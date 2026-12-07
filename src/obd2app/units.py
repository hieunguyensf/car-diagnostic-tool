"""Canonical conversions. Internal values are SI; convert only at the edge.

Constants (SPEC §13.6):
  1 mi = 1.609344 km
  1 gal(US) = 3.785411784 L
  1 lb = 453.59237 g
  °F = °C * 9/5 + 32
  1 psi = 6.894757 kPa
"""

from __future__ import annotations

import re

MI_PER_KM = 0.6213711922373339  # exact 1/1.609344
KM_PER_MI = 1.609344
L_PER_GAL = 3.785411784
G_PER_LB = 453.59237
KPA_PER_PSI = 6.894757

TIRE_RE = re.compile(r"^(?:LT|P|ST)?(\d{2,3})/(\d{2,3})Z?R(\d{2}(?:\.\d)?)$", re.IGNORECASE)


def km_to_mi(km: float) -> float:
    return km * MI_PER_KM


def mi_to_km(mi: float) -> float:
    return mi * KM_PER_MI


def l_to_gal(liters: float) -> float:
    return liters / L_PER_GAL


def gal_to_l(gal: float) -> float:
    return gal * L_PER_GAL


def c_to_f(c: float) -> float:
    return c * 9.0 / 5.0 + 32.0


def f_to_c(f: float) -> float:
    return (f - 32.0) * 5.0 / 9.0


def kpa_to_psi(kpa: float) -> float:
    return kpa / KPA_PER_PSI


def psi_to_kpa(psi: float) -> float:
    return psi * KPA_PER_PSI


def g_to_lb(g: float) -> float:
    return g / G_PER_LB


def tire_diameter_mm(size: str) -> float:
    """Nominal diameter from a size such as ``265/70R16`` or ``LT265/75R16``."""
    match = TIRE_RE.match(size.strip().replace(" ", ""))
    if match is None:
        raise ValueError(f"tire size {size!r} is not W/AR[R|ZR]D")
    width = float(match.group(1))
    aspect = float(match.group(2))
    rim_in = float(match.group(3))
    return 2.0 * width * aspect / 100.0 + rim_in * 25.4


def tire_factor(stock_size: str | None, current_size: str | None) -> float | None:
    """``k_tire = Dia_current / Dia_stock``. None when either size is missing."""
    if not stock_size or not current_size:
        return None
    stock = tire_diameter_mm(stock_size)
    if stock == 0:
        return None
    return tire_diameter_mm(current_size) / stock


def display_distance(km: float, unit: str, uncertainty_km: float | None = None) -> str:
    """Tenths of a mile, or whole miles when uncertainty exceeds 5 mi (SPEC §13.1)."""
    if unit == "km":
        value = km
        suffix = "km"
        uncertainty = uncertainty_km
        whole_threshold = 5 * KM_PER_MI
    else:
        value = km_to_mi(km)
        suffix = "mi"
        uncertainty = None if uncertainty_km is None else km_to_mi(uncertainty_km)
        whole_threshold = 5.0
    if uncertainty is not None and uncertainty > whole_threshold:
        return f"{round(value):.0f} {suffix}"
    return f"{value:.1f} {suffix}"
