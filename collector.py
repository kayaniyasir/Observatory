"""Generate public Pages snapshot. Only explicitly selected public agency feeds."""
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import server
from datetime import datetime, timezone

def extra(name, url, parser):
    try:
        data = json.loads(server.download(url))
        items = parser(data)
        return {"name": name, "status": "Connected", "items": items, "updated": server.utcnow(), "error": ""}
    except Exception as exc:
        return {"name": name, "status": "Unavailable", "items": [], "updated": None, "error": str(exc)[:160]}

def nws(data):
    rows = []
    for f in data["features"]:
        p = f["properties"]
        if p.get("status") != "Actual" or p.get("messageType") == "Cancel":
            continue
        row = server.record("NWS Weather Alerts", p.get("headline") or p.get("event"), "https://www.weather.gov/", p.get("sent"), "Weather warning", detail=p.get("areaDesc"))
        row.update(official_severity=p.get("severity"), expires=p.get("expires"), geometry=f.get("geometry"), evidence_type="official warning")
        rows.append(row)
    return rows

def storms(data):
    return [server.record("NOAA Tropical Cyclones", x.get("name"), "https://www.nhc.noaa.gov/", x.get("lastUpdate"), "Natural hazard", detail="Official cyclone listing; consult advisory for impact area") for x in data["activeStorms"]]

def vulnerabilities(data):
    return [server.record("NVD CVE sample", x["cve"]["id"], "https://nvd.nist.gov/vuln/detail/"+x["cve"]["id"], x["cve"].get("published"), "Cyber", detail="Published vulnerability; exposure not established") for x in data["vulnerabilities"][:50]]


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
sources.extend([
    extra("NWS Weather Alerts", "https://api.weather.gov/alerts/active", nws),
    extra("NOAA Tropical Cyclones", "https://www.nhc.noaa.gov/CurrentStorms.json", storms),
    extra("NVD Recent CVEs", "https://services.nvd.nist.gov/rest/json/cves/2.0?resultsPerPage=50", vulnerabilities),
])
out = Path("site/data")
out.mkdir(parents=True, exist_ok=True)
(out / "intelligence.json").write_text(json.dumps({"sources": sources, "updated": server.utcnow(),
    "warning": "Periodic source observations, not verified local threat assessments."}, ensure_ascii=False), encoding="utf-8")
print([(s["name"], s["status"], len(s["items"])) for s in sources])

# Public-domain OurAirports reference dataset; not a flight schedule.
import csv
import io
try:
    raw = server.download("https://ourairports.com/data/airports.csv")
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    airports = []
    for a in rows:
        if a["scheduled_service"] != "yes" or a["type"] not in ("large_airport", "medium_airport", "small_airport"):
            continue
        airports.append({"name": a["name"], "iata": a["iata_code"], "icao": a["ident"],
                         "lat": float(a["latitude_deg"]), "lon": float(a["longitude_deg"]), "country": a["iso_country"]})
    (out / "airports.json").write_text(json.dumps(airports, ensure_ascii=False), encoding="utf-8")
    print("Airport reference records:", len(airports))
except Exception as exc:
    print("Airport reference unavailable:", str(exc))
