"""Emissions readiness rule set. Only California BAR 2015 is encoded (SPEC §12.6b).

Other jurisdictions are not invented. ``custom`` and ``none`` do not assert a pass/fail.
"""

from __future__ import annotations

from dataclasses import dataclass

BAR_REFERENCE = "https://bar.ca.gov/obd-test-reference"

# Friendly labels for python-OBD monitor attribute names.
MONITOR_LABELS: dict[str, str] = {
    "MISFIRE_MONITORING": "Misfire",
    "FUEL_SYSTEM_MONITORING": "Fuel system",
    "COMPONENT_MONITORING": "Components",
    "CATALYST_MONITORING": "Catalyst",
    "HEATED_CATALYST_MONITORING": "Heated catalyst",
    "EVAPORATIVE_SYSTEM_MONITORING": "Evaporative system",
    "SECONDARY_AIR_SYSTEM_MONITORING": "Secondary air",
    "OXYGEN_SENSOR_MONITORING": "Oxygen sensor",
    "OXYGEN_SENSOR_HEATER_MONITORING": "Oxygen sensor heater",
    "EGR_VVT_SYSTEM_MONITORING": "EGR / VVT",
    "NMHC_CATALYST_MONITORING": "NMHC catalyst",
    "NOX_SCR_AFTERTREATMENT_MONITORING": "NOx/SCR",
    "BOOST_PRESSURE_MONITORING": "Boost pressure",
    "EXHAUST_GAS_SENSOR_MONITORING": "Exhaust gas sensor",
    "PM_FILTER_MONITORING": "Particulate filter",
}


@dataclass(frozen=True)
class ReadinessVerdict:
    rule_set: str
    verdict: str  # likely_ok | likely_not_ok | not_ok | no_rule
    wording: str
    incomplete: tuple[str, ...]
    reference: str | None


def evaluate(
    *,
    rule_set: str,
    year: int,
    fuel: str,
    mil: bool,
    monitors: dict[str, tuple[bool, bool]],
) -> ReadinessVerdict:
    """``monitors`` maps name → (available, complete). Unavailable is never "not ready"."""
    incomplete = tuple(
        name for name, (available, complete) in monitors.items() if available and not complete
    )
    disclaimer = " This does not guarantee passing an inspection."
    if rule_set in ("none", "custom"):
        return ReadinessVerdict(
            rule_set=rule_set,
            verdict="no_rule",
            wording=(
                "No inspection rule set is selected. Incomplete monitors are listed, "
                "but this app does not assert another state's rules." + disclaimer
            ),
            incomplete=incomplete,
            reference=BAR_REFERENCE if rule_set == "custom" else None,
        )
    if mil:
        return ReadinessVerdict(
            rule_set=rule_set,
            verdict="not_ok",
            wording=(
                "not OK. Based on the selected rule set this would likely not satisfy the "
                "readiness part because the malfunction indicator is on." + disclaimer
            ),
            incomplete=incomplete,
            reference=BAR_REFERENCE,
        )
    if fuel == "diesel":
        if year <= 2006:
            ok = len(incomplete) == 0
            detail = "1998–2006 diesel: zero incomplete monitors allowed"
        else:
            allowed = {"PM_FILTER_MONITORING", "NMHC_CATALYST_MONITORING"}
            ok = all(name in allowed for name in incomplete)
            detail = "2007 and newer diesel: only the particulate filter and NMHC may be incomplete"
    elif year <= 1999:
        ok = len(incomplete) <= 1
        detail = "1996–1999 gas: any one incomplete monitor is allowed"
    else:
        ok = all(name == "EVAPORATIVE_SYSTEM_MONITORING" for name in incomplete)
        detail = "2000 and newer gas: only the evaporative system may be incomplete"
    if ok:
        short = "likely OK (one incomplete allowed)" if len(incomplete) == 1 else "likely OK"
        wording = (
            f"{short}. Based on the selected rule set this would likely satisfy the readiness "
            f"part ({detail})." + disclaimer
        )
        verdict = "likely_ok"
    else:
        wording = (
            "likely not OK. Based on the selected rule set this would likely not satisfy the "
            f"readiness part ({detail})." + disclaimer
        )
        verdict = "likely_not_ok"
    return ReadinessVerdict(rule_set, verdict, wording, incomplete, BAR_REFERENCE)
