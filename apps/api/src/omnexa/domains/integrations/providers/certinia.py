"""Certinia PSA provider adapter and business analytics engine."""

from __future__ import annotations

import json
import re
from typing import Any, cast
from urllib.parse import urlencode, urlparse

import httpx

from omnexa.core.config import settings
from omnexa.domains.integrations.credentials import redact
from omnexa.domains.integrations.exceptions import (
    ActionValidationFailed,
    ProviderAuthenticationError,
    ProviderError,
    ProviderRateLimited,
)
from omnexa.domains.integrations.executor import SafeHttpClient, generate_pkce_pair
from omnexa.domains.integrations.registry import ProviderAdapter

_RECORD_ID_RE = re.compile(r'^[a-zA-Z0-9]{15,18}$')
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _parse_scopes(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope for scope in value.replace(',', ' ').split() if scope))


def _requested_scopes() -> tuple[str, ...]:
    scopes = _parse_scopes(settings.certinia_scopes)
    if not scopes:
        raise ProviderAuthenticationError(message='Certinia OAuth scopes are not configured')
    return scopes


def _validate_instance_url(instance_url: str | None) -> str:
    if not instance_url or not isinstance(instance_url, str):
        raise ProviderAuthenticationError(message='Certinia instance URL is missing')
    try:
        parsed = urlparse(instance_url)
    except ValueError as exc:
        raise ProviderError(
            code='integration.unsafe_url', message='Certinia instance URL is invalid'
        ) from exc
    if parsed.scheme != 'https' or not parsed.hostname:
        raise ProviderError(
            code='integration.unsafe_url', message='Certinia instance URL must be HTTPS'
        )
    if parsed.username or parsed.password or parsed.fragment:
        raise ProviderError(
            code='integration.unsafe_url', message='Certinia instance URL is invalid'
        )
    if parsed.port not in {None, 443}:
        raise ProviderError(
            code='integration.unsafe_url', message='Certinia instance URL port is invalid'
        )
    host = parsed.hostname.lower()
    if not (
        host == 'login.salesforce.com'
        or host == 'test.salesforce.com'
        or host.endswith('.salesforce.com')
        or host.endswith('.force.com')
    ):
        raise ProviderError(
            code='integration.unsafe_url', message='Certinia instance host is not permitted'
        )
    return f'https://{host}'


def _escape_soql_literal(value: str) -> str:
    return value.replace('\\', '\\\\').replace("'", "\\'")


