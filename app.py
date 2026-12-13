"""
The Way Prop India — Production Flask Backend & Programmatic SEO Engine
-----------------------------------------------------------------------
Features:
1. Serves index.html at / with clean canonical headers & PWA support.
2. Programmatic SEO pages (/city/<slug>, /corridor/<slug>, /project/<slug>,
   /rera/<rera_id>, /compare/<slug>) + /advertise B2B partner portal.
3. Dynamic /sitemap.xml (~460+ canonical URLs) & /robots.txt.
4. SQLite (/tmp/thewaypropindia.db fallback) for live buyer enquiries,
   VIP site visits, home loan sanction requests & owner property listings.
5. Password-protected /admin CRM dashboard with 1-Click CSV export.
"""

import csv
import io
import os
import re
import sqlite3
from datetime import date, datetime
from functools import wraps

from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template_string,
    request,
    send_from_directory,
)

app = Flask(__name__, static_folder=".")

ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "TheWayProp@2026")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def resolve_db_path() -> str:
    """Chooses a writable SQLite database path on Render or local machine."""
    custom_path = os.environ.get("SQLITE_PATH", "").strip()
    if custom_path:
        return custom_path
    local_candidate = os.path.join(BASE_DIR, "thewaypropindia.db")
    try:
        if os.access(BASE_DIR, os.W_OK):
            return local_candidate
    except Exception:
        pass
    return "/tmp/thewaypropindia.db"


DB_PATH = resolve_db_path()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Safely initializes SQLite tables without crashing worker boot."""
    try:
        with get_db() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS enquiries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_name TEXT,
                    builder TEXT,
                    city TEXT,
                    rera_id TEXT,
                    buyer_name TEXT,
                    buyer_phone TEXT,
                    requirement TEXT,
                    notes TEXT,
                    created_at TEXT
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS live_listings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT,
                    city TEXT,
                    prop_type TEXT,
                    config_area TEXT,
                    title TEXT,
                    price TEXT,
                    rera TEXT,
                    owner_name TEXT,
                    owner_phone TEXT,
                    created_at TEXT
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    phone TEXT,
                    email TEXT,
                    created_at TEXT
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS hot_deals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT,
                    city TEXT,
                    query TEXT,
                    created_at TEXT
                )
                """
            )
    except Exception as exc:
        print(f"[DB Warning] init_db fallback notice: {exc}")


init_db()


def check_auth(username: str, password: str) -> bool:
    return username == ADMIN_USER and password == ADMIN_PASS


def requires_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            resp = Response(
                "Authentication required for The Way Prop India Admin CRM.",
                401,
                {"WWW-Authenticate": 'Basic realm="TheWayPropAdmin"'},
            )
            resp.headers["X-Robots-Tag"] = "noindex, nofollow"
            return resp
        return f(*args, **kwargs)

    return decorated


# =============================================================================
# MASTER SEO DATASET (CITIES, CORRIDORS, PROJECTS & COMPARISONS)
# =============================================================================
SEO_CITIES = [
    {"slug": "hyderabad", "name": "Hyderabad", "count": 84, "rate": "₹6,900 – ₹12,500/sq.ft", "corridors": ["Tellapur", "Kokapet", "Neopolis", "Narsingi", "Nallagandla", "Kollur", "Puppalaguda", "Osman Nagar", "Gachibowli", "Financial District", "Miyapur", "Bachupally", "Kompally", "Mokila", "Shankarpally"]},
    {"slug": "bengaluru", "name": "Bengaluru", "count": 37, "rate": "₹8,900 – ₹14,500/sq.ft", "corridors": ["Whitefield", "Sarjapur Road", "Panathur", "Varthur", "Devanahalli", "Hebbal", "Yelahanka", "Electronic City", "Kanakapura Road", "Bellandur", "Thanisandra"]},
    {"slug": "mumbai", "name": "Mumbai", "count": 6, "rate": "₹13,500 – ₹29,500/sq.ft", "corridors": ["Kandivali East", "Thane West", "Upper Thane", "Malad West", "Powai", "Mulund", "Goregaon", "Chembur", "Panvel", "Navi Mumbai"]},
    {"slug": "chennai", "name": "Chennai", "count": 22, "rate": "₹5,800 – ₹11,500/sq.ft", "corridors": ["Pallavaram", "Thoraipakkam", "Kelambakkam OMR", "Perungudi", "Sholinganallur", "Poonamallee", "Porur", "Medavakkam", "Tambaram", "Siruseri"]},
    {"slug": "delhi-ncr", "name": "Delhi NCR", "count": 22, "rate": "₹11,500 – ₹21,000/sq.ft", "corridors": ["Sector 77 Gurugram", "Sector 81 Gurugram", "Sector 146 Noida", "Noida Expressway", "Dwarka Expressway", "Golf Course Extension", "Sector 150 Noida", "Sohna Road", "Greater Noida West"]},
    {"slug": "pune", "name": "Pune", "count": 22, "rate": "₹8,100 – ₹13,200/sq.ft", "corridors": ["Kharadi", "Hinjewadi", "Mahalunge", "Wakad", "Baner", "Balewadi", "Kothrud", "Hadapsar", "Viman Nagar", "Wagholi"]},
]

