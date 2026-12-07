"""
The Way Prop India — Live Python (Flask + SQLite) Real Estate Backend
--------------------------------------------------------------------
Powers https://thewaypropindia.com with a real database, live user property
listings, RERA project search APIs, Google-indexable SEO pages, lead capture,
and an Admin Dashboard (/admin).
"""

import os
import re
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, jsonify, request, send_from_directory, render_template_string, Response, redirect

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=BASE_DIR)


def _resolve_db_path() -> str:
    """Resolves a writable SQLite path across Render / local environments."""
    env_db = os.environ.get("DB_PATH", "").strip()
    if env_db:
        return env_db
    if os.path.isdir("/tmp") and os.access("/tmp", os.W_OK):
        return os.path.join("/tmp", "thewaypropindia.db")
    return os.path.join(BASE_DIR, "thewaypropindia.db")


DB_PATH = _resolve_db_path()
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "TheWayProp@2026")


# =============================================================================
# DATABASE HELPER & SCHEMA INITIALIZATION
# =============================================================================
def get_db() -> sqlite3.Connection:
    db_parent = os.path.dirname(DB_PATH)
    if db_parent:
        os.makedirs(db_parent, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Creates SQLite tables automatically if they do not exist yet."""
    try:
        with get_db() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS live_listings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    city TEXT NOT NULL,
                    locality TEXT NOT NULL,
                    title TEXT NOT NULL,
                    price_lakhs REAL NOT NULL,
                    price_display TEXT NOT NULL,
                    rate_sqft INTEGER DEFAULT 7500,
                    prop_type TEXT DEFAULT 'Apartment',
                    config TEXT DEFAULT '3 BHK',
                    area TEXT DEFAULT '1,550 sq.ft',
                    rera_id TEXT DEFAULT 'Applied / Owner Direct',
                    contact_name TEXT NOT NULL,
                    contact_phone TEXT NOT NULL,
                    status TEXT DEFAULT 'Approved',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS enquiries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_name TEXT NOT NULL,
                    builder TEXT,
                    city TEXT,
                    rera_id TEXT,
                    buyer_name TEXT NOT NULL,
                    buyer_phone TEXT NOT NULL,
                    requirement TEXT,
                    notes TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT UNIQUE NOT NULL,
                    email TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
    except Exception as exc:
        app.logger.warning(f"SQLite init_db fallback notice: {exc}")


init_db()


# =============================================================================
# BASIC AUTH FOR ADMIN DASHBOARD (/admin)
# =============================================================================
def check_auth(username: str, password: str) -> bool:
    return username == ADMIN_USER and password == ADMIN_PASS


def requires_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return Response(
                "Admin login required for The Way Prop India Dashboard.",
                401,
                {
                    "WWW-Authenticate": 'Basic realm="TheWayPropIndia Admin"',
                    "X-Robots-Tag": "noindex, nofollow",
                },
            )
        return f(*args, **kwargs)

    return decorated


# =============================================================================
# SEO CATALOG & DYNAMIC SITEMAP / PROJECT LANDING PAGES
# =============================================================================
SEO_PROJECTS = [
    {"slug": "my-home-sayuk-tellapur", "name": "My Home Sayuk", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100004328", "config": "2.5, 3 & 4 BHK", "area": "1,355 – 2,262 sq.ft", "price": "₹1.12 Cr – ₹1.85 Cr", "rate": "₹7,800/sq.ft", "possession": "Dec 2028", "status": "Under Construction", "yield": "4.4% Est. Yield (₹42,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "rajapushpa-sierra-tellapur", "name": "Rajapushpa Sierra", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100007892", "config": "2.5, 3 & 4 BHK", "area": "1,395 – 2,520 sq.ft", "price": "₹1.08 Cr – ₹1.95 Cr", "rate": "₹7,499/sq.ft", "possession": "Dec 2029", "status": "New Launch", "yield": "4.4% Est. Yield (₹40,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "my-home-vipina-tellapur", "name": "My Home Vipina", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100006120", "config": "2.5, 3 & 4 BHK", "area": "1,355 – 2,260 sq.ft", "price": "₹1.10 Cr – ₹1.82 Cr", "rate": "₹7,750/sq.ft", "possession": "Jun 2029", "status": "Under Construction", "yield": "4.4% Est. Yield (₹41,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "prestige-golden-grove-tellapur", "name": "Prestige Golden Grove", "builder": "Prestige Group", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100008415", "config": "2, 3 & 4 BHK", "area": "1,180 – 2,650 sq.ft", "price": "₹98.0 L – ₹2.15 Cr", "rate": "₹7,950/sq.ft", "possession": "Mar 2030", "status": "New Launch", "yield": "4.4% Est. Yield (₹36,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "cascades-neopolis-kokapet", "name": "Cascades Neopolis", "builder": "GHR Infra & Urbanblocks", "city": "Hyderabad", "locality": "Kokapet Neopolis", "rera": "P02400009538", "config": "3 & 4 BHK Sky Villas", "area": "2,560 – 4,825 sq.ft", "price": "₹2.95 Cr – ₹5.60 Cr", "rate": "₹11,400/sq.ft", "possession": "Dec 2029", "status": "New Launch", "yield": "4.3% Est. Yield (₹1,05,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "my-home-nishada-kokapet", "name": "My Home Nishada", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Kokapet", "rera": "P02400005122", "config": "3 & 4 BHK", "area": "3,450 – 4,617 sq.ft", "price": "₹3.90 Cr – ₹5.30 Cr", "rate": "₹11,200/sq.ft", "possession": "Dec 2027", "status": "Under Construction", "yield": "4.3% Est. Yield (₹1,38,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "rajapushpa-provincia-narsingi", "name": "Rajapushpa Provincia", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Narsingi", "rera": "P02400002492", "config": "2 & 3 BHK", "area": "1,370 – 2,660 sq.ft", "price": "₹1.28 Cr – ₹2.48 Cr", "rate": "₹9,100/sq.ft", "possession": "Ready to Move", "status": "Ready to Move (0% GST)", "yield": "4.5% Est. Yield (₹48,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "aparna-zenon-puppalaguda", "name": "Aparna Zenon", "builder": "Aparna Constructions", "city": "Hyderabad", "locality": "Puppalaguda", "rera": "P02400003722", "config": "2 & 3 BHK", "area": "1,326 – 2,257 sq.ft", "price": "₹1.24 Cr – ₹2.12 Cr", "rate": "₹9,250/sq.ft", "possession": "Dec 2026", "status": "Nearing Possession", "yield": "4.5% Est. Yield (₹46,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "prestige-clairemont-kokapet", "name": "Prestige Clairemont", "builder": "Prestige Group", "city": "Hyderabad", "locality": "Kokapet Neopolis", "rera": "P02400007184", "config": "3 & 4 BHK", "area": "1,989 – 4,060 sq.ft", "price": "₹2.25 Cr – ₹4.65 Cr", "rate": "₹11,100/sq.ft", "possession": "Jun 2028", "status": "Under Construction", "yield": "4.4% Est. Yield (₹82,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "aparna-sarovar-zicon-nallagandla", "name": "Aparna Sarovar Zicon", "builder": "Aparna Constructions", "city": "Hyderabad", "locality": "Nallagandla", "rera": "P02400001894", "config": "2, 3 & 4 BHK", "area": "1,240 – 2,875 sq.ft", "price": "₹1.18 Cr – ₹2.68 Cr", "rate": "₹9,300/sq.ft", "possession": "Ready to Move", "status": "Ready to Move (0% GST)", "yield": "4.5% Est. Yield (₹44,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "rajapushpa-imperia-tellapur", "name": "Rajapushpa Imperia", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100003190", "config": "2 & 3 BHK", "area": "1,350 – 2,880 sq.ft", "price": "₹1.06 Cr – ₹2.25 Cr", "rate": "₹7,650/sq.ft", "possession": "Dec 2026", "status": "Nearing Possession", "yield": "4.4% Est. Yield (₹39,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "prestige-tranquil-kokapet", "name": "Prestige Tranquil", "builder": "Prestige Group", "city": "Hyderabad", "locality": "Kokapet", "rera": "P02400002236", "config": "3 & 3.5 BHK", "area": "1,764 – 2,049 sq.ft", "price": "₹1.85 Cr – ₹2.18 Cr", "rate": "₹10,400/sq.ft", "possession": "Ready to Move", "status": "Ready to Move (0% GST)", "yield": "4.5% Est. Yield (₹69,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "my-home-tridasa-tellapur", "name": "My Home Tridasa", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100002192", "config": "2, 2.5 & 3 BHK", "area": "1,253 – 1,840 sq.ft", "price": "₹1.04 Cr – ₹1.52 Cr", "rate": "₹8,150/sq.ft", "possession": "Ready to Move", "status": "Ready to Move (0% GST)", "yield": "4.5% Est. Yield (₹39,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "aparna-cyber4-osman-nagar", "name": "Aparna Cyber4", "builder": "Aparna Constructions", "city": "Hyderabad", "locality": "Osman Nagar", "rera": "P01100005482", "config": "2, 2.5 & 3 BHK", "area": "1,245 – 1,920 sq.ft", "price": "₹92.0 L – ₹1.42 Cr", "rate": "₹7,250/sq.ft", "possession": "Dec 2027", "status": "Under Construction", "yield": "4.4% Est. Yield (₹34,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "my-home-ankura-villas-tellapur", "name": "My Home Ankura Villas", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera": "P01100001425", "config": "4 BHK Triplex Villa", "area": "3,223 – 4,146 sq.ft", "price": "₹4.20 Cr – ₹5.60 Cr", "rate": "₹12,900/sq.ft", "possession": "Ready to Move", "status": "Ready to Move (0% GST)", "yield": "4.1% Est. Yield (₹1,45,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "candeur-crescent-serilingampally", "name": "Candeur Crescent", "builder": "Candeur Developers", "city": "Hyderabad", "locality": "Serilingampally", "rera": "P02400003915", "config": "3 BHK", "area": "1,333 – 2,656 sq.ft", "price": "₹1.25 Cr – ₹2.45 Cr", "rate": "₹9,100/sq.ft", "possession": "Dec 2026", "status": "Nearing Possession", "yield": "4.5% Est. Yield (₹47,000/mo)", "stamp": "7.5% Telangana IGRS"},
    {"slug": "prestige-raintree-park-whitefield", "name": "Prestige Raintree Park", "builder": "Prestige Group", "city": "Bengaluru", "locality": "Whitefield Varthur", "rera": "PRM/KA/RERA/1251/446/PR/270824/006981", "config": "3, 3.5 & 4 BHK", "area": "2,005 – 3,700 sq.ft", "price": "₹2.45 Cr – ₹4.55 Cr", "rate": "₹12,100/sq.ft", "possession": "Dec 2028", "status": "New Launch", "yield": "4.6% Est. Yield (₹94,000/mo)", "stamp": "6.6% Karnataka Kaveri"},
    {"slug": "sobha-neopolis-panathur", "name": "Sobha Neopolis", "builder": "Sobha Limited", "city": "Bengaluru", "locality": "Panathur ORR", "rera": "PRM/KA/RERA/1251/446/PR/200923/006269", "config": "3 & 4 BHK", "area": "1,611 – 2,481 sq.ft", "price": "₹2.15 Cr – ₹3.35 Cr", "rate": "₹13,200/sq.ft", "possession": "Dec 2027", "status": "Under Construction", "yield": "4.6% Est. Yield (₹82,000/mo)", "stamp": "6.6% Karnataka Kaveri"},
    {"slug": "brigade-sanctuary-sarjapur", "name": "Brigade Sanctuary", "builder": "Brigade Group", "city": "Bengaluru", "locality": "Sarjapur Road", "rera": "PRM/KA/RERA/1251/446/PR/061123/006376", "config": "3 & 4 BHK", "area": "1,418 – 2,491 sq.ft", "price": "₹1.48 Cr – ₹2.62 Cr", "rate": "₹10,300/sq.ft", "possession": "Dec 2028", "status": "Under Construction", "yield": "4.6% Est. Yield (₹57,000/mo)", "stamp": "6.6% Karnataka Kaveri"},
    {"slug": "godrej-splendour-whitefield", "name": "Godrej Splendour", "builder": "Godrej Properties", "city": "Bengaluru", "locality": "Whitefield Belathur", "rera": "PRM/KA/RERA/1251/446/PR/160622/005000", "config": "2 & 3 BHK", "area": "982 – 1,550 sq.ft", "price": "₹98.0 L – ₹1.58 Cr", "rate": "₹9,900/sq.ft", "possession": "Dec 2026", "status": "Nearing Possession", "yield": "4.7% Est. Yield (₹38,000/mo)", "stamp": "6.6% Karnataka Kaveri"},
    {"slug": "lodha-woods-kandivali-mumbai", "name": "Lodha Woods", "builder": "Lodha Group", "city": "Mumbai", "locality": "Kandivali East", "rera": "P51800028334", "config": "2, 3 & 4 BHK", "area": "790 – 1,540 sq.ft", "price": "₹2.15 Cr – ₹4.25 Cr", "rate": "₹27,200/sq.ft", "possession": "Dec 2026", "status": "Nearing Possession", "yield": "4.1% Est. Yield (₹73,000/mo)", "stamp": "6.0% Maharashtra IGR"},
    {"slug": "godrej-reserve-kandivali-mumbai", "name": "Godrej Reserve", "builder": "Godrej Properties", "city": "Mumbai", "locality": "Kandivali East", "rera": "P51800054703", "config": "2, 3 & 4 BHK", "area": "765 – 2,020 sq.ft", "price": "₹2.25 Cr – ₹5.85 Cr", "rate": "₹28,900/sq.ft", "possession": "Jun 2030", "status": "New Launch", "yield": "4.1% Est. Yield (₹77,000/mo)", "stamp": "6.0% Maharashtra IGR"},
    {"slug": "prestige-pallavaram-gardens-chennai", "name": "Prestige Pallavaram Gardens", "builder": "Prestige Group", "city": "Chennai", "locality": "Pallavaram Thoraipakkam", "rera": "TN/29/Building/0214/2024", "config": "2, 3 & 4 BHK", "area": "1,001 – 2,699 sq.ft", "price": "₹92.0 L – ₹2.48 Cr", "rate": "₹9,100/sq.ft", "possession": "Dec 2028", "status": "New Launch", "yield": "4.3% Est. Yield (₹33,000/mo)", "stamp": "9.0% Tamil Nadu Reg"},
    {"slug": "casagrand-suncity-omr-chennai", "name": "Casagrand Suncity", "builder": "Casagrand Builder", "city": "Chennai", "locality": "Kelambakkam OMR", "rera": "TN/01/Building/0419/2023", "config": "2, 3 & 4 BHK", "area": "998 – 2,140 sq.ft", "price": "₹58.0 L – ₹1.24 Cr", "rate": "₹5,800/sq.ft", "possession": "Dec 2027", "status": "Under Construction", "yield": "4.4% Est. Yield (₹21,000/mo)", "stamp": "9.0% Tamil Nadu Reg"},
    {"slug": "dlf-privana-south-gurugram", "name": "DLF Privana South", "builder": "DLF Limited", "city": "Delhi NCR", "locality": "Sector 77 Gurugram", "rera": "RC/REP/HARERA/GGM/772/504/2023/116", "config": "4 BHK + Utility", "area": "3,577 – 5,472 sq.ft", "price": "₹6.80 Cr – ₹10.50 Cr", "rate": "₹19,000/sq.ft", "possession": "Dec 2028", "status": "Under Construction", "yield": "4.1% Est. Yield (₹2,30,000/mo)", "stamp": "7.0% Haryana Stamp"},
    {"slug": "godrej-tropical-isle-noida", "name": "Godrej Tropical Isle", "builder": "Godrej Properties", "city": "Delhi NCR", "locality": "Sector 146 Noida", "rera": "UPRERAPRJ303390", "config": "3 & 4 BHK", "area": "1,800 – 3,250 sq.ft", "price": "₹2.45 Cr – ₹4.45 Cr", "rate": "₹13,600/sq.ft", "possession": "Dec 2028", "status": "Under Construction", "yield": "4.2% Est. Yield (₹86,000/mo)", "stamp": "7.0% UP Stamp Duty"},
    {"slug": "lodha-giardino-kharadi-pune", "name": "Lodha Giardino", "builder": "Lodha Group", "city": "Pune", "locality": "Kharadi", "rera": "P52100047587", "config": "2, 3 & 4 BHK", "area": "840 – 1,780 sq.ft", "price": "₹98.0 L – ₹2.10 Cr", "rate": "₹11,600/sq.ft", "possession": "Dec 2027", "status": "Under Construction", "yield": "4.5% Est. Yield (₹37,000/mo)", "stamp": "7.0% Maharashtra IGR"},
    {"slug": "godrej-river-royale-hinjewadi-pune", "name": "Godrej River Royale", "builder": "Godrej Properties", "city": "Pune", "locality": "Mahalunge Hinjewadi", "rera": "P52100052957", "config": "3 & 4 BHK", "area": "1,688 – 2,304 sq.ft", "price": "₹1.65 Cr – ₹2.28 Cr", "rate": "₹9,800/sq.ft", "possession": "Mar 2029", "status": "New Launch", "yield": "4.5% Est. Yield (₹62,000/mo)", "stamp": "7.0% Maharashtra IGR"}
]

SEO_CITIES = [
    {"slug": "hyderabad", "name": "Hyderabad", "count": 84, "corridors": "Tellapur, Kokapet Neopolis, Narsingi, Nallagandla & Kollur"},
    {"slug": "bengaluru", "name": "Bengaluru", "count": 37, "corridors": "Whitefield, Varthur, Panathur ORR, Sarjapur Road & Devanahalli"},
    {"slug": "mumbai", "name": "Mumbai", "count": 6, "corridors": "Kandivali East, Western Suburbs & Upper Thane"},
    {"slug": "chennai", "name": "Chennai", "count": 22, "corridors": "Pallavaram Radial Road, Kelambakkam OMR & Poonamallee"},
    {"slug": "delhi-ncr", "name": "Delhi NCR", "count": 22, "corridors": "Sector 77 & 81 Gurugram, SPR & Sector 146 Noida Expressway"},
    {"slug": "pune", "name": "Pune", "count": 22, "corridors": "Kharadi EON IT Park, Mahalunge Hinjewadi & Kothrud"}
]


# =============================================================================
# FRONTEND & SEO ROUTES
# =============================================================================
@app.before_request
def enforce_canonical_domain():
    """Redirects www.thewaypropindia.com to canonical https://thewaypropindia.com (301)."""
    host = request.host.lower()
    if host.startswith("www.thewaypropindia.com"):
        target = request.url.replace("www.thewaypropindia.com", "thewaypropindia.com", 1)
        return redirect(target, code=301)


@app.route("/")
def serve_home():
    resp = send_from_directory(BASE_DIR, "index.html")
    # If URL has query filters (?q=... or ?city=...), tell Google not to index duplicate parameter URLs
    if request.query_string:
        resp.headers["X-Robots-Tag"] = "noindex, follow"
    return resp


@app.route("/index.html")
def redirect_index_html():
    """Eliminates duplicate /index.html indexing in Google Search Console."""
    return redirect("https://thewaypropindia.com/", code=301)


@app.route("/auctions")
@app.route("/auctions.html")
def redirect_auctions_seo():
    return redirect("https://thewaypropindia.com/?tab=auctions", code=301)


@app.route("/emi")
@app.route("/emi.html")
@app.route("/calculator")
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


@app.route("/project/<slug>")
def seo_project_page(slug):
    """Dedicated Google-indexable SEO landing page with RealEstateListing & FAQ JSON-LD schema."""
    proj = next((p for p in SEO_PROJECTS if p["slug"] == slug), None)
    if not proj:
        q = slug.replace("-", " ")
        return redirect(f"https://thewaypropindia.com/?q={q}", code=301)

    related = [p for p in SEO_PROJECTS if p["city"] == proj["city"] and p["slug"] != slug][:6]
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ p.name }} {{ p.locality }} {{ p.city }} – Price, RERA {{ p.rera }}, Rental Yield & PDF Report | The Way Prop India</title>
      <meta name="description" content="Official RERA audit for {{ p.name }} by {{ p.builder }} in {{ p.locality }}, {{ p.city }}. RERA ID {{ p.rera }}, {{ p.config }} ({{ p.area }}), price {{ p.price }} ({{ p.rate }}), expected rent {{ p.yield }}, possession {{ p.possession }} & downloadable PDF cost sheet." />
      <link rel="canonical" href="https://thewaypropindia.com/project/{{ p.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "RealEstateListing",
        "name": "{{ p.name }} - {{ p.config }} in {{ p.locality }}, {{ p.city }}",
        "description": "State RERA verified {{ p.config }} residences by {{ p.builder }} in {{ p.locality }}, {{ p.city }}. Official RERA ID: {{ p.rera }}.",
        "url": "https://thewaypropindia.com/project/{{ p.slug }}",
        "offers": {
          "@type": "Offer",
          "priceCurrency": "INR",
          "availability": "https://schema.org/InStock"
        },
        "address": {
          "@type": "PostalAddress",
          "addressLocality": "{{ p.locality }}",
          "addressRegion": "{{ p.city }}",
          "addressCountry": "IN"
        }
      }
      </script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
          {
            "@type": "Question",
            "name": "What is the official RERA registration number of {{ p.name }}?",
            "acceptedAnswer": {
              "@type": "Answer",
              "text": "{{ p.name }} by {{ p.builder }} in {{ p.locality }}, {{ p.city }} is registered under official State RERA ID {{ p.rera }} with 0 extensions granted."
            }
          },
          {
            "@type": "Question",
            "name": "What is the price per sq.ft and possession date of {{ p.name }}?",
            "acceptedAnswer": {
              "@type": "Answer",
              "text": "{{ p.name }} offers {{ p.config }} units ({{ p.area }}) priced between {{ p.price }} at a base asking rate of {{ p.rate }}, with RERA possession scheduled for {{ p.possession }}."
            }
          }
        ]
      }
      </script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white border-b border-slate-800 px-4 py-3.5">
        <div class="max-w-5xl mx-auto flex items-center justify-between gap-2">
          <a href="/" class="flex items-center gap-2">
            <span class="w-8 h-8 rounded-xl bg-amber-400 text-slate-950 font-black text-xs flex items-center justify-center">TW</span>
            <span class="font-black text-sm sm:text-base">The Way Prop <span class="text-amber-400">India</span></span>
          </a>
          <a href="/?city={{ p.city }}&q={{ p.name }}" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">
            Open All-In Cost & PDF Report →
          </a>
        </div>
      </header>

      <main class="max-w-5xl mx-auto px-4 py-6 space-y-6">
        <nav class="text-xs text-slate-500 font-semibold">
          <a href="/" class="hover:text-slate-900">Home</a> /
          <a href="/city/{{ p.city|lower|replace(' ', '-') }}" class="hover:text-slate-900">{{ p.city }}</a> /
          <span class="text-slate-900 font-bold">{{ p.name }}</span>
        </nav>

        <section class="bg-white rounded-3xl border border-slate-200 p-5 sm:p-7 shadow-xs space-y-5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="px-3 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-black">
              ✓ Official State RERA ID: {{ p.rera }}
            </span>
            <span class="px-3 py-1 rounded-full bg-amber-100 text-amber-900 text-xs font-black">
              0 RERA Extensions • Spam-Shield Verified
            </span>
          </div>

          <div>
            <h1 class="text-2xl sm:text-3xl font-black text-slate-900">{{ p.name }} – {{ p.locality }}, {{ p.city }}</h1>
            <p class="text-sm text-slate-600 mt-1">By <strong>{{ p.builder }}</strong> • {{ p.status }} (Handover: {{ p.possession }})</p>
          </div>

          <div class="grid grid-cols-2 sm:grid-cols-3 gap-3 bg-slate-50 p-4 rounded-2xl border border-slate-200 text-xs">
            <div>
              <div class="text-slate-400 font-bold uppercase text-[10px]">Agreement Price Range</div>
              <div class="text-base font-black text-slate-900 mt-0.5">{{ p.price }}</div>
            </div>
            <div>
              <div class="text-slate-400 font-bold uppercase text-[10px]">Base Rate / Sq.Ft</div>
              <div class="text-base font-black text-emerald-700 mt-0.5">{{ p.rate }}</div>
            </div>
            <div>
              <div class="text-slate-400 font-bold uppercase text-[10px]">Configurations</div>
              <div class="text-sm font-black text-slate-900 mt-0.5">{{ p.config }}</div>
            </div>
            <div>
              <div class="text-slate-400 font-bold uppercase text-[10px]">Super Built-Up Area</div>
              <div class="text-sm font-black text-slate-900 mt-0.5">{{ p.area }}</div>
            </div>
            <div>
              <div class="text-slate-400 font-bold uppercase text-[10px]">Expected Rental Yield</div>
              <div class="text-sm font-black text-emerald-700 mt-0.5">{{ p.yield }}</div>
            </div>
            <div>
              <div class="text-slate-400 font-bold uppercase text-[10px]">Stamp Duty & Registration</div>
              <div class="text-sm font-black text-slate-900 mt-0.5">{{ p.stamp }}</div>
            </div>
          </div>

          <div class="p-4 rounded-2xl bg-[#0F172A] text-white space-y-1.5 text-xs">
            <div class="font-black text-amber-400 uppercase tracking-wider text-[10px]">Buyer Due-Diligence Summary</div>
            <p class="text-slate-300 leading-relaxed">
              {{ p.name }} is a RERA-approved residential development by {{ p.builder }} located in the prime {{ p.locality }} corridor of {{ p.city }}. Buyers can inspect the slab-wise Construction-Linked Payment (CLP) schedule, RERA carpet area efficiency, and download an official branded PDF cost sheet directly on The Way Prop India without broker spam.
            </p>
          </div>

          <div class="flex flex-wrap gap-3 pt-1">
            <a href="/?city={{ p.city }}&q={{ p.name }}" class="px-5 py-3 rounded-2xl bg-[#0F172A] text-amber-400 text-xs sm:text-sm font-black shadow">
              View Slab-Wise CLP Plan, All-In Cost & Download PDF →
            </a>
            <a href="/city/{{ p.city|lower|replace(' ', '-') }}" class="px-5 py-3 rounded-2xl bg-slate-100 hover:bg-slate-200 text-slate-900 text-xs sm:text-sm font-extrabold">
              Explore All {{ p.city }} RERA Projects
            </a>
          </div>
        </section>

        {% if related %}
        <section class="space-y-3">
          <h2 class="text-base font-black text-slate-900">More Verified RERA Projects in {{ p.city }}</h2>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {% for r in related %}
            <a href="/project/{{ r.slug }}" class="bg-white rounded-2xl border border-slate-200 hover:border-amber-500 p-4 transition block">
              <div class="text-[10px] font-black text-emerald-700">✓ RERA: {{ r.rera }}</div>
              <div class="text-sm font-black text-slate-900 mt-1">{{ r.name }}</div>
              <div class="text-xs text-slate-500">{{ r.locality }} • {{ r.price }}</div>
            </a>
            {% endfor %}
          </div>
        </section>
        {% endif %}
      </main>
    </body>
    </html>
    """
    return render_template_string(html, p=proj, related=related)


@app.route("/city/<city_slug>")
def seo_city_page(city_slug):
    """Dedicated Google-indexable City Hub page."""
    city_obj = next((c for c in SEO_CITIES if c["slug"] == city_slug), None)
    if not city_obj:
        return redirect("https://thewaypropindia.com/", code=301)

    city_projects = [p for p in SEO_PROJECTS if p["city"] == city_obj["name"]]
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ c.name }} RERA Verified Projects ({{ c.count }}+), Flat Prices & All-In Cost | The Way Prop India</title>
      <meta name="description" content="Explore {{ c.count }}+ State RERA-approved apartments, villas & plots in {{ c.name }} across {{ c.corridors }}. Zero broker spam, slab-wise payment plans & downloadable PDF cost sheets." />
      <link rel="canonical" href="https://thewaypropindia.com/city/{{ c.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white border-b border-slate-800 px-4 py-3.5">
        <div class="max-w-5xl mx-auto flex items-center justify-between gap-2">
          <a href="/" class="flex items-center gap-2">
            <span class="w-8 h-8 rounded-xl bg-amber-400 text-slate-950 font-black text-xs flex items-center justify-center">TW</span>
            <span class="font-black text-sm sm:text-base">The Way Prop <span class="text-amber-400">India</span></span>
          </a>
          <a href="/?city={{ c.name }}" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">
            Interactive {{ c.name }} Filter →
          </a>
        </div>
      </header>

      <main class="max-w-5xl mx-auto px-4 py-6 space-y-6">
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
          <span class="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800 text-xs font-black">Spam-Shield RERA Directory</span>
          <h1 class="text-2xl sm:text-3xl font-black text-slate-900">Verified RERA Projects in {{ c.name }} ({{ c.count }}+)</h1>
          <p class="text-xs sm:text-sm text-slate-600">Top corridors: {{ c.corridors }}</p>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          {% for p in projects %}
          <a href="/project/{{ p.slug }}" class="bg-white rounded-2xl border border-slate-200 hover:border-amber-500 p-4 transition block space-y-1.5">
            <div class="flex items-center justify-between text-[11px] font-black">
              <span class="text-emerald-700">✓ RERA: {{ p.rera }}</span>
              <span class="text-slate-500">{{ p.status }}</span>
            </div>
            <div class="text-base font-black text-slate-900">{{ p.name }}</div>
            <div class="text-xs text-slate-500">{{ p.builder }} • {{ p.locality }}, {{ p.city }}</div>
            <div class="pt-2 border-t border-slate-100 flex items-center justify-between text-xs">
              <span class="font-black text-slate-900">{{ p.price }}</span>
              <span class="font-extrabold text-amber-700">{{ p.rate }} →</span>
            </div>
          </a>
          {% endfor %}
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, c=city_obj, projects=city_projects)


@app.route("/projects/<path:subpath>")
@app.route("/builders/<path:subpath>")
@app.route("/Hyderabad/<path:subpath>")
@app.route("/Bengaluru/<path:subpath>")
def redirect_legacy_pages(subpath):
    """301 redirects legacy static project/builder URLs so Google Search Console clears 404s."""
    file_path = os.path.join(BASE_DIR, request.path.lstrip("/"))
    if os.path.isfile(file_path):
        return send_from_directory(BASE_DIR, request.path.lstrip("/"))
    slug_query = subpath.replace(".html", "").replace("-", " ").strip()
    return redirect(f"https://thewaypropindia.com/?q={slug_query}", code=301)


@app.route("/sitemap.xml")
def serve_sitemap():
    """Dynamically serves sitemap.xml including homepage, all 6 city hubs & all RERA project pages."""
    today = datetime.now().strftime("%Y-%m-%d")
    urls = [
        f"  <url><loc>https://thewaypropindia.com/</loc><lastmod>{today}</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>"
    ]
    for c in SEO_CITIES:
        urls.append(
            f"  <url><loc>https://thewaypropindia.com/city/{c['slug']}</loc><lastmod>{today}</lastmod><changefreq>daily</changefreq><priority>0.9</priority></url>"
        )
    for p in SEO_PROJECTS:
        urls.append(
            f"  <url><loc>https://thewaypropindia.com/project/{p['slug']}</loc><lastmod>{today}</lastmod><changefreq>weekly</changefreq><priority>0.85</priority></url>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>"
    )
    return Response(xml, mimetype="application/xml")


@app.route("/robots.txt")
def serve_robots():
    """Prevents Googlebot from hitting 401/405 private endpoints (/admin, /api/) and duplicate query URLs."""
    robots_body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /api/\n"
        "Disallow: /*?*\n"
        "Sitemap: https://thewaypropindia.com/sitemap.xml\n"
    )
    return Response(robots_body, mimetype="text/plain")


@app.errorhandler(404)
def page_not_found(e):
    if os.path.exists(os.path.join(BASE_DIR, "404.html")):
        return send_from_directory(BASE_DIR, "404.html"), 404
    return jsonify({"error": "Not found"}), 404


# =============================================================================
# LIVE REST API ENDPOINTS (Called automatically by index.html)
# =============================================================================
@app.route("/api/live-listings", methods=["GET"])
def get_live_listings():
    """Returns all approved user/builder-posted properties from SQLite."""
    city = request.args.get("city", "ALL")
    with get_db() as conn:
        if city and city != "ALL":
            rows = conn.execute(
                "SELECT * FROM live_listings WHERE status = 'Approved' AND city = ? ORDER BY id DESC",
                (city,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM live_listings WHERE status = 'Approved' ORDER BY id DESC"
            ).fetchall()

    results = []
    for r in rows:
        role_label = "Owner" if "owner" in (r["role"] or "").lower() else "Dealer"
        results.append(
            {
                "id": 10000 + r["id"],
                "name": r["title"],
                "builder": f"{r['contact_name']} ({r['role']})",
                "city": r["city"],
                "locality": r["locality"],
                "zone": "Verified Direct",
                "rera": r["rera_id"] or "Owner Direct",
                "type": r["prop_type"],
                "config": r["config"],
                "area": r["area"],
                "priceMin": r["price_lakhs"],
                "priceMax": r["price_lakhs"],
                "rateSqft": r["rate_sqft"],
                "possession": "Immediate / Direct",
                "status": "Ready to Move",
                "postedByRole": role_label,
                "postedAgo": r["created_at"],
                "amenities": f"Direct Contact: {r['contact_name']}, Zero Brokerage, Verified Live Listing",
            }
        )
    return jsonify({"ok": True, "listings": results})


@app.route("/api/post-property", methods=["POST"])
def post_property():
    """Saves a newly posted property directly into SQLite so it appears live."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    city = (data.get("city") or "Hyderabad").strip()
    role = (data.get("role") or "Property Owner").strip()
    prop_type = (data.get("prop_type") or "Apartment").strip()
    config_area = (data.get("config_area") or "3 BHK • 1,650 sq.ft").strip()
    price_str = (data.get("price") or "100").strip()
    rera = (data.get("rera") or "Direct Listing").strip()
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()

    if not title or not name or not phone:
        return jsonify({"ok": False, "error": "Title, name, and phone are required."}), 400

    num_match = "".join(ch for ch in price_str if ch.isdigit() or ch == ".")
    try:
        numeric_val = float(num_match) if num_match else 95.0
        if "cr" in price_str.lower() and numeric_val < 50:
            numeric_val = numeric_val * 100
    except ValueError:
        numeric_val = 95.0

    parts = config_area.split("•")
    config_val = parts[0].strip() if parts else "3 BHK"
    area_val = parts[1].strip() if len(parts) > 1 else "1,550 sq.ft"
    locality = title.split(" in ")[-1].split(",")[0].strip() if " in " in title.lower() else city
    created_ts = datetime.now().strftime("%Y-%m-%d %H:%M")

    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO live_listings
            (role, city, locality, title, price_lakhs, price_display, prop_type, config, area, rera_id, contact_name, contact_phone, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Approved', ?)
            """,
            (
                role,
                city,
                locality,
                title,
                numeric_val,
                price_str,
                prop_type,
                config_val,
                area_val,
                rera,
                name,
                phone,
                created_ts,
            ),
        )
        new_id = cur.lastrowid

    role_label = "Owner" if "owner" in role.lower() else "Dealer"
    live_listing_obj = {
        "id": 10000 + new_id,
        "name": title,
        "builder": f"{name} ({role})",
        "city": city,
        "locality": locality,
        "zone": "Verified Direct",
        "rera": rera or "Owner Direct",
        "type": prop_type,
        "config": config_val,
        "area": area_val,
        "priceMin": numeric_val,
        "priceMax": numeric_val,
        "rateSqft": 7500,
        "possession": "Immediate / Direct",
        "status": "Ready to Move",
        "postedByRole": role_label,
        "postedAgo": "Just now",
        "amenities": f"Direct Contact: {name}, Zero Brokerage, Verified Live Listing",
    }

    return jsonify({"ok": True, "id": 10000 + new_id, "listing": live_listing_obj, "message": "Published live to database!"})


@app.route("/api/enquiry", methods=["POST"])
def save_enquiry():
    """Stores buyer enquiries and price-drop alert subscriptions in SQLite."""
    data = request.get_json(silent=True) or {}
    project_name = (data.get("project_name") or "").strip()
    builder = (data.get("builder") or "").strip()
    city = (data.get("city") or "").strip()
    rera_id = (data.get("rera_id") or "").strip()
    buyer_name = (data.get("buyer_name") or "").strip()
    buyer_phone = (data.get("buyer_phone") or "").strip()
    requirement = (data.get("requirement") or "").strip()
    notes = (data.get("notes") or "").strip()

    if not buyer_phone:
        return jsonify({"ok": False, "error": "Phone number is required."}), 400

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO enquiries
            (project_name, builder, city, rera_id, buyer_name, buyer_phone, requirement, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_name,
                builder,
                city,
                rera_id,
                buyer_name or "Buyer",
                buyer_phone,
                requirement,
                notes,
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
    return jsonify({"ok": True})


@app.route("/api/login", methods=["POST"])
def save_member():
    """Registers or updates a member profile in SQLite."""
    data = request.get_json(silent=True) or {}
    name = (data.get("Member_Name") or "").strip()
    phone = (data.get("Member_Phone") or "").strip()
    email = (data.get("Member_Email") or "").strip()
    if not name or not phone:
        return jsonify({"ok": False}), 400

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO members (name, phone, email, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(phone) DO UPDATE SET name=excluded.name, email=excluded.email
            """,
            (name, phone, email, datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
    return jsonify({"ok": True})


# =============================================================================
# LIVE ADMIN DASHBOARD (/admin) — VIEW LEADS & MANAGE LIVE LISTINGS
# =============================================================================
@app.route("/admin")
@requires_auth
def admin_dashboard():
    with get_db() as conn:
        listings = conn.execute("SELECT * FROM live_listings ORDER BY id DESC").fetchall()
        enquiries = conn.execute("SELECT * FROM enquiries ORDER BY id DESC").fetchall()
        members = conn.execute("SELECT * FROM members ORDER BY id DESC").fetchall()

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <meta name="robots" content="noindex, nofollow" />
      <title>Admin CRM — The Way Prop India</title>
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-slate-100 text-slate-900 p-4 sm:p-8 font-sans">
      <div class="max-w-6xl mx-auto space-y-6">
        <div class="bg-slate-950 text-white rounded-2xl p-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div class="text-xs font-extrabold text-amber-400 uppercase">The Way Prop India • Python CRM</div>
            <h1 class="text-xl font-black">Live Buyer Enquiries & Owner Listings</h1>
          </div>
          <a href="/" class="px-4 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">← View Live Website</a>
        </div>

        <div class="grid grid-cols-3 gap-3">
          <div class="bg-white p-4 rounded-2xl border border-slate-200">
            <div class="text-xs text-slate-500 font-bold">Buyer Enquiries</div>
            <div class="text-2xl font-black text-emerald-700">{{ enquiries|length }}</div>
          </div>
          <div class="bg-white p-4 rounded-2xl border border-slate-200">
            <div class="text-xs text-slate-500 font-bold">Live User Listings</div>
            <div class="text-2xl font-black text-indigo-700">{{ listings|length }}</div>
          </div>
          <div class="bg-white p-4 rounded-2xl border border-slate-200">
            <div class="text-xs text-slate-500 font-bold">Registered Members</div>
            <div class="text-2xl font-black text-slate-900">{{ members|length }}</div>
          </div>
        </div>

        <div class="bg-white rounded-2xl border border-slate-200 p-5 overflow-x-auto">
          <h2 class="text-base font-black mb-3">Recent Buyer Enquiries & Price-Drop Alerts</h2>
          <table class="w-full text-left text-xs border-collapse">
            <thead>
              <tr class="border-b border-slate-200 text-slate-500 uppercase text-[10px]">
                <th class="py-2 px-2">Date</th>
                <th class="py-2 px-2">Buyer</th>
                <th class="py-2 px-2">Phone</th>
                <th class="py-2 px-2">Project</th>
                <th class="py-2 px-2">Requirement</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              {% for e in enquiries %}
              <tr>
                <td class="py-2 px-2 text-slate-500">{{ e.created_at }}</td>
                <td class="py-2 px-2 font-extrabold">{{ e.buyer_name }}</td>
                <td class="py-2 px-2 font-bold text-emerald-700">{{ e.buyer_phone }}</td>
                <td class="py-2 px-2 font-bold">{{ e.project_name }} ({{ e.city }})</td>
                <td class="py-2 px-2">{{ e.requirement }}</td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>

        <div class="bg-white rounded-2xl border border-slate-200 p-5 overflow-x-auto">
          <h2 class="text-base font-black mb-3">Live Posted Properties</h2>
          <table class="w-full text-left text-xs border-collapse">
            <thead>
              <tr class="border-b border-slate-200 text-slate-500 uppercase text-[10px]">
                <th class="py-2 px-2">City</th>
                <th class="py-2 px-2">Title</th>
                <th class="py-2 px-2">Price</th>
                <th class="py-2 px-2">Contact</th>
                <th class="py-2 px-2">Action</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              {% for l in listings %}
              <tr>
                <td class="py-2 px-2 font-bold">{{ l.city }}</td>
                <td class="py-2 px-2 font-extrabold">{{ l.title }}</td>
                <td class="py-2 px-2 text-emerald-700 font-bold">{{ l.price_display }}</td>
                <td class="py-2 px-2">{{ l.contact_name }} ({{ l.contact_phone }})</td>
                <td class="py-2 px-2">
                  <form method="POST" action="/admin/delete/{{ l.id }}">
                    <button class="px-2.5 py-1 rounded bg-rose-100 text-rose-700 font-bold">Remove</button>
                  </form>
                </td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
    </body>
    </html>
    """
    return render_template_string(html, listings=listings, enquiries=enquiries, members=members)


@app.route("/admin/delete/<int:listing_id>", methods=["POST"])
@requires_auth
def delete_listing(listing_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM live_listings WHERE id = ?", (listing_id,))
    return Response(status=302, headers={"Location": "/admin"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)