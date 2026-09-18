"""P16 proof-provider registrations."""

from omnexa.domains.integrations.providers.github import GitHubAdapter
from omnexa.domains.integrations.providers.slack import SlackAdapter
from omnexa.domains.integrations.registry import ActionDefinition, IntegrationDefinition, registry
from omnexa.domains.integrations.schemas import AuthenticationType, RiskClass

GITHUB_DEFINITION = IntegrationDefinition(
    key='github',
    display_name='GitHub',
    authentication_type=AuthenticationType.OAUTH2,
    scopes=('repo', 'read:user'),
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


def register_proof_providers() -> None:
    try:
        registry.get_definition('github')
    except KeyError:
        registry.register(GITHUB_DEFINITION, GitHubAdapter())
    try:
        registry.get_definition('slack')
    except KeyError:
        registry.register(SLACK_DEFINITION, SlackAdapter())


register_proof_providers()
