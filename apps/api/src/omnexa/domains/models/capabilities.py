"""Model capabilities."""

from typing import Any


class Capability:
    CHAT = 'chat'
    STREAMING = 'streaming'
    TOOLS = 'tools'
    VISION = 'vision'
    REASONING = 'reasoning'

    ALL = frozenset({CHAT, STREAMING, TOOLS, VISION, REASONING})

    @staticmethod
    def validate(capability: str) -> bool:
        return capability in Capability.ALL

    @staticmethod
    def from_dict(data: dict[str, Any]) -> set[str]:
        return {c for c in data if c in Capability.ALL}
