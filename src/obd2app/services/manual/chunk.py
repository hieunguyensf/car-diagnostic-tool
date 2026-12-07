"""Turn page text into overlapping chunks and tag torque values and DTC tokens."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Unit spellings the owner's manual might use. The pattern is configurable via TORQUE_UNITS.
TORQUE_UNITS = r"N[·.\-*]?m|kgf[·.\-*]?cm|kgf[·.\-*]?m|ft[·.\-*]?lbf|lbf[·.\-*]?ft|in[·.\-*]?lbf"
TORQUE_RE = re.compile(rf"(\d+(?:\.\d+)?)\s*({TORQUE_UNITS})", re.IGNORECASE)
DTC_RE = re.compile(r"\b[PCBU][0-3][0-9A-F]{3}\b")
HEADING_NUM = re.compile(r"^\d+(?:\.\d+)*\s+[A-Z]")
# Table-of-contents lines: "ABS (EATC)……131" or "ABS (EATC) . . . . . 131".
_LEADER = re.compile(r"(?:(?:\.\s*){2,}|[…\u2024\u00b7\u22ef]+\s*|\s{4,})\d{1,4}\s*$")
_FIGURE = re.compile(r"^E\d{5,}$", re.IGNORECASE)
_CONTINUED = re.compile(r"(?:\b(AND|OR|OF|THE|A|TO|FOR|WITH|IN|ON)|-)$")


@dataclass(frozen=True)
class Chunk:
    page_start: int
    page_end: int
    heading: str
    text: str
    has_torque: bool
    dtc_codes: str
    torque_spans: tuple[str, ...]


def is_heading(line: str) -> bool:
    text = line.strip()
    if not text or len(text) > 80:
        return False
    if HEADING_NUM.match(text):
        return True
    letters = [ch for ch in text if ch.isalpha()]
    return bool(letters) and len(text) >= 4 and all(ch.isupper() for ch in letters)


def is_index_line(line: str) -> bool:
    """A contents or index row: leaders (dots, spaced dots, ellipses) and a page number."""
    text = line.strip()
    if not text:
        return False
    if _LEADER.search(text):
        return True
    # "ABS (EATC) . . . . 131" is the common PDF extraction when dots are spaced.
    return bool(re.search(r"\d{1,4}\s*$", text) and text.count(".") >= 3)


def is_figure_token(text: str) -> bool:
    """Figure ids such as E306781 are not section titles."""
    return bool(_FIGURE.match(text.strip()))


def is_index_text(text: str) -> bool:
    """True when a chunk is mostly dotted leaders and page numbers."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return False
    hits = sum(1 for line in lines if is_index_line(line))
    if len(lines) == 1:
        return hits == 1
    return hits >= 2 and hits / len(lines) >= 0.4


def repair_heading(heading: str, text: str) -> str:
    """Join a heading the PDF split, such as 'ENGINE OIL CAPACITY AND' + the next line."""
    title = heading.strip()
    if not title or not _CONTINUED.search(title):
        return title
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines[:-1]):
        if line != title and not line.startswith(title):
            continue
        nxt = lines[index + 1]
        letters = [ch for ch in nxt if ch.isalpha()]
        if (
            letters
            and all(ch.isupper() for ch in letters)
            and len(nxt) <= 80
            and not is_index_line(nxt)
            and not is_figure_token(nxt)
        ):
            return f"{title} {nxt}".strip()
    return title


def torque_spans(text: str) -> tuple[str, ...]:
    return tuple(match.group(0) for match in TORQUE_RE.finditer(text))


def chunk_pages(
    pages: list[tuple[int, str]], *, size: int = 1200, overlap: int = 150
) -> list[Chunk]:
    chunks: list[Chunk] = []
    heading = ""
    buf = ""
    page_start = pages[0][0] if pages else 1
    page_end = page_start
    for page_no, text in pages:
        for line in text.splitlines():
            stripped = line.strip()
            if is_index_line(stripped) or is_figure_token(stripped):
                continue
            if is_heading(stripped):
                if buf.strip():
                    chunks.extend(_emit(heading, buf, page_start, page_end, size, overlap))
                    buf = ""
                heading = stripped
                page_start = page_no
            buf += line + "\n"
            page_end = page_no
            if len(buf) >= size:
                chunks.extend(_emit(heading, buf, page_start, page_end, size, overlap))
                buf = buf[-overlap:]
                page_start = page_no
    if buf.strip():
        chunks.extend(_emit(heading, buf, page_start, page_end, size, overlap))
    return chunks


def _emit(
    heading: str, text: str, page_start: int, page_end: int, size: int, overlap: int
) -> list[Chunk]:
    body = text.strip()
    title = repair_heading(heading, body)
    if not body or is_index_text(body) or is_index_line(title) or is_figure_token(title):
        return []
    heading = title
    spans = torque_spans(body)
    codes = " ".join(dict.fromkeys(DTC_RE.findall(body)))
    if len(body) <= size:
        return [Chunk(page_start, page_end, heading, body, bool(spans), codes, spans)]
    out: list[Chunk] = []
    start = 0
    while start < len(body):
        piece = body[start : start + size]
        piece_spans = torque_spans(piece)
        piece_codes = " ".join(dict.fromkeys(DTC_RE.findall(piece)))
        out.append(
            Chunk(
                page_start,
                page_end,
                heading,
                piece.strip(),
                bool(piece_spans),
                piece_codes,
                piece_spans,
            )
        )
        if start + size >= len(body):
            break
        start += size - overlap
    return out
