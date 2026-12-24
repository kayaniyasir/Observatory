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

# Collect media discovery metadata server-side, avoiding browser CORS.
import urllib.parse
import time
import urllib.error
gdelt_limited = False

def gdelt_articles(query, maxrecords, timespan):
    global gdelt_limited
    if gdelt_limited:
        raise RuntimeError("GDELT quota reached; remaining queries deferred to next scheduled collection")
    try:
        params = urllib.parse.urlencode({"query":query,"mode":"ArtList","format":"json","maxrecords":maxrecords,"timespan":timespan,"sort":"DateDesc"})
        raw = server.download("https://api.gdeltproject.org/api/v2/doc/doc?"+params)
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("articles"), list):
            raise ValueError("Invalid GDELT article response")
        return [{"url":a["url"],"publisher":a.get("domain",""),"seen":a.get("seendate",""),"title":a.get("title","")} for a in data["articles"] if isinstance(a,dict) and a.get("url")]
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            gdelt_limited = True
        raise
    finally:
        if not gdelt_limited:
            time.sleep(12)

groups = {
"Conflict & security": '"armed conflict" OR "security warning" OR "military escalation"',
"Civil unrest & borders": '"civil unrest" OR "border closure" OR "state of emergency"',
"Aviation & transport": '"airspace closure" OR "flight cancellations" OR "airport closure"',
"Health & biological": '"disease outbreak" OR "health emergency"',
"Chemical & radiological": '"chemical leak" OR "radiation leak" OR "toxic spill"',
"Weather & disasters": '"severe weather" OR "flash flooding" OR "earthquake" OR "wildfire"',
"Cyber & internet": '"cyberattack" OR "internet shutdown" OR "network outage"',
"Energy & essential services": '"power outage" OR "water shortage" OR "fuel shortage"',
"Economic & diplomatic": '"economic sanctions" OR "diplomatic crisis" OR "trade disruption"',
"Industrial & humanitarian": '"industrial explosion" OR "humanitarian crisis" OR "mass evacuation"'
}
# Prioritize local Saudi/Gulf context. Rotate the global category order so
# a capped provider does not permanently disadvantage the same categories.
regional = []
for region, query in [
    ("Saudi Arabia", '("Saudi Arabia" OR Riyadh OR Jeddah OR Dammam)'),
    ("Gulf region", '("Persian Gulf" OR "Arabian Gulf" OR "Gulf states")')
]:
    try:
        articles = gdelt_articles(query+" (warning OR disruption OR threat OR outage OR closure OR emergency OR attack OR flooding)",75,"72h")
        regional.append({"category":region,"status":"Connected","articles":articles})
    except Exception as exc:
        regional.append({"category":region,"status":"Unavailable","articles":[],"error":str(exc)[:160]})
