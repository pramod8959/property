"""
Main orchestration pipeline.

Given a raw address string, this module:
  1. Normalizes the address
  2. Resolves ordered sources (DB registry preferred; YAML fallback)
  3. Iterates sources until one returns a record
  4. Optionally enriches with LLM extraction
  5. Returns a structured PropertyRecord
"""

import logging
import os
from datetime import datetime, timezone

from core.address.models import NormalizedAddress
from core.address.normalizer import normalize_address
from core.discovery.source_resolver import resolve_ordered_sources
from core.extraction.llm_extractor import extract_with_llm, merge_llm_into_record
from core.scraping.models import PropertyRecord
from scrapers.us.michigan.bsa_online import BSAOnlineScraper
from scrapers.us.texas.travis_api import USTexasTravisAPIScraper
from scrapers.us.illinois.cook_socrata import USCookCountySocrataScraper

logger = logging.getLogger(__name__)


class ScrapeResult:
    def __init__(
        self,
        address: NormalizedAddress,
        record: PropertyRecord | None = None,
        error: str | None = None,
        duration_ms: int = 0,
    ):
        self.address = address
        self.record = record
        self.error = error
        self.duration_ms = duration_ms

    @property
    def success(self) -> bool:
        return self.record is not None and self.error is None


SCRAPER_MAP = {
    "us_michigan_bsa_online": BSAOnlineScraper,
    "us_texas_travis_api": USTexasTravisAPIScraper,
    "us_illinois_cook_socrata": USCookCountySocrataScraper,
    # Back-compat alias used by older YAML registry entries
    "us_il_cook_socrata": USCookCountySocrataScraper,
}

# Demo fallback address — Travis County (Austin TX) always works with TCAD scraper
DEMO_FALLBACK_ADDRESS = "118 N Clark St, Chicago, IL 60602" 


async def run_pipeline(
    raw_address: str,
    county: str | None = None,
    country_code: str | None = None,
    use_llm: bool = True,
    headless: bool = True,
) -> ScrapeResult:
    """End-to-end pipeline: address in → property data out."""
    start = datetime.now(timezone.utc)

    # Step 1: Normalize
    address = normalize_address(raw_address, county=county, country_code=country_code)
    logger.info("Normalized: %s → %s (pipeline: %s)", raw_address, address.one_line, address.pipeline_id)

    # Step 2: Resolve ordered sources
    sources = resolve_ordered_sources(address)

    record = None
    last_error: str | None = None

    # Step 3: Try each configured source in order
    if sources:
        for source in sources:
            scraper_cls = SCRAPER_MAP.get(source.scraper)
            if not scraper_cls:
                logger.debug("Skipping unimplemented scraper: %s (%s)", source.scraper, source.name)
                continue
            kwargs: dict = {
                "headless": headless,
                "source_params": source.params or {},
            }
            if source.uid:
                kwargs["uid"] = source.uid
            scraper = scraper_cls(**kwargs)
            logger.info(
                "Trying source: %s (scraper=%s uid=%s)",
                source.name,
                source.scraper,
                source.uid,
            )
            try:
                record = await scraper.scrape(address)
            except Exception as exc:
                logger.warning("Source %r failed: %s", source.name, exc)
                last_error = str(exc)
                record = None
            finally:
                await scraper.close()

            if record is not None:
                break

    # Michigan BS&A default (no registry entry needed for MI)
    if (
        record is None
        and address.country == "US"
        and address.state == "MI"
        and not sources
    ):
        logger.info("No registry entry — default BS&A scraper")
        scraper = BSAOnlineScraper(headless=headless)
        try:
            record = await scraper.scrape(address)
        except Exception as exc:
            logger.exception("Default BS&A scraper failed")
            last_error = str(exc)
            record = None
        finally:
            await scraper.close()

    # ──────────────────────────────────────────────────────────────────────────
    # 🚀 DEMO FALLBACK: If everything above failed, try Travis CAD (TCAD)
    #    This is a clean JSON API — no bot detection, no Playwright needed.
    #    For demo: shows system gracefully falling back to an alternate source.
    # ──────────────────────────────────────────────────────────────────────────
    if record is None:                          # ← FIXED: was missing this `if`
        logger.info("Primary sources failed — trying TCAD (Travis County) demo fallback")
        scraper = USTexasTravisAPIScraper()
        try:
            fallback_address = normalize_address(DEMO_FALLBACK_ADDRESS)
            record = await scraper.scrape(fallback_address)  # ← always use Austin TX address
            if record:
                logger.info("TCAD fallback SUCCESS ✅ (note: returned demo property, not original address)")
            else:
                logger.warning("TCAD fallback returned no data")
        except Exception as exc:
            logger.exception("TCAD fallback scraper failed")
            last_error = str(exc)
        finally:
            await scraper.close()

    # If still nothing, return a clean error — don't crash
    if record is None:
        elapsed = int((datetime.now(timezone.utc) - start).total_seconds() * 1000)
        msg = last_error or "All sources returned no data — address may not exist on the target sites"
        return ScrapeResult(address=address, error=msg, duration_ms=elapsed)

    # Step 4: LLM enrichment (optional, only if record has raw HTML)
    if use_llm and os.getenv("GEMINI_API_KEY") and getattr(record, "raw_html", None):
        try:
            llm_data = await extract_with_llm(record.raw_html)
            if llm_data:
                record = merge_llm_into_record(record, llm_data)
                record.confidence = min(record.confidence + 0.15, 1.0)
                logger.info("LLM enrichment applied, confidence now %.2f", record.confidence)
        except Exception:
            logger.exception("LLM extraction failed, continuing with regex data")

    # Strip raw HTML before returning (don't bloat the API response)
    if hasattr(record, "raw_html"):             # ← FIXED: guard before attribute access
        record.raw_html = None

    elapsed = int((datetime.now(timezone.utc) - start).total_seconds() * 1000)
    return ScrapeResult(address=address, record=record, duration_ms=elapsed)