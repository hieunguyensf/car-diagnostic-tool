"""FTS5 query sanitizer. Tokens are quoted; the last token is a prefix."""

from __future__ import annotations

import re


def sanitize_fts(query: str) -> tuple[str, str]:
    """Return ``(and_query, or_query)``. Empty when the user typed no tokens."""
    tokens = re.findall(r"[A-Za-z0-9]+", query)
    if not tokens:
        return "", ""
    quoted = [f'"{token}"' for token in tokens[:-1]]
    quoted.append(f'"{tokens[-1]}"*')
    return " AND ".join(quoted), " OR ".join(quoted)
