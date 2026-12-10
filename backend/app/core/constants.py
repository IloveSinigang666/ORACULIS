"""Shared constants: severity scale used across collectors, rules engine, and API."""

SEVERITIES: list[str] = ["info", "minor", "moderate", "severe", "critical"]
SEVERITY_ORDER: dict[str, int] = {name: idx for idx, name in enumerate(SEVERITIES)}


def severity_at_least(severity: str, minimum: int) -> bool:
    """True if `severity` is at numeric rank `minimum` or higher."""
    return SEVERITY_ORDER.get(severity, 0) >= minimum


def severity_from_magnitude(magnitude: float) -> str:
    """Map earthquake magnitude to the ORACULIS severity scale."""
    if magnitude >= 7.0:
        return "critical"
    if magnitude >= 6.0:
        return "severe"
    if magnitude >= 5.0:
        return "moderate"
    if magnitude >= 4.0:
        return "minor"
    return "info"
