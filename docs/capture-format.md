# Capture format

`.obdcap` is UTF-8 JSON Lines. `.obdcap.gz` is the same stream gzipped.

Line 1 is a header: `format` is `obdcap/1`, plus `source`, adapter, vehicle, supported PIDs, and `pii_scrubbed`. VIN is omitted unless a future export flag says otherwise. GPS is not recorded.

Later lines are `sample` (`t`, `key`, `v`, `u`, `lat`, `ok`) or `event` (`connection`, `dtc`, `status`, `gap`). `t` is seconds from the start of the capture. `ok: false` is a null response, not a zero.

`ReplaySource` emits rows when `t / speed_factor` has elapsed. Trips created from a replay are tagged `data_source=replay` and are excluded from lifetime stats.

Start a recording with `POST /api/capture/start` while the simulator or a live adapter is running. Files land in `var/captures/`.
