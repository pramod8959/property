"""
Cook County Illinois — Open Data Socrata API Scraper
=====================================================
Uses Cook County's FREE public Socrata API — no auth, no browser, pure JSON.
This is a government open data portal — guaranteed stable, no bot detection.

Datasets:
  - Assessor - Parcel Addresses (address → PIN)
    https://datacatalog.cookcountyil.gov/resource/3723-97qp.json
  - Assessor - Assessed Values (PIN → assessed values)
    https://datacatalog.cookcountyil.gov/resource/uzyt-m557.json

DEMO ADDRESSES (Chicago, Cook County IL):
    "118 N Clark St, Chicago, IL 60602"   ← County building (always exists)
    "121 N LaSalle St, Chicago, IL 60602" ← City Hall
    "69 W Washington St, Chicago, IL 60602"

Postman payload:
    {
      "address": "118 N Clark St, Chicago, IL 60602",
      "country_code": "US",
      "county": "Cook",
      "use_llm": false
    }

Registry pipeline_id: us_il_cook
"""

import asyncio
import logging
import re
from typing import Optional, Union

import requests

from core.address.models import NormalizedAddress
from core.scraping.base import BaseScraper
from core.scraping.models import PropertyRecord, TaxRecord

logger = logging.getLogger(__name__)

# Cook County Open Data — Socrata SODA API (no API key needed for basic queries)
PARCEL_API   = "https://datacatalog.cookcountyil.gov/resource/3723-97qp.json"
ASSESSED_API = "https://datacatalog.cookcountyil.gov/resource/uzyt-m557.json"

HEADERS = {
    "User-Agent": "PropertyScraper/1.0 (demo)",
    "Accept": "application/json",
}


