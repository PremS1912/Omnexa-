"""Conversation domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class ConversationError(DomainError):
    code = 'conversations.error'
    message = 'A conversation error occurred.'

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


class ProjectNotFound(ConversationError):
    code = 'conversations.project_not_found'
    message = 'Project not found.'


class ConversationNotFound(ConversationError):
    code = 'conversations.conversation_not_found'
    message = 'Conversation not found.'


class MessageNotFound(ConversationError):
    code = 'conversations.message_not_found'
    message = 'Message not found.'


class ConversationArchived(ConversationError):
    code = 'conversations.conversation_archived'
    message = 'Conversation has been archived.'


class InvalidMessageRole(ConversationError):
    code = 'conversations.invalid_message_role'
    message = 'Invalid message role.'
