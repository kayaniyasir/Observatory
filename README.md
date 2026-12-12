# OBSERVATORY

**Open-source intelligence and location-aware decision support — development prototype**

OBSERVATORY is an experimental dashboard for global developments, location-specific alerts, health/biohazard intelligence, and decision support for public, diplomatic, government, security, healthcare, university, and travel audiences.

> **Important:** This is an experimental aggregation interface, **not** a verified emergency-warning system. A source report does not automatically establish a threat, local relevance, or personalized risk. Unknown remains Unknown when evidence is insufficient. Follow official emergency services and public advisories.

## Current prototype (v0.7)

- Global/country/city selection and audience-role switching.
- Worldwide geographic map powered by **MapLibre GL JS / OpenFreeMap**, with a local fallback panel.
- Keyless ingestion of public earthquake, natural-event, disaster, news, medical, cyber, health, and academic feeds (where endpoints are accessible).
- Source connectivity status and freshness; unconfirmed feeds are shown as unavailable rather than invented.
- Location filtering is preliminary: direct coordinates within a user-configured radius, or text mentions of selected locations. **It is not a verified geographic-impact model.**
- Local weather via Open-Meteo (subject to its terms and service availability).
- News and reports displayed with source links. No automated high-stakes recommendations or real threat predictions.

## Run on Windows

1. Install Python 3.10+.
2. Download or clone this repository.
3. Double-click **START.bat** or run **python server.py**.
4. Open **http://127.0.0.1:8000**.

No pip installation, API token, or map subscription is required for this prototype. Internet access is required for online tiles and live feeds.

## Project layout

- `index.html`: frontend dashboard
- `server.py`: localhost-only standard-library feed collector and JSON endpoints
- `START.bat`: Windows local launcher
- `sources/registry.json`: curated **candidate** source directory (not guaranteed connected)
- `docs/architecture.md`: roadmap, data governance, and threat-model boundaries
- `.gitignore`: excludes local data, secrets and caches

## Main REST endpoints

- `GET /api/intelligence` — per-feed health, timestamp and collected records.
- `GET /api/weather?lat=24.7136&lon=46.6753` — Open-Meteo current weather proxy.
- `GET /api/health` — local service health.

## Next steps

1. Verify each provider's terms, rate limits, geospatial coverage and allowed redistribution.
2. Add country/province/city geocoding and polygon-aware event relevance, including confirmed indirect impacts.
3. Separate verified official warnings, media claims, observations and forecasts in the UI.
4. Improve source deduplication, multilingual extraction, citations and provenance.
5. Implement forecast evaluation, uncertainty, human review, alert governance and institutional access controls.
6. Adopt PostgreSQL/PostGIS and deploy privately before external institutional use.

## Privacy and security

This repository contains **public demonstration code only**. Do not commit access tokens, credentials, personally identifiable information, private incident data, protected location intelligence, or sensitive institutional data. Browser geolocation is optional. Default backend binds to 127.0.0.1; do not expose it directly to the public internet. Check source licensing before any commercial deployment.
