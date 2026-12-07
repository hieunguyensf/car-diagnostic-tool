"""Index lines and split headings, without a real Ford PDF."""

from obd2app.services.manual.chunk import is_index_text, repair_heading
from obd2app.sources.pyobd_source import _canonicalize


def test_index_lines_are_not_a_body_section() -> None:
    toc = "ABS (EATC)……131\nOil capacity ……………… 375\nWheel nuts …… 369\n"
    assert is_index_text(toc) is True
    body = "ENGINE OIL CAPACITY AND SPECIFICATION\n5.7 qt (5.4 L) with filter.\n"
    assert is_index_text(body) is False


def test_split_heading_is_joined() -> None:
    text = "ENGINE OIL CAPACITY AND\nSPECIFICATION\n5.7 qt with filter.\n"
    assert (
        repair_heading("ENGINE OIL CAPACITY AND", text) == "ENGINE OIL CAPACITY AND SPECIFICATION"
    )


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
