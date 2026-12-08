"""Rank manual hits for an owner: drop index junk, dedupe, boost warning lamps."""

from __future__ import annotations

import re

from obd2app.services.manual.chunk import (
    fuller_heading,
    is_figure_token,
    is_index_line,
    is_index_text,
)

# Phrase an owner types → extra FTS words, and headings to push down.
_LIGHTS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "wrench light",
        ("warning", "lamps", "indicators", "malfunction", "powertrain", "wrench"),
        ("lug wrench", "wheel nut", "interior lamp", "interior light", "dome", "map light"),
    ),
    (
        "check engine light",
        ("malfunction", "indicator", "warning", "lamps", "service", "engine"),
        ("interior lamp", "interior light", "dome"),
    ),
    (
        "check engine",
        ("malfunction", "indicator", "warning", "lamps", "service"),
        ("interior lamp", "interior light"),
    ),
    (
        "tire pressure light",
        ("tire", "pressure", "monitoring", "warning", "lamps", "tpms"),
        ("lug wrench", "interior"),
    ),
    (
        "tire pressure",
        ("tire", "pressure", "monitoring", "tpms", "warning"),
        ("lug wrench",),
    ),
    (
        "oil light",
        ("oil", "pressure", "warning", "lamps"),
        ("interior", "dipstick"),
    ),
    (
        "battery light",
        ("battery", "charging", "warning", "lamps"),
        ("interior",),
    ),
    (
        "abs light",
        ("anti-lock", "brake", "warning", "lamps", "abs"),
        ("interior",),
    ),
    (
        "airbag light",
        ("airbag", "warning", "lamps"),
        ("interior",),
    ),
    (
        "brake light",
        ("brake", "warning", "lamps"),
        ("interior", "bulb"),
    ),
)


def synonym_fts(query: str) -> str:
    """OR-query that pulls the Warning Lamps section in for a light nickname."""
    folded = " ".join(query.lower().split())
    tokens: list[str] = []
    for phrase, words, _demote in _LIGHTS:
        if phrase in folded:
            tokens.extend(words)
    if not tokens:
        return ""
    tokens.extend(re.findall(r"[a-z0-9]+", folded))
    unique = list(dict.fromkeys(tokens))
    return " OR ".join(f'"{token}"' for token in unique)


def focus_snippet(text: str, query: str) -> str:
    """A short window centered on the idea the owner typed, not the first FTS token."""
    folded = " ".join(query.lower().split())
    needles: list[str] = []
    if "wrench" in folded:
        needles = ["powertrain malfunction", "powertrain warning", "wrench"]
    elif "tire pressure" in folded:
        needles = ["tire pressure monitoring", "low tire pressure", "tire pressure"]
    elif "check engine" in folded:
        needles = ["malfunction indicator", "check engine", "service engine soon"]
    elif "oil life" in folded:
        needles = ["intelligent oil-life", "oil life", "oil-life"]
    for phrase, words, _demote in _LIGHTS:
        if phrase in folded:
            needles.extend([phrase, *words])
    needles.extend(re.findall(r"[a-z0-9]+", folded))
    lower = text.lower()
    for needle in needles:
        if len(needle) < 3:
            continue
        index = lower.find(needle)
        if index >= 0:
            return _window(text, index, len(needle))
    return _window(text, 0, 0)


def _window(text: str, index: int, length: int) -> str:
    start = max(0, index - 70)
    end = min(len(text), index + max(length, 1) + 90)
    piece = re.sub(r"\s+", " ", text[start:end]).strip()
    if length > 0:
        target = text[index : index + length]
        piece = re.sub(re.escape(target), lambda match: f"<b>{match.group(0)}</b>", piece, count=1)
    prefix = "… " if start > 0 else ""
    suffix = " …" if end < len(text) else ""
    return f"{prefix}{piece}{suffix}"


def _score(item: dict[str, object]) -> float:
    raw = item.get("score")
    return float(raw) if isinstance(raw, int | float) else 0.0


def rank_hits(rows: list[dict[str, object]], query: str, limit: int) -> list[dict[str, object]]:
    """Drop TOC and figure-id rows, prefer warning-lamp sections, one hit per page+heading."""
    folded = " ".join(query.lower().split())
    boost = False
    demote: list[str] = []
    for phrase, _words, needles in _LIGHTS:
        if phrase in folded:
            boost = True
            demote.extend(needles)
    best: dict[tuple[int, str], dict[str, object]] = {}
    for row in rows:
        text = str(row.get("text") or "")
        heading = fuller_heading(str(row.get("heading") or ""), text)
        if is_index_line(heading) or is_index_text(text) or is_figure_token(heading):
            continue
        if is_figure_token(text.strip()) and len(text.strip()) < 40:
            continue
        raw_score = row.get("score")
        score = float(raw_score) if isinstance(raw_score, int | float) else 0.0
        blob = f"{heading}\n{text}".lower()
        if boost and ("warning lamp" in blob or "warning lamps" in blob or "indicators" in blob):
            score -= 30.0
        if any(needle in blob for needle in demote):
            score += 20.0
        cleaned = {key: value for key, value in row.items() if key != "text"}
        cleaned["heading"] = heading
        cleaned["score"] = score
        cleaned["snippet_html"] = focus_snippet(text, query)
        section = re.sub(r"\s+", " ", heading.strip().lower())
        raw_page = row.get("page_start")
        page = raw_page if isinstance(raw_page, int) else 0
        key = (page, section)
        previous = best.get(key)
        prev_score = previous.get("score") if previous is not None else None
        if previous is None or not isinstance(prev_score, int | float) or score < float(prev_score):
            best[key] = cleaned
    ranked = sorted(best.values(), key=_score)
    return ranked[:limit]
