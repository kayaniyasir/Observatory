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
media = []
for category, query in groups.items():
    try:
        params = urllib.parse.urlencode({"query":"("+query+")","mode":"ArtList","format":"json","maxrecords":25,"timespan":"24h","sort":"DateDesc"})
        data = json.loads(server.download("https://api.gdeltproject.org/api/v2/doc/doc?"+params))
        articles = [{"url":a["url"],"publisher":a.get("domain",""),"seen":a.get("seendate",""),"title":a.get("title","")} for a in data.get("articles",[]) if a.get("url")]
        media.append({"category":category,"status":"Connected","articles":articles})
    except Exception as exc:
        media.append({"category":category,"status":"Unavailable","articles":[],"error":str(exc)[:120]})
    time.sleep(6)
(out / "media.json").write_text(json.dumps({"updated":server.utcnow(),"groups":media},ensure_ascii=False),encoding="utf-8")
print("Media discovery:",[(g["category"],g["status"],len(g["articles"])) for g in media])

# Dedicated Saudi/Gulf regional discovery, separate from worldwide samples.
regional = []
for region, query in [
    ("Saudi Arabia", '("Saudi Arabia" OR Riyadh OR Jeddah OR Dammam)'),
    ("Gulf region", '("Persian Gulf" OR "Arabian Gulf" OR "Gulf states")')
]:
    try:
        params = urllib.parse.urlencode({"query":query+" (warning OR disruption OR threat OR outage OR closure OR emergency OR attack OR flooding)","mode":"ArtList","format":"json","maxrecords":75,"timespan":"72h","sort":"DateDesc"})
        data = json.loads(server.download("https://api.gdeltproject.org/api/v2/doc/doc?"+params))
        regional.append({"category":region,"status":"Connected","articles":[{"url":a["url"],"publisher":a.get("domain",""),"seen":a.get("seendate",""),"title":a.get("title","")} for a in data.get("articles",[]) if a.get("url")]})
    except Exception as exc:
        regional.append({"category":region,"status":"Unavailable","articles":[],"error":str(exc)[:120]})
    time.sleep(6)
(out / "regional-media.json").write_text(json.dumps({"updated":server.utcnow(),"groups":regional},ensure_ascii=False),encoding="utf-8")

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
