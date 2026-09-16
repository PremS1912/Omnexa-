"""UUIDv7 generation for Python 3.12 compatibility.

Canonical runtime is Python 3.12 (ADR-0002) which lacks uuid.uuid7()
(added in Python 3.14). UUIDv7 is required by ADR-0003.
This implementation generates standard RFC 9562 UUIDv7 without external
dependencies.
"""

import time
import uuid


def uuid7() -> uuid.UUID:
    """Generate a UUIDv7 in application code."""
    timestamp = int(time.time() * 1000) & 0xFFFFFFFFFFFF
    buf = bytearray(uuid.uuid4().bytes)
    buf[0] = (timestamp >> 40) & 0xFF
    buf[1] = (timestamp >> 32) & 0xFF
    buf[2] = (timestamp >> 24) & 0xFF
    buf[3] = (timestamp >> 16) & 0xFF
    buf[4] = (timestamp >> 8) & 0xFF
    buf[5] = timestamp & 0xFF
    buf[6] = (buf[6] & 0x0F) | 0x70
    buf[7] = (buf[7] & 0x3F) | 0x80
    return uuid.UUID(bytes=bytes(buf))