class CertiniaAdapter(ProviderAdapter):
    key = 'certinia'
    auth_host = 'login.salesforce.com'
    allowed_hosts = frozenset(
        {
            'login.salesforce.com',
            'test.salesforce.com',
            '*.salesforce.com',
            '*.force.com',
        }
    )
    redirect_allowlist = frozenset(
        {
            'salesforce.com',
            'force.com',
            '*.salesforce.com',
            '*.force.com',
        }
    )

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client
        self.http = SafeHttpClient(
            set(self.allowed_hosts),
            client=client,
            integration_key='certinia',
        )

    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        *,
        pkce: bool = False,
        code_challenge: str | None = None,
    ) -> str:
        client_id = settings.certinia_client_id
        if not client_id:
            raise ProviderAuthenticationError(message='Certinia OAuth client is not configured')
        requested_scopes = _requested_scopes()
        params: dict[str, str] = {
            'response_type': 'code',
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'scope': ' '.join(requested_scopes),
            'state': state,
        }
        if pkce:
            if code_challenge:
                params['code_challenge'] = code_challenge
            else:
                _, code_challenge = generate_pkce_pair()
                params['code_challenge'] = code_challenge
            params['code_challenge_method'] = 'S256'
        query = urlencode(params)
        return f'https://{self.auth_host}/services/oauth2/authorize?{query}'

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        *,
        state: str | None = None,
        pkce_verifier: str | None = None,
    ) -> dict[str, Any]:
        client_id = settings.certinia_client_id
        client_secret = settings.certinia_client_secret
        if not client_id or not client_secret:
            raise ProviderAuthenticationError(message='Certinia OAuth client is not configured')
        data: dict[str, str] = {
            'grant_type': 'authorization_code',
            'client_id': client_id,
            'client_secret': client_secret,
            'code': code,
            'redirect_uri': redirect_uri,
        }
        if pkce_verifier:
            data['code_verifier'] = pkce_verifier
        response = await self.http.request(
            'POST',
            f'https://{self.auth_host}/services/oauth2/token',
            data=data,
        )
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderAuthenticationError()
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderAuthenticationError() from exc
        if not isinstance(payload, dict) or not payload.get('access_token'):
            raise ProviderAuthenticationError()
        instance_url = _validate_instance_url(payload.get('instance_url'))
        scopes_raw = payload.get('scope', '')
        scopes = _parse_scopes(scopes_raw) if isinstance(scopes_raw, str) else ()
        if not scopes:
            scopes = _requested_scopes()
        return {
            'access_token': payload['access_token'],
            'refresh_token': payload.get('refresh_token'),
            'instance_url': instance_url,
            'id': payload.get('id'),
            'signature': payload.get('signature'),
            'token_type': payload.get('token_type', 'Bearer'),
            'issued_at': payload.get('issued_at'),
            'scope': list(scopes),
        }

    async def refresh(self, credentials: dict[str, Any]) -> dict[str, Any]:
        client_id = settings.certinia_client_id
        client_secret = settings.certinia_client_secret
        refresh_token = credentials.get('refresh_token')
        if not client_id or not client_secret or not refresh_token:
            raise ProviderAuthenticationError(message='Certinia refresh credentials missing')
        data: dict[str, str] = {
            'grant_type': 'refresh_token',
            'client_id': client_id,
            'client_secret': client_secret,
            'refresh_token': str(refresh_token),
        }
        response = await self.http.request(
            'POST',
            f'https://{self.auth_host}/services/oauth2/token',
            data=data,
        )
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderAuthenticationError()
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderAuthenticationError() from exc
        if not isinstance(payload, dict) or not payload.get('access_token'):
            raise ProviderAuthenticationError()
        updated = dict(credentials)
        updated['access_token'] = payload['access_token']
        if payload.get('refresh_token'):
            updated['refresh_token'] = payload['refresh_token']
        if payload.get('instance_url'):
            updated['instance_url'] = _validate_instance_url(payload['instance_url'])
        return updated

    async def _query(
        self,
        instance_url: str,
        access_token: str,
        query: str,
    ) -> dict[str, Any]:
        headers = {
            'Authorization': f'Bearer {access_token}',
            'Accept': 'application/json',
        }
        response = await self.http.request(
            'GET',
            f'{instance_url}/services/data/v60.0/query',
            headers=headers,
            params={'q': query},
        )
        if response.status_code == 401:
            raise ProviderAuthenticationError()
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderError(message='Certinia query failed')
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(message='Certinia returned an invalid response') from exc
        return cast(dict[str, Any], redact(payload))

    async def execute(
        self,
        connection_id: str,
        action_key: str,
        arguments: dict[str, Any],
        credentials: dict[str, Any],
    ) -> dict[str, Any]:
        access_token = credentials.get('access_token')
        if not access_token:
            raise ProviderAuthenticationError(message='Certinia access token is missing')
        instance_url = _validate_instance_url(credentials.get('instance_url'))

        if action_key == 'certinia.projects.read':
            return await self._execute_projects_read(instance_url, access_token, arguments)
        if action_key == 'certinia.resources.read':
            return await self._execute_resources_read(instance_url, access_token, arguments)
        if action_key == 'certinia.timecards.read':
            return await self._execute_timecards_read(instance_url, access_token, arguments)
        if action_key == 'certinia.actuals.read':
            return await self._execute_actuals_read(instance_url, access_token, arguments)
        if action_key == 'certinia.analytics.anomalies':
            return await self._execute_anomalies_analysis(instance_url, access_token, arguments)
        if action_key == 'certinia.analytics.summary':
            return await self._execute_summary_analysis(instance_url, access_token, arguments)
        raise ProviderError(message='Certinia action is not implemented')

    async def _execute_projects_read(
        self, instance_url: str, access_token: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        clauses = []
        project_id = arguments.get('project_id')
        if project_id:
            if not isinstance(project_id, str) or not _RECORD_ID_RE.match(project_id):
                raise ActionValidationFailed(message='Invalid project_id')
            clauses.append(f"Id = '{_escape_soql_literal(project_id)}'")
        status = arguments.get('status')
        if status:
            if not isinstance(status, str):
                raise ActionValidationFailed(message='Invalid status')
            clauses.append(f"pse__Project_Status__c = '{_escape_soql_literal(status)}'")
        account_id = arguments.get('account_id')
        if account_id:
            if not isinstance(account_id, str) or not _RECORD_ID_RE.match(account_id):
                raise ActionValidationFailed(message='Invalid account_id')
            clauses.append(f"pse__Account__c = '{_escape_soql_literal(account_id)}'")

        limit = min(int(arguments.get('limit', 50)), 200)
        where_clause = f' WHERE {" AND ".join(clauses)}' if clauses else ''
        query = (
            'SELECT Id, Name, pse__Account__c, pse__Account__r.Name, pse__Project_Status__c, '
            'pse__Stage__c, pse__Start_Date__c, pse__End_Date__c, pse__Bookings__c, '
            'pse__Billings__c, pse__Planned_Hours__c, pse__Total_Assigned_Hours__c, '
            'pse__Project_Manager__c, pse__Project_Manager__r.Name '
            f'FROM pse__Proj__c{where_clause} ORDER BY Name LIMIT {limit}'
        )
        return await self._query(instance_url, access_token, query)

    async def _execute_resources_read(
        self, instance_url: str, access_token: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        clauses = ['pse__Is_Resource__c = true']
        resource_id = arguments.get('resource_id')
        if resource_id:
            if not isinstance(resource_id, str) or not _RECORD_ID_RE.match(resource_id):
                raise ActionValidationFailed(message='Invalid resource_id')
            clauses.append(f"Id = '{_escape_soql_literal(resource_id)}'")
        role = arguments.get('role')
        if role:
            if not isinstance(role, str):
                raise ActionValidationFailed(message='Invalid role')
            clauses.append(f"pse__Resource_Role__c = '{_escape_soql_literal(role)}'")
        region_id = arguments.get('region_id')
        if region_id:
            if not isinstance(region_id, str) or not _RECORD_ID_RE.match(region_id):
                raise ActionValidationFailed(message='Invalid region_id')
            clauses.append(f"pse__Region__c = '{_escape_soql_literal(region_id)}'")

        limit = min(int(arguments.get('limit', 50)), 200)
        where_clause = f' WHERE {" AND ".join(clauses)}'
        query = (
            'SELECT Id, Name, Email, pse__Resource_Role__c, pse__Region__c, '
            'pse__Region__r.Name, pse__Is_Resource__c, pse__Is_Resource_Active__c, '
            'pse__Utilization_Target__c '
            f'FROM Contact{where_clause} ORDER BY Name LIMIT {limit}'
        )
        return await self._query(instance_url, access_token, query)

    async def _execute_timecards_read(
        self, instance_url: str, access_token: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        clauses = []
        project_id = arguments.get('project_id')
        if project_id:
            if not isinstance(project_id, str) or not _RECORD_ID_RE.match(project_id):
                raise ActionValidationFailed(message='Invalid project_id')
            clauses.append(f"pse__Project__c = '{_escape_soql_literal(project_id)}'")
        resource_id = arguments.get('resource_id')
        if resource_id:
            if not isinstance(resource_id, str) or not _RECORD_ID_RE.match(resource_id):
                raise ActionValidationFailed(message='Invalid resource_id')
            clauses.append(f"pse__Resource__c = '{_escape_soql_literal(resource_id)}'")
        start_date = arguments.get('start_date')
        if start_date:
            if not isinstance(start_date, str) or not _DATE_RE.match(start_date):
                raise ActionValidationFailed(message='Invalid start_date (YYYY-MM-DD expected)')
            clauses.append(f'pse__Start_Date__c >= {start_date}')
        end_date = arguments.get('end_date')
        if end_date:
            if not isinstance(end_date, str) or not _DATE_RE.match(end_date):
                raise ActionValidationFailed(message='Invalid end_date (YYYY-MM-DD expected)')
            clauses.append(f'pse__End_Date__c <= {end_date}')
        status = arguments.get('status')
        if status:
            if not isinstance(status, str):
                raise ActionValidationFailed(message='Invalid status')
            clauses.append(f"pse__Status__c = '{_escape_soql_literal(status)}'")

        limit = min(int(arguments.get('limit', 50)), 200)
        where_clause = f' WHERE {" AND ".join(clauses)}' if clauses else ''
        query = (
            'SELECT Id, Name, pse__Project__c, pse__Project__r.Name, pse__Resource__c, '
            'pse__Resource__r.Name, pse__Start_Date__c, pse__End_Date__c, pse__Total_Hours__c, '
            'pse__Total_Billable_Amount__c, pse__Status__c, pse__Billable__c, pse__Approved__c, '
            'pse__Include_In_Financials__c '
            f'FROM pse__Timecard_Header__c{where_clause} ORDER BY pse__Start_Date__c DESC LIMIT {limit}'
        )
        return await self._query(instance_url, access_token, query)

    async def _execute_actuals_read(
        self, instance_url: str, access_token: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        clauses = []
        project_id = arguments.get('project_id')
        if project_id:
            if not isinstance(project_id, str) or not _RECORD_ID_RE.match(project_id):
                raise ActionValidationFailed(message='Invalid project_id')
            clauses.append(f"pse__Project__c = '{_escape_soql_literal(project_id)}'")
        time_period_id = arguments.get('time_period_id')
        if time_period_id:
            if not isinstance(time_period_id, str) or not _RECORD_ID_RE.match(time_period_id):
                raise ActionValidationFailed(message='Invalid time_period_id')
            clauses.append(f"pse__Time_Period__c = '{_escape_soql_literal(time_period_id)}'")
        category = arguments.get('transaction_category')
        if category:
            if not isinstance(category, str):
                raise ActionValidationFailed(message='Invalid transaction_category')
            clauses.append(f"pse__Transaction_Category__c = '{_escape_soql_literal(category)}'")

        limit = min(int(arguments.get('limit', 50)), 200)
        where_clause = f' WHERE {" AND ".join(clauses)}' if clauses else ''
        query = (
            'SELECT Id, Name, pse__Project__c, pse__Project__r.Name, pse__Transaction_Category__c, '
            'pse__Amount__c, pse__Billable_Amount__c, pse__Cost_Amount__c, pse__Hours__c, '
            'pse__Type__c, pse__Time_Period__c, pse__Effective_Date__c '
            f'FROM pse__Actuals__c{where_clause} ORDER BY Name LIMIT {limit}'
        )
        return await self._query(instance_url, access_token, query)

    async def _execute_anomalies_analysis(
        self, instance_url: str, access_token: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        project_id = arguments.get('project_id')
        threshold_hours = float(arguments.get('threshold_hours_per_day', 12.0))
        budget_variance_threshold = float(arguments.get('budget_variance_threshold_percent', 15.0))

        projects_res = await self._execute_projects_read(
            instance_url, access_token, {'project_id': project_id} if project_id else {}
        )
        timecards_res = await self._execute_timecards_read(
            instance_url,
            access_token,
            {'project_id': project_id, 'limit': 200} if project_id else {'limit': 200},
        )
        actuals_res = await self._execute_actuals_read(
            instance_url,
            access_token,
            {'project_id': project_id, 'limit': 200} if project_id else {'limit': 200},
        )

        projects = projects_res.get('records', [])
        timecards = timecards_res.get('records', [])
        actuals = actuals_res.get('records', [])

        anomalies: list[dict[str, Any]] = []
        grounded_records: set[str] = set()

        for tc in timecards:
            tc_id = tc.get('Id')
            if tc_id:
                grounded_records.add(tc_id)
            hours = float(tc.get('pse__Total_Hours__c') or 0.0)
            if hours > (threshold_hours * 5):
                anomalies.append(
                    {
                        'type': 'OVER_UTILIZATION',
                        'severity': 'high',
                        'description': f'Timecard {tc_id} logged excessive hours ({hours:.1f} hrs) exceeding threshold ({threshold_hours * 5:.1f} hrs/wk)',
                        'record_ids': [tc_id] if tc_id else [],
                    }
                )
            proj_status = (
                tc.get('pse__Project__r', {}).get('pse__Project_Status__c')
                if isinstance(tc.get('pse__Project__r'), dict)
                else None
            )
            if not tc.get('pse__Approved__c') and proj_status in {
                'Completed',
                'Closed',
                'Delivered',
            }:
                anomalies.append(
                    {
                        'type': 'UNAPPROVED_TIMECARD_ON_CLOSED_PROJECT',
                        'severity': 'medium',
                        'description': f'Timecard {tc_id} is unapproved on closed/completed project',
                        'record_ids': [tc_id] if tc_id else [],
                    }
                )

        for proj in projects:
            p_id = proj.get('Id')
            if p_id:
                grounded_records.add(p_id)
            bookings = float(proj.get('pse__Bookings__c') or 0.0)
            billings = float(proj.get('pse__Billings__c') or 0.0)
            if bookings > 0 and billings > (bookings * (1 + budget_variance_threshold / 100.0)):
                variance = ((billings - bookings) / bookings) * 100.0
                anomalies.append(
                    {
                        'type': 'BUDGET_OVERRUN',
                        'severity': 'high',
                        'description': f'Project {proj.get("Name")} billings (${billings:,.2f}) exceeded budget (${bookings:,.2f}) by {variance:.1f}%',
                        'record_ids': [p_id] if p_id else [],
                    }
                )

        for act in actuals:
            act_id = act.get('Id')
            if act_id:
                grounded_records.add(act_id)
            amount = float(act.get('pse__Amount__c') or 0.0)
            category = act.get('pse__Transaction_Category__c', '')
            if amount < 0 and 'Adjustment' not in category and 'Credit' not in category:
                anomalies.append(
                    {
                        'type': 'NEGATIVE_ACTUAL_AMOUNT',
                        'severity': 'low',
                        'description': f'Actual record {act_id} contains unexpected negative amount (${amount:,.2f}) without adjustment category',
                        'record_ids': [act_id] if act_id else [],
                    }
                )

        return {
            'project_id': project_id,
            'anomalies': anomalies,
            'total_anomalies': len(anomalies),
            'grounded_records': sorted(grounded_records),
        }

    async def _execute_summary_analysis(
        self, instance_url: str, access_token: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        project_id = arguments.get('project_id')
        account_id = arguments.get('account_id')

        projects_args: dict[str, Any] = {}
        if project_id:
            projects_args['project_id'] = project_id
        if account_id:
            projects_args['account_id'] = account_id

        projects_res = await self._execute_projects_read(instance_url, access_token, projects_args)
        timecards_res = await self._execute_timecards_read(
            instance_url,
            access_token,
            {'project_id': project_id, 'limit': 200} if project_id else {'limit': 200},
        )
        actuals_res = await self._execute_actuals_read(
            instance_url,
            access_token,
            {'project_id': project_id, 'limit': 200} if project_id else {'limit': 200},
        )

        projects = projects_res.get('records', [])
        timecards = timecards_res.get('records', [])
        actuals = actuals_res.get('records', [])

        grounded_records: set[str] = set()
        total_bookings = sum(float(p.get('pse__Bookings__c') or 0.0) for p in projects)
        total_billings = sum(float(p.get('pse__Billings__c') or 0.0) for p in projects)
        total_planned_hours = sum(float(p.get('pse__Planned_Hours__c') or 0.0) for p in projects)
        total_assigned_hours = sum(
            float(p.get('pse__Total_Assigned_Hours__c') or 0.0) for p in projects
        )
        for p in projects:
            if p.get('Id'):
                grounded_records.add(p['Id'])

        total_timecard_hours = sum(float(tc.get('pse__Total_Hours__c') or 0.0) for tc in timecards)
        for tc in timecards:
            if tc.get('Id'):
                grounded_records.add(tc['Id'])

        total_cost = sum(
            float(act.get('pse__Cost_Amount__c') or act.get('pse__Amount__c') or 0.0)
            for act in actuals
            if 'Cost' in str(act.get('pse__Type__c', ''))
            or 'Expense' in str(act.get('pse__Transaction_Category__c', ''))
        )
        for act in actuals:
            if act.get('Id'):
                grounded_records.add(act['Id'])

        gross_margin = total_billings - total_cost
        margin_percent = (gross_margin / total_billings * 100.0) if total_billings > 0 else 0.0
        burn_rate_percent = (total_billings / total_bookings * 100.0) if total_bookings > 0 else 0.0
        hours_variance = (
            ((total_timecard_hours - total_planned_hours) / total_planned_hours * 100.0)
            if total_planned_hours > 0
            else 0.0
        )

        if (total_planned_hours > 0 and total_timecard_hours > total_planned_hours * 1.20) or (
            total_bookings > 0 and total_billings > total_bookings * 1.20
        ):
            health = 'critical'
        elif (total_planned_hours > 0 and total_timecard_hours > total_planned_hours * 1.05) or (
            total_bookings > 0 and total_billings > total_bookings * 1.05
        ):
            health = 'at_risk'
        else:
            health = 'healthy'

        findings: list[str] = []
        if projects:
            findings.append(
                f'Analyzed {len(projects)} project(s) with total planned budget of ${total_bookings:,.2f}.'
            )
        findings.append(
            f'Recorded actual billings of ${total_billings:,.2f} against expenses/cost of ${total_cost:,.2f} (margin: {margin_percent:.1f}%).'
        )
        findings.append(
            f'Logged {total_timecard_hours:,.1f} timecard hours against {total_planned_hours:,.1f} planned hours (variance: {hours_variance:+.1f}%).'
        )
        findings.append(f'Computed project health status: {health.upper()}.')

        return {
            'project_id': project_id,
            'account_id': account_id,
            'project_count': len(projects),
            'health': health,
            'financials': {
                'total_bookings': total_bookings,
                'total_billings': total_billings,
                'total_cost': total_cost,
                'gross_margin': gross_margin,
                'margin_percent': round(margin_percent, 2),
                'burn_rate_percent': round(burn_rate_percent, 2),
            },
            'hours': {
                'planned_hours': total_planned_hours,
                'assigned_hours': total_assigned_hours,
                'actual_hours': total_timecard_hours,
                'variance_percent': round(hours_variance, 2),
            },
            'key_findings': findings,
            'grounded_records': sorted(grounded_records),
        }

    def verify_webhook(
        self,
        raw_body: bytes,
        headers: dict[str, str],
        credentials: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        try:
            payload = json.loads(raw_body.decode())
        except (UnicodeDecodeError, ValueError) as exc:
            raise ProviderError(message='Certinia webhook body is malformed') from exc
        if not isinstance(payload, dict):
            raise ProviderError(message='Certinia webhook body is malformed')
        event_id = (
            headers.get('x-certinia-event-id') or payload.get('replayId') or payload.get('id')
        )
        if not event_id:
            raise ProviderError(message='Certinia webhook event ID is missing')
        return str(event_id), {
            'type': payload.get('event', {}).get('type') or 'certinia.event',
            'payload': payload,
            'provider_account_id': credentials.get('id'),
        }
