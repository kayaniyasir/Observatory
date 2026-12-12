"""Generate public Pages snapshot. Only explicitly selected public agency feeds."""
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import server

# Avoid republishing publisher headlines until reuse permissions are reviewed.
allowed = {"USGS Earthquakes", "NASA EONET", "FDA Recalls", "CISA KEV", "NOAA Space Weather"}
selected = [(name, config) for name, config in server.SOURCES.items() if name in allowed]
with ThreadPoolExecutor(max_workers=5) as pool:
    list(pool.map(server.refresh_one, selected))
sources = []
for name, config in server.SOURCES.items():
    if name in allowed:
        sources.append(server.cache[name])
    else:
        sources.append({"name": name, "status": "Link only", "items": [], "updated": None,
                        "error": "Public redistribution review pending"})
out = Path("site/data")
out.mkdir(parents=True, exist_ok=True)
(out / "intelligence.json").write_text(json.dumps({"sources": sources, "updated": server.utcnow(),
    "warning": "Periodic source observations, not verified local threat assessments."}, ensure_ascii=False), encoding="utf-8")
print([(s["name"], s["status"], len(s["items"])) for s in sources])
