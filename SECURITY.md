# Security

This app is local-first. The database, manuals, and captures stay in `var/` on the machine that runs it.

The server binds to `127.0.0.1` unless you set another host. A non-loopback host refuses to start until `OBD2APP_TOKEN` is set, and HTTP requests then need `Authorization: Bearer <token>`.

The only command that changes the vehicle is OBD Mode 04 (clear trouble codes). It is off by default and requires a recent codes read, a typed `CLEAR`, and two acknowledgements. It is refused while the vehicle is moving.

Report a vulnerability through a private GitHub advisory. Do not open a public issue that includes a VIN, a manual, or a capture from a real car.