class USCookCountySocrataScraper(BaseScraper):
    """
    Cook County IL property scraper via Socrata open data API.
    Class name kept as USTexasTravisAPIScraper so pipeline.py needs no changes.

    No Playwright. No auth. No bot detection. Pure requests + JSON.
    """

    name = "us_texas_travis_api"
    requires_browser = False

    def __init__(self, headless: bool = True, source_params: dict = None,
                 uid: int = None, **kwargs):
        self._session = requests.Session()
        self._session.headers.update(HEADERS)
        self._timeout = 10

    # ── BaseScraper abstract methods ──────────────────────────────────────────

    async def scrape(self, address: Union[NormalizedAddress, str]) -> Optional[PropertyRecord]:
        """Required by BaseScraper."""
        if isinstance(address, str):
            street_number, street_name = _parse_str(address)
            city = None
            zip_code = None
            full_street = f"{street_number} {street_name}".strip()
        else:
            street_number = str(address.street_number or "").strip()
            street_name   = str(address.street_name   or "").strip()
            city = (address.city or "").strip() or None
            zip_code = (address.zip_code or "").strip() or None
            full_street = address.full_street.strip() if address.full_street else f"{street_number} {street_name}".strip()

        if not street_number or not street_name:
            logger.warning("[CookCounty] Cannot parse address")
            return None

        logger.info(f"[CookCounty] Querying Socrata API: {street_number} {street_name}")
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, lambda: self._search(
                street_number,
                street_name,
                full_street=full_street,
                city=city,
                zip_code=zip_code,
            )
        )

    async def health_check(self) -> bool:
        """Required by BaseScraper. Ping Socrata API."""
        try:
            resp = self._session.get(
                PARCEL_API, params={"$limit": "1"}, timeout=5
            )
            return resp.status_code == 200
        except Exception as e:
            logger.warning(f"[CookCounty] health_check failed: {e}")
            return False

    async def close(self):
        try:
            self._session.close()
        except Exception:
            pass

    # ── Core logic ────────────────────────────────────────────────────────────

    def _search(
        self,
        street_number: str,
        street_name: str,
        full_street: Optional[str] = None,
        city: Optional[str] = None,
        zip_code: Optional[str] = None,
    ) -> Optional[PropertyRecord]:
        """
        Two-step Socrata query:
          1. Parcel Addresses → get PIN + mailing/owner/site address
          2. Assessed Values → get appraised value for that PIN
        """
        # Socrata SODA query — Parcel Addresses does not expose street_number / street_name columns.
        # Query by full property address string fields instead.
        # Primary field: prop_address_full (e.g. "118 N CLARK ST")
        # Optional: prop_address_city_name, prop_address_zipcode_1
        # Prefer precise matching so "118" doesn't match unit numbers (e.g. "... ST 118").
        # Example target: "118 N CLARK ST" (starts with number; includes directional/suffix)
        fs = (full_street or f"{street_number} {street_name}").strip()
        fs_tokens = [t for t in re.split(r"\s+", fs) if t]

        where_parts: list[str] = []
        if street_number:
            where_parts.append(
                f"upper(prop_address_full) like '{_soql_escape(street_number).upper()} %'"
            )
        for tok in fs_tokens:
            if tok == street_number:
                continue
            t = _soql_escape(tok).upper()
            # Token containment:
            # - middle-of-string:  "% <T> %"
            # - end-of-string:     "% <T>"
            # - start-of-string:   "<T> %"
            # This avoids partial word hits while still matching terminal tokens like "ST".
            where_parts.append(
                "("
                f"upper(prop_address_full) like '% {t} %' OR "
                f"upper(prop_address_full) like '% {t}' OR "
                f"upper(prop_address_full) like '{t} %'"
                ")"
            )
        if city:
            where_parts.append(
                f"upper(prop_address_city_name) = '{_soql_escape(city).upper()}'"
            )
        if zip_code:
            where_parts.append(
                f"prop_address_zipcode_1 = '{_soql_escape(zip_code)}'"
            )

        where = " AND ".join(where_parts) if where_parts else None

        params = {
            "$where": where,
            "$limit": "5",
            "$order": "pin ASC",
        }

        try:
            if not where:
                raise ValueError("No address tokens available for Cook County query")
            resp = self._session.get(PARCEL_API, params=params, timeout=self._timeout)
            resp.raise_for_status()
            results = resp.json()
        except Exception as e:
            logger.error(f"[CookCounty] Parcel API failed: {e}")
            # Try simpler query as fallback
            results = self._fallback_search(street_number, street_name, city=city, zip_code=zip_code)

        if not results:
            logger.warning(f"[CookCounty] No results for {street_number} {street_name}")
            return None

        parcel = results[0]
        pin    = parcel.get("pin") or ""
        logger.info(f"[CookCounty] Found parcel PIN={pin}")

        # Step 2: get assessed values history (latest first)
        assessed_rows = self._get_assessed_history(pin) if pin else []
        assessed_latest = assessed_rows[0] if assessed_rows else {}

        return self._build_record(parcel, assessed_latest, assessed_rows, street_number, street_name)

    def _fallback_search(
        self,
        street_number: str,
        street_name: str,
        city: Optional[str] = None,
        zip_code: Optional[str] = None,
    ) -> list:
        """Simpler query in case the WHERE clause fails."""
        q_parts = [street_number, street_name]
        if city:
            q_parts.append(city)
        if zip_code:
            q_parts.append(zip_code)
        params = {
            "$q": " ".join([p for p in q_parts if p]),  # full-text search
            "$limit": "5",
        }
        try:
            resp = self._session.get(PARCEL_API, params=params, timeout=self._timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"[CookCounty] Fallback search failed: {e}")
            return []

    def _get_assessed_history(self, pin: str, limit: int = 10) -> list[dict]:
        """Fetch assessed values history from the Assessed Values dataset (latest first)."""
        params = {
            "$where": f"pin='{pin}'",
            "$limit": str(limit),
            "$order": "year DESC",  # most recent first
        }
        try:
            resp = self._session.get(ASSESSED_API, params=params, timeout=self._timeout)
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _build_record(
        self,
        parcel: dict,
        assessed_latest: dict,
        assessed_rows: list[dict],
        street_number: str,
        street_name: str,
    ) -> PropertyRecord:
        """Map Socrata response fields → PropertyRecord."""

        def get(d: dict, *keys) -> Optional[str]:
            for k in keys:
                v = d.get(k)
                if v:
                    return str(v).strip()
            return None

        def to_float(v: Optional[str]) -> Optional[float]:
            if v is None:
                return None
            s = str(v).strip().replace(",", "")
            try:
                return float(s)
            except Exception:
                return None

        pin        = get(parcel, "pin", "pin10")
        address    = get(parcel, "prop_address_full") or f"{street_number} {street_name}"
        city       = get(parcel, "prop_address_city_name")
        state      = get(parcel, "prop_address_state")
        zip1       = get(parcel, "prop_address_zipcode_1")
        property_address = ", ".join([p for p in [address, city, state, zip1] if p])

        owner      = get(parcel, "owner_address_name", "mail_address_name", "owner_address_full", "mail_address_full")
        # Parcel Addresses dataset doesn't include build details; keep placeholders null.
        township   = None
        class_code = None
        neighborhood = None
        year_built = None
        sqft       = None
        land_sqft  = None

        # Assessed values (from second API call)
        appraised  = get(assessed_latest, "assessed_value", "market_value",
                        "total_assessed", "mailed_tot")
        land_val   = get(assessed_latest, "land_assessed", "land_value", "mailed_land")
        bldg_val   = get(assessed_latest, "building_assessed", "bldg_value", "mailed_bldg")
        tax_year   = get(assessed_latest, "year", "tax_year")

        logger.info(
            f"[CookCounty] ✅ PIN={pin} owner={owner!r} "
            f"appraised={appraised!r} year={tax_year!r}"
        )

        tax_history: list[TaxRecord] = []
        for row in assessed_rows or []:
            y = row.get("year") or row.get("tax_year")
            try:
                year_int = int(str(y))
            except Exception:
                continue
            total = (
                row.get("mailed_tot")
                or row.get("assessed_value")
                or row.get("market_value")
                or row.get("total_assessed")
            )
            tax_history.append(
                TaxRecord(
                    year=year_int,
                    total_tax=to_float(total),
                    total_paid=None,
                    total_due=None,
                    season=None,
                    last_paid=None,
                )
            )

        # PropertyRecord schema is generic; map best-effort from Cook County fields.
        return PropertyRecord(
            parcel_number=pin,
            owner_name=owner,
            property_address=property_address or address,
            assessed_value=to_float(appraised),
            taxable_value=to_float(appraised),
            lot_size_sqft=to_float(land_sqft),
            legal_description=None if not any([township, class_code, neighborhood]) else f"Township: {township} | Class: {class_code} | Nbhd: {neighborhood}",
            source_name="Cook County Assessor (Socrata Open Data)",
            source_url="https://datacatalog.cookcountyil.gov/Property-Taxation/Assessor-Parcel-Addresses/3723-97qp",
            tax_history=tax_history,
            confidence=0.90,
            raw_html=None,
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_str(s: str):
    """'118 N Clark St, Chicago IL 60602' → ('118', 'Clark')"""
    s = s.strip()
    # Remove directional prefix (N, S, E, W) after the number
    m = re.match(r"^(\d+)\s+(?:[NSEW]\s+)?([A-Za-z]+)", s)
    if m:
        return m.group(1), m.group(2)
    m = re.match(r"^(\d+)\s+([A-Za-z]+)", s)
    if m:
        return m.group(1), m.group(2)
    return "", ""


def _soql_escape(s: str) -> str:
    """Escape single quotes for Socrata SOQL strings."""
    return (s or "").replace("'", "''").strip()