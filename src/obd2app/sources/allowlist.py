"""Command allow-list. The only vehicle write is Mode 04, and only when ``clear=True``.

python-OBD marks ``CLEAR_DTC`` as always supported (``base_commands``). This module is the
guard. Derived from python-OBD 0.7.3 init and query framing (``obd/elm327.py``, ``obd/obd.py``):

* baud probe ``\\x7f\\x7f`` (auto-baud, not a vehicle command)
* adapter AT commands (``ATZ``, ``ATE0``, ``ATH1``, ``ATL0``, ``AT RV``, ``ATSP0``, ``ATTP``,
  ``ATDPN``, ``AT SH``, ``ATI``, ``ATRV``)
* a bare CR, which python-OBD sends to repeat the previous fast command
* Mode 01 / 02 + PID, Mode 03, Mode 07, Mode 09 + PID
* Mode 06 PID listing (python-OBD queries ``0600`` during discovery; it is a read)
* Mode 04 only when the guarded clear path sets ``clear=True``
"""

from __future__ import annotations

import re

# Vehicle-path bytes. Mode 04 is intentionally absent.
# Our layer, before python-OBD. Mode 06 is a read but it is not a feature we expose.
_VEHICLE_READ = re.compile(
    r"^(?:"
    r"0[12][0-9A-F]{2}"
    r"|03"
    r"|07"
    r"|09[0-9A-F]{2}"
    r")$",
    re.IGNORECASE,
)
_CLEAR = re.compile(r"^04$", re.IGNORECASE)
_AT = re.compile(r"^AT ?[A-Z0-9 ]*$", re.IGNORECASE)
_BAUD_PROBE = "\x7f\x7f"

# Wire log (after stripping a fast-mode trailing frame-count digit on OBD requests).
WIRE_LINE = re.compile(
    r"^(?:"
    r"\x7f\x7f"
    r"|AT ?[A-Z0-9 ]*"
    r"|0[12][0-9A-F]{2}[0-9]?"
    r"|03|07"
    r"|06[0-9A-F]{2}[0-9]?"
    r"|09[0-9A-F]{2}[0-9]?"
    r")$",
    re.IGNORECASE,
)
WIRE_LINE_WITH_CLEAR = re.compile(
    r"^(?:"
    r"\x7f\x7f"
    r"|AT ?[A-Z0-9 ]*"
    r"|0[12][0-9A-F]{2}[0-9]?"
    r"|03|04|07"
    r"|06[0-9A-F]{2}[0-9]?"
    r"|09[0-9A-F]{2}[0-9]?"
    r")$",
    re.IGNORECASE,
)


class ForbiddenCommand(Exception):
    """The command is not on the read allow-list (or Mode 04 was not guarded)."""


def normalize_command(command: str) -> str:
    text = command.strip()
    if text == _BAUD_PROBE:
        return text
    return text.upper()


def assert_vehicle_command(command: str, *, clear: bool = False) -> None:
    """Reject anything that is not a standard read, or an unguarded Mode 04."""
    text = normalize_command(command)
    if text == "" or text == _BAUD_PROBE or _AT.match(text):
        return
    # python-OBD appends a frame-count digit in fast mode: ``010C1``.
    body = text
    if re.fullmatch(r"0[129][0-9A-F]{2}[0-9]", text, re.IGNORECASE) or re.fullmatch(
        r"06[0-9A-F]{2}[0-9]", text, re.IGNORECASE
    ):
        body = text[:-1]
    if _VEHICLE_READ.match(body):
        return
    if clear and _CLEAR.match(body):
        return
    raise ForbiddenCommand(f"command {command!r} is not allow-listed")


def wire_line_ok(line: str, *, allow_clear: bool = False) -> bool:
    # A bare CR repeats the previous command (python-OBD fast mode). It is not a new request.
    if line.strip() == "":
        return True
    pattern = WIRE_LINE_WITH_CLEAR if allow_clear else WIRE_LINE
    return pattern.match(line.strip()) is not None
