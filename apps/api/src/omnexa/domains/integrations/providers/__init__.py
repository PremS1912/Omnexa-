"""Integration provider registrations."""

from omnexa.domains.integrations.providers.certinia import CertiniaAdapter
from omnexa.domains.integrations.providers.github import GitHubAdapter
from omnexa.domains.integrations.providers.google_analytics import GoogleAnalyticsAdapter
from omnexa.domains.integrations.providers.google_search_console import GoogleSearchConsoleAdapter
from omnexa.domains.integrations.providers.salesforce import SalesforceAdapter
from omnexa.domains.integrations.providers.slack import SlackAdapter
from omnexa.domains.integrations.registry import ActionDefinition, IntegrationDefinition, registry
from omnexa.domains.integrations.schemas import AuthenticationType, RiskClass

GITHUB_DEFINITION = IntegrationDefinition(
    key='github',
    display_name='GitHub',
    authentication_type=AuthenticationType.OAUTH2,
    scopes=('read:user',),
    capabilities={
        'repository.read': RiskClass.READ,
        'issue.read': RiskClass.READ,
        'pull_request.read': RiskClass.READ,
        'issue_comment.write': RiskClass.EXTERNAL,
    },
    rate_limits={'requests_per_minute': 50},
    webhook_support=True,
    documentation_url='https://docs.github.com',
    actions={
        'github.repository.read': ActionDefinition(
            key='github.repository.read',
            input_schema={
                'type': 'object',
                'required': ['owner', 'repo'],
                'properties': {'owner': {'type': 'string'}, 'repo': {'type': 'string'}},
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'github.issue.read': ActionDefinition(
            key='github.issue.read',
            input_schema={
                'type': 'object',
                'required': ['owner', 'repo', 'number'],
                'properties': {
                    'owner': {'type': 'string'},
                    'repo': {'type': 'string'},
                    'number': {'type': 'integer', 'minimum': 1},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'github.pull_request.read': ActionDefinition(
            key='github.pull_request.read',
            input_schema={
                'type': 'object',
                'required': ['owner', 'repo', 'number'],
                'properties': {
                    'owner': {'type': 'string'},
                    'repo': {'type': 'string'},
                    'number': {'type': 'integer', 'minimum': 1},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'github.issue_comment.write': ActionDefinition(
            key='github.issue_comment.write',
            input_schema={
                'type': 'object',
                'required': ['owner', 'repo', 'number', 'body'],
                'properties': {
                    'owner': {'type': 'string'},
                    'repo': {'type': 'string'},
                    'number': {'type': 'integer', 'minimum': 1},
                    'body': {'type': 'string', 'minLength': 1, 'maxLength': 65536},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.EXTERNAL,
            requires_approval=True,
            max_request_bytes=64 * 1024,
        ),
    },
)

SLACK_DEFINITION = IntegrationDefinition(
    key='slack',
    display_name='Slack',
    authentication_type=AuthenticationType.OAUTH2,
    scopes=('channels:read', 'groups:read', 'mpim:read', 'im:read', 'chat:write'),
    capabilities={
        'channels.read': RiskClass.READ,
        'messages.read': RiskClass.READ,
        'messages.write': RiskClass.EXTERNAL,
    },
    rate_limits={'requests_per_minute': 50},
    webhook_support=True,
    documentation_url='https://api.slack.com',
    actions={
        'slack.channels.read': ActionDefinition(
            key='slack.channels.read',
            input_schema={'type': 'object', 'additionalProperties': False},
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'slack.messages.read': ActionDefinition(
            key='slack.messages.read',
            input_schema={
                'type': 'object',
                'required': ['channel'],
                'properties': {
                    'channel': {'type': 'string', 'minLength': 1},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'default': 20},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'slack.messages.write': ActionDefinition(
            key='slack.messages.write',
            input_schema={
                'type': 'object',
                'required': ['channel', 'text'],
                'properties': {
                    'channel': {'type': 'string', 'minLength': 1},
                    'text': {'type': 'string', 'minLength': 1, 'maxLength': 3000},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.EXTERNAL,
            requires_approval=True,
            max_request_bytes=4 * 1024,
        ),
    },
)


SALESFORCE_DEFINITION = IntegrationDefinition(
    key='salesforce',
    display_name='Salesforce',
    authentication_type=AuthenticationType.OAUTH2,
    scopes=('api', 'refresh_token'),
    capabilities={
        'object.describe': RiskClass.READ,
        'record.read': RiskClass.READ,
        'report.read': RiskClass.READ,
        'soql.query': RiskClass.READ,
    },
    rate_limits={'requests_per_minute': 100},
    webhook_support=False,
    documentation_url='https://developer.salesforce.com/docs/atlas.en-us.api_rest.meta/api_rest/',
    actions={
        'salesforce.object.describe': ActionDefinition(
            key='salesforce.object.describe',
            input_schema={
                'type': 'object',
                'required': ['sobject'],
                'properties': {'sobject': {'type': 'string', 'minLength': 1, 'maxLength': 100}},
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'salesforce.record.read': ActionDefinition(
            key='salesforce.record.read',
            input_schema={
                'type': 'object',
                'required': ['sobject', 'record_id'],
                'properties': {
                    'sobject': {'type': 'string', 'minLength': 1, 'maxLength': 100},
                    'record_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'fields': {'type': 'array', 'items': {'type': 'string'}},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'salesforce.report.read': ActionDefinition(
            key='salesforce.report.read',
            input_schema={
                'type': 'object',
                'required': ['report_id'],
                'properties': {
                    'report_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'include_details': {'type': 'boolean', 'default': True},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'salesforce.soql.query': ActionDefinition(
            key='salesforce.soql.query',
            input_schema={
                'type': 'object',
                'required': ['query'],
                'properties': {
                    'query': {'type': 'string', 'minLength': 1, 'maxLength': 20000},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
    },
)


CERTINIA_DEFINITION = IntegrationDefinition(
    key='certinia',
    display_name='Certinia PSA',
    authentication_type=AuthenticationType.OAUTH2,
    scopes=('api', 'refresh_token'),
    capabilities={
        'projects.read': RiskClass.READ,
        'resources.read': RiskClass.READ,
        'timecards.read': RiskClass.READ,
        'actuals.read': RiskClass.READ,
        'analytics.anomalies': RiskClass.READ,
        'analytics.summary': RiskClass.READ,
    },
    rate_limits={'requests_per_minute': 100},
    webhook_support=False,
    documentation_url='https://help.certinia.com/psa/',
    actions={
        'certinia.projects.read': ActionDefinition(
            key='certinia.projects.read',
            input_schema={
                'type': 'object',
                'properties': {
                    'project_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'status': {'type': 'string', 'maxLength': 50},
                    'account_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'certinia.resources.read': ActionDefinition(
            key='certinia.resources.read',
            input_schema={
                'type': 'object',
                'properties': {
                    'resource_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'role': {'type': 'string', 'maxLength': 100},
                    'region_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'certinia.timecards.read': ActionDefinition(
            key='certinia.timecards.read',
            input_schema={
                'type': 'object',
                'properties': {
                    'project_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'resource_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'start_date': {'type': 'string', 'pattern': r'^\d{4}-\d{2}-\d{2}$'},
                    'end_date': {'type': 'string', 'pattern': r'^\d{4}-\d{2}-\d{2}$'},
                    'status': {'type': 'string', 'maxLength': 50},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'certinia.actuals.read': ActionDefinition(
            key='certinia.actuals.read',
            input_schema={
                'type': 'object',
                'properties': {
                    'project_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'time_period_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'transaction_category': {'type': 'string', 'maxLength': 100},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'certinia.analytics.anomalies': ActionDefinition(
            key='certinia.analytics.anomalies',
            input_schema={
                'type': 'object',
                'properties': {
                    'project_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'threshold_hours_per_day': {
                        'type': 'number',
                        'minimum': 8.0,
                        'maximum': 24.0,
                        'default': 12.0,
                    },
                    'budget_variance_threshold_percent': {
                        'type': 'number',
                        'minimum': 0.0,
                        'maximum': 100.0,
                        'default': 15.0,
                    },
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'certinia.analytics.summary': ActionDefinition(
            key='certinia.analytics.summary',
            input_schema={
                'type': 'object',
                'properties': {
                    'project_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                    'account_id': {'type': 'string', 'minLength': 15, 'maxLength': 18},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
    },
)

GOOGLE_SEARCH_CONSOLE_DEFINITION = IntegrationDefinition(
    key='google_search_console',
    display_name='Google Search Console',
    authentication_type=AuthenticationType.OAUTH2,
    scopes=('https://www.googleapis.com/auth/webmasters.readonly',),
    capabilities={
        'sites.read': RiskClass.READ,
        'search_analytics.read': RiskClass.READ,
        'url_inspection.read': RiskClass.READ,
        'sitemaps.read': RiskClass.READ,
    },
    rate_limits={'requests_per_minute': 100},
    webhook_support=False,
    documentation_url='https://developers.google.com/webmaster-tools',
    actions={
        'gsc.sites.list': ActionDefinition(
            key='gsc.sites.list',
            input_schema={'type': 'object'},
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'gsc.search_analytics.query': ActionDefinition(
            key='gsc.search_analytics.query',
            input_schema={
                'type': 'object',
                'required': ['site_url', 'start_date', 'end_date'],
                'properties': {
                    'site_url': {'type': 'string', 'minLength': 1},
                    'start_date': {'type': 'string', 'minLength': 10, 'maxLength': 10},
                    'end_date': {'type': 'string', 'minLength': 10, 'maxLength': 10},
                    'dimensions': {'type': 'array', 'items': {'type': 'string'}},
                    'row_limit': {
                        'type': 'integer',
                        'minimum': 1,
                        'maximum': 25000,
                        'default': 1000,
                    },
                    'start_row': {'type': 'integer', 'minimum': 0, 'default': 0},
                    'type': {'type': 'string', 'default': 'web'},
                    'dimension_filter_groups': {'type': 'array', 'items': {'type': 'object'}},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'gsc.url_inspection.inspect': ActionDefinition(
            key='gsc.url_inspection.inspect',
            input_schema={
                'type': 'object',
                'required': ['site_url', 'inspection_url'],
                'properties': {
                    'site_url': {'type': 'string', 'minLength': 1},
                    'inspection_url': {'type': 'string', 'minLength': 1},
                    'language_code': {'type': 'string', 'default': 'en'},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'gsc.sitemaps.list': ActionDefinition(
            key='gsc.sitemaps.list',
            input_schema={
                'type': 'object',
                'required': ['site_url'],
                'properties': {
                    'site_url': {'type': 'string', 'minLength': 1},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
    },
)

GOOGLE_ANALYTICS_DEFINITION = IntegrationDefinition(
    key='google_analytics',
    display_name='Google Analytics 4',
    authentication_type=AuthenticationType.OAUTH2,
    scopes=('https://www.googleapis.com/auth/analytics.readonly',),
    capabilities={
        'properties.read': RiskClass.READ,
        'reports.read': RiskClass.READ,
    },
    rate_limits={'requests_per_minute': 100},
    webhook_support=False,
    documentation_url='https://developers.google.com/analytics',
    actions={
        'ga4.properties.list': ActionDefinition(
            key='ga4.properties.list',
            input_schema={'type': 'object'},
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
        'ga4.reports.run': ActionDefinition(
            key='ga4.reports.run',
            input_schema={
                'type': 'object',
                'required': ['property_id', 'start_date', 'end_date'],
                'properties': {
                    'property_id': {'type': 'string', 'minLength': 1},
                    'start_date': {'type': 'string', 'minLength': 10, 'maxLength': 10},
                    'end_date': {'type': 'string', 'minLength': 10, 'maxLength': 10},
                    'metrics': {'type': 'array', 'items': {'type': 'string'}},
                    'dimensions': {'type': 'array', 'items': {'type': 'string'}},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100000, 'default': 1000},
                    'dimension_filter': {'type': 'object'},
                    'metric_filter': {'type': 'object'},
                },
                'additionalProperties': False,
            },
            output_schema={'type': 'object'},
            risk_class=RiskClass.READ,
            idempotent=True,
        ),
    },
)


def register_proof_providers() -> None:
    try:
        registry.get_definition('github')
    except KeyError:
        registry.register(GITHUB_DEFINITION, GitHubAdapter())
    try:
        registry.get_definition('slack')
    except KeyError:
        registry.register(SLACK_DEFINITION, SlackAdapter())
    try:
        registry.get_definition('salesforce')
    except KeyError:
        registry.register(SALESFORCE_DEFINITION, SalesforceAdapter())
    try:
        registry.get_definition('certinia')
    except KeyError:
        registry.register(CERTINIA_DEFINITION, CertiniaAdapter())
    try:
        registry.get_definition('google_search_console')
    except KeyError:
        registry.register(GOOGLE_SEARCH_CONSOLE_DEFINITION, GoogleSearchConsoleAdapter())
    try:
        registry.get_definition('google_analytics')
    except KeyError:
        registry.register(GOOGLE_ANALYTICS_DEFINITION, GoogleAnalyticsAdapter())


register_proof_providers()
