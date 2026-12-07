"""Fuel-flow formulas (SPEC §13.3–13.5). Gasoline constants are the verified presets.

Do not use these for diesel or lean-burn engines unless the owner set AFR and density.
``apply_fuel_trims`` is experimental [HEURISTIC] and off by default.
"""

from __future__ import annotations

from obd2app.units import G_PER_LB, L_PER_GAL, MI_PER_KM

# Lightner's published constant uses 454 g/lb. Ours uses the exact 453.59237 g/lb.
LIGHTNER_MPG_FACTOR = 710.7
R_GAS = 8.314  # J/(mol·K)
MM_AIR = 28.97  # g/mol


def fuel_mass_gps(
    maf_gps: float,
    afr_stoich: float,
    *,
    stft_pct: float = 0.0,
    ltft_pct: float = 0.0,
    apply_trims: bool = False,
) -> float:
    air = maf_gps
    if apply_trims:
        # [HEURISTIC] not from a cited source. Default off.
        air = maf_gps * (1.0 + (stft_pct + ltft_pct) / 100.0)
    return air / afr_stoich


def fuel_gal_per_hour(
    maf_gps: float, afr_stoich: float, density_lb_per_gal: float, **trim: float | bool
) -> float:
    apply = bool(trim.get("apply_trims", False))
    stft = float(trim.get("stft_pct", 0.0))
    ltft = float(trim.get("ltft_pct", 0.0))
    m_fuel = fuel_mass_gps(maf_gps, afr_stoich, stft_pct=stft, ltft_pct=ltft, apply_trims=apply)
    rho_g_per_gal = density_lb_per_gal * G_PER_LB
    return m_fuel * 3600.0 / rho_g_per_gal


def fuel_lph(maf_gps: float, afr_stoich: float = 14.7, density_lb_per_gal: float = 6.17) -> float:
    return fuel_gal_per_hour(maf_gps, afr_stoich, density_lb_per_gal) * L_PER_GAL


def mpg_from_maf(
    speed_kph: float, maf_gps: float, afr_stoich: float = 14.7, density_lb_per_gal: float = 6.17
) -> float | None:
    if maf_gps <= 0 or speed_kph <= 0:
        return None
    gph = fuel_gal_per_hour(maf_gps, afr_stoich, density_lb_per_gal)
    if gph <= 0:
        return None
    return (speed_kph * MI_PER_KM) / gph


def lightner_mpg(speed_kph: float, maf_gps: float) -> float:
    """``710.7 * VSS / (MAF_g_per_s * 100)`` using Lightner's 454 g/lb constant."""
    return LIGHTNER_MPG_FACTOR * speed_kph / (maf_gps * 100.0)


def l_per_100km(fuel_lph_value: float, speed_kph: float) -> float | None:
    if speed_kph <= 0:
        return None
    return 100.0 * fuel_lph_value / speed_kph


def maf_from_speed_density(
    rpm: float, map_kpa: float, iat_c: float, displacement_l: float, ve_pct: float
) -> float:
    """Ideal-gas synthetic MAF for a four-stroke engine (SPEC §13.4)."""
    iat_k = iat_c + 273.15
    if iat_k <= 0 or rpm <= 0 or map_kpa <= 0:
        return 0.0
    imap = rpm * map_kpa / iat_k
    return (imap / 120.0) * (ve_pct / 100.0) * displacement_l * MM_AIR / R_GAS


def select_fuel_method(
    supported: set[str],
    *,
    fuel_type: str,
    afr: float | None,
    density: float | None,
    displacement_l: float | None,
    forced: str = "auto",
) -> str:
    """Return ``fuel_rate_pid`` | ``maf`` | ``speed_density`` | ``none``."""
    if forced != "auto":
        return forced
    if "FUEL_RATE" in supported:
        return "fuel_rate_pid"
    needs_chemistry = fuel_type != "gasoline" and (afr is None or density is None)
    if needs_chemistry:
        return "none"
    if "MAF" in supported:
        return "maf"
    if displacement_l and {"RPM", "INTAKE_PRESSURE", "INTAKE_TEMP"} <= supported:
        return "speed_density"
    return "none"


def fuel_calibration_factor(actual_l: list[float], estimated_l: list[float]) -> float | None:
    """``k_fuel = Σ actual / Σ estimated``. None when there is nothing to compare.

    Caller enforces the 0.6–1.6 clamp-check (SPEC §13.5).
    """
    if len(actual_l) != len(estimated_l) or not actual_l:
        return None
    est = sum(estimated_l)
    if est <= 0:
        return None
    return sum(actual_l) / est
