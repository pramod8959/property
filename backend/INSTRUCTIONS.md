# Backend instructions: architecture + current coverage

This doc explains (1) how the backend is structured, (2) how an address turns into “which portal do we hit?”, and (3) which counties/portals work today in this repo (and why).

## Code structure (what lives where)

At a high level, the backend is **registry-driven**: we normalize an address, resolve a list of “sources” (portals) for that jurisdiction, then try the matching scraper(s) in priority order until one returns a `PropertyRecord`.

- **API**
  - `api/main.py`: FastAPI app wiring.
  - `api/routes/scrape.py`: `POST /scrape` entrypoint; calls `run_pipeline(...)`.
  - `api/schemas/*`: request/response schemas.

- **Core**
  - `core/address/normalizer.py`: parses the raw address into a `NormalizedAddress` (street/city/state/zip/county/country) and assigns a `pipeline_id` (example: `us_il_cook`).
  - `core/discovery/source_resolver.py`: resolves ordered sources for the address.
    - Prefer DB sources (when enabled), otherwise YAML registry under `registry/`.
  - `core/orchestration/pipeline.py`: the orchestrator loop that tries each resolved source and returns the first successful `PropertyRecord`.
  - `core/scraping/models.py`: defines `PropertyRecord` (the output shape).

- **Registry**
  - `registry/**`: YAML configs that map a jurisdiction → one or more sources.
  - Each source references a `scraper` string which must exist in `core/orchestration/pipeline.py::SCRAPER_MAP`.

- **Scrapers**
  - `scrapers/us/illinois/cook_socrata.py`: **Cook County, IL** via Socrata Open Data (HTTP/JSON; no browser).
  - `scrapers/us/michigan/bsa_online.py`: **Michigan** BS&A Online (Playwright/browser; uses `uid` per municipality).
  - `scrapers/us/texas/travis_api.py`: currently present, but **not a real Travis CAD implementation** in this repo (see coverage section).

## Request flow (how a scrape works)

1. **`POST /scrape`** hits `api/routes/scrape.py`.
2. The pipeline runs in `core/orchestration/pipeline.py::run_pipeline`.
3. Address is parsed in `core/address/normalizer.py` into `NormalizedAddress`, including:
   - `pipeline_id` like `us_il_cook` (computed from `country/state/county`).
4. Sources are resolved by `core/discovery/source_resolver.py`:
   - DB registry (if enabled) and/or YAML registry files.
5. For each source, the pipeline picks the scraper class from `SCRAPER_MAP` and calls:
   - `scraper.scrape(normalized_address)`
6. First scraper to return a non-null `PropertyRecord` wins.

## Current working portals / counties (as of this repo state)

### Works now 

- **Cook County, IL (US-IL-Cook)** 
  - **Pipeline id**: `us_il_cook` 
  - **Registry**: `registry/us/illinois/cook.yaml` 
  - **Scraper**: `scrapers/us/illinois/cook_socrata.py` 
  - **Why it works**:
    - Uses **official Cook County Socrata Open Data** (JSON API), not a web portal UI.
    - Very stable vs “portal scraping” because it’s an API endpoint designed for programmatic access.
  - **Data quality notes**: 
    - Returns `parcel_number`, owner name, property address, assessed values (best-effort).
    - Does **not** provide full building/tax history in this minimal implementation.

### Might work (browser-dependent)

- **Calhoun County, MI (US-MI-Calhoun) via BS&A**
  - **Pipeline id**: `us_mi_calhoun`
  - **Registry**: `registry/us/michigan/calhoun.yaml`
  - **Scraper**: `scrapers/us/michigan/bsa_online.py` (`us_michigan_bsa_online`)
  - **Why it can work**:
    - Targets a common vendor (BS&A Online) with a known navigation pattern.
  - **Why it can fail**:
    - Requires Playwright + a working browser runtime.
    - Vendor UI changes, bot protections, or missing `uid` coverage can break it.
  - **Important**:
    - The YAML also references `us_michigan_fetchgis`, but **there is no FetchGIS scraper implemented** in this repo right now, so those entries will be skipped.

## Counties / portals that do NOT work yet (and why)

- **Harris County, TX (US-TX-Harris)**
  - **Registry**: `registry/us/texas/harris.yaml`
  - **Scraper configured**: `us_texas_harris_hcad`
  - **Why it won’t work**:
    - There is **no `us_texas_harris_hcad` implementation** in `SCRAPER_MAP` today.
    - The pipeline will resolve the source, but it will be skipped as “unimplemented scraper”.

- **Travis County, TX (US-TX-Travis)**
  - **Registry**: `registry/us/texas/travis.yaml`
  - **Scraper configured**: `us_texas_travis_api`
  - **Why it won’t work (in this repo as-is)**:
    - The file `scrapers/us/texas/travis_api.py` currently contains **Cook County Socrata code paths** (it calls `datacatalog.cookcountyil.gov`), so it does not actually query Travis CAD.
    - Result: it will return “no data” for real Travis County addresses until replaced with a real Travis CAD API integration.

## “Portal scraping” vs “API scraping” (why blocks happen)

- **Portal scraping (fragile / more blocks)**:
  - HTML pages change; selectors break; bot protection and rate limits are common.
  - You often need Playwright + proxies + throttling.

- **Official JSON APIs (preferred when available)**:
  - Stable schemas, less breakage, usually no JS/browser needed.
  - Cook County is implemented this way (Socrata).

## How to extend coverage safely

- **Add a new county**:
  - Create a YAML entry under `registry/us/<state>/<county>.yaml`
  - Implement a scraper module under `scrapers/...`
  - Add it to `core/orchestration/pipeline.py::SCRAPER_MAP`

- **Prefer “API-first”**:
  - If the jurisdiction has Socrata / ArcGIS / a documented endpoint, implement that before attempting browser automation.

