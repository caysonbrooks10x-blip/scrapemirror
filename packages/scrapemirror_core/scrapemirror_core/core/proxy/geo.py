"""Geo-targeting manager for country/city/ISP/ASN-specific proxy rotation."""
from __future__ import annotations

import threading
from typing import Optional
from dataclasses import dataclass
import logging

log = logging.getLogger(__name__)

SUPPORTED_COUNTRIES = {
    "us", "gb", "de", "fr", "es", "it", "nl", "pl", "se", "no",
    "dk", "fi", "at", "ch", "be", "ie", "pt", "cz", "sk", "hu",
    "ro", "bg", "gr", "hr", "ua", "ru", "tr", "il", "ae", "sa",
    "in", "jp", "kr", "sg", "au", "nz", "ca", "mx", "br", "ar",
    "cl", "co", "pe", "ve", "eg", "za", "ng", "ke", "ma", "gh",
    "tw", "hk", "th", "my", "id", "vn", "ph", "pk", "bd",
}


@dataclass
class GeoTarget:
    country: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    isp: Optional[str] = None
    asn: Optional[str] = None
    zip_code: Optional[str] = None
    mobile: bool = False


class GeoTargetingManager:
    """Manages geo-targeting for proxy pool."""

    def __init__(self):
        self._lock = threading.RLock()
        self._target_cache: dict[str, GeoTarget] = {}

    def validate_country(self, country: str) -> Optional[str]:
        code = country.lower().strip()
        if len(code) == 2 and code in SUPPORTED_COUNTRIES:
            return code
        if len(code) == 3:
            alpha3_map = {
                "usa": "us", "gbr": "gb", "deu": "de", "fra": "fr",
                "esp": "es", "ita": "it", "jpn": "jp", "aus": "au",
                "can": "ca", "bra": "br", "ind": "in", "sgp": "sg",
            }
            if code in alpha3_map:
                return alpha3_map[code]
        log.warning(f"geo: unsupported country code '{country}'")
        return None

    def build_target(self, country: Optional[str] = None,
                    city: Optional[str] = None,
                    state: Optional[str] = None,
                    isp: Optional[str] = None,
                    asn: Optional[str] = None,
                    mobile: bool = False) -> Optional[GeoTarget]:
        validated_country = None
        if country:
            validated_country = self.validate_country(country)
            if validated_country is None:
                return None

        return GeoTarget(
            country=validated_country,
            city=city,
            state=state,
            isp=isp,
            asn=asn,
            mobile=mobile,
        )
