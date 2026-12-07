# python-OBD socket connect

Checked against python-OBD 0.7.3 on 2026-12-07.

`obd.OBD("socket://127.0.0.1:<port>")` reaches status `Car Connected` when the other end is `fake_elm327`. The library opens that URL with pyserial's `socket://` handler. No pty fallback was needed.

Observed init lines, in order:

`\x7f\x7f`, `ATZ`, `ATE0`, `ATH1`, `ATL0`, `AT RV`, `ATSP0`, `0100`, `ATDPN`, then PID-support queries `0100`, `0120`, `0140`, `0600`, `0900`.

`ATZ`, `ATSP0`, and the first `0100` each sleep about one second inside python-OBD, so a cold connect takes a little over three seconds. RPM and Mode 03 DTCs decode. Mode 04 is not sent unless the guarded clear path asks for it.

The wire allow-list is in `src/obd2app/sources/allowlist.py`.
