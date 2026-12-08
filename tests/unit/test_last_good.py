"""A failed PID read keeps the last good value, and PID 01/41 fill the monitor table."""

from obd2app.core.session import remember_sample
from obd2app.sources.base import MonitorBit, PidSpec, Sample, StatusSnapshot
from obd2app.sources.pyobd_source import PyObdSource, monitors_from_status


def _sample(key: str, value: float | None, ok: bool, wall: float = 10.0) -> Sample:
    return Sample(1.0, wall, key, value, "rpm", 20.0, ok, None if ok else "timeout")


def test_failed_read_keeps_the_last_good_value() -> None:
    latest: dict[str, Sample] = {}
    assert remember_sample(latest, _sample("RPM", None, False)) is False
    assert latest["RPM"].ok is False
    assert remember_sample(latest, _sample("RPM", 900.0, True, wall=11.0)) is True
    assert remember_sample(latest, _sample("RPM", None, False, wall=12.0)) is False
    assert latest["RPM"].ok is True
    assert latest["RPM"].value == 900.0
    assert latest["RPM"].t_wall == 11.0


class _Bit:
    def __init__(self, available: bool, complete: bool) -> None:
        self.available = available
        self.complete = complete


class _Status:
    def __init__(self, *, catalyst_done: bool) -> None:
        self.MIL = False
        self.DTC_count = 0
        self.ignition_type = "spark"
        self.MISFIRE_MONITORING = _Bit(True, True)
        self.FUEL_SYSTEM_MONITORING = _Bit(True, True)
        self.COMPONENT_MONITORING = _Bit(True, True)
        self.CATALYST_MONITORING = _Bit(True, catalyst_done)
        self.HEATED_CATALYST_MONITORING = _Bit(False, False)
        self.EVAPORATIVE_SYSTEM_MONITORING = _Bit(True, True)
        self.SECONDARY_AIR_SYSTEM_MONITORING = _Bit(True, True)
        self.OXYGEN_SENSOR_MONITORING = _Bit(True, True)
        self.OXYGEN_SENSOR_HEATER_MONITORING = _Bit(True, True)
        self.EGR_VVT_SYSTEM_MONITORING = _Bit(True, True)


def test_empty_status_is_not_a_table_of_unsupported_monitors() -> None:
    blank = _Status(catalyst_done=True)
    for name in (
        "MISFIRE_MONITORING",
        "FUEL_SYSTEM_MONITORING",
        "COMPONENT_MONITORING",
        "CATALYST_MONITORING",
        "HEATED_CATALYST_MONITORING",
        "EVAPORATIVE_SYSTEM_MONITORING",
        "SECONDARY_AIR_SYSTEM_MONITORING",
        "OXYGEN_SENSOR_MONITORING",
        "OXYGEN_SENSOR_HEATER_MONITORING",
        "EGR_VVT_SYSTEM_MONITORING",
    ):
        setattr(blank, name, _Bit(False, False))
    assert monitors_from_status(blank) == {}


def test_read_status_uses_pid_01_and_pid_41() -> None:
    since_clear = _Status(catalyst_done=True)
    this_drive = _Status(catalyst_done=False)

    class _Resp:
        def __init__(self, value: object) -> None:
            self.value = value

        def is_null(self) -> bool:
            return False

    class _Conn:
        def query(self, command: object) -> _Resp:
            name = str(getattr(command, "name", ""))
            if name == "STATUS_DRIVE_CYCLE":
                return _Resp(this_drive)
            return _Resp(since_clear)

    source = PyObdSource.__new__(PyObdSource)
    source._conn = _Conn()

    def query(key: str) -> Sample:
        if key == "WARMUPS_SINCE_DTC_CLEAR":
            return _sample(key, 4.0, True)
        if key == "DISTANCE_SINCE_DTC_CLEAR":
            return _sample(key, 12.0, True)
        return _sample(key, None, True)

    source.query = query  # type: ignore[method-assign]
    source.supported = lambda: [  # type: ignore[method-assign]
        PidSpec(
            "STATUS_DRIVE_CYCLE", 1, 65, "Monitor status this drive cycle", None, None, None, "D"
        )
    ]
    snap = PyObdSource.read_status(source)
    assert isinstance(snap, StatusSnapshot)
    assert snap.monitors["CATALYST_MONITORING"] == MonitorBit(True, True)
    assert snap.monitors["HEATED_CATALYST_MONITORING"] == MonitorBit(False, False)
    assert snap.drive_cycle is not None
    assert snap.drive_cycle["CATALYST_MONITORING"].complete is False
    assert snap.warmups_since_clear == 4
    assert snap.km_since_clear == 12.0
