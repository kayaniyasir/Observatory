"""OBSERVATORY v0.7 — local research prototype (standard library only).

Do not expose this unauthenticated development server to the public internet.
Source records are observations/reports, NOT verified threats or emergency alerts.
"""
from __future__ import annotations
import json
import os
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
PORT = int(os.environ.get("OBSERVATORY_PORT", "8000"))
USER_AGENT = "ObservatoryPrototype/0.7 (local academic research; feed reader)"
SOURCES = {
    "USGS Earthquakes": ("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson", "quake", "Earthquake"),
    "NASA EONET": ("https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=100", "nasa", "Natural hazard"),
    "GDACS": ("https://www.gdacs.org/xml/rss.xml", "rss", "Disaster"),
    "BBC World": ("https://feeds.bbci.co.uk/news/world/rss.xml", "rss", "News"),
    "Al Jazeera": ("https://www.aljazeera.com/xml/rss/all.xml", "rss", "News"),
    "Dawn": ("https://www.dawn.com/feeds/home", "rss", "News"),
    "DW": ("https://rss.dw.com/rdf/rss-en-all", "rss", "News"),
    "UN News": ("https://news.un.org/feed/subscribe/en/news/all/rss.xml", "rss", "Diplomatic"),
    "WHO Outbreak News": ("https://www.who.int/api/news/diseaseoutbreaknews", "who", "Biological / health"),
    "FDA Recalls": ("https://api.fda.gov/drug/enforcement.json?limit=20", "fda", "Medical"),
    "CISA KEV": ("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", "cisa", "Cyber"),
    "NOAA Space Weather": ("https://services.swpc.noaa.gov/json/planetary_k_index_1m.json", "noaa", "Space weather"),
    "arXiv AI": ("https://export.arxiv.org/api/query?search_query=cat:cs.AI&sortBy=submittedDate&sortOrder=descending&max_results=12", "rss", "Academic"),
}
cache = {}
cache_lock = threading.Lock()
last_cycle = None

def utcnow():
    return datetime.now(timezone.utc).isoformat()

def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/xml, application/rss+xml, */*"})
    with urllib.request.urlopen(req, timeout=18) as response:
        return response.read(8_000_000)

def record(source, title, url="", date="", domain="News", lat=None, lon=None, detail=""):
    return {"source": source, "title": str(title or "").strip()[:400], "url": str(url or "")[:1200],
            "date": str(date or "")[:100], "domain": domain,
            "lat": lat, "lon": lon, "detail": str(detail or "")[:400]}

def parse_rss(raw, source, domain):
    root = ET.fromstring(raw)
    rows = []
    for e in root.findall(".//item") + root.findall(".//{*}entry"):
        def field(name):
            node = e.find("{*}" + name)
            return (node.text or "").strip() if node is not None else ""
        link = field("link")
        linknode = e.find("{*}link")
        if not link and linknode is not None:
            link = linknode.get("href", "")
        rows.append(record(source, field("title"), link, field("pubDate") or field("updated") or field("published"), domain))
    return rows[:80]

def parse(source, raw, kind, domain):
    if kind == "rss":
        return parse_rss(raw, source, domain)
    data = json.loads(raw)
    out = []
    if kind == "quake":
        for f in data.get("features", []):
            p, geometry = f.get("properties", {}), f.get("geometry") or {}
            xy = geometry.get("coordinates") or []
            lon, lat = (xy[0], xy[1]) if len(xy) >= 2 else (None, None)
            date = datetime.fromtimestamp(p["time"]/1000, timezone.utc).isoformat() if p.get("time") else ""
            out.append(record(source, p.get("title"), p.get("url"), date, domain, lat, lon, f"Magnitude {p.get('mag', 'unknown')}; impact not established"))
    elif kind == "nasa":
        for event in data.get("events", []):
            geos = event.get("geometry") or []
            geo = geos[-1] if geos else {}
            coords = geo.get("coordinates") or []
            lon, lat = (coords[0], coords[1]) if geo.get("type") == "Point" and len(coords) >= 2 else (None, None)
            out.append(record(source, event.get("title"), event.get("link"), geo.get("date"), domain, lat, lon))
    elif kind == "fda":
        for event in data.get("results", []):
            out.append(record(source, event.get("reason_for_recall", "FDA recall"), "https://www.fda.gov/safety/recalls-market-withdrawals-safety-alerts", event.get("report_date"), domain, detail=event.get("classification", "US regulatory record")))
    elif kind == "cisa":
        rows = sorted(data.get("vulnerabilities", []), key=lambda x: x.get("dateAdded", ""), reverse=True)
        for event in rows[:35]:
            out.append(record(source, event.get("vulnerabilityName"), "https://www.cisa.gov/known-exploited-vulnerabilities-catalog", event.get("dateAdded"), domain, detail=event.get("cveID", "")))
    elif kind == "who":
        entries = data.get("value", []) if isinstance(data, dict) else []
        for event in entries[:50]:
            out.append(record(source, event.get("Title", "WHO report"), "https://www.who.int/emergencies/disease-outbreak-news", event.get("PublicationDate"), domain))
    elif kind == "noaa" and data:
        event = data[-1]
        out.append(record(source, "Planetary K-index observation", "https://www.swpc.noaa.gov/", event.get("time_tag"), domain, detail=str(event.get("kp_index", ""))))
    return out[:150]

def refresh_one(entry):
    name, (url, kind, domain) = entry
    try:
        items = parse(name, download(url), kind, domain)
        result = {"name": name, "status": "Connected", "items": items, "updated": utcnow(), "error": ""}
    except Exception as exc:
        with cache_lock:
            old = cache.get(name, {})
        result = {"name": name, "status": "Stale" if old.get("items") else "Unavailable",
                  "items": old.get("items", []), "updated": old.get("updated"), "error": str(exc)[:160]}
    with cache_lock:
        cache[name] = result

def collector():
    global last_cycle
    while True:
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(refresh_one, SOURCES.items()))
        last_cycle = utcnow()
        time.sleep(900)

class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlparse(self.path)
        if path.path == "/api/health":
            return self.json_response({"status": "ok", "version": "0.7", "last_collection": last_cycle})
        if path.path == "/api/intelligence":
            with cache_lock:
                snapshot = [cache.get(name, {"name": name, "status": "Pending", "updated": None, "error": "", "items": []}) for name in SOURCES]
            return self.json_response({"sources": snapshot, "updated": last_cycle,
                                       "warning": "Source reports do not constitute verified threats or local impact assessments."})
        if path.path == "/api/weather":
            try:
                params = urllib.parse.parse_qs(path.query)
                lat, lon = float(params["lat"][0]), float(params["lon"][0])
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError("Coordinates out of range")
                url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
                    "latitude": lat, "longitude": lon, "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                    "hourly": "precipitation_probability", "forecast_days": 2})
                return self.json_response(json.loads(download(url)))
            except (KeyError, IndexError, ValueError) as exc:
                return self.json_response({"error": str(exc)}, 400)
            except Exception as exc:
                return self.json_response({"error": str(exc)[:160]}, 502)
        return super().do_GET()
    def json_response(self, data, status=200):
        content = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

if __name__ == "__main__":
    threading.Thread(target=collector, daemon=True, name="feed-collector").start()
    print(f"OBSERVATORY v0.7: http://127.0.0.1:{PORT} (local development only)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