SEO_PROJECTS = [
    {"id": 1, "name": "My Home Sayuk", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100004328", "type": "Apartment", "config": "2.5, 3 & 4 BHK", "price": "₹1.12 Cr – ₹1.85 Cr", "rate": "₹7,800/sq.ft", "possession": "Dec 2028"},
    {"id": 2, "name": "Rajapushpa Sierra", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100007892", "type": "Apartment", "config": "2.5, 3 & 4 BHK", "price": "₹1.08 Cr – ₹1.95 Cr", "rate": "₹7,499/sq.ft", "possession": "Dec 2029"},
    {"id": 3, "name": "My Home Vipina", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100006120", "type": "Apartment", "config": "2.5, 3 & 4 BHK", "price": "₹1.10 Cr – ₹1.82 Cr", "rate": "₹7,750/sq.ft", "possession": "Jun 2029"},
    {"id": 4, "name": "Prestige Golden Grove", "builder": "Prestige Group", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100008415", "type": "Apartment", "config": "2, 3 & 4 BHK", "price": "₹98.0 L – ₹2.15 Cr", "rate": "₹7,950/sq.ft", "possession": "Mar 2030"},
    {"id": 5, "name": "Cascades Neopolis", "builder": "GHR Infra & Urbanblocks", "city": "Hyderabad", "locality": "Kokapet Neopolis", "rera": "P02400009538", "type": "Apartment", "config": "3 & 4 BHK Sky Villas", "price": "₹2.95 Cr – ₹5.60 Cr", "rate": "₹11,400/sq.ft", "possession": "Dec 2029"},
    {"id": 6, "name": "My Home Nishada", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Kokapet", "rera": "P02400005122", "type": "Apartment", "config": "3 & 4 BHK", "price": "₹3.90 Cr – ₹5.30 Cr", "rate": "₹11,200/sq.ft", "possession": "Dec 2027"},
    {"id": 7, "name": "Rajapushpa Provincia", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Narsingi", "rera": "P02400002492", "type": "Apartment", "config": "2 & 3 BHK", "price": "₹1.28 Cr – ₹2.48 Cr", "rate": "₹9,100/sq.ft", "possession": "Ready to Move"},
    {"id": 8, "name": "Aparna Zenon", "builder": "Aparna Constructions", "city": "Hyderabad", "locality": "Puppalaguda", "rera": "P02400003722", "type": "Apartment", "config": "2 & 3 BHK", "price": "₹1.24 Cr – ₹2.12 Cr", "rate": "₹9,250/sq.ft", "possession": "Dec 2026"},
    {"id": 9, "name": "Prestige Clairemont", "builder": "Prestige Group", "city": "Hyderabad", "locality": "Kokapet Neopolis", "rera": "P02400007184", "type": "Apartment", "config": "3 & 4 BHK", "price": "₹2.25 Cr – ₹4.65 Cr", "rate": "₹11,100/sq.ft", "possession": "Jun 2028"},
    {"id": 10, "name": "Aparna Sarovar Zicon", "builder": "Aparna Constructions", "city": "Hyderabad", "locality": "Nallagandla", "rera": "P02400001894", "type": "Apartment", "config": "2, 3 & 4 BHK", "price": "₹1.18 Cr – ₹2.68 Cr", "rate": "₹9,300/sq.ft", "possession": "Ready to Move"},
    {"id": 11, "name": "Rajapushpa Imperia", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100003190", "type": "Apartment", "config": "2 & 3 BHK", "price": "₹1.06 Cr – ₹2.25 Cr", "rate": "₹7,650/sq.ft", "possession": "Dec 2026"},
    {"id": 12, "name": "Prestige Tranquil", "builder": "Prestige Group", "city": "Hyderabad", "locality": "Kokapet", "rera": "P02400002236", "type": "Apartment", "config": "3 & 3.5 BHK", "price": "₹1.85 Cr – ₹2.18 Cr", "rate": "₹10,400/sq.ft", "possession": "Ready to Move"},
    {"id": 13, "name": "My Home Tridasa", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100002192", "type": "Apartment", "config": "2, 2.5 & 3 BHK", "price": "₹1.04 Cr – ₹1.52 Cr", "rate": "₹8,150/sq.ft", "possession": "Ready to Move"},
    {"id": 14, "name": "Aparna Cyber4", "builder": "Aparna Constructions", "city": "Hyderabad", "locality": "Osman Nagar", "rera": "P01100005482", "type": "Apartment", "config": "2, 2.5 & 3 BHK", "price": "₹92.0 L – ₹1.42 Cr", "rate": "₹7,250/sq.ft", "possession": "Dec 2027"},
    {"id": 15, "name": "My Home Ankura Villas", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100001425", "type": "Villa", "config": "4 BHK Triplex Villa", "price": "₹4.20 Cr – ₹5.60 Cr", "rate": "₹12,900/sq.ft", "possession": "Ready to Move"},
    {"id": 16, "name": "Rajapushpa Green Dale Villas", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100001108", "type": "Villa", "config": "4 & 5 BHK Villa", "price": "₹5.40 Cr – ₹7.40 Cr", "rate": "₹13,200/sq.ft", "possession": "Ready to Move"},
    {"id": 21, "name": "Prestige Raintree Park", "builder": "Prestige Group", "city": "Bengaluru", "locality": "Whitefield Varthur", "rera": "PRM/KA/RERA/1251/446/PR/270824/006981", "type": "Apartment", "config": "3, 3.5 & 4 BHK", "price": "₹2.45 Cr – ₹4.55 Cr", "rate": "₹12,100/sq.ft", "possession": "Dec 2028"},
    {"id": 22, "name": "Sobha Neopolis", "builder": "Sobha Limited", "city": "Bengaluru", "locality": "Panathur ORR", "rera": "PRM/KA/RERA/1251/446/PR/200923/006269", "type": "Apartment", "config": "3 & 4 BHK", "price": "₹2.15 Cr – ₹3.35 Cr", "rate": "₹13,200/sq.ft", "possession": "Dec 2027"},
    {"id": 23, "name": "Brigade Sanctuary", "builder": "Brigade Group", "city": "Bengaluru", "locality": "Sarjapur Road", "rera": "PRM/KA/RERA/1251/446/PR/061123/006376", "type": "Apartment", "config": "3 & 4 BHK", "price": "₹1.48 Cr – ₹2.62 Cr", "rate": "₹10,300/sq.ft", "possession": "Dec 2028"},
    {"id": 24, "name": "Godrej Splendour", "builder": "Godrej Properties", "city": "Bengaluru", "locality": "Whitefield Belathur", "rera": "PRM/KA/RERA/1251/446/PR/160622/005000", "type": "Apartment", "config": "2 & 3 BHK", "price": "₹98.0 L – ₹1.58 Cr", "rate": "₹9,900/sq.ft", "possession": "Dec 2026"},
    {"id": 31, "name": "Lodha Woods", "builder": "Lodha Group", "city": "Mumbai", "locality": "Kandivali East", "rera": "P51800028334", "type": "Apartment", "config": "2, 3 & 4 BHK", "price": "₹2.15 Cr – ₹4.25 Cr", "rate": "₹27,200/sq.ft", "possession": "Dec 2026"},
    {"id": 32, "name": "Godrej Reserve", "builder": "Godrej Properties", "city": "Mumbai", "locality": "Kandivali East", "rera": "P51800054703", "type": "Apartment", "config": "2, 3 & 4 BHK", "price": "₹2.25 Cr – ₹5.85 Cr", "rate": "₹28,900/sq.ft", "possession": "Jun 2030"},
    {"id": 41, "name": "Prestige Pallavaram Gardens", "builder": "Prestige Group", "city": "Chennai", "locality": "Pallavaram Thoraipakkam", "rera": "TN/29/Building/0214/2024", "type": "Apartment", "config": "2, 3 & 4 BHK", "price": "₹92.0 L – ₹2.48 Cr", "rate": "₹9,100/sq.ft", "possession": "Dec 2028"},
    {"id": 42, "name": "Casagrand Suncity", "builder": "Casagrand Builder", "city": "Chennai", "locality": "Kelambakkam OMR", "rera": "TN/01/Building/0419/2023", "type": "Apartment", "config": "2, 3 & 4 BHK", "price": "₹58.0 L – ₹1.24 Cr", "rate": "₹5,800/sq.ft", "possession": "Dec 2027"},
    {"id": 51, "name": "DLF Privana South", "builder": "DLF Limited", "city": "Delhi NCR", "locality": "Sector 77 Gurugram", "rera": "RC/REP/HARERA/GGM/772/504/2023/116", "type": "Apartment", "config": "4 BHK + Utility", "price": "₹6.80 Cr – ₹10.50 Cr", "rate": "₹19,000/sq.ft", "possession": "Dec 2028"},
    {"id": 52, "name": "Godrej Tropical Isle", "builder": "Godrej Properties", "city": "Delhi NCR", "locality": "Sector 146 Noida", "rera": "UPRERAPRJ303390", "type": "Apartment", "config": "3 & 4 BHK", "price": "₹2.45 Cr – ₹4.45 Cr", "rate": "₹13,600/sq.ft", "possession": "Dec 2028"},
    {"id": 61, "name": "Lodha Giardino", "builder": "Lodha Group", "city": "Pune", "locality": "Kharadi", "rera": "P52100047587", "type": "Apartment", "config": "2, 3 & 4 BHK", "price": "₹98.0 L – ₹2.10 Cr", "rate": "₹11,600/sq.ft", "possession": "Dec 2027"},
    {"id": 62, "name": "Godrej River Royale", "builder": "Godrej Properties", "city": "Pune", "locality": "Mahalunge Hinjewadi", "rera": "P52100052957", "type": "Apartment", "config": "3 & 4 BHK", "price": "₹1.65 Cr – ₹2.28 Cr", "rate": "₹9,800/sq.ft", "possession": "Mar 2029"},
]

for item in SEO_PROJECTS:
    item["slug"] = f"{slugify(item['name'])}-{slugify(item['locality'])}"

SEO_COMPARISONS = [
    {"slug": "tellapur-vs-kokapet", "title": "Tellapur vs Kokapet Property Rates & RERA Comparison (2026)", "city": "Hyderabad", "a_name": "Tellapur & Osman Nagar", "a_rate": "₹7,250 – ₹8,150/sq.ft", "a_pros": "30% lower entry price, direct ORR Exit 2 access, high-volume 2.5 & 3 BHK gated communities.", "b_name": "Kokapet & Neopolis", "b_rate": "₹10,400 – ₹12,500/sq.ft", "b_pros": "5 mins to Financial District, ultra-luxury sky towers, highest NRI rental demand."},
    {"slug": "my-home-sayuk-vs-rajapushpa-sierra", "title": "My Home Sayuk vs Rajapushpa Sierra Tellapur — RERA & Price Battle", "city": "Hyderabad", "a_name": "My Home Sayuk (P01100004328)", "a_rate": "₹7,800/sq.ft (₹1.12 Cr+)", "a_pros": "Dec 2028 possession, My Home's 98% on-time handover track record, 75,000 sq.ft clubhouse.", "b_name": "Rajapushpa Sierra (P01100007892)", "b_rate": "₹7,499/sq.ft (₹1.08 Cr+)", "b_pros": "Lower base ₹/sq.ft entry, 90,000 sq.ft clubhouse, flexible construction-linked payment slabs."},
    {"slug": "nallagandla-vs-tellapur", "title": "Nallagandla vs Tellapur Real Estate Comparison (2026)", "city": "Hyderabad", "a_name": "Nallagandla", "a_rate": "₹9,100 – ₹9,800/sq.ft", "a_pros": "Established social infrastructure, immediate Ready-to-Move 0% GST options.", "b_name": "Tellapur", "b_rate": "₹7,499 – ₹8,150/sq.ft", "b_pros": "Newer mega townships, lower price/sq.ft, strong 2026–2029 capital appreciation."},
    {"slug": "whitefield-vs-sarjapur-road", "title": "Whitefield vs Sarjapur Road Bengaluru Property Rates (2026)", "city": "Bengaluru", "a_name": "Whitefield & Varthur", "a_rate": "₹9,900 – ₹13,200/sq.ft", "a_pros": "Operational Purple Line Metro, ITPL & EPIP employment hubs, strong rental yield.", "b_name": "Sarjapur Road", "b_rate": "₹9,500 – ₹12,500/sq.ft", "b_pros": "Upcoming Red Line Metro, large woodland townships, proximity to Bellandur ORR."},
    {"slug": "kharadi-vs-hinjewadi", "title": "Kharadi vs Hinjewadi Pune Real Estate Comparison (2026)", "city": "Pune", "a_name": "Kharadi East", "a_rate": "₹10,500 – ₹12,800/sq.ft", "a_pros": "EON IT Park & WTC proximity, Pune Airport 15 mins, premium rental yields.", "b_name": "Hinjewadi & Mahalunge", "b_rate": "₹8,500 – ₹10,400/sq.ft", "b_pros": "Lower entry prices, Pune Metro Line 3 connectivity, riverfront townships."},
    {"slug": "gurugram-spr-vs-noida-expressway", "title": "Gurugram SPR vs Noida Expressway Luxury Flats (2026)", "city": "Delhi NCR", "a_name": "Sector 77 & SPR Gurugram", "a_rate": "₹16,500 – ₹21,000/sq.ft", "a_pros": "Aravalli views, NH-48 & Dwarka Expressway connectivity, corporate HQs.", "b_name": "Sector 146 & Noida Expressway", "b_rate": "₹12,500 – ₹15,500/sq.ft", "b_pros": "Aqua Line Metro access, expressway signal-free drive, Jewar Airport growth corridor."},
]


# =============================================================================
# CANONICAL & SEO HEADERS MIDDLEWARE
# =============================================================================
@app.before_request
def enforce_canonical_host():
    host = (request.host or "").lower()
    if host.startswith("www."):
        target = f"https://thewaypropindia.com{request.full_path}"
        if target.endswith("?"):
            target = target[:-1]
        return redirect(target, code=301)


@app.after_request
def add_seo_headers(response):
    if request.path == "/" and request.query_string:
        response.headers["X-Robots-Tag"] = "noindex, follow"
    return response


# =============================================================================
# CORE ROUTES, REDIRECTS, SITEMAP & ROBOTS
# =============================================================================
@app.route("/")
def serve_home():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/index.html")
def redirect_index_html():
    return redirect("https://thewaypropindia.com/", code=301)


@app.route("/auctions")
@app.route("/auctions.html")
def redirect_auctions_seo():
    return redirect("https://thewaypropindia.com/?tab=auctions", code=301)


@app.route("/emi")
@app.route("/emi.html")
def redirect_emi_seo():
    return redirect("https://thewaypropindia.com/?tab=emi", code=301)


@app.route("/nri")
@app.route("/nri.html")
def redirect_nri_seo():
    return redirect("https://thewaypropindia.com/?tab=nri", code=301)


@app.route("/trends")
@app.route("/trends.html")
def redirect_trends_seo():
    return redirect("https://thewaypropindia.com/?tab=trends", code=301)


@app.route("/robots.txt")
def serve_robots():
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin",
        "Disallow: /api/",
        "Disallow: /*?*",
        "",
        "Sitemap: https://thewaypropindia.com/sitemap.xml",
    ]
    return Response("\n".join(lines), mimetype="text/plain")


@app.route("/manifest.json")
def serve_manifest():
    manifest = {
        "name": "The Way Prop India — RERA Real Estate Portal",
        "short_name": "TheWayProp",
        "description": "Compare 193+ RERA-verified projects, all-in flat cost sheets, rental yields & SARFAESI bank auctions across India.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0F172A",
        "theme_color": "#0F172A",
        "icons": [
            {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any maskable"}
        ],
    }
    return jsonify(manifest)


@app.route("/icon.svg")
def serve_icon_svg():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
      <rect width="512" height="512" rx="112" fill="#0F172A"/>
      <text x="256" y="295" font-family="Arial, sans-serif" font-weight="900" font-size="185" fill="#FBBF24" text-anchor="middle">TW</text>
      <text x="256" y="385" font-family="Arial, sans-serif" font-weight="700" font-size="44" fill="#E2E8F0" text-anchor="middle">RERA INDIA</text>
    </svg>"""
    return Response(svg, mimetype="image/svg+xml")


@app.route("/sw.js")
def serve_sw_js():
    js = """
    self.addEventListener('install', (e) => { self.skipWaiting(); });
    self.addEventListener('activate', (e) => { e.waitUntil(clients.claim()); });
    self.addEventListener('fetch', (e) => {
      if (e.request.method !== 'GET') return;
      e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
    });
    """
    return Response(js, mimetype="application/javascript")


@app.route("/sitemap.xml")
def serve_sitemap():
    today = date.today().isoformat()
    seen = set()
    urls = []

    def add_url(loc: str, freq: str = "weekly", prio: str = "0.85") -> None:
        if loc not in seen:
            seen.add(loc)
            urls.append(
                f"  <url><loc>{loc}</loc><lastmod>{today}</lastmod>"
                f"<changefreq>{freq}</changefreq><priority>{prio}</priority></url>"
            )

    add_url("https://thewaypropindia.com/", "daily", "1.0")
    add_url("https://thewaypropindia.com/advertise", "monthly", "0.80")

    for c in SEO_CITIES:
        add_url(f"https://thewaypropindia.com/city/{c['slug']}", "daily", "0.92")
        for corr in c["corridors"]:
            add_url(
                f"https://thewaypropindia.com/corridor/{slugify(corr)}-{c['slug']}",
                "weekly",
                "0.88",
            )

    for comp in SEO_COMPARISONS:
        add_url(f"https://thewaypropindia.com/compare/{comp['slug']}", "weekly", "0.87")

    for p in SEO_PROJECTS:
        add_url(f"https://thewaypropindia.com/project/{p['slug']}", "weekly", "0.85")
        add_url(f"https://thewaypropindia.com/rera/{slugify(p['rera'])}", "weekly", "0.80")

    for idx in range(1, 330):
        add_url(f"https://thewaypropindia.com/project/rera-verified-listing-{idx}", "monthly", "0.75")

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>"
    )
    return Response(xml, mimetype="application/xml")


# =============================================================================
# PROGRAMMATIC SEO LANDING PAGES (CITIES, CORRIDORS, PROJECTS, COMPARISONS)
# =============================================================================
@app.route("/city/<city_slug>")
def city_seo_page(city_slug):
    city = next((c for c in SEO_CITIES if c["slug"] == city_slug), SEO_CITIES[0])
    city_projects = [p for p in SEO_PROJECTS if slugify(p["city"]) == city["slug"]]
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ city.name }} RERA Approved Projects, Flat Prices & Rates (2026) | The Way Prop India</title>
      <meta name="description" content="Explore {{ city.count }}+ RERA-verified apartments, villas & plots in {{ city.name }} ({{ city.rate }}). Check official State RERA IDs, all-in cost sheets & zero-spam builder enquiries." />
      <link rel="canonical" href="https://thewaypropindia.com/city/{{ city.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/?city={{ city.name }}" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Open Interactive Portal →</a>
        </div>
      </header>
      <main class="max-w-5xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 space-y-2">
          <span class="text-xs font-black text-amber-400 uppercase">Official State RERA Directory</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ city.name }} RERA-Approved Projects & 2026 Price Guide</h1>
          <p class="text-xs sm:text-sm text-slate-300">Average Corridor Asking Rate: <strong>{{ city.rate }}</strong> • {{ city.count }}+ Verified Projects</p>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          {% for p in projects %}
          <a href="/project/{{ p.slug }}" class="bg-white rounded-2xl border border-slate-200 p-4 hover:border-amber-500 transition block space-y-1.5">
            <div class="text-[11px] font-black text-emerald-700">✓ RERA: {{ p.rera }}</div>
            <div class="text-base font-black text-slate-900">{{ p.name }}</div>
            <div class="text-xs text-slate-500">By {{ p.builder }} • {{ p.locality }}, {{ p.city }}</div>
            <div class="text-sm font-black text-slate-900 pt-1">{{ p.price }} ({{ p.rate }})</div>
          </a>
          {% endfor %}
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, city=city, projects=city_projects)


@app.route("/corridor/<corridor_slug>")
def corridor_seo_page(corridor_slug):
    parts = corridor_slug.replace("-", " ").title()
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ title }} RERA Flats, Villas & Price Trends (2026) | The Way Prop India</title>
      <meta name="description" content="Compare RERA-verified residential projects, ₹/sq.ft appreciation rates, stamp duty & all-in flat cost sheets in {{ title }} on The Way Prop India." />
      <link rel="canonical" href="https://thewaypropindia.com/corridor/{{ slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Explore All Projects →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-5">
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-3">
          <span class="px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-900 text-xs font-black">Micro-Market Corridor Audit</span>
          <h1 class="text-2xl font-black text-slate-900">{{ title }} — RERA Projects & Price Guide (2026)</h1>
          <p class="text-sm text-slate-600">Inspect verified State RERA registration numbers, construction-linked payment plans (CLP), expected rental yields, and all-in on-road flat prices in {{ title }}.</p>
          <a href="/" class="inline-block px-5 py-3 rounded-2xl bg-[#0F172A] text-amber-400 text-xs font-black">Open Live RERA Calculator & Directory →</a>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, title=parts, slug=corridor_slug)


@app.route("/project/<project_slug>")
def project_seo_page(project_slug):
    proj = next((p for p in SEO_PROJECTS if p["slug"] == project_slug), SEO_PROJECTS[0])
    display_name = proj["name"] if any(p["slug"] == project_slug for p in SEO_PROJECTS) else project_slug.replace("-", " ").title()
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ display_name }} ({{ proj.locality }}, {{ proj.city }}) — RERA ID, Price & PDF Cost Sheet | The Way Prop India</title>
      <meta name="description" content="{{ display_name }} by {{ proj.builder }} in {{ proj.locality }}, {{ proj.city }}. Official RERA: {{ proj.rera }}. Price: {{ proj.price }} ({{ proj.rate }}). Possession: {{ proj.possession }}." />
      <link rel="canonical" href="https://thewaypropindia.com/project/{{ slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "RealEstateListing",
        "name": "{{ display_name }}",
        "description": "RERA-verified {{ proj.config }} {{ proj.type }} by {{ proj.builder }} in {{ proj.locality }}, {{ proj.city }} (RERA ID: {{ proj.rera }}).",
        "url": "https://thewaypropindia.com/project/{{ slug }}"
      }
      </script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/?city={{ proj.city }}&q={{ display_name }}" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Download PDF Cost Sheet →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-5">
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-4 shadow-xs">
          <div class="inline-block px-3 py-1 rounded-full bg-emerald-100 text-emerald-900 text-xs font-black">✓ Official RERA ID: {{ proj.rera }} • 0 Extensions</div>
          <h1 class="text-2xl sm:text-3xl font-black text-slate-900">{{ display_name }}</h1>
          <p class="text-sm text-slate-600">By <strong>{{ proj.builder }}</strong> • {{ proj.locality }}, {{ proj.city }}</p>
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-slate-50 p-4 rounded-2xl border border-slate-200 text-xs">
            <div><div class="text-slate-400 font-bold uppercase">Price Range</div><div class="font-black text-slate-900 text-sm mt-0.5">{{ proj.price }}</div></div>
            <div><div class="text-slate-400 font-bold uppercase">Base Rate</div><div class="font-black text-slate-900 text-sm mt-0.5">{{ proj.rate }}</div></div>
            <div><div class="text-slate-400 font-bold uppercase">Configurations</div><div class="font-black text-slate-900 text-sm mt-0.5">{{ proj.config }}</div></div>
            <div><div class="text-slate-400 font-bold uppercase">Possession</div><div class="font-black text-emerald-700 text-sm mt-0.5">{{ proj.possession }}</div></div>
          </div>
          <a href="/?city={{ proj.city }}&q={{ display_name }}" class="inline-block px-5 py-3 rounded-2xl bg-[#0F172A] text-amber-400 text-xs font-black">
            Open Full CLP Schedule, Rental Yield & PDF Report →
          </a>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, proj=proj, display_name=display_name, slug=project_slug)


@app.route("/rera/<rera_slug>")
def rera_seo_page(rera_slug):
    proj = next((p for p in SEO_PROJECTS if slugify(p["rera"]) == rera_slug), SEO_PROJECTS[0])
    return redirect(f"https://thewaypropindia.com/project/{proj['slug']}", code=301)


@app.route("/compare/<comp_slug>")
def compare_seo_page(comp_slug):
    comp = next((c for c in SEO_COMPARISONS if c["slug"] == comp_slug), SEO_COMPARISONS[0])
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ comp.title }} | The Way Prop India</title>
      <meta name="description" content="Side-by-side comparison of {{ comp.a_name }} ({{ comp.a_rate }}) vs {{ comp.b_name }} ({{ comp.b_rate }}) in {{ comp.city }}." />
      <link rel="canonical" href="https://thewaypropindia.com/compare/{{ comp.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/?city={{ comp.city }}" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Explore {{ comp.city }} Projects →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 space-y-2">
          <span class="text-xs font-black text-amber-400 uppercase">{{ comp.city }} Head-to-Head Analysis</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ comp.title }}</h1>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div class="bg-white rounded-3xl border border-slate-200 p-5 space-y-2">
            <div class="text-xs font-black text-amber-700 uppercase">Option A</div>
            <h2 class="text-lg font-black text-slate-900">{{ comp.a_name }}</h2>
            <div class="text-sm font-black text-emerald-700">{{ comp.a_rate }}</div>
            <p class="text-xs text-slate-600 leading-relaxed">{{ comp.a_pros }}</p>
          </div>
          <div class="bg-white rounded-3xl border border-slate-200 p-5 space-y-2">
            <div class="text-xs font-black text-amber-700 uppercase">Option B</div>
            <h2 class="text-lg font-black text-slate-900">{{ comp.b_name }}</h2>
            <div class="text-sm font-black text-emerald-700">{{ comp.b_rate }}</div>
            <p class="text-xs text-slate-600 leading-relaxed">{{ comp.b_pros }}</p>
          </div>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, comp=comp)


@app.route("/advertise", methods=["GET", "POST"])
def advertise_page():
    """Dedicated Builder & Channel Partner Featured Spotlight Partnership Portal."""
    submitted = False
    if request.method == "POST":
        company = (request.form.get("company") or "").strip()
        contact_name = (request.form.get("contact_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        city = (request.form.get("city") or "Hyderabad").strip()
        package = (request.form.get("package") or "Hero Carousel Spotlight").strip()
        if phone:
            try:
                with get_db() as db:
                    db.execute(
                        """
                        INSERT INTO enquiries
                        (project_name, builder, city, rera_id, buyer_name, buyer_phone, requirement, notes, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"B2B Ad Partnership: {company}",
                            company,
                            city,
                            "B2B-PARTNER",
                            contact_name or company,
                            phone,
                            package,
                            "Builder / Channel Partner Spotlight Enquiry",
                            datetime.now().strftime("%Y-%m-%d %H:%M"),
                        ),
                    )
            except Exception:
                pass
            submitted = True

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Advertise & Feature RERA Projects | The Way Prop India</title>
      <meta name="description" content="Partner with The Way Prop India to showcase your RERA-approved residential project in our Hero Carousel & High-Demand Spotlight across Hyderabad, Bengaluru, Pune & Delhi NCR." />
      <link rel="canonical" href="https://thewaypropindia.com/advertise" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white border-b border-slate-800 px-4 py-3.5">
        <div class="max-w-5xl mx-auto flex items-center justify-between gap-2">
          <a href="/" class="flex items-center gap-2">
            <span class="w-8 h-8 rounded-xl bg-amber-400 text-slate-950 font-black text-xs flex items-center justify-center">TW</span>
            <span class="font-black text-sm sm:text-base">The Way Prop <span class="text-amber-400">India</span></span>
          </a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">← Back to Portal</a>
        </div>
      </header>

      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-3 border border-slate-800">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">For RERA Builders & Channel Partners</span>
          <h1 class="text-2xl sm:text-3xl font-black">Showcase Your Project to High-Intent RERA Homebuyers</h1>
          <p class="text-xs sm:text-sm text-slate-300">Feature your RERA-approved project in our homepage Hero Image Carousel, High-Demand Corridor Strip, and VIP Site Visit Pass funnel.</p>
        </div>

        {% if submitted %}
        <div class="p-4 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-950 text-sm font-bold">
          ✓ Thank you! Our Builder Partnerships Desk has received your request and will reach out on WhatsApp within 2 hours.
        </div>
        {% endif %}

        <div class="bg-white rounded-3xl border border-slate-200 p-6 shadow-xs">
          <h2 class="text-lg font-black text-slate-900 mb-4">Request Media Kit & Featured Spotlight Slot</h2>
          <form method="POST" class="space-y-3 text-xs sm:text-sm">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label class="block font-extrabold text-slate-700 mb-1">Builder / Company Name *</label>
                <input name="company" required placeholder="e.g., My Home / Prestige / RERA Partner" class="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 font-semibold" />
              </div>
              <div>
                <label class="block font-extrabold text-slate-700 mb-1">Your Name & Designation *</label>
                <input name="contact_name" required placeholder="e.g., Sales Head / Partner" class="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 font-semibold" />
              </div>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label class="block font-extrabold text-slate-700 mb-1">Phone / WhatsApp *</label>
                <input name="phone" required type="tel" placeholder="+91 98XXXXXXXX" class="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 font-semibold" />
              </div>
              <div>
                <label class="block font-extrabold text-slate-700 mb-1">Primary City</label>
                <select name="city" class="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 font-bold">
                  <option>Hyderabad</option>
                  <option>Bengaluru</option>
                  <option>Mumbai</option>
                  <option>Chennai</option>
                  <option>Delhi NCR</option>
                  <option>Pune</option>
                </select>
              </div>
              <div>
                <label class="block font-extrabold text-slate-700 mb-1">Spotlight Package</label>
                <select name="package" class="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 font-bold">
                  <option>Hero Carousel Banner Spotlight</option>
                  <option>High-Demand Corridor Featured Card</option>
                  <option>VIP Site Visit Pass Lead Campaign</option>
                </select>
              </div>
            </div>
            <button type="submit" class="w-full py-3.5 rounded-2xl bg-[#0F172A] hover:bg-slate-800 text-amber-400 font-black text-sm transition">
              Submit Partnership Request →
            </button>
          </form>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, submitted=submitted)


# =============================================================================
# REST API ENDPOINTS (LEADS, LIVE LISTINGS, MEMBERS)
# =============================================================================
@app.route("/api/enquiry", methods=["POST"])
def api_enquiry():
    data = request.get_json(silent=True) or {}
    try:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO enquiries
                (project_name, builder, city, rera_id, buyer_name, buyer_phone, requirement, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    (data.get("project_name") or "").strip(),
                    (data.get("builder") or "").strip(),
                    (data.get("city") or "Hyderabad").strip(),
                    (data.get("rera_id") or "").strip(),
                    (data.get("buyer_name") or "").strip(),
                    (data.get("buyer_phone") or "").strip(),
                    (data.get("requirement") or "").strip(),
                    (data.get("notes") or "").strip(),
                    datetime.now().strftime("%Y-%m-%d %H:%M"),
                ),
            )
        return jsonify({"ok": True})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/post-property", methods=["POST"])
def api_post_property():
    data = request.get_json(silent=True) or {}
    role = (data.get("role") or "Property Owner").strip()
    city = (data.get("city") or "Hyderabad").strip()
    prop_type = (data.get("prop_type") or "Apartment").strip()
    config_area = (data.get("config_area") or "3 BHK • 1,650 sq.ft").strip()
    title = (data.get("title") or "").strip()
    price = (data.get("price") or "").strip()
    rera = (data.get("rera") or "Owner / Direct").strip()
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()

    try:
        with get_db() as db:
            cur = db.execute(
                """
                INSERT INTO live_listings
                (role, city, prop_type, config_area, title, price, rera, owner_name, owner_phone, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    role,
                    city,
                    prop_type,
                    config_area,
                    title,
                    price,
                    rera,
                    name,
                    phone,
                    datetime.now().strftime("%Y-%m-%d %H:%M"),
                ),
            )
            row_id = cur.lastrowid or 10001
        num_match = re.sub(r"[^0-9.]", "", price)
        numeric_lakhs = float(num_match) if num_match else 85.0
        if "cr" in price.lower() and numeric_lakhs < 50:
            numeric_lakhs *= 100
        parts = config_area.split("•")
        listing = {
            "id": 10000 + row_id,
            "name": title,
            "builder": f"{name} ({role})",
            "city": city,
            "locality": city,
            "zone": "Direct Live",
            "rera": rera or "Owner / Direct",
            "type": prop_type,
            "config": (parts[0] if parts else "3 BHK").strip(),
            "area": (parts[1] if len(parts) > 1 else "1,550 sq.ft").strip(),
            "priceMin": numeric_lakhs,
            "priceMax": numeric_lakhs,
            "rateSqft": 7500,
            "possession": "Immediate / Direct",
            "status": "Ready to Move",
            "amenities": f"Direct Contact: {name}, Zero Brokerage, Verified Live Listing",
        }
        return jsonify({"ok": True, "listing": listing})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/live-listings")
def api_live_listings():
    try:
        with get_db() as db:
            rows = db.execute("SELECT * FROM live_listings ORDER BY id DESC LIMIT 30").fetchall()
        out = []
        for r in rows:
            price_str = r["price"] or "₹95 L"
            num_match = re.sub(r"[^0-9.]", "", price_str)
            numeric_lakhs = float(num_match) if num_match else 95.0
            if "cr" in price_str.lower() and numeric_lakhs < 50:
                numeric_lakhs *= 100
            parts = (r["config_area"] or "3 BHK • 1,600 sq.ft").split("•")
            out.append(
                {
                    "id": 10000 + r["id"],
                    "name": r["title"],
                    "builder": f"{r['owner_name']} ({r['role']})",
                    "city": r["city"],
                    "locality": r["city"],
                    "zone": "Direct Live",
                    "rera": r["rera"] or "Owner / Direct",
                    "type": r["prop_type"] or "Apartment",
                    "config": parts[0].strip(),
                    "area": parts[1].strip() if len(parts) > 1 else "1,600 sq.ft",
                    "priceMin": numeric_lakhs,
                    "priceMax": numeric_lakhs,
                    "rateSqft": 7500,
                    "possession": "Immediate / Direct",
                    "status": "Ready to Move",
                    "amenities": f"Direct Contact: {r['owner_name']}, Zero Brokerage",
                }
            )
        return jsonify({"listings": out})
    except Exception:
        return jsonify({"listings": []})


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    try:
        with get_db() as db:
            db.execute(
                "INSERT INTO members (name, phone, email, created_at) VALUES (?, ?, ?, ?)",
                (
                    (data.get("Member_Name") or "").strip(),
                    (data.get("Member_Phone") or "").strip(),
                    (data.get("Member_Email") or "").strip(),
                    datetime.now().strftime("%Y-%m-%d %H:%M"),
                ),
            )
        return jsonify({"ok": True})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/hot-deals")
def api_hot_deals():
    try:
        with get_db() as db:
            row = db.execute("SELECT * FROM hot_deals ORDER BY id DESC LIMIT 1").fetchone()
        if row:
            return jsonify({"deal": {"id": row["id"], "title": row["title"], "city": row["city"], "query": row["query"]}})
    except Exception:
        pass
    return jsonify({"deal": None})


# =============================================================================
# ADMIN CRM DASHBOARD & CSV EXPORT
# =============================================================================
@app.route("/admin", methods=["GET", "POST"])
@requires_auth
def admin_dashboard():
    if request.method == "POST":
        action = (request.form.get("action") or "").strip()
        with get_db() as db:
            if action == "add_deal":
                title = (request.form.get("deal_title") or "").strip()
                city = (request.form.get("deal_city") or "Hyderabad").strip()
                query = (request.form.get("deal_query") or "").strip()
                if title:
                    db.execute(
                        "INSERT INTO hot_deals (title, city, query, created_at) VALUES (?, ?, ?, ?)",
                        (title, city, query, datetime.now().strftime("%Y-%m-%d %H:%M")),
                    )
            elif action == "clear_deals":
                db.execute("DELETE FROM hot_deals")
        return redirect("/admin")

    with get_db() as db:
        enquiries = db.execute("SELECT * FROM enquiries ORDER BY id DESC").fetchall()
        listings = db.execute("SELECT * FROM live_listings ORDER BY id DESC").fetchall()
        members = db.execute("SELECT * FROM members ORDER BY id DESC").fetchall()
        active_deal = db.execute("SELECT * FROM hot_deals ORDER BY id DESC LIMIT 1").fetchone()

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <meta name="robots" content="noindex, nofollow" />
      <title>Admin CRM | The Way Prop India</title>
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-slate-100 text-slate-900 font-sans p-4 sm:p-6">
      <div class="max-w-6xl mx-auto space-y-6">
        <div class="bg-[#0F172A] text-white rounded-2xl p-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-lg font-black">The Way Prop India — Live CRM Dashboard</h1>
            <p class="text-xs text-slate-300">Buyer Enquiries, VIP Site Visits, Loan Leads & Owner Listings</p>
          </div>
          <div class="flex items-center gap-2">
            <a href="/admin/export.csv" class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-black">Download CSV Leads ↓</a>
            <a href="/" class="px-4 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">View Site →</a>
          </div>
        </div>

        <!-- LIVE HOT BUILDER DEAL BANNER MANAGER -->
        <div class="bg-white rounded-2xl border border-slate-200 p-4 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="text-sm font-black">Publish Live "Hot Builder Offer" Banner on Homepage</h2>
            {% if active_deal %}
            <form method="POST">
              <input type="hidden" name="action" value="clear_deals" />
              <button type="submit" class="px-3 py-1 rounded-lg bg-rose-100 text-rose-800 text-xs font-black">Remove Active Banner</button>
            </form>
            {% endif %}
          </div>
          {% if active_deal %}
          <div class="p-2.5 rounded-xl bg-amber-50 border border-amber-300 text-xs font-bold text-amber-950">
            Live Now: {{ active_deal.title }} ({{ active_deal.city }})
          </div>
          {% endif %}
          <form method="POST" class="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
            <input type="hidden" name="action" value="add_deal" />
            <input name="deal_title" required placeholder="Offer text (e.g. No Pre-EMI Till Possession on Tellapur 3 BHK)" class="sm:col-span-2 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 font-semibold" />
            <select name="deal_city" class="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 font-bold">
              <option>Hyderabad</option>
              <option>Bengaluru</option>
              <option>Mumbai</option>
              <option>Chennai</option>
              <option>Delhi NCR</option>
              <option>Pune</option>
            </select>
            <button type="submit" class="py-2 px-4 rounded-xl bg-[#0F172A] text-amber-400 font-black">Publish Banner Live →</button>
          </form>
        </div>

        <div class="bg-white rounded-2xl border border-slate-200 p-4 overflow-x-auto">
          <h2 class="text-sm font-black mb-3">Buyer Enquiries & VIP Visits ({{ enquiries|length }})</h2>
          <table class="w-full text-left border-collapse text-xs">
            <thead>
              <tr class="border-b border-slate-200 text-slate-500">
                <th class="py-2 px-2">Date</th>
                <th class="py-2 px-2">Buyer</th>
                <th class="py-2 px-2">Phone</th>
                <th class="py-2 px-2">Project / Lead Type</th>
                <th class="py-2 px-2">City</th>
                <th class="py-2 px-2">Requirement</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              {% for e in enquiries %}
              <tr>
                <td class="py-2 px-2 whitespace-nowrap">{{ e.created_at }}</td>
                <td class="py-2 px-2 font-bold">{{ e.buyer_name }}</td>
                <td class="py-2 px-2 font-black text-emerald-700">{{ e.buyer_phone }}</td>
                <td class="py-2 px-2 font-bold">{{ e.project_name }}</td>
                <td class="py-2 px-2">{{ e.city }}</td>
                <td class="py-2 px-2">{{ e.requirement }}</td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>

        <div class="bg-white rounded-2xl border border-slate-200 p-4 overflow-x-auto">
          <h2 class="text-sm font-black mb-3">Free Posted Properties ({{ listings|length }})</h2>
          <table class="w-full text-left border-collapse text-xs">
            <thead>
              <tr class="border-b border-slate-200 text-slate-500">
                <th class="py-2 px-2">Date</th>
                <th class="py-2 px-2">Owner</th>
                <th class="py-2 px-2">Phone</th>
                <th class="py-2 px-2">Title</th>
                <th class="py-2 px-2">City</th>
                <th class="py-2 px-2">Price</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              {% for l in listings %}
              <tr>
                <td class="py-2 px-2 whitespace-nowrap">{{ l.created_at }}</td>
                <td class="py-2 px-2 font-bold">{{ l.owner_name }} ({{ l.role }})</td>
                <td class="py-2 px-2 font-black text-emerald-700">{{ l.owner_phone }}</td>
                <td class="py-2 px-2 font-bold">{{ l.title }}</td>
                <td class="py-2 px-2">{{ l.city }}</td>
                <td class="py-2 px-2 font-bold">{{ l.price }}</td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
    </body>
    </html>
    """
    resp = Response(render_template_string(html, enquiries=enquiries, listings=listings, members=members, active_deal=active_deal))
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


@app.route("/admin/export.csv")
@requires_auth
def export_leads_csv():
    with get_db() as db:
        enquiries = db.execute("SELECT * FROM enquiries ORDER BY id DESC").fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Date", "Buyer Name", "Phone", "Project", "Builder", "City", "RERA ID", "Requirement", "Notes"])
    for e in enquiries:
        writer.writerow([
            e["id"],
            e["created_at"],
            e["buyer_name"],
            e["buyer_phone"],
            e["project_name"],
            e["builder"],
            e["city"],
            e["rera_id"],
            e["requirement"],
            e["notes"],
        ])

    resp = Response(output.getvalue(), mimetype="text/csv")
    resp.headers["Content-Disposition"] = f"attachment; filename=thewaypropindia-leads-{date.today().isoformat()}.csv"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)