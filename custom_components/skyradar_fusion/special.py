"""Special categories: emergencies, firefighting, medical, gliders/balloons, drones.

These are extra tags on top of the normal air_category (helicopter, military,
commercial, private). An aircraft can carry several of them at once.
"""

from __future__ import annotations

import re

from .const import DEFAULT_FIREFIGHTING_SQUAWKS

SPECIAL_EMERGENCIES = "emergencies"
SPECIAL_FIREFIGHTING = "firefighting"
SPECIAL_MEDICAL = "medical"
SPECIAL_GLIDERS_BALLOONS = "gliders_balloons"
SPECIAL_DRONES = "drones"

SPECIAL_KEYS = [
    SPECIAL_EMERGENCIES,
    SPECIAL_FIREFIGHTING,
    SPECIAL_MEDICAL,
    SPECIAL_GLIDERS_BALLOONS,
    SPECIAL_DRONES,
]

# key -> (entity name, icon)
SPECIAL_SENSORS = {
    SPECIAL_EMERGENCIES: ("Emergencies in area", "mdi:alert"),
    SPECIAL_FIREFIGHTING: ("Firefighting in area", "mdi:fire"),
    SPECIAL_MEDICAL: ("Medical in area", "mdi:medical-bag"),
    SPECIAL_GLIDERS_BALLOONS: ("Gliders & balloons in area", "mdi:airballoon"),
    SPECIAL_DRONES: ("Drones in area", "mdi:quadcopter"),
}

EMERGENCY_SQUAWKS = {
    "7700": "general emergency",
    "7600": "radio failure",
    "7500": "hijack",
}

# adsb.fi `emergency` field values that mean an actual emergency.
# "lifeguard" is the medical flag and is handled by the Medical category.
EMERGENCY_FIELD_TYPES = {
    "general": "general emergency",
    "nordo": "radio failure",
    "unlawful": "hijack",
}
NO_EMERGENCY_VALUES = {"", "none"}

_SQUAWK_RE = re.compile(r"^[0-7]{4}$")


def parse_squawk_list(value) -> tuple[list[str], list[str]]:
    """Parse a comma separated list of squawk codes.

    Returns (valid, invalid). Valid squawks are four octal digits (0-7).
    An empty value falls back to the default (1255).
    """
    text = str(value if value is not None else "").replace(";", ",").replace(" ", ",")
    items = [x.strip() for x in text.split(",") if x.strip()]
    if not items:
        items = [DEFAULT_FIREFIGHTING_SQUAWKS]
    valid: list[str] = []
    invalid: list[str] = []
    for item in items:
        if _SQUAWK_RE.match(item):
            if item not in valid:
                valid.append(item)
        else:
            invalid.append(item)
    return valid, invalid


def emergency_type(ac: dict) -> str | None:
    """Return a readable emergency type, or None when there is no emergency."""
    squawk = str(ac.get("squawk") or "").strip()
    if squawk in EMERGENCY_SQUAWKS:
        return EMERGENCY_SQUAWKS[squawk]
    field = str(ac.get("emergency") or "").strip().lower()
    if field in NO_EMERGENCY_VALUES or field == "lifeguard":
        return None
    return EMERGENCY_FIELD_TYPES.get(field, field)


def classify_special(ac: dict, firefighting_squawks) -> list[str]:
    """Return the special category keys that apply to one aircraft."""
    tags: list[str] = []
    if emergency_type(ac):
        tags.append(SPECIAL_EMERGENCIES)
    squawk = str(ac.get("squawk") or "").strip()
    if squawk and squawk in firefighting_squawks:
        tags.append(SPECIAL_FIREFIGHTING)
    if str(ac.get("emergency") or "").strip().lower() == "lifeguard":
        tags.append(SPECIAL_MEDICAL)
    emitter = str(ac.get("category") or "").strip().upper()
    if emitter in ("B1", "B2"):
        tags.append(SPECIAL_GLIDERS_BALLOONS)
    if emitter == "B6":
        tags.append(SPECIAL_DRONES)
    return tags


def summarize(ac: dict, key: str) -> dict:
    """Compact description of one aircraft for a special category attribute."""
    summary = {
        "callsign": (ac.get("flight") or "").strip() or None,
        "registration": ac.get("r"),
        "hex": ac.get("hex"),
        "type": ac.get("t"),
        "distance_m": ac.get("distance_meter"),
        "altitude": ac.get("alt_baro"),
        "squawk": ac.get("squawk"),
    }
    if key == SPECIAL_EMERGENCIES:
        summary["emergency_type"] = emergency_type(ac)
    return {k: v for k, v in summary.items() if v is not None}
