import asyncio, logging, re
from typing import Optional, Union
import requests
from core.address.models import NormalizedAddress
from core.scraping.base import BaseScraper
from core.scraping.models import PropertyRecord

logger = logging.getLogger(__name__)

PARCEL_API   = "https://datacatalog.cookcountyil.gov/resource/nj4t-kc8j.json"
ASSESSED_API = "https://datacatalog.cookcountyil.gov/resource/uzyt-m557.json"
HEADERS = {"User-Agent": "PropertyScraper/1.0", "Accept": "application/json"}


class USTexasTravisAPIScraper(BaseScraper):
    name = "us_texas_travis_api"
    requires_browser = False

    def __init__(self, headless=True, source_params=None, uid=None, **kwargs):
        self._session = requests.Session()
        self._session.headers.update(HEADERS)

    async def scrape(self, address: Union[NormalizedAddress, str]) -> Optional[PropertyRecord]:
        if isinstance(address, str):
            m1 = re.match(r"^(\d+)\s+(?:[NSEW]\s+)?([A-Za-z]+)", address.strip())
            m2 = re.match(r"^(\d+)\s+([A-Za-z]+)", address.strip())
            m = m1 or m2
            street_number = m.group(1) if m else ""
            street_name   = m.group(2) if m else ""
        else:
            street_number = str(address.street_number or "").strip()
            street_name   = str(address.street_name   or "").strip()

        if not street_number or not street_name:
            logger.warning("[CookCounty] Cannot parse address")
            return None

        logger.info(f"[CookCounty] Querying: {street_number} {street_name}")
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: self._search(street_number, street_name))

    async def health_check(self) -> bool:
        try:
            r = self._session.get(PARCEL_API, params={"$limit": "1"}, timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    async def close(self):
        try: self._session.close()
        except Exception: pass

    def _search(self, num: str, name: str) -> Optional[PropertyRecord]:
        where = f"street_number='{num}' AND upper(street_name) like '%{name.upper()}%'"
        try:
            r = self._session.get(PARCEL_API, params={"$where": where, "$limit": "5"}, timeout=10)
            r.raise_for_status()
            results = r.json()
        except Exception as e:
            logger.error(f"[CookCounty] API error: {e}")
            try:
                r = self._session.get(PARCEL_API, params={"$q": f"{num} {name}", "$limit": "5"}, timeout=10)
                results = r.json()
            except Exception:
                return None

        if not results:
            logger.warning(f"[CookCounty] No results for {num} {name}")
            return None

        p   = results[0]
        pin = p.get("pin") or p.get("pin14") or ""
        logger.info(f"[CookCounty] Found PIN={pin}")

        asmnt = {}
        if pin:
            try:
                r2 = self._session.get(ASSESSED_API,
                    params={"$where": f"pin='{pin}'", "$limit": "1", "$order": "year DESC"}, timeout=10)
                d2 = r2.json()
                asmnt = d2[0] if d2 else {}
            except Exception: pass

        def g(d, *keys):
            for k in keys:
                v = d.get(k)
                if v: return str(v).strip()
            return None

        addr = g(p, "prop_address", "address", "site_addr") or f"{num} {name}"
        logger.info(f"[CookCounty] ✅ PIN={pin} addr={addr} appraised={g(asmnt, 'assessed_value', 'mailed_tot')!r}")

        return PropertyRecord(
            source="Cook County Assessor (IL Open Data)",
            raw_address=f"{num} {name}",
            normalized_address=addr,
            owner_name=g(p, "owner_name", "taxpayer_name", "mail_owner"),
            site_address=addr,
            account_number=pin,
            appraised_value=g(asmnt, "assessed_value", "market_value", "mailed_tot"),
            land_value=g(asmnt, "land_assessed", "mailed_land"),
            improvement_value=g(asmnt, "building_assessed", "mailed_bldg"),
            year_built=g(p, "year_built", "yr_built"),
            square_footage=g(p, "building_sqft", "bldg_sqft"),
            legal_description=f"Township:{g(p,'township_name','township')} Class:{g(p,'class','property_class')}",
            property_use=g(p, "class", "property_class"),
            confidence=0.90,
            raw_html=None,
        )
    
    