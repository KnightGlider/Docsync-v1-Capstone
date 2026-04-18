"""ID generation. API Contract §2 — ULID-style strings with entity prefix.

We use uuid4 (stdlib) rendered base32 for ordering-insensitive uniqueness. A true
ULID is not in the allow-listed dependencies and is unnecessary for correctness.
"""

from __future__ import annotations

import base64
import uuid


def new_id(prefix: str) -> str:
    """Return a prefixed short id, e.g. `new_id('proj')` → `proj_01HZX...`."""
    raw = uuid.uuid4().bytes
    # base32 without padding — 26 chars, uppercase, lexicographically safe.
    token = base64.b32encode(raw).rstrip(b"=").decode("ascii")
    return f"{prefix}_{token}"
