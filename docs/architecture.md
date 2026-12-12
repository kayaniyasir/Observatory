# Architecture and risk-governance notes

## Architecture: development stage
1. **Collector:** keyless public RSS, XML, GeoJSON, and JSON feeds, no credentials in source code.
2. **Normalizer:** title, source URL, publication date, domain, point coordinates where present.
3. **Geographic filter:** a point-distance radius and text mentions (prototype). Must be replaced by validated administrative polygons and impact areas.
4. **Audience profile:** changes interpretation and preparedness guidance; never changes verified facts.
5. **Map and wire:** MapLibre + OpenFreeMap and source-linked records.
6. **Review state:** no automated assignment of imminent threat, safety, event likelihood or severity from headlines.
7. **Operational roadmap:** deduplication, source provenance, human verification, boundary-based relevance, notification governance, forecasting calibration, audit trail.

## Risk model (planned; **not implemented**)
Separate:
- source reliability and provenance;
- observation certainty (reported vs confirmed);
- event severity, likelihood and timeframe;
- geographic affected footprint and indirect dependencies;
- exposure of voluntary audience profile;
- expected impact and mitigation options;
- confidence and missing data.

A country risk score must not be assigned from an isolated city incident; the model must show Unknown when geographic coverage is inadequate. Religion, nationality, political opinion or protected characteristics are not threat indicators.

## Biological and medical intelligence
Official WHO/CDC/ECDC/health ministry notices, FDA/SFDA/DRAP recalls, WOAH, food and water safety, disease outbreak surveillance. Reports must identify outbreak date, affected geography, pathogen/hazard class, official confirmation, population relevance, and confidence. Do not infer an outbreak from a research article.

## Institutional workspaces
Public, security, embassy/consular, government, healthcare, university, business, humanitarian, researcher, traveller. Roles are **presentation presets**, not authentication. Institutional/nonpublic data requires separate access control, encryption, logging and legal review.

## Privacy and usage
Do not collect precise location without user permission. Do not retain coordinates beyond a session by default. No person-level tracking or private-person surveillance. For deployment, apply appropriate privacy laws and source usage licences. Separate misinformation analysis from claims about protected groups.

## Current security boundaries
Local backend binds to loopback only; no authentication or production hardening. Do not expose on a VPS without proper TLS, authentication, rate limits, input validation, least-privilege secrets, monitoring and maintenance. Test external service availability separately.

## Release gates
- Runtime smoke tests for server syntax and JSON routes.
- Browser smoke tests for MapLibre loading and fallback.
- Feed connection audit and provider terms review.
- Data-quality tests for event time, geolocation and duplicates.
- Analyst review before high-urgency alerts.
- Measured forecast calibration before predictive scores are shown.