(out / "regional-media.json").write_text(json.dumps({"updated":server.utcnow(),"groups":regional},ensure_ascii=False),encoding="utf-8")
media = []
ordered = list(groups.items())
offset = int(time.time() // 900) % len(ordered)
for category, query in ordered[offset:] + ordered[:offset]:
    try:
        articles = gdelt_articles("("+query+")",25,"24h")
        media.append({"category":category,"status":"Connected","articles":articles})
    except Exception as exc:
        media.append({"category":category,"status":"Unavailable","articles":[],"error":str(exc)[:160]})
media.sort(key=lambda x:list(groups).index(x["category"]))
(out / "media.json").write_text(json.dumps({"updated":server.utcnow(),"groups":media},ensure_ascii=False),encoding="utf-8")
print("Media discovery:",[(g["category"],g["status"],len(g["articles"]),g.get("error","")) for g in media])
print("Regional discovery:",[(g["category"],g["status"],len(g["articles"]),g.get("error","")) for g in regional])

# Additional keyless public reference feeds; observations do not establish local risk.
def awc_metar(data):
    return [server.record("Aviation Weather Center", str(x.get("icaoId",""))+" METAR", "https://aviationweather.gov/", x.get("reportTime"), "Aviation", detail=str(x.get("rawOb",""))[:300]) for x in data if x.get("icaoId")]
def osv_epss(data):
    return [server.record("FIRST EPSS", x.get("cve"), "https://www.first.org/epss/", x.get("date"), "Cyber", detail="Global exploitation probability estimate: "+str(x.get("epss"))+"; local exposure unknown") for x in data.get("data",[])]
with ThreadPoolExecutor(max_workers=2) as pool:
    additional=list(pool.map(lambda args: extra(*args), [
        ("Aviation Weather Center", "https://aviationweather.gov/api/data/metar?ids=OERK,OEJN,OEDF,OMDB,OTHH,OPIS&format=json", awc_metar),
        ("FIRST EPSS", "https://api.first.org/data/v1/epss?limit=30&order=!epss", osv_epss)
    ]))
sources.extend(additional)
(out / "intelligence.json").write_text(json.dumps({"sources":sources,"updated":server.utcnow(),"warning":"Periodic source observations, not verified local threat assessments."},ensure_ascii=False),encoding="utf-8")
print("Additional feeds:",[(s["name"],s["status"],len(s["items"])) for s in additional])

# UK FCDO official travel-document index. Public GOV.UK Search API, OGL v3.
# Only names/links/update timestamps; no warning severity, incident count or inferred risk.
import re
def fcdo_index(data):
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError("Invalid GOV.UK search response")
    seen = set()
    rows = []
    for item in data["results"]:
        if not isinstance(item, dict):
            continue
        link = item.get("link", "")
        title = item.get("title", "")
        if (not isinstance(link, str) or not re.fullmatch(r"/foreign-travel-advice/[a-z0-9-]+", link)
                or not isinstance(title, str) or not title.strip() or link in seen):
            continue
        seen.add(link)
        stamp = item.get("public_timestamp")
        if not isinstance(stamp, str):
            stamp = None
        rows.append({"title": title[:180], "url": "https://www.gov.uk" + link, "date": stamp})
    if not rows:
        raise ValueError("No valid travel-advice documents returned")
    return rows

fcdo_url = "https://www.gov.uk/api/search.json?" + urllib.parse.urlencode({
    "filter_content_store_document_type": "travel_advice", "count": "500",
    "fields": "title,link,public_timestamp", "order": "-public_timestamp"
})
travel = extra("UK FCDO Travel Advice", fcdo_url, fcdo_index)
(out / "travel-advice.json").write_text(json.dumps({
    "source": travel["name"], "status": travel["status"], "items": travel["items"],
    "updated": travel["updated"], "error": travel["error"],
    "notice": "Official travel guidance index, not incident data or risk severity. Contains public sector information licensed under the Open Government Licence v3.0.",
    "licence": "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
}, ensure_ascii=False), encoding="utf-8")
print("UK travel advice index:", travel["status"], len(travel["items"]))

# Rolling source-availability history. No article text, user data, location searches,
# event payloads or inferred risk scores are retained in this aggregate archive.
from datetime import timedelta
ARCHIVE_URL = "https://kayaniyasir.github.io/Observatory/data/collection-history.json"
ARCHIVE_PATH = out / "collection-history.json"
RETENTION_DAYS = 7
MAX_SNAPSHOTS = 700

def history_time(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except (TypeError, ValueError, AttributeError):
        return None

def summary_item(name, status, records):
    s = status if status in ("Connected", "Unavailable", "Link only") else "Unavailable"
    return {"name": str(name)[:100], "status": s,
            "count": records if s == "Connected" and type(records) is int and 0 <= records <= 1000000 else None}

def normal_history_snapshot(obj, now):
    if not isinstance(obj, dict):
        return None
    t = history_time(obj.get("collected_at"))
    if not t or not now-timedelta(days=RETENTION_DAYS) <= t <= now+timedelta(minutes=5):
        return None
    clean = {"collected_at": t.isoformat()}
    for key in ("feeds", "media", "regional", "guidance"):
        entries = obj.get(key)
        if not isinstance(entries, list) or len(entries) > 100:
            return None
        seen = set()
        clean[key] = []
        for r in entries:
            if not isinstance(r, dict) or not isinstance(r.get("name"), str) or r["name"] in seen:
                continue
            seen.add(r["name"])
            clean[key].append(summary_item(r["name"], r.get("status"), r.get("count")))
    return clean

def merge_history(previous, current, now):
    rows = {}
    for x in previous[-MAX_SNAPSHOTS:] + [current]:
        clean = normal_history_snapshot(x, now)
        if clean:
            rows[clean["collected_at"]] = clean
    return sorted(rows.values(), key=lambda x:x["collected_at"])[-MAX_SNAPSHOTS:]

history_now = datetime.now(timezone.utc)
current_history = {
    "collected_at": history_now.isoformat(),
    "feeds": [summary_item(s["name"], s["status"], len(s["items"])) for s in sources],
    "media": [summary_item(s["category"], s["status"], len(s["articles"])) for s in media],
    "regional": [summary_item(s["category"], s["status"], len(s["articles"])) for s in regional],
    "guidance": [summary_item(travel["name"], travel["status"], len(travel["items"]))]
}
previous_history = []
history_continuity = "New archive"
try:
    archived = json.loads(server.download(ARCHIVE_URL))
    if not isinstance(archived, dict) or archived.get("version") != 1 or not isinstance(archived.get("snapshots"), list):
        raise ValueError("Unexpected archive schema")
    previous_history = archived["snapshots"]
    history_continuity = "Previous archive loaded"
except Exception as exc:
    if getattr(exc, "code", None) != 404:
        history_continuity = "Previous archive unavailable; continuity not established"
    print("Collection archive: previous archive not loaded", str(exc)[:120])
history = merge_history(previous_history, current_history, history_now)
ARCHIVE_PATH.write_text(json.dumps({
    "version": 1, "updated": history_now.isoformat(), "retention_days": RETENTION_DAYS,
    "continuity": history_continuity, "snapshots": history,
    "notice": "Collection snapshots, not incident history. Records can repeat across snapshots; do not sum as distinct events. Null count = unavailable, not zero."
}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print("Collection history snapshots:", len(history), history_continuity)
