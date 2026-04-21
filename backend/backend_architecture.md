# Backend Architecture Documentation

This document outlines the architecture of the backend system for the property scraping application. It includes a hierarchical overview of all files and directories, along with key code details for each file.

## Directory Structure 

```
backend/
├── .env
├── __init__.py
├── __main__.py
├── api/
│   ├── __init__.py
│   ├── main.py
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── health.py
│   │   └── scrape.py
│   └── schemas/
│       ├── __init__.py
│       ├── requests.py
│       └── responses.py
├── core/
│   ├── __init__.py
│   ├── address/
│   │   ├── __init__.py
│   │   ├── geocode_nominatim.py
│   │   ├── models.py
│   │   └── normalizer.py
│   ├── discovery/
│   │   ├── __init__.py
│   │   ├── netronline.py
│   │   ├── registry.py
│   │   ├── site_repository.py
│   │   └── source_resolver.py
│   ├── extraction/
│   │   ├── __init__.py
│   │   └── llm_extractor.py
│   ├── orchestration/
│   │   ├── __init__.py
│   │   └── pipeline.py
│   └── scraping/
│       ├── __init__.py
│       ├── base.py
│       └── models.py
├── infrastructure/
│   └── sql/
│       ├── seed_calhoun_example.sql
│       └── site_registry.sql
├── registry/
│   └── us/
│       ├── michigan/
│       │   └── calhoun.yaml
│       └── texas/
│           ├── harris.yaml
│           └── travis.yaml
├── scrapers/
│   ├── __init__.py
│   ├── generic/
│   │   ├── __init__.py
│   │   └── http_scraper.py
│   ├── us/
│       ├── __init__.py
│       ├── michigan/
│       │   ├── __init__.py
│       │   └── bsa_online.py
│       └── texas/
│           ├── __init__.py
│           └── travis_api.py
├── requirements.txt
└── run_demo.py
```

## File Details

### Root Level Files

#### `.env`
- **Purpose**: Environment configuration file for API keys and settings.
- **Code Details**: Contains API keys for Gemini LLM and Google Maps Geocoding.

#### `__init__.py`
- **Purpose**: Marks the backend directory as a Python package.
- **Code Details**: Empty file.

#### `__main__.py`
- **Purpose**: Entry point for running the backend as a module.
- **Code Details**:
  ```python
  from api.main import app
  import uvicorn

  if __name__ == "__main__":
      uvicorn.run(app, host="0.0.0.0", port=8000)
  ```

#### `requirements.txt`
- **Purpose**: Lists Python dependencies.
- **Code Details**: Contains package names and versions, e.g., `fastapi>=0.115.0`, `uvicorn>=0.34.0`, etc.

#### `run_demo.py`
- **Purpose**: Standalone demo script for testing property scraping.
- **Code Details**: Imports and runs the pipeline for a demo address.

### API Module

#### `api/__init__.py`
- **Purpose**: Marks the api directory as a package.
- **Code Details**: Empty.

#### `api/main.py`
- **Purpose**: FastAPI application setup.
- **Code Details**:
  - Defines the FastAPI app.
  - Includes CORS middleware.
  - Mounts routes from `routes/`.

#### `api/routes/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `api/routes/health.py`
- **Purpose**: Health check endpoint.
- **Code Details**:
  ```python
  @router.get("/health")
  def health():
      return {"status": "ok"}
  ```

#### `api/routes/scrape.py`
- **Purpose**: Main scraping endpoint.
- **Code Details**:
  - POST `/scrape` endpoint.
  - Calls `run_pipeline` with request data.

#### `api/schemas/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `api/schemas/requests.py`
- **Purpose**: Pydantic models for API requests.
- **Code Details**:
  - `ScrapeRequest` model with fields like `address`, `country_code`, etc.

#### `api/schemas/responses.py`
- **Purpose**: Pydantic models for API responses.
- **Code Details**:
  - `ScrapeResponse`, `AddressResponse`, `PropertyResponse` models.

### Core Module

#### `core/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `core/address/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `core/address/models.py`
- **Purpose**: Data models for addresses.
- **Code Details**:
  - `NormalizedAddress` Pydantic model with fields like `raw_input`, `street_number`, etc.
  - Updated to use `Optional` for Python 3.9 compatibility instead of `| None`.

#### `core/address/normalizer.py`
- **Purpose**: Address normalization logic.
- **Code Details**:
  - `normalize_address` function using usaddress and geocoding.
  - Added `COUNTY_LOOKUP` dictionary for zip code to county mapping (e.g., TX 77002 -> Harris).
  - Updated type annotations to use `Optional` instead of `| None`.

#### `core/discovery/registry.py`
- **Purpose**: Jurisdiction registry management.
- **Code Details**:
  - `JurisdictionRegistry` class loading YAML configs.
  - Updated dataclass fields to use `Optional` for Python 3.9.

#### `core/scraping/models.py`
- **Purpose**: Data models for scraping.
- **Code Details**:
  - `PropertyRecord`, `SaleRecord`, etc., Pydantic models.
  - Updated all fields to use `Optional` instead of `| None`.

#### `registry/us/texas/harris.yaml`
- **Purpose**: Registry config for Harris, TX.
- **Code Details**: YAML with jurisdiction and sources.
  - Updated `scraper` field to `"us_texas_harris_hcad"` (note: scraper implementation not currently present).

#### `registry/us/texas/travis.yaml`
- **Purpose**: Registry config for Travis, TX.
- **Code Details**: YAML with jurisdiction and sources for Travis CAD API.

### Scrapers Module

#### `scrapers/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `scrapers/generic/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `scrapers/generic/http_scraper.py`
- **Purpose**: Generic HTTP scraper.
- **Code Details**: Basic HTTP scraping logic.

#### `scrapers/us/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `scrapers/us/michigan/__init__.py`
- **Purpose**: Package marker.
- **Code Details**: Empty.

#### `scrapers/us/michigan/bsa_online.py`
- **Purpose**: Scraper for Michigan BS&A Online.
- **Code Details**:
  - `BSAOnlineScraper` class using Playwright.

#### `scrapers/us/texas/__init__.py`
- **Purpose**: Package marker and scraper registry.
- **Code Details**:
  - Imports `USTexasTravisAPIScraper` from `travis_api`.
  - Defines `SCRAPER_REGISTRY` dictionary mapping scraper names to classes.

#### `scrapers/us/texas/travis_api.py`
- **Purpose**: Scraper for Travis County Appraisal District (Austin, TX).
- **Code Details**:
  - `USTexasTravisAPIScraper` class using the public JSON API.
  - No browser required (`requires_browser = False`).
  - Implements `scrape`, `health_check`, and `close` methods.
  - Maps API responses to `PropertyRecord` models.</content>
<parameter name="filePath">/Users/yashgupta/Desktop/lame/property/backend/backend_architecture.md