"""DTC byte decode, matching python-OBD ``parse_dtc`` (SPEC §12.6, §17.3).

The two-byte layout: top 2 bits of byte 1 select P/C/B/U, the next 2 bits are the
second character, and the remaining three nibbles are hex.
"""

from __future__ import annotations

_FAMILIES = "PCBU"


def decode_dtc_bytes(a: int, b: int) -> str | None:
    if a == 0 and b == 0:
        return None
    family = _FAMILIES[(a >> 6) & 0x3]
    digit = (a >> 4) & 0x3
    return f"{family}{digit}{a & 0xF:X}{b >> 4:X}{b & 0xF:X}"


def encode_dtc(code: str) -> tuple[int, int]:
    """Inverse of ``decode_dtc_bytes`` for the wire fake."""
    family = _FAMILIES.index(code[0])
    digit = int(code[1])
    nibble = int(code[2], 16)
    a = (family << 6) | (digit << 4) | nibble
    b = (int(code[3], 16) << 4) | int(code[4], 16)
    return a, b
