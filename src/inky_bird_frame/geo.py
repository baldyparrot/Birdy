"""Location lookup helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import DataSourceError
from .http import get_json

_US_ZIP_RE = re.compile(r"^\d{5}$")
_CA_POSTAL_RE = re.compile(r"^([A-Za-z]\d[A-Za-z])[ ]?(\d[A-Za-z]\d)$")


@dataclass(frozen=True)
class ZipLocation:
    zip_code: str
    place_name: str
    state: str
    latitude: float
    longitude: float

    @property
    def label(self) -> str:
        return f"{self.place_name}, {self.state} | ZIP {self.zip_code}"


def normalize_postal_code(value: str) -> tuple[str, str]:
    """Return (country, normalized_code) for a US ZIP or Canadian postal code.

    ``country`` is ``"us"`` or ``"ca"``. The normalized US code is the bare
    five digits; the normalized Canadian code is upper-cased and
    single-space-separated, e.g. ``"M6E 1G7"``.
    """
    candidate = value.strip()
    if _US_ZIP_RE.match(candidate):
        return "us", candidate
    match = _CA_POSTAL_RE.match(candidate.upper())
    if match is not None:
        return "ca", f"{match.group(1)} {match.group(2)}"
    raise ValueError(
        "zip_code must be a five digit US ZIP code or a Canadian postal code (e.g. A1A 1A1)"
    )


def parse_zippopotam_response(zip_code: str, payload: object) -> ZipLocation:
    if not isinstance(payload, dict):
        raise DataSourceError("ZIP lookup response was not an object")

    places = payload.get("places")
    if not isinstance(places, list) or not places:
        raise DataSourceError(f"No places returned for ZIP {zip_code}")

    first = places[0]
    if not isinstance(first, dict):
        raise DataSourceError(f"Malformed place returned for ZIP {zip_code}")

    try:
        return ZipLocation(
            zip_code=zip_code,
            place_name=str(first["place name"]),
            state=str(first["state abbreviation"]),
            latitude=float(first["latitude"]),
            longitude=float(first["longitude"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise DataSourceError(f"Malformed ZIP lookup data for {zip_code}") from exc


def lookup_postal_code(zip_code: str, timeout_seconds: float = 10.0) -> ZipLocation:
    country, normalized = normalize_postal_code(zip_code)
    if country == "us":
        payload = get_json(f"https://api.zippopotam.us/us/{normalized}", timeout_seconds)
    else:
        # Zippopotam's Canadian dataset is keyed by the three-character
        # Forward Sortation Area (the first half of the postal code), not
        # the full six-character code.
        forward_sortation_area = normalized.split(" ")[0]
        payload = get_json(
            f"https://api.zippopotam.us/ca/{forward_sortation_area}", timeout_seconds
        )
    return parse_zippopotam_response(normalized, payload)
