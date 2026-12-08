"""Index lines and split headings, without a real Ford PDF."""

from obd2app.services.manual.chunk import (
    chunk_pages,
    fuller_heading,
    is_figure_token,
    is_index_line,
    is_index_text,
    printed_page_number,
    repair_heading,
)
from obd2app.services.manual.rank import focus_snippet, rank_hits
from obd2app.sources.pyobd_source import _canonicalize


def test_index_lines_are_not_a_body_section() -> None:
    toc = "ABS (EATC)……131\nOil capacity ……………… 375\nWheel nuts …… 369\n"
    assert is_index_text(toc) is True
    spaced = "ABS (EATC) . . . . . . . . 131"
    assert is_index_line(spaced) is True
    assert is_index_text(spaced) is True
    body = "ENGINE OIL CAPACITY AND SPECIFICATION\n5.7 qt (5.4 L) with filter.\n"
    assert is_index_text(body) is False
    assert is_figure_token("E306781") is True
    assert is_figure_token("WHEEL NUTS") is False


def test_index_and_figure_lines_are_dropped_at_index_time() -> None:
    pages = [
        (1, "ABS (EATC) . . . . . . 131\nOil capacity ……………… 375\n"),
        (2, "E306781\nFigure only.\n"),
        (3, "WHEEL NUTS\nTighten the hub nut to 150 Nm.\n"),
    ]
    chunks = chunk_pages(pages)
    blob = "\n".join(f"{chunk.heading}\n{chunk.text}" for chunk in chunks)
    assert "131" not in blob
    assert "E306781" not in blob
    assert any(chunk.heading == "WHEEL NUTS" for chunk in chunks)


def test_wrench_light_prefers_warning_lamps() -> None:
    rows = [
        {
            "chunk_id": 1,
            "page_start": 10,
            "page_end": 10,
            "heading": "INTERIOR LAMPS",
            "text": "Dome light and map light. A small wrench icon is printed near the lamp.",
            "snippet_html": "wrench",
            "score": -8.0,
            "has_torque": False,
        },
        {
            "chunk_id": 2,
            "page_start": 11,
            "page_end": 11,
            "heading": "LUG WRENCH",
            "text": "The lug wrench is stored with the jack.",
            "snippet_html": "wrench",
            "score": -6.0,
            "has_torque": False,
        },
        {
            "chunk_id": 3,
            "page_start": 12,
            "page_end": 12,
            "heading": "WARNING LAMPS AND INDICATORS",
            "text": "Powertrain malfunction (wrench). This warning lamp means the powertrain needs service.",
            "snippet_html": "wrench",
            "score": -1.0,
            "has_torque": False,
        },
        {
            "chunk_id": 4,
            "page_start": 13,
            "page_end": 13,
            "heading": "ABS (EATC)……131",
            "text": "ABS (EATC)……131",
            "snippet_html": "ABS",
            "score": -12.0,
            "has_torque": False,
        },
        {
            "chunk_id": 5,
            "page_start": 12,
            "page_end": 12,
            "heading": "WARNING LAMPS AND INDICATORS",
            "text": "Duplicate of the warning lamps section.",
            "snippet_html": "wrench",
            "score": -0.5,
            "has_torque": False,
        },
    ]
    ranked = rank_hits(rows, "wrench light", 5)
    assert ranked
    assert str(ranked[0]["heading"]).startswith("WARNING LAMPS")
    assert all("……" not in str(row["heading"]) for row in ranked)
    assert sum(1 for row in ranked if row["page_start"] == 12) == 1


def test_split_heading_is_joined() -> None:
    text = "ENGINE OIL CAPACITY AND\nSPECIFICATION\n5.7 qt with filter.\n"
    assert (
        repair_heading("ENGINE OIL CAPACITY AND", text) == "ENGINE OIL CAPACITY AND SPECIFICATION"
    )


def test_compatibility_index_rows_are_leaders() -> None:
    assert is_index_line("COMPATIBILITY · · · · · · 546")
    assert is_index_line("COMPATIBILITY          546")
    assert is_index_text("COMPATIBILITY · · · 545\nOIL LIFE · · · 313\n")


def test_split_section_title_is_one_heading() -> None:
    pages = [
        (1, "TIRE PRESSURE\nMONITORING SYSTEM\nWhen the light is on, check the tires.\n"),
        (2, "BRAKE PADS\nWEAR\nReplace the pads if they are thin.\n"),
        (3, "REAR VIEW CAMERA\n(IF EQUIPPED)\nThe camera shows the bumper.\n"),
    ]
    chunks = chunk_pages(pages)
    headings = [chunk.heading for chunk in chunks]
    assert "TIRE PRESSURE MONITORING SYSTEM" in headings
    assert "WEAR" not in headings
    assert any("(IF EQUIPPED)" in heading for heading in headings)
    joined = fuller_heading(
        "MONITORING SYSTEM",
        "TIRE PRESSURE\nMONITORING SYSTEM\nWhen the light is on.\n",
    )
    assert joined == "TIRE PRESSURE MONITORING SYSTEM"


def test_printed_footer_is_not_the_pdf_index() -> None:
    text = "Tire Pressure Monitoring System\nWhen the light is on.\n355\n"
    assert printed_page_number(text) == 355
    assert printed_page_number("No footer on this page.\n") is None


def test_wrench_snippet_centers_on_the_powertrain_lamp() -> None:
    filler = "Malfunction Indicator Lamp is a different warning. " * 6
    text = (
        filler + "The powertrain malfunction (wrench) means the gasoline powertrain needs service."
    )
    snippet = focus_snippet(text, "wrench light")
    assert "<b>powertrain malfunction</b>" in snippet
    assert "<b>Malfunction" not in snippet


class _Bit:
    def __init__(self, available: bool, complete: bool) -> None:
        self.available = available
        self.complete = complete


class _Status:
    MIL = False
    DTC_count = 0
    CATALYST_MONITORING = _Bit(True, True)
    MISFIRE_MONITORING = _Bit(True, False)


def test_status_object_is_a_sentence() -> None:
    text = _canonicalize("STATUS", _Status())
    assert text == "MIL off · 0 DTCs · 1/2 monitors complete"
