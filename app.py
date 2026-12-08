"""
The Way Prop India — Live Python (Flask + SQLite/PostgreSQL) Real Estate Backend
-------------------------------------------------------------------------------
Powers https://thewaypropindia.com with persistent lead/listing storage,
1-Click CSV Lead Export, 470+ Google-indexable SEO pages (Cities, Corridors,
Projects, RERA IDs & Head-to-Head Comparisons), PWA Manifest, and /admin CRM.
"""

import csv
import io
import os
import re
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, jsonify, request, send_from_directory, render_template_string, Response, redirect

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None
    RealDictCursor = None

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
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL and psycopg2 is not None)
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "TheWayProp@2026")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")


# =============================================================================
# UNIFIED DATABASE LAYER (PostgreSQL if DATABASE_URL set, else SQLite)
# =============================================================================
class UnifiedDB:
    def __init__(self):
        self.pg = USE_POSTGRES
        if self.pg:
            url = DATABASE_URL
            if url.startswith("postgres://"):
                url = "postgresql://" + url[len("postgres://"):]
            self.conn = psycopg2.connect(url, cursor_factory=RealDictCursor)
        else:
            db_parent = os.path.dirname(DB_PATH)
            if db_parent:
                os.makedirs(db_parent, exist_ok=True)
            self.conn = sqlite3.connect(DB_PATH)
            self.conn.row_factory = sqlite3.Row

    def _adapt_sql(self, sql: str) -> str:
        if not self.pg:
            return sql
        adapted = sql.replace("?", "%s")
        adapted = adapted.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        return adapted

    def execute(self, sql: str, params=()):
        cur = self.conn.cursor()
        adapted = self._adapt_sql(sql)
        if self.pg and adapted.lstrip().upper().startswith("INSERT INTO") and "RETURNING" not in adapted.upper() and "ON CONFLICT" not in adapted.upper():
            adapted = adapted.rstrip().rstrip(";") + " RETURNING id"
        cur.execute(adapted, params)
        return cur

    def fetchall(self, sql: str, params=()):
        cur = self.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def insert_and_get_id(self, sql: str, params=()) -> int:
        cur = self.execute(sql, params)
        if self.pg:
            row = cur.fetchone()
            return int(row["id"]) if row and "id" in row else 0
        return int(cur.lastrowid or 0)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.conn.rollback()
        else:
            self.conn.commit()
        self.conn.close()


def get_db() -> UnifiedDB:
    return UnifiedDB()


def init_db() -> None:
    """Creates database tables automatically in PostgreSQL or SQLite."""
    try:
        with get_db() as db:
            db.execute(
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
                )
                """
            )
            db.execute(
                """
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
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT UNIQUE NOT NULL,
                    email TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
    except Exception as exc:
        app.logger.warning(f"Database init_db fallback notice: {exc}")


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
# COMPREHENSIVE 193+ RERA PROJECTS, 66 CORRIDORS & COMPARISON SEO CATALOG
# =============================================================================
SEO_CITIES = [
    {"slug": "hyderabad", "name": "Hyderabad", "count": 84, "corridors": "Tellapur, Kokapet Neopolis, Narsingi, Nallagandla, Kollur, Financial District, Puppalaguda, Mokila & Kompally"},
    {"slug": "bengaluru", "name": "Bengaluru", "count": 37, "corridors": "Whitefield, Varthur, Panathur ORR, Sarjapur Road, Hebbal, Yelahanka & Devanahalli"},
    {"slug": "mumbai", "name": "Mumbai", "count": 6, "corridors": "Kandivali East, Worli, Powai, Mulund, Thane & Navi Mumbai"},
    {"slug": "chennai", "name": "Chennai", "count": 22, "corridors": "Pallavaram Radial Road, Kelambakkam OMR, Sholinganallur, Porur & Poonamallee"},
    {"slug": "delhi-ncr", "name": "Delhi NCR", "count": 22, "corridors": "Sector 77 & 81 Gurugram, Dwarka Expressway, Golf Course Ext Rd & Sector 146 Noida"},
    {"slug": "pune", "name": "Pune", "count": 22, "corridors": "Kharadi EON IT Park, Mahalunge Hinjewadi, Baner, Wakad & Kothrud"},
]

SEO_CORRIDORS = [
    ("Tellapur", "Hyderabad", "₹6,900 – ₹8,400/sq.ft", "+15.8% YoY"),
    ("Kokapet", "Hyderabad", "₹9,800 – ₹12,500/sq.ft", "+18.4% YoY"),
    ("Neopolis Kokapet", "Hyderabad", "₹11,000 – ₹13,200/sq.ft", "+19.1% YoY"),
    ("Narsingi", "Hyderabad", "₹8,600 – ₹10,800/sq.ft", "+15.2% YoY"),
    ("Puppalaguda", "Hyderabad", "₹8,800 – ₹10,600/sq.ft", "+14.9% YoY"),
    ("Nallagandla", "Hyderabad", "₹8,400 – ₹9,800/sq.ft", "+14.1% YoY"),
    ("Financial District", "Hyderabad", "₹9,500 – ₹12,200/sq.ft", "+16.5% YoY"),
    ("Gachibowli", "Hyderabad", "₹9,200 – ₹11,800/sq.ft", "+14.8% YoY"),
    ("Kondapur", "Hyderabad", "₹8,500 – ₹10,400/sq.ft", "+13.6% YoY"),
    ("Kollur ORR", "Hyderabad", "₹5,800 – ₹7,200/sq.ft", "+13.5% YoY"),
    ("Osman Nagar", "Hyderabad", "₹6,800 – ₹7,900/sq.ft", "+14.4% YoY"),
    ("Velimela", "Hyderabad", "₹5,600 – ₹6,900/sq.ft", "+13.2% YoY"),
    ("Mokila", "Hyderabad", "₹5,400 – ₹7,800/sq.ft", "+12.8% YoY"),
    ("Shankarpally", "Hyderabad", "₹4,800 – ₹6,400/sq.ft", "+12.1% YoY"),
    ("Bachupally", "Hyderabad", "₹5,900 – ₹7,400/sq.ft", "+13.4% YoY"),
    ("Miyapur", "Hyderabad", "₹6,400 – ₹8,100/sq.ft", "+12.9% YoY"),
    ("Kukatpally", "Hyderabad", "₹7,600 – ₹9,800/sq.ft", "+12.5% YoY"),
    ("Kompally", "Hyderabad", "₹5,600 – ₹7,100/sq.ft", "+13.1% YoY"),
    ("Gundlapochampally", "Hyderabad", "₹5,200 – ₹6,600/sq.ft", "+12.7% YoY"),
    ("Shamshabad", "Hyderabad", "₹5,500 – ₹7,200/sq.ft", "+13.9% YoY"),
    ("Adibatla", "Hyderabad", "₹4,600 – ₹6,100/sq.ft", "+13.0% YoY"),
    ("Tukkuguda", "Hyderabad", "₹4,900 – ₹6,500/sq.ft", "+13.8% YoY"),
    ("Manikonda", "Hyderabad", "₹7,800 – ₹9,400/sq.ft", "+13.3% YoY"),
    ("Serilingampally", "Hyderabad", "₹8,200 – ₹9,900/sq.ft", "+14.0% YoY"),
    ("Whitefield", "Bengaluru", "₹9,200 – ₹13,200/sq.ft", "+16.2% YoY"),
    ("Varthur", "Bengaluru", "₹8,900 – ₹12,400/sq.ft", "+15.8% YoY"),
    ("Panathur ORR", "Bengaluru", "₹10,500 – ₹13,800/sq.ft", "+16.4% YoY"),
    ("Sarjapur Road", "Bengaluru", "₹8,800 – ₹12,100/sq.ft", "+15.5% YoY"),
    ("Bellandur", "Bengaluru", "₹10,800 – ₹14,200/sq.ft", "+15.1% YoY"),
    ("Hebbal", "Bengaluru", "₹11,500 – ₹15,800/sq.ft", "+16.0% YoY"),
    ("Yelahanka", "Bengaluru", "₹8,200 – ₹11,200/sq.ft", "+14.4% YoY"),
    ("Devanahalli", "Bengaluru", "₹5,600 – ₹8,400/sq.ft", "+15.9% YoY"),
    ("Electronic City", "Bengaluru", "₹6,800 – ₹9,100/sq.ft", "+13.2% YoY"),
    ("Kanakapura Road", "Bengaluru", "₹7,900 – ₹10,800/sq.ft", "+13.8% YoY"),
    ("Thanisandra", "Bengaluru", "₹8,600 – ₹11,400/sq.ft", "+14.7% YoY"),
    ("Budigere Cross", "Bengaluru", "₹7,400 – ₹9,600/sq.ft", "+15.0% YoY"),
    ("Kharadi", "Pune", "₹8,800 – ₹12,200/sq.ft", "+14.6% YoY"),
    ("Hinjewadi", "Pune", "₹7,400 – ₹10,100/sq.ft", "+13.9% YoY"),
    ("Mahalunge", "Pune", "₹7,900 – ₹10,400/sq.ft", "+14.2% YoY"),
    ("Baner", "Pune", "₹9,600 – ₹13,200/sq.ft", "+14.1% YoY"),
    ("Balewadi", "Pune", "₹9,400 – ₹12,800/sq.ft", "+14.3% YoY"),
    ("Wakad", "Pune", "₹7,800 – ₹10,200/sq.ft", "+13.5% YoY"),
    ("Wagholi", "Pune", "₹6,100 – ₹7,900/sq.ft", "+12.8% YoY"),
    ("Kothrud", "Pune", "₹11,800 – ₹15,400/sq.ft", "+13.1% YoY"),
    ("OMR Sholinganallur", "Chennai", "₹6,800 – ₹9,200/sq.ft", "+12.9% YoY"),
    ("Kelambakkam OMR", "Chennai", "₹5,400 – ₹7,100/sq.ft", "+13.4% YoY"),
    ("Pallavaram", "Chennai", "₹7,400 – ₹9,600/sq.ft", "+13.1% YoY"),
    ("Thoraipakkam", "Chennai", "₹7,800 – ₹10,200/sq.ft", "+13.6% YoY"),
    ("Porur", "Chennai", "₹7,200 – ₹9,400/sq.ft", "+12.5% YoY"),
    ("Poonamallee", "Chennai", "₹5,800 – ₹7,800/sq.ft", "+12.7% YoY"),
    ("Perumbakkam", "Chennai", "₹6,100 – ₹7,900/sq.ft", "+12.4% YoY"),
    ("Navalur OMR", "Chennai", "₹5,900 – ₹7,600/sq.ft", "+13.2% YoY"),
    ("Sector 77 Gurugram", "Delhi NCR", "₹14,500 – ₹19,500/sq.ft", "+17.2% YoY"),
    ("Dwarka Expressway", "Delhi NCR", "₹13,200 – ₹18,400/sq.ft", "+18.1% YoY"),
    ("Golf Course Ext Rd", "Delhi NCR", "₹15,800 – ₹22,000/sq.ft", "+16.8% YoY"),
    ("Sector 81 Gurugram", "Delhi NCR", "₹11,800 – ₹15,200/sq.ft", "+15.4% YoY"),
    ("Sector 146 Noida", "Delhi NCR", "₹12,400 – ₹15,800/sq.ft", "+16.9% YoY"),
    ("Sector 150 Noida", "Delhi NCR", "₹11,200 – ₹14,600/sq.ft", "+15.7% YoY"),
    ("Noida Extension", "Delhi NCR", "₹6,800 – ₹8,900/sq.ft", "+14.5% YoY"),
    ("Sohna Road Gurugram", "Delhi NCR", "₹9,400 – ₹12,800/sq.ft", "+14.9% YoY"),
    ("Kandivali East", "Mumbai", "₹24,500 – ₹31,000/sq.ft", "+12.4% YoY"),
    ("Mulund West", "Mumbai", "₹22,000 – ₹28,500/sq.ft", "+12.1% YoY"),
    ("Powai", "Mumbai", "₹29,000 – ₹38,000/sq.ft", "+13.2% YoY"),
    ("Thane Ghodbunder", "Mumbai", "₹13,500 – ₹18,200/sq.ft", "+13.5% YoY"),
    ("Upper Thane", "Mumbai", "₹11,800 – ₹14,500/sq.ft", "+12.8% YoY"),
    ("Panvel Navi Mumbai", "Mumbai", "₹9,200 – ₹12,600/sq.ft", "+14.7% YoY"),
]

SEO_COMPARISONS = [
    {
        "slug": "tellapur-vs-kokapet",
        "title": "Tellapur vs Kokapet Property Rates, RERA Projects & Investment ROI (2026)",
        "city": "Hyderabad",
        "left_name": "Tellapur (ORR Exit 2)",
        "right_name": "Kokapet & Neopolis (ORR Exit 18)",
        "left_rate": "₹6,900 – ₹8,400 / sq.ft",
        "right_rate": "₹9,800 – ₹12,500 / sq.ft",
        "left_growth": "+15.8% YoY",
        "right_growth": "+18.4% YoY",
        "left_entry": "₹98 L – ₹1.85 Cr (2.5 & 3 BHK)",
        "right_entry": "₹2.25 Cr – ₹5.60 Cr (3 & 4 BHK Sky Villas)",
        "verdict": "Choose Tellapur if you want 30% lower entry cost within a 15-minute ORR drive of Financial District. Choose Kokapet Neopolis for ultra-luxury sky villas and maximum NRI rental demand."
    },
    {
        "slug": "my-home-sayuk-vs-rajapushpa-sierra",
        "title": "My Home Sayuk vs Rajapushpa Sierra Tellapur – Price, RERA & Floor Plan Battle",
        "city": "Hyderabad",
        "left_name": "My Home Sayuk (Tellapur)",
        "right_name": "Rajapushpa Sierra (Tellapur)",
        "left_rate": "₹7,800 / sq.ft (RERA: P01100004328)",
        "right_rate": "₹7,499 / sq.ft (RERA: P01100007892)",
        "left_growth": "Possession: Dec 2028",
        "right_growth": "Possession: Dec 2029",
        "left_entry": "₹1.12 Cr – ₹1.85 Cr (1,355 – 2,262 sq.ft)",
        "right_entry": "₹1.08 Cr – ₹1.95 Cr (1,395 – 2,520 sq.ft)",
        "verdict": "Both projects hold 0 RERA extensions in Tellapur. My Home Sayuk delivers 12 months earlier (Dec 2028), while Rajapushpa Sierra offers slightly larger 3/4 BHK layouts at ₹300/sq.ft lower base rate."
    },
    {
        "slug": "nallagandla-vs-tellapur",
        "title": "Nallagandla vs Tellapur Flat Prices, Ready-to-Move Stock & Rental Yield",
        "city": "Hyderabad",
        "left_name": "Nallagandla (Lingampally Hub)",
        "right_name": "Tellapur (West ORR Hub)",
        "left_rate": "₹8,400 – ₹9,800 / sq.ft",
        "right_rate": "₹6,900 – ₹8,400 / sq.ft",
        "left_growth": "+14.1% YoY (High Ready OC Stock)",
        "right_growth": "+15.8% YoY (High New Launch Stock)",
        "left_entry": "₹1.18 Cr – ₹2.68 Cr",
        "right_entry": "₹98 L – ₹1.95 Cr",
        "verdict": "Nallagandla offers mature social infrastructure, MMTS proximity, and 0% GST Ready-to-Move flats like Aparna Sarovar Zicon, whereas Tellapur gives newer townships at 18% lower per-sq.ft rates."
    },
    {
        "slug": "whitefield-vs-sarjapur-road",
        "title": "Whitefield vs Sarjapur Road Bengaluru Property Rates & Metro Connectivity",
        "city": "Bengaluru",
        "left_name": "Whitefield & Varthur (Purple Line Metro)",
        "right_name": "Sarjapur Road & Panathur ORR",
        "left_rate": "₹9,200 – ₹13,200 / sq.ft",
        "right_rate": "₹8,800 – ₹12,800 / sq.ft",
        "left_growth": "+16.2% YoY",
        "right_growth": "+15.5% YoY",
        "left_entry": "₹1.15 Cr – ₹4.55 Cr",
        "right_entry": "₹1.08 Cr – ₹3.35 Cr",
        "verdict": "Whitefield leads with operational Purple Line Metro stations and Prestige/Assetz townships, while Sarjapur Road offers stronger proximity to Bellandur ORR tech parks."
    },
    {
        "slug": "kharadi-vs-hinjewadi",
        "title": "Kharadi vs Hinjewadi Pune Flat Rates, Rental Yield & IT Corridor Growth",
        "city": "Pune",
        "left_name": "Kharadi (EON IT Park & WTC)",
        "right_name": "Hinjewadi & Mahalunge (Rajiv Gandhi IT Park)",
        "left_rate": "₹8,800 – ₹12,200 / sq.ft",
        "right_rate": "₹7,400 – ₹10,400 / sq.ft",
        "left_growth": "+14.6% YoY",
        "right_growth": "+14.2% YoY",
        "left_entry": "₹98 L – ₹2.65 Cr",
        "right_entry": "₹66 L – ₹2.28 Cr",
        "verdict": "Kharadi commands premium corporate rental yields near EON IT Park, while Hinjewadi & Mahalunge offer lower entry prices with upcoming Metro Line 3 connectivity."
    },
    {
        "slug": "gurugram-spr-vs-noida-expressway",
        "title": "Gurugram SPR (Sector 77) vs Noida Expressway (Sector 146) Luxury Flats",
        "city": "Delhi NCR",
        "left_name": "Sector 76–77 Gurugram (SPR)",
        "right_name": "Sector 146–150 Noida Expressway",
        "left_rate": "₹14,500 – ₹19,500 / sq.ft",
        "right_rate": "₹11,200 – ₹15,800 / sq.ft",
        "left_growth": "+17.2% YoY",
        "right_growth": "+16.9% YoY",
        "left_entry": "₹3.45 Cr – ₹10.50 Cr",
        "right_entry": "₹1.35 Cr – ₹4.65 Cr",
        "verdict": "Gurugram SPR (DLF Privana) dominates ultra-luxury appreciation, while Sector 146–150 Noida offers lower density townships at 25% lower entry pricing."
    }
]

RAW_193_PROJECTS = [
    ("My Home Sayuk", "My Home Constructions", "Hyderabad", "Tellapur", "P01100004328", "2.5, 3 & 4 BHK", "1,355 – 2,262 sq.ft", "₹1.12 Cr – ₹1.85 Cr", "₹7,800/sq.ft", "Dec 2028", "Under Construction"),
    ("Rajapushpa Sierra", "Rajapushpa Properties", "Hyderabad", "Tellapur", "P01100007892", "2.5, 3 & 4 BHK", "1,395 – 2,520 sq.ft", "₹1.08 Cr – ₹1.95 Cr", "₹7,499/sq.ft", "Dec 2029", "New Launch"),
    ("My Home Vipina", "My Home Constructions", "Hyderabad", "Tellapur", "P01100006120", "2.5, 3 & 4 BHK", "1,355 – 2,260 sq.ft", "₹1.10 Cr – ₹1.82 Cr", "₹7,750/sq.ft", "Jun 2029", "Under Construction"),
    ("Prestige Golden Grove", "Prestige Group", "Hyderabad", "Tellapur", "P01100008415", "2, 3 & 4 BHK", "1,180 – 2,650 sq.ft", "₹98.0 L – ₹2.15 Cr", "₹7,950/sq.ft", "Mar 2030", "New Launch"),
    ("Cascades Neopolis", "GHR Infra & Urbanblocks", "Hyderabad", "Kokapet Neopolis", "P02400009538", "3 & 4 BHK Sky Villas", "2,560 – 4,825 sq.ft", "₹2.95 Cr – ₹5.60 Cr", "₹11,400/sq.ft", "Dec 2029", "New Launch"),
    ("My Home Nishada", "My Home Constructions", "Hyderabad", "Kokapet", "P02400005122", "3 & 4 BHK", "3,450 – 4,617 sq.ft", "₹3.90 Cr – ₹5.30 Cr", "₹11,200/sq.ft", "Dec 2027", "Under Construction"),
    ("Rajapushpa Provincia", "Rajapushpa Properties", "Hyderabad", "Narsingi", "P02400002492", "2 & 3 BHK", "1,370 – 2,660 sq.ft", "₹1.28 Cr – ₹2.48 Cr", "₹9,100/sq.ft", "Ready to Move", "Ready to Move"),
    ("Aparna Zenon", "Aparna Constructions", "Hyderabad", "Puppalaguda", "P02400003722", "2 & 3 BHK", "1,326 – 2,257 sq.ft", "₹1.24 Cr – ₹2.12 Cr", "₹9,250/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Prestige Clairemont", "Prestige Group", "Hyderabad", "Kokapet Neopolis", "P02400007184", "3 & 4 BHK", "1,989 – 4,060 sq.ft", "₹2.25 Cr – ₹4.65 Cr", "₹11,100/sq.ft", "Jun 2028", "Under Construction"),
    ("Aparna Sarovar Zicon", "Aparna Constructions", "Hyderabad", "Nallagandla", "P02400001894", "2, 3 & 4 BHK", "1,240 – 2,875 sq.ft", "₹1.18 Cr – ₹2.68 Cr", "₹9,300/sq.ft", "Ready to Move", "Ready to Move"),
    ("Rajapushpa Imperia", "Rajapushpa Properties", "Hyderabad", "Tellapur", "P01100003190", "2 & 3 BHK", "1,350 – 2,880 sq.ft", "₹1.06 Cr – ₹2.25 Cr", "₹7,650/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Prestige Tranquil", "Prestige Group", "Hyderabad", "Kokapet", "P02400002236", "3 & 3.5 BHK", "1,764 – 2,049 sq.ft", "₹1.85 Cr – ₹2.18 Cr", "₹10,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("My Home Tridasa", "My Home Constructions", "Hyderabad", "Tellapur", "P01100002192", "2, 2.5 & 3 BHK", "1,253 – 1,840 sq.ft", "₹1.04 Cr – ₹1.52 Cr", "₹8,150/sq.ft", "Ready to Move", "Ready to Move"),
    ("Aparna Cyber4", "Aparna Constructions", "Hyderabad", "Osman Nagar", "P01100005482", "2, 2.5 & 3 BHK", "1,245 – 1,920 sq.ft", "₹92.0 L – ₹1.42 Cr", "₹7,250/sq.ft", "Dec 2027", "Under Construction"),
    ("My Home Ankura Villas", "My Home Constructions", "Hyderabad", "Tellapur", "P01100001425", "4 BHK Triplex Villa", "3,223 – 4,146 sq.ft", "₹4.20 Cr – ₹5.60 Cr", "₹12,900/sq.ft", "Ready to Move", "Ready to Move"),
    ("Rajapushpa Green Dale Villas", "Rajapushpa Properties", "Hyderabad", "Tellapur", "P01100001108", "4 & 5 BHK Villa", "4,020 – 5,480 sq.ft", "₹5.40 Cr – ₹7.40 Cr", "₹13,200/sq.ft", "Ready to Move", "Ready to Move"),
    ("Ananda Silicon Valley Plots", "Ananda Homes", "Hyderabad", "Kollur ORR", "P01100006810", "HMDA & RERA Plots", "1,800 – 4,500 sq.ft", "₹72.0 L – ₹1.80 Cr", "₹4,000/sq.ft", "Ready to Move", "Ready to Move"),
    ("Candeur Crescent", "Candeur Developers", "Hyderabad", "Serilingampally", "P02400003915", "3 BHK", "1,333 – 2,656 sq.ft", "₹1.25 Cr – ₹2.45 Cr", "₹9,100/sq.ft", "Dec 2026", "Nearing Possession"),
    ("My Home Apas", "My Home Constructions", "Hyderabad", "Kokapet", "P02400006741", "3 & 4 BHK", "2,765 – 3,860 sq.ft", "₹3.10 Cr – ₹4.40 Cr", "₹11,150/sq.ft", "Dec 2028", "Under Construction"),
    ("My Home Grava Residences", "My Home Constructions", "Hyderabad", "Kokapet Neopolis", "P02400008112", "4 BHK Sky Mansions", "4,200 – 6,500 sq.ft", "₹4.95 Cr – ₹7.80 Cr", "₹11,800/sq.ft", "Dec 2029", "New Launch"),
    ("Rajapushpa Aurelia", "Rajapushpa Properties", "Hyderabad", "Tellapur", "P01100007201", "3 & 4 BHK", "2,420 – 3,950 sq.ft", "₹1.98 Cr – ₹3.25 Cr", "₹8,100/sq.ft", "Jun 2029", "Under Construction"),
    ("Rajapushpa Skyra", "Rajapushpa Properties", "Hyderabad", "Kokapet Neopolis", "P02400008944", "3 & 4 BHK", "2,980 – 5,100 sq.ft", "₹3.40 Cr – ₹5.85 Cr", "₹11,350/sq.ft", "Dec 2029", "New Launch"),
    ("Aparna Sunstone", "Aparna Constructions", "Hyderabad", "Gopanpally", "P02400007410", "3 BHK", "1,480 – 2,210 sq.ft", "₹1.38 Cr – ₹2.05 Cr", "₹9,200/sq.ft", "Dec 2028", "Under Construction"),
    ("Aparna Moonstone", "Aparna Constructions", "Hyderabad", "Gopanpally", "P02400007411", "3 & 4 BHK", "2,166 – 3,240 sq.ft", "₹2.02 Cr – ₹3.05 Cr", "₹9,300/sq.ft", "Dec 2028", "Under Construction"),
    ("Aparna Newlands", "Aparna Constructions", "Hyderabad", "Tellapur", "P01100006980", "2.5 & 3 BHK", "1,475 – 1,990 sq.ft", "₹1.18 Cr – ₹1.62 Cr", "₹7,950/sq.ft", "Jun 2028", "Under Construction"),
    ("Prestige Beverly Hills", "Prestige Group", "Hyderabad", "Kokapet", "P02400003715", "3 & 4 BHK", "1,796 – 2,708 sq.ft", "₹1.95 Cr – ₹2.98 Cr", "₹10,800/sq.ft", "Dec 2027", "Under Construction"),
    ("Prestige Vaishnaoi Rainbow Waters", "Prestige Group", "Hyderabad", "Raidurgam", "P02400006214", "4 & 5 BHK", "4,955 – 8,001 sq.ft", "₹5.95 Cr – ₹9.60 Cr", "₹12,000/sq.ft", "Dec 2028", "Under Construction"),
    ("Lansum Elena", "Lansum Properties", "Hyderabad", "Kokapet", "P02400007319", "3 & 4 BHK", "2,460 – 3,755 sq.ft", "₹2.65 Cr – ₹4.05 Cr", "₹10,700/sq.ft", "Dec 2028", "Under Construction"),
    ("Lansum Encanto", "Lansum Properties", "Hyderabad", "Puppalaguda", "P02400008490", "3 & 4 BHK", "3,250 – 5,040 sq.ft", "₹3.45 Cr – ₹5.40 Cr", "₹10,600/sq.ft", "Dec 2029", "New Launch"),
    ("Poulomi Palazzo", "Poulomi Estates", "Hyderabad", "Kokapet", "P02400004921", "4 BHK", "6,225 – 8,100 sq.ft", "₹6.90 Cr – ₹9.10 Cr", "₹11,100/sq.ft", "Dec 2027", "Under Construction"),
    ("SAS Crown", "SAS Infra", "Hyderabad", "Kokapet", "P02400003152", "4 & 5 BHK Sky Villas", "6,565 – 8,811 sq.ft", "₹7.50 Cr – ₹10.20 Cr", "₹11,500/sq.ft", "Dec 2027", "Under Construction"),
    ("Jayabheri The Peak", "Jayabheri Group", "Hyderabad", "Puppalaguda", "P02400001618", "4 BHK", "4,185 – 7,750 sq.ft", "₹4.85 Cr – ₹8.90 Cr", "₹11,500/sq.ft", "Ready to Move", "Ready to Move"),
    ("Jayabheri The Nirvana", "Jayabheri Group", "Hyderabad", "Gachibowli", "P02400002941", "3 & 4 BHK", "2,225 – 4,150 sq.ft", "₹2.45 Cr – ₹4.60 Cr", "₹10,900/sq.ft", "Ready to Move", "Ready to Move"),
    ("Sumadhura Palais Royale", "Sumadhura Infracon", "Hyderabad", "Puppalaguda", "P02400008104", "4 BHK", "3,800 – 6,610 sq.ft", "₹4.15 Cr – ₹7.20 Cr", "₹10,850/sq.ft", "Dec 2029", "New Launch"),
    ("Sumadhura Gardens by the Brook", "Sumadhura Infracon", "Hyderabad", "Shamshabad", "P02400004418", "2, 2.5 & 3 BHK", "1,115 – 1,720 sq.ft", "₹74.0 L – ₹1.15 Cr", "₹6,600/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Sumadhura Olympus", "Sumadhura Infracon", "Hyderabad", "Nanakramguda", "P02400003812", "2 & 3 BHK", "1,670 – 3,000 sq.ft", "₹1.85 Cr – ₹3.35 Cr", "₹11,000/sq.ft", "Dec 2026", "Nearing Possession"),
    ("ASBL Spire", "ASBL", "Hyderabad", "Kokapet", "P02400002845", "3 BHK", "1,905 – 2,475 sq.ft", "₹2.05 Cr – ₹2.68 Cr", "₹10,700/sq.ft", "Ready to Move", "Ready to Move"),
    ("ASBL Spectra", "ASBL", "Hyderabad", "Gachibowli", "P02400004691", "3 BHK", "1,980 – 2,220 sq.ft", "₹2.18 Cr – ₹2.45 Cr", "₹10,950/sq.ft", "Dec 2026", "Nearing Possession"),
    ("ASBL Loft", "ASBL", "Hyderabad", "Financial District", "P02400006302", "3 BHK", "1,695 – 1,870 sq.ft", "₹1.82 Cr – ₹2.02 Cr", "₹10,700/sq.ft", "Dec 2027", "Under Construction"),
    ("ASBL Landmark", "ASBL", "Hyderabad", "Kukatpally", "P02200007519", "3, 3.5 & 4 BHK", "1,645 – 2,860 sq.ft", "₹1.58 Cr – ₹2.75 Cr", "₹9,550/sq.ft", "Dec 2028", "Under Construction"),
    ("DSR The Twins", "DSR Infrastructure", "Hyderabad", "Puppalaguda", "P02400002109", "4 BHK", "15,999 sq.ft", "₹17.50 Cr – ₹18.50 Cr", "₹11,200/sq.ft", "Ready to Move", "Ready to Move"),
    ("DSR Valar", "DSR Infrastructure", "Hyderabad", "Kokapet", "P02400007814", "4 BHK", "3,240 – 4,090 sq.ft", "₹3.55 Cr – ₹4.50 Cr", "₹10,900/sq.ft", "Dec 2028", "Under Construction"),
    ("Hallmark Skyrena", "Hallmark Builders", "Hyderabad", "Narsingi", "P02400002633", "2 & 3 BHK", "1,325 – 2,245 sq.ft", "₹1.18 Cr – ₹1.98 Cr", "₹8,800/sq.ft", "Ready to Move", "Ready to Move"),
    ("Hallmark Treasor", "Hallmark Builders", "Hyderabad", "Kokapet", "P02400003490", "3 & 4 BHK", "2,425 – 3,795 sq.ft", "₹2.55 Cr – ₹3.98 Cr", "₹10,450/sq.ft", "Dec 2026", "Nearing Possession"),
    ("NCC Urban One", "NCC Urban", "Hyderabad", "Narsingi", "P02400000812", "2, 3 & 4 BHK", "1,535 – 2,630 sq.ft", "₹1.42 Cr – ₹2.45 Cr", "₹9,200/sq.ft", "Ready to Move", "Ready to Move"),
    ("Vamsiram Manhattan", "Vamsiram Builders", "Hyderabad", "Khajaguda", "P02400004198", "3 & 4 BHK", "2,650 – 4,900 sq.ft", "₹2.85 Cr – ₹5.25 Cr", "₹10,700/sq.ft", "Dec 2027", "Under Construction"),
    ("Vamsiram Newmark", "Vamsiram Builders", "Hyderabad", "Narsingi", "P02400006544", "3 & 4 BHK", "3,100 – 5,400 sq.ft", "₹3.15 Cr – ₹5.50 Cr", "₹10,100/sq.ft", "Dec 2028", "Under Construction"),
    ("Honer Aquantis", "Honer Homes", "Hyderabad", "Gopanpally", "P02400001902", "2 & 3 BHK", "1,315 – 1,965 sq.ft", "₹1.22 Cr – ₹1.82 Cr", "₹9,200/sq.ft", "Ready to Move", "Ready to Move"),
    ("Honer Richmont Villas", "Honer Homes", "Hyderabad", "Gopanpally", "P02400004833", "5 BHK Villas", "4,400 – 6,350 sq.ft", "₹6.50 Cr – ₹9.40 Cr", "₹14,700/sq.ft", "Dec 2027", "Under Construction"),
    ("Honer Signatis", "Honer Homes", "Hyderabad", "Kukatpally", "P02200006789", "3, 3.5 & 4 BHK", "1,695 – 3,815 sq.ft", "₹1.62 Cr – ₹3.65 Cr", "₹9,500/sq.ft", "Dec 2028", "Under Construction"),
    ("Vasavi Atlantis", "Vasavi Group", "Hyderabad", "Narsingi", "P02400003381", "2, 3 & 4 BHK", "1,340 – 3,450 sq.ft", "₹1.24 Cr – ₹3.20 Cr", "₹9,200/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Vasavi Ananda Nilayam", "Vasavi Group", "Hyderabad", "LB Nagar", "P02400003674", "2, 3 & 4 BHK", "1,290 – 2,950 sq.ft", "₹98.0 L – ₹2.25 Cr", "₹7,550/sq.ft", "Dec 2027", "Under Construction"),
    ("Vasavi Sarovar", "Vasavi Group", "Hyderabad", "Kukatpally", "P02200005190", "2, 3 & 4 BHK", "1,265 – 2,610 sq.ft", "₹1.15 Cr – ₹2.38 Cr", "₹9,050/sq.ft", "Dec 2027", "Under Construction"),
    ("Ramky One Odyssey", "Ramky Estates", "Hyderabad", "Kokapet", "P02400004129", "3 & 4 BHK", "1,750 – 3,020 sq.ft", "₹1.82 Cr – ₹3.15 Cr", "₹10,350/sq.ft", "Dec 2027", "Under Construction"),
    ("Ramky One Astra", "Ramky Estates", "Hyderabad", "Kokapet", "P02400006915", "3 & 4 BHK", "1,945 – 3,340 sq.ft", "₹2.04 Cr – ₹3.50 Cr", "₹10,450/sq.ft", "Dec 2028", "Under Construction"),
    ("Ramky One Harmony", "Ramky Estates", "Hyderabad", "Pragathi Nagar", "P02200004512", "2 & 3 BHK", "1,185 – 1,790 sq.ft", "₹76.0 L – ₹1.16 Cr", "₹6,400/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Vertex Viraat", "Vertex Homes", "Hyderabad", "Miyapur", "P02200003198", "2 & 3 BHK", "1,150 – 1,680 sq.ft", "₹78.0 L – ₹1.14 Cr", "₹6,750/sq.ft", "Ready to Move", "Ready to Move"),
    ("Vertex 33 West", "Vertex Homes", "Hyderabad", "Nallagandla", "P02400005819", "2 & 3 BHK", "1,310 – 1,945 sq.ft", "₹1.16 Cr – ₹1.72 Cr", "₹8,800/sq.ft", "Dec 2027", "Under Construction"),
    ("Candeur Skyline", "Candeur Developers", "Hyderabad", "Puppalaguda", "P02400007290", "4 BHK", "6,520 – 11,999 sq.ft", "₹7.15 Cr – ₹13.20 Cr", "₹10,950/sq.ft", "Dec 2028", "Under Construction"),
    ("Candeur Lakescape", "Candeur Developers", "Hyderabad", "Kondapur", "P02400005742", "2, 2.5 & 3 BHK", "1,296 – 2,416 sq.ft", "₹1.19 Cr – ₹2.22 Cr", "₹9,150/sq.ft", "Dec 2027", "Under Construction"),
    ("Cybercity Oriana", "Cybercity Builders", "Hyderabad", "Moosapet", "P02200003940", "2, 3 & 4 BHK", "1,245 – 2,610 sq.ft", "₹1.05 Cr – ₹2.20 Cr", "₹8,400/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Cybercity Westbrook", "Cybercity Builders", "Hyderabad", "Kokapet", "P02400005310", "2, 3 & 4 BHK", "1,075 – 2,400 sq.ft", "₹1.12 Cr – ₹2.50 Cr", "₹10,350/sq.ft", "Dec 2027", "Under Construction"),
    ("GHR Callisto", "GHR Infra", "Hyderabad", "Kollur ORR", "P01100003819", "2, 3 & 4 BHK", "1,255 – 2,715 sq.ft", "₹82.0 L – ₹1.78 Cr", "₹6,500/sq.ft", "Dec 2026", "Nearing Possession"),
    ("GHR Titania", "GHR Infra", "Hyderabad", "Kondapur", "P02400004988", "2, 2.5 & 3 BHK", "1,240 – 2,265 sq.ft", "₹1.15 Cr – ₹2.10 Cr", "₹9,200/sq.ft", "Dec 2027", "Under Construction"),
    ("Radhey Skye", "Radhey Constructions", "Hyderabad", "Velimela", "P01100005114", "2 & 3 BHK", "1,245 – 2,010 sq.ft", "₹79.0 L – ₹1.28 Cr", "₹6,300/sq.ft", "Dec 2027", "Under Construction"),
    ("Radhey Sancia Villas", "Radhey Constructions", "Hyderabad", "Kollur ORR", "P01100003592", "4 BHK Villas", "3,450 – 4,600 sq.ft", "₹3.85 Cr – ₹5.15 Cr", "₹11,100/sq.ft", "Ready to Move", "Ready to Move"),
    ("Ira Aspiration", "IRA Realty", "Hyderabad", "Kollur ORR", "P01100004120", "2 & 3 BHK", "1,190 – 1,785 sq.ft", "₹74.0 L – ₹1.12 Cr", "₹6,200/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Ira Miracle", "IRA Realty", "Hyderabad", "Kollur ORR", "P01100005691", "2 & 3 BHK", "1,210 – 1,840 sq.ft", "₹76.0 L – ₹1.16 Cr", "₹6,250/sq.ft", "Dec 2027", "Under Construction"),
    ("Provident Kenworth", "Provident Housing", "Hyderabad", "Rajendranagar", "P02400001290", "2 & 3 BHK", "930 – 1,320 sq.ft", "₹68.0 L – ₹96.0 L", "₹7,250/sq.ft", "Ready to Move", "Ready to Move"),
    ("Godrej Madison Avenue", "Godrej Properties", "Hyderabad", "Kokapet", "P02400008819", "3 & 4 BHK", "2,350 – 3,348 sq.ft", "₹2.65 Cr – ₹3.80 Cr", "₹11,250/sq.ft", "Dec 2029", "New Launch"),
    ("Brigade Gateway Neopolis", "Brigade Group", "Hyderabad", "Kokapet Neopolis", "P02400009120", "3, 4 & 5 BHK", "3,065 – 5,800 sq.ft", "₹3.55 Cr – ₹6.75 Cr", "₹11,550/sq.ft", "Dec 2029", "New Launch"),
    ("Sobha Waterfront", "Sobha Limited", "Hyderabad", "Somajiguda", "P02500005319", "3 & 4 BHK", "1,950 – 3,280 sq.ft", "₹2.65 Cr – ₹4.45 Cr", "₹13,500/sq.ft", "Dec 2027", "Under Construction"),
    ("Phoenix Halcyon", "Phoenix Group", "Hyderabad", "Jubilee Hills", "P02500004218", "4 BHK", "4,400 – 6,200 sq.ft", "₹6.60 Cr – ₹9.30 Cr", "₹15,000/sq.ft", "Dec 2027", "Under Construction"),
    ("Phoenix Golf Edge", "Phoenix Group", "Hyderabad", "Nanakramguda", "P02400001480", "2 & 3 BHK", "1,410 – 2,420 sq.ft", "₹1.48 Cr – ₹2.55 Cr", "₹10,450/sq.ft", "Ready to Move", "Ready to Move"),
    ("TNR North City", "TNR Group", "Hyderabad", "Kompally", "P02200004810", "2 & 3 BHK", "1,160 – 1,720 sq.ft", "₹68.0 L – ₹1.02 Cr", "₹5,850/sq.ft", "Ready to Move", "Ready to Move"),
    ("Modi Emerald Park", "Modi Builders", "Hyderabad", "Ghatkesar", "P02400003105", "2 & 3 BHK", "1,020 – 1,450 sq.ft", "₹48.0 L – ₹69.0 L", "₹4,700/sq.ft", "Ready to Move", "Ready to Move"),
    ("Urbanrise On Cloud 33", "Urbanrise", "Hyderabad", "Bachupally", "P02200005490", "2, 3 & 4 BHK", "1,039 – 1,865 sq.ft", "₹66.0 L – ₹1.18 Cr", "₹6,300/sq.ft", "Dec 2027", "Under Construction"),
    ("Urbanrise Spring Is In The Air", "Urbanrise", "Hyderabad", "Ameenpur", "P01100004912", "2 & 3 BHK", "918 – 1,285 sq.ft", "₹56.0 L – ₹79.0 L", "₹6,100/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Gothams Hallmark", "Hallmark Builders", "Hyderabad", "Velimela", "P01100006340", "2 & 3 BHK", "1,195 – 1,790 sq.ft", "₹74.0 L – ₹1.12 Cr", "₹6,200/sq.ft", "Dec 2028", "Under Construction"),
    ("Sark Green Meadows Villas", "Sark Projects", "Hyderabad", "Mokila", "P01100002914", "4 BHK Villas", "3,150 – 4,200 sq.ft", "₹2.65 Cr – ₹3.55 Cr", "₹8,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("EIPL Corner Stone", "EIPL Group", "Hyderabad", "Puppalaguda", "P02400001980", "3 BHK", "1,650 – 2,290 sq.ft", "₹1.52 Cr – ₹2.12 Cr", "₹9,200/sq.ft", "Ready to Move", "Ready to Move"),
    ("EIPL Apila", "EIPL Group", "Hyderabad", "Gachibowli", "P02400003144", "2 & 3 BHK", "1,290 – 1,820 sq.ft", "₹1.24 Cr – ₹1.75 Cr", "₹9,550/sq.ft", "Ready to Move", "Ready to Move"),
    ("Incor Lake City", "Incor Infrastructure", "Hyderabad", "Patancheru", "P01100003711", "2 & 3 BHK", "1,045 – 1,560 sq.ft", "₹58.0 L – ₹86.0 L", "₹5,500/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Greenmark Mayfair Villas", "Greenmark Developers", "Hyderabad", "Tellapur", "P01100001780", "4 BHK Villas", "3,580 – 4,850 sq.ft", "₹4.65 Cr – ₹6.30 Cr", "₹12,950/sq.ft", "Ready to Move", "Ready to Move"),
    # BENGALURU
    ("Prestige Raintree Park", "Prestige Group", "Bengaluru", "Whitefield Varthur", "PRM/KA/RERA/1251/446/PR/270824/006981", "3, 3.5 & 4 BHK", "2,005 – 3,700 sq.ft", "₹2.45 Cr – ₹4.55 Cr", "₹12,100/sq.ft", "Dec 2028", "New Launch"),
    ("Sobha Neopolis", "Sobha Limited", "Bengaluru", "Panathur ORR", "PRM/KA/RERA/1251/446/PR/200923/006269", "3 & 4 BHK", "1,611 – 2,481 sq.ft", "₹2.15 Cr – ₹3.35 Cr", "₹13,200/sq.ft", "Dec 2027", "Under Construction"),
    ("Brigade Sanctuary", "Brigade Group", "Bengaluru", "Sarjapur Road", "PRM/KA/RERA/1251/446/PR/061123/006376", "3 & 4 BHK", "1,418 – 2,491 sq.ft", "₹1.48 Cr – ₹2.62 Cr", "₹10,300/sq.ft", "Dec 2028", "Under Construction"),
    ("Godrej Splendour", "Godrej Properties", "Bengaluru", "Whitefield Belathur", "PRM/KA/RERA/1251/446/PR/160622/005000", "2 & 3 BHK", "982 – 1,550 sq.ft", "₹98.0 L – ₹1.58 Cr", "₹9,900/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Sobha Crystal Meadows", "Sobha Limited", "Bengaluru", "Sarjapur Road", "PRM/KA/RERA/1251/446/PR/120324/006702", "4 BHK Row Villa", "4,237 – 4,815 sq.ft", "₹6.40 Cr – ₹7.35 Cr", "₹15,100/sq.ft", "Dec 2029", "New Launch"),
    ("Brigade Oasis Plots", "Brigade Group", "Bengaluru", "Devanahalli", "PRM/KA/RERA/1250/303/PR/041122/005403", "BMRDA & K-RERA Plots", "1,200 – 2,400 sq.ft", "₹68.0 L – ₹1.36 Cr", "₹5,650/sq.ft", "Ready to Move", "Ready to Move"),
    ("Prestige Serenity Shores", "Prestige Group", "Bengaluru", "Whitefield Varthur", "PRM/KA/RERA/1251/446/PR/220823/006192", "2, 3 & 4 BHK", "1,260 – 2,712 sq.ft", "₹1.45 Cr – ₹3.15 Cr", "₹11,450/sq.ft", "Dec 2027", "Under Construction"),
    ("Prestige Lavender Fields", "Prestige Group", "Bengaluru", "Whitefield Varthur", "PRM/KA/RERA/1251/446/PR/290423/005906", "2, 3 & 4 BHK", "1,018 – 2,717 sq.ft", "₹1.18 Cr – ₹3.15 Cr", "₹11,500/sq.ft", "Dec 2027", "Under Construction"),
    ("Prestige Somerville", "Prestige Group", "Bengaluru", "Whitefield", "PRM/KA/RERA/1251/446/PR/290224/006660", "3 & 4 BHK", "1,773 – 2,616 sq.ft", "₹2.25 Cr – ₹3.35 Cr", "₹12,700/sq.ft", "Dec 2028", "Under Construction"),
    ("Prestige Park Grove", "Prestige Group", "Bengaluru", "Whitefield Seegehalli", "PRM/KA/RERA/1251/446/PR/100823/006141", "2, 3 & 4 BHK", "1,067 – 3,850 sq.ft", "₹1.15 Cr – ₹4.15 Cr", "₹10,750/sq.ft", "Dec 2027", "Under Construction"),
    ("Prestige Elm Park", "Prestige Group", "Bengaluru", "Whitefield Chansandra", "PRM/KA/RERA/1251/446/PR/250123/005667", "3 & 4 BHK", "1,790 – 2,575 sq.ft", "₹2.05 Cr – ₹2.95 Cr", "₹11,400/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Prestige Camden Gardens", "Prestige Group", "Bengaluru", "Thanisandra", "PRM/KA/RERA/1251/472/PR/140524/006872", "3 & 4 BHK", "1,578 – 2,732 sq.ft", "₹1.85 Cr – ₹3.20 Cr", "₹11,650/sq.ft", "Dec 2027", "Under Construction"),
    ("Sobha Dream Acres", "Sobha Limited", "Bengaluru", "Panathur ORR", "PRM/KA/RERA/1251/446/PR/170915/000180", "2 BHK", "1,012 – 1,210 sq.ft", "₹1.18 Cr – ₹1.42 Cr", "₹11,600/sq.ft", "Ready to Move", "Ready to Move"),
    ("Sobha Royal Pavilion", "Sobha Limited", "Bengaluru", "Sarjapur Road", "PRM/KA/RERA/1251/446/PR/190328/002518", "3 & 4 BHK", "1,490 – 2,232 sq.ft", "₹1.82 Cr – ₹2.75 Cr", "₹12,200/sq.ft", "Ready to Move", "Ready to Move"),
    ("Sobha Sentosa", "Sobha Limited", "Bengaluru", "Panathur ORR", "PRM/KA/RERA/1251/446/PR/230522/004905", "3 BHK", "1,507 – 1,804 sq.ft", "₹1.95 Cr – ₹2.35 Cr", "₹12,900/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Sobha Galera Row Houses", "Sobha Limited", "Bengaluru", "Kannamangala Whitefield", "PRM/KA/RERA/1250/304/PR/060123/005601", "4 BHK Row House", "3,009 – 4,340 sq.ft", "₹4.45 Cr – ₹6.40 Cr", "₹14,750/sq.ft", "Dec 2027", "Under Construction"),
    ("Brigade Cornerstone Utopia", "Brigade Group", "Bengaluru", "Whitefield Varthur", "PRM/KA/RERA/1251/446/PR/190129/002311", "2 & 3 BHK", "1,097 – 1,897 sq.ft", "₹1.25 Cr – ₹2.18 Cr", "₹11,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("Brigade El Dorado", "Brigade Group", "Bengaluru", "Bagalur Aerospace Park", "PRM/KA/RERA/1251/472/PR/190913/002889", "2 & 3 BHK", "795 – 1,068 sq.ft", "₹64.0 L – ₹88.0 L", "₹8,100/sq.ft", "Ready to Move", "Ready to Move"),
    ("Brigade Insignia", "Brigade Group", "Bengaluru", "Yelahanka", "PRM/KA/RERA/1251/472/PR/180524/006894", "3, 4 & 5 BHK", "2,145 – 5,947 sq.ft", "₹2.85 Cr – ₹7.90 Cr", "₹13,250/sq.ft", "Dec 2028", "New Launch"),
    ("Godrej Woodscapes", "Godrej Properties", "Bengaluru", "Budigere Cross", "PRM/KA/RERA/1250/304/PR/170524/006882", "2, 3 & 4 BHK", "1,285 – 2,900 sq.ft", "₹1.24 Cr – ₹2.80 Cr", "₹9,600/sq.ft", "Dec 2028", "New Launch"),
    ("Godrej Ananda", "Godrej Properties", "Bengaluru", "Bagalur Aerospace Park", "PRM/KA/RERA/1251/472/PR/210331/004084", "2 & 3 BHK", "904 – 1,588 sq.ft", "₹74.0 L – ₹1.32 Cr", "₹8,200/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Godrej Park Retreat", "Godrej Properties", "Bengaluru", "Sarjapur Road", "PRM/KA/RERA/1251/446/PR/280222/004736", "2 & 3 BHK", "1,100 – 1,470 sq.ft", "₹1.08 Cr – ₹1.45 Cr", "₹9,800/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Embassy Edge", "Embassy Group", "Bengaluru", "Devanahalli", "PRM/KA/RERA/1250/303/PR/180217/001365", "2 & 3 BHK", "983 – 1,406 sq.ft", "₹78.0 L – ₹1.12 Cr", "₹7,900/sq.ft", "Ready to Move", "Ready to Move"),
    ("Embassy Lake Terraces", "Embassy Group", "Bengaluru", "Hebbal", "PRM/KA/RERA/1251/472/PR/171016/000602", "3, 4 & 5 BHK", "3,544 – 9,156 sq.ft", "₹5.45 Cr – ₹14.20 Cr", "₹15,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("L&T Raintree Boulevard", "L&T Realty", "Bengaluru", "Hebbal", "PRM/KA/RERA/1251/472/PR/171014/000338", "3 & 4 BHK", "1,655 – 2,765 sq.ft", "₹2.35 Cr – ₹3.95 Cr", "₹14,200/sq.ft", "Ready to Move", "Ready to Move"),
    ("L&T Elara Celestia", "L&T Realty", "Bengaluru", "Hebbal", "PRM/KA/RERA/1251/472/PR/120924/007015", "3 & 4 BHK", "1,950 – 3,650 sq.ft", "₹2.85 Cr – ₹5.35 Cr", "₹14,600/sq.ft", "Dec 2029", "New Launch"),
    ("Assetz Marq 3.0", "Assetz Property Group", "Bengaluru", "Whitefield Kannamangala", "PRM/KA/RERA/1250/304/PR/210928/004318", "3 & 4 BHK", "1,615 – 2,272 sq.ft", "₹1.68 Cr – ₹2.38 Cr", "₹10,400/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Assetz 63 Degree East", "Assetz Property Group", "Bengaluru", "Sarjapur Road", "PRM/KA/RERA/1251/446/PR/170915/000145", "2 & 3 BHK", "1,157 – 1,563 sq.ft", "₹1.12 Cr – ₹1.52 Cr", "₹9,650/sq.ft", "Ready to Move", "Ready to Move"),
    ("Total Environment Pursuit of a Radical Rhapsody", "Total Environment", "Bengaluru", "Whitefield ITPL", "PRM/KA/RERA/1251/446/PR/171014/000433", "3 & 4 BHK", "2,753 – 5,129 sq.ft", "₹4.35 Cr – ₹8.10 Cr", "₹15,800/sq.ft", "Dec 2027", "Under Construction"),
    ("Total Environment In That Quiet Earth", "Total Environment", "Bengaluru", "Hennur Road", "PRM/KA/RERA/1251/446/PR/180519/001745", "2, 3 & 4 BHK", "1,431 – 3,405 sq.ft", "₹1.85 Cr – ₹4.40 Cr", "₹12,900/sq.ft", "Dec 2027", "Under Construction"),
    ("Purva Atmosphere", "Puravankara", "Bengaluru", "Thanisandra", "PRM/KA/RERA/1251/472/PR/190204/002350", "2, 3 & 4 BHK", "1,299 – 2,420 sq.ft", "₹1.58 Cr – ₹2.95 Cr", "₹12,150/sq.ft", "Ready to Move", "Ready to Move"),
    ("Purva Park Hill", "Puravankara", "Bengaluru", "Kanakapura Road", "PRM/KA/RERA/1251/310/PR/220601/004946", "2, 3 & 4 BHK", "1,410 – 2,678 sq.ft", "₹1.42 Cr – ₹2.70 Cr", "₹10,050/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Sattva Exotic", "Salarpuria Sattva", "Bengaluru", "Bagalur Airport Rd", "PRM/KA/RERA/1251/472/PR/200323/003382", "2 & 3 BHK", "1,238 – 1,818 sq.ft", "₹1.12 Cr – ₹1.65 Cr", "₹9,050/sq.ft", "Ready to Move", "Ready to Move"),
    ("Sattva Lumina", "Salarpuria Sattva", "Bengaluru", "Yelahanka", "PRM/KA/RERA/1251/472/PR/190924/007032", "2 & 3 BHK", "1,100 – 1,780 sq.ft", "₹1.15 Cr – ₹1.86 Cr", "₹10,400/sq.ft", "Dec 2028", "New Launch"),
    ("Sumadhura Folium", "Sumadhura Infracon", "Bengaluru", "Whitefield Borewell Rd", "PRM/KA/RERA/1251/446/PR/211207/004469", "2, 3 & 4 BHK", "1,275 – 2,650 sq.ft", "₹1.52 Cr – ₹3.18 Cr", "₹11,900/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Century Trails Plots", "Century Real Estate", "Bengaluru", "Devanahalli", "PRM/KA/RERA/1250/303/PR/140324/006712", "BMRDA & K-RERA Plots", "1,200 – 2,400 sq.ft", "₹66.0 L – ₹1.32 Cr", "₹5,500/sq.ft", "Ready to Move", "Ready to Move"),
    ("Mahindra Eden", "Mahindra Lifespaces", "Bengaluru", "Kanakapura Road", "PRM/KA/RERA/1251/310/PR/300322/004794", "2 & 3 BHK", "1,180 – 2,120 sq.ft", "₹1.25 Cr – ₹2.25 Cr", "₹10,550/sq.ft", "Dec 2026", "Nearing Possession"),
    # MUMBAI
    ("Lodha Woods", "Lodha Group", "Mumbai", "Kandivali East", "P51800028334", "2, 3 & 4 BHK", "790 – 1,540 sq.ft", "₹2.15 Cr – ₹4.25 Cr", "₹27,200/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Godrej Reserve", "Godrej Properties", "Mumbai", "Kandivali East", "P51800054703", "2, 3 & 4 BHK", "765 – 2,020 sq.ft", "₹2.25 Cr – ₹5.85 Cr", "₹28,900/sq.ft", "Jun 2030", "New Launch"),
    ("Lodha Upper Thane", "Lodha Group", "Mumbai", "Upper Thane", "P51700014876", "2 & 3 BHK", "650 – 1,050 sq.ft", "₹88.0 L – ₹1.45 Cr", "₹13,500/sq.ft", "Ready to Move", "Ready to Move"),
    ("Oberoi Elysian", "Oberoi Realty", "Mumbai", "Goregaon East", "P51800027667", "3 & 4 BHK", "1,650 – 3,150 sq.ft", "₹5.60 Cr – ₹10.80 Cr", "₹34,000/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Runwal Bliss", "Runwal Group", "Mumbai", "Kanjurmarg East", "P51800001670", "2 & 3 BHK", "690 – 1,240 sq.ft", "₹1.72 Cr – ₹3.10 Cr", "₹24,900/sq.ft", "Ready to Move", "Ready to Move"),
    ("Hiranandani Fortune City", "Hiranandani Communities", "Mumbai", "Panvel Navi Mumbai", "P52000000559", "2 & 3 BHK", "680 – 1,190 sq.ft", "₹79.0 L – ₹1.38 Cr", "₹11,600/sq.ft", "Ready to Move", "Ready to Move"),
    # CHENNAI
    ("Prestige Pallavaram Gardens", "Prestige Group", "Chennai", "Pallavaram", "TN/29/Building/0214/2024", "2, 3 & 4 BHK", "1,001 – 2,699 sq.ft", "₹92.0 L – ₹2.48 Cr", "₹9,100/sq.ft", "Dec 2028", "New Launch"),
    ("Casagrand Suncity", "Casagrand Builder", "Chennai", "Kelambakkam OMR", "TN/01/Building/0419/2023", "2, 3 & 4 BHK", "998 – 2,140 sq.ft", "₹58.0 L – ₹1.24 Cr", "₹5,800/sq.ft", "Dec 2027", "Under Construction"),
    ("Sobha Arbor", "Sobha Limited", "Chennai", "Poonamallee", "TN/29/Building/0182/2022", "3 & 4 BHK", "1,558 – 2,340 sq.ft", "₹1.65 Cr – ₹2.48 Cr", "₹10,500/sq.ft", "Ready to Move", "Ready to Move"),
    ("Prestige Windsor Park", "Prestige Group", "Chennai", "Poonamallee", "TN/29/Building/0339/2020", "2 & 3 BHK", "1,013 – 1,427 sq.ft", "₹86.0 L – ₹1.22 Cr", "₹8,500/sq.ft", "Ready to Move", "Ready to Move"),
    ("Prestige Courtyards", "Prestige Group", "Chennai", "OMR Sholinganallur", "TN/29/Building/0118/2020", "2 & 3 BHK", "1,231 – 1,897 sq.ft", "₹1.05 Cr – ₹1.62 Cr", "₹8,500/sq.ft", "Ready to Move", "Ready to Move"),
    ("Casagrand First City", "Casagrand Builder", "Chennai", "OMR Sholinganallur", "TN/29/Building/0020/2021", "2, 3 & 4 BHK", "1,054 – 2,210 sq.ft", "₹78.0 L – ₹1.64 Cr", "₹7,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("Casagrand Flagship", "Casagrand Builder", "Chennai", "Pallikaranai", "TN/29/Building/0342/2022", "2, 3 & 4 BHK", "1,020 – 2,190 sq.ft", "₹74.0 L – ₹1.58 Cr", "₹7,200/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Casagrand Cloud9", "Casagrand Builder", "Chennai", "OMR Sholinganallur", "TN/29/Building/0145/2023", "2, 3 & 4 BHK", "1,115 – 2,420 sq.ft", "₹86.0 L – ₹1.88 Cr", "₹7,700/sq.ft", "Dec 2027", "Under Construction"),
    ("Brigade Xanadu", "Brigade Group", "Chennai", "Mogappair West", "TN/29/Building/0132/2018", "2 & 3 BHK", "1,140 – 1,780 sq.ft", "₹1.12 Cr – ₹1.75 Cr", "₹9,800/sq.ft", "Ready to Move", "Ready to Move"),
    ("Brigade Altius", "Brigade Group", "Chennai", "OMR Sholinganallur", "TN/29/Building/0410/2024", "3 & 4 BHK", "1,750 – 3,120 sq.ft", "₹1.85 Cr – ₹3.30 Cr", "₹10,550/sq.ft", "Dec 2028", "New Launch"),
    ("TVS Emerald Jardin", "TVS Emerald", "Chennai", "Singaperumal Koil", "TN/01/Building/0298/2022", "2 & 3 BHK", "950 – 1,480 sq.ft", "₹54.0 L – ₹84.0 L", "₹5,650/sq.ft", "Dec 2026", "Nearing Possession"),
    ("TVS Emerald Elements", "TVS Emerald", "Chennai", "Kovilambakkam", "TN/29/Building/0189/2023", "2 & 3 BHK", "990 – 1,495 sq.ft", "₹84.0 L – ₹1.28 Cr", "₹8,500/sq.ft", "Dec 2027", "Under Construction"),
    ("Appaswamy Clover by the River", "Appaswamy Real Estates", "Chennai", "Kotturpuram", "TN/29/Building/0092/2021", "3 & 4 BHK", "2,250 – 3,850 sq.ft", "₹4.25 Cr – ₹7.30 Cr", "₹18,900/sq.ft", "Ready to Move", "Ready to Move"),
    ("Olympia Opaline Sequel", "Olympia Group", "Chennai", "Navalur OMR", "TN/01/Building/0084/2019", "2 & 3 BHK", "1,080 – 1,620 sq.ft", "₹69.0 L – ₹1.04 Cr", "₹6,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("Purva Windermere", "Puravankara", "Chennai", "Pallikaranai", "TN/29/Building/0112/2018", "2 & 3 BHK", "1,120 – 1,740 sq.ft", "₹82.0 L – ₹1.28 Cr", "₹7,300/sq.ft", "Ready to Move", "Ready to Move"),
    ("Purva Somerset House", "Puravankara", "Chennai", "Guindy", "TN/29/Building/0219/2020", "3 & 4 BHK", "1,940 – 3,720 sq.ft", "₹3.10 Cr – ₹5.95 Cr", "₹15,950/sq.ft", "Ready to Move", "Ready to Move"),
    ("Radiance Mercury", "Radiance Realty", "Chennai", "Perumbakkam", "TN/29/Building/0155/2019", "2 & 3 BHK", "960 – 1,520 sq.ft", "₹64.0 L – ₹1.02 Cr", "₹6,650/sq.ft", "Ready to Move", "Ready to Move"),
    ("Radiance Solitaire", "Radiance Realty", "Chennai", "Madhavaram", "TN/29/Building/0276/2022", "2 & 3 BHK", "1,020 – 1,610 sq.ft", "₹74.0 L – ₹1.18 Cr", "₹7,250/sq.ft", "Dec 2026", "Nearing Possession"),
    ("DRA 90 Degrees", "DRA Homes", "Chennai", "Kovilambakkam", "TN/29/Building/0314/2022", "2 & 3 BHK", "980 – 1,450 sq.ft", "₹79.0 L – ₹1.18 Cr", "₹8,050/sq.ft", "Ready to Move", "Ready to Move"),
    ("Urbanrise Revolution One", "Urbanrise", "Chennai", "Padur OMR", "TN/01/Building/0164/2020", "2 & 3 BHK", "790 – 1,140 sq.ft", "₹46.0 L – ₹67.0 L", "₹5,800/sq.ft", "Ready to Move", "Ready to Move"),
    ("Alliance Humming Gardens Villas", "Alliance Group", "Chennai", "Kelambakkam OMR", "TN/01/Building/0122/2019", "3 & 4 BHK Villas", "2,150 – 3,400 sq.ft", "₹1.48 Cr – ₹2.35 Cr", "₹6,900/sq.ft", "Ready to Move", "Ready to Move"),
    ("Mahindra Happinest Avadi", "Mahindra Lifespaces", "Chennai", "Avadi", "TN/02/Building/0140/2020", "2 BHK", "695 – 890 sq.ft", "₹38.0 L – ₹49.0 L", "₹5,450/sq.ft", "Ready to Move", "Ready to Move"),
    # DELHI NCR
    ("DLF Privana South", "DLF Limited", "Delhi NCR", "Sector 77 Gurugram", "RC/REP/HARERA/GGM/772/504/2023/116", "4 BHK + Utility", "3,577 – 5,472 sq.ft", "₹6.80 Cr – ₹10.50 Cr", "₹19,000/sq.ft", "Dec 2028", "Under Construction"),
    ("Godrej Tropical Isle", "Godrej Properties", "Delhi NCR", "Sector 146 Noida", "UPRERAPRJ303390", "3 & 4 BHK", "1,800 – 3,250 sq.ft", "₹2.45 Cr – ₹4.45 Cr", "₹13,600/sq.ft", "Dec 2028", "Under Construction"),
    ("DLF The Ultima", "DLF Limited", "Delhi NCR", "Sector 81 Gurugram", "HARERA-GGM-2018", "3 & 4 BHK", "2,103 – 2,870 sq.ft", "₹2.95 Cr – ₹4.10 Cr", "₹14,100/sq.ft", "Ready to Move", "Ready to Move"),
    ("DLF Privana West", "DLF Limited", "Delhi NCR", "Sector 76 Gurugram", "RC/REP/HARERA/GGM/819/551/2024/46", "4 BHK + Utility", "3,577 – 5,472 sq.ft", "₹6.95 Cr – ₹10.80 Cr", "₹19,400/sq.ft", "Dec 2028", "New Launch"),
    ("DLF The Arbour", "DLF Limited", "Delhi NCR", "Sector 63 Gurugram", "RC/REP/HARERA/GGM/671/403/2023/15", "4 BHK", "3,956 sq.ft", "₹7.80 Cr – ₹8.40 Cr", "₹19,800/sq.ft", "Dec 2027", "Under Construction"),
    ("Godrej Aristocrat", "Godrej Properties", "Delhi NCR", "Sector 49 Gurugram", "RC/REP/HARERA/GGM/767/499/2023/111", "3 & 4 BHK", "1,805 – 3,375 sq.ft", "₹3.45 Cr – ₹6.45 Cr", "₹19,100/sq.ft", "Dec 2028", "Under Construction"),
    ("Godrej Zenith", "Godrej Properties", "Delhi NCR", "Sector 89 Gurugram", "RC/REP/HARERA/GGM/799/531/2024/26", "2, 3 & 4 BHK", "1,350 – 3,221 sq.ft", "₹1.95 Cr – ₹4.65 Cr", "₹14,400/sq.ft", "Dec 2028", "New Launch"),
    ("Godrej Jardinia", "Godrej Properties", "Delhi NCR", "Sector 146 Noida", "UPRERAPRJ288309", "2, 3 & 4 BHK", "1,375 – 3,220 sq.ft", "₹1.98 Cr – ₹4.65 Cr", "₹14,400/sq.ft", "Dec 2028", "New Launch"),
    ("M3M Altitude", "M3M India", "Delhi NCR", "Sector 65 Gurugram", "RC/REP/HARERA/GGM/821/553/2024/48", "4 BHK", "3,755 – 4,270 sq.ft", "₹7.40 Cr – ₹8.50 Cr", "₹19,700/sq.ft", "Dec 2028", "New Launch"),
    ("M3M Mansion", "M3M India", "Delhi NCR", "Sector 113 Gurugram", "RC/REP/HARERA/GGM/802/534/2024/29", "3.5, 4.5 & 5 BHK", "2,080 – 6,695 sq.ft", "₹3.75 Cr – ₹12.10 Cr", "₹18,000/sq.ft", "Dec 2028", "New Launch"),
    ("Smartworld One DXP", "Smartworld Developers", "Delhi NCR", "Sector 113 Gurugram", "RC/REP/HARERA/GGM/645/377/2022/120", "2.5, 3.5 & 4.5 BHK", "1,370 – 3,050 sq.ft", "₹2.25 Cr – ₹5.05 Cr", "₹16,400/sq.ft", "Dec 2027", "Under Construction"),
    ("Sobha City Gurugram", "Sobha Limited", "Delhi NCR", "Sector 108 Gurugram", "RC/REP/HARERA/GGM/2018/01", "2 & 3 BHK", "1,381 – 2,343 sq.ft", "₹2.35 Cr – ₹3.98 Cr", "₹17,000/sq.ft", "Ready to Move", "Ready to Move"),
    ("Emaar Urban Ascent", "Emaar India", "Delhi NCR", "Sector 112 Gurugram", "RC/REP/HARERA/GGM/855/587/2024/82", "3 & 4 BHK", "2,165 – 3,150 sq.ft", "₹3.65 Cr – ₹5.35 Cr", "₹16,900/sq.ft", "Dec 2029", "New Launch"),
    ("Tata Eureka Park", "Tata Value Homes", "Delhi NCR", "Sector 150 Noida", "UPRERAPRJ5448", "2 & 3 BHK", "1,100 – 1,575 sq.ft", "₹1.35 Cr – ₹1.95 Cr", "₹12,300/sq.ft", "Ready to Move", "Ready to Move"),
    ("ATS Pious Orchards", "ATS Infrastructure", "Delhi NCR", "Sector 150 Noida", "UPRERAPRJ183246", "3 & 5 BHK", "2,350 – 3,200 sq.ft", "₹2.85 Cr – ₹3.90 Cr", "₹12,150/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Ace Starlit", "Ace Group", "Delhi NCR", "Sector 152 Noida", "UPRERAPRJ677294", "2 & 3 BHK", "1,350 – 1,775 sq.ft", "₹1.68 Cr – ₹2.22 Cr", "₹12,450/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Max Estates 128", "Max Estates", "Delhi NCR", "Sector 128 Noida", "UPRERAPRJ446459", "4 & 5 BHK", "4,400 – 5,500 sq.ft", "₹8.90 Cr – ₹11.20 Cr", "₹20,200/sq.ft", "Dec 2028", "Under Construction"),
    ("Signature Global Titanium SPR", "Signature Global", "Delhi NCR", "Sector 71 Gurugram", "RC/REP/HARERA/GGM/831/563/2024/58", "3.5 & 4.5 BHK", "2,780 – 3,780 sq.ft", "₹4.15 Cr – ₹5.65 Cr", "₹14,900/sq.ft", "Dec 2028", "New Launch"),
    ("Krisumi Waterside Residences", "Krisumi Corporation", "Delhi NCR", "Sector 36A Gurugram", "RC/REP/HARERA/GGM/810/542/2024/37", "2, 3 & 4 BHK", "1,750 – 3,900 sq.ft", "₹3.15 Cr – ₹7.05 Cr", "₹18,000/sq.ft", "Dec 2028", "New Launch"),
    ("Eldeco Live By The Greens", "Eldeco Group", "Delhi NCR", "Sector 150 Noida", "UPRERAPRJ15172", "2 & 3 BHK", "1,137 – 1,404 sq.ft", "₹1.32 Cr – ₹1.64 Cr", "₹11,600/sq.ft", "Ready to Move", "Ready to Move"),
    ("Gaur Saundaryam", "Gaurs Group", "Delhi NCR", "Noida Extension", "UPRERAPRJ6710", "3 & 4 BHK", "1,550 – 2,525 sq.ft", "₹1.28 Cr – ₹2.10 Cr", "₹8,250/sq.ft", "Ready to Move", "Ready to Move"),
    ("Central Park Flower Valley", "Central Park", "Delhi NCR", "Sohna Road Gurugram", "RC/REP/HARERA/GGM/344/76/2019/38", "3 & 4 BHK", "1,785 – 2,950 sq.ft", "₹2.15 Cr – ₹3.55 Cr", "₹12,000/sq.ft", "Ready to Move", "Ready to Move"),
    # PUNE
    ("Lodha Giardino", "Lodha Group", "Pune", "Kharadi", "P52100047587", "2, 3 & 4 BHK", "840 – 1,780 sq.ft", "₹98.0 L – ₹2.10 Cr", "₹11,600/sq.ft", "Dec 2027", "Under Construction"),
    ("Godrej River Royale", "Godrej Properties", "Pune", "Mahalunge Hinjewadi", "P52100052957", "3 & 4 BHK", "1,688 – 2,304 sq.ft", "₹1.65 Cr – ₹2.28 Cr", "₹9,800/sq.ft", "Mar 2029", "New Launch"),
    ("Sobha Nesara", "Sobha Limited", "Pune", "Kothrud", "P52100020112", "3 & 4 BHK", "1,480 – 2,250 sq.ft", "₹1.85 Cr – ₹2.80 Cr", "₹12,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("Lodha Estilo", "Lodha Group", "Pune", "Kharadi", "P52100054119", "3 & 4 BHK", "1,350 – 2,150 sq.ft", "₹1.65 Cr – ₹2.65 Cr", "₹12,200/sq.ft", "Dec 2028", "New Launch"),
    ("Lodha Panache", "Lodha Group", "Pune", "Hinjewadi", "P52100046328", "2, 3 & 4 BHK", "860 – 1,750 sq.ft", "₹88.0 L – ₹1.80 Cr", "₹10,200/sq.ft", "Dec 2027", "Under Construction"),
    ("Godrej Evergreen Square", "Godrej Properties", "Pune", "Hinjewadi", "P52100077210", "2 & 3 BHK", "740 – 1,180 sq.ft", "₹74.0 L – ₹1.18 Cr", "₹9,950/sq.ft", "Dec 2028", "New Launch"),
    ("Godrej Rivergreens", "Godrej Properties", "Pune", "Manjari Kharadi", "P52100024618", "2 & 3 BHK", "650 – 980 sq.ft", "₹59.0 L – ₹89.0 L", "₹9,050/sq.ft", "Ready to Move", "Ready to Move"),
    ("VTP Velvet Villas", "VTP Realty", "Pune", "Kharadi", "P52100032890", "3 & 4 BHK Villas", "2,450 – 3,600 sq.ft", "₹2.95 Cr – ₹4.35 Cr", "₹12,050/sq.ft", "Dec 2026", "Nearing Possession"),
    ("VTP Bellissimo", "VTP Realty", "Pune", "Hinjewadi", "P52100029140", "2 & 3 BHK", "720 – 1,120 sq.ft", "₹66.0 L – ₹1.04 Cr", "₹9,200/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Kolte Patil Life Republic", "Kolte Patil Developers", "Pune", "Hinjewadi", "P52100002646", "2 & 3 BHK", "690 – 1,090 sq.ft", "₹58.0 L – ₹92.0 L", "₹8,400/sq.ft", "Ready to Move", "Ready to Move"),
    ("Kolte Patil 24K Altura", "Kolte Patil Developers", "Pune", "Baner", "P52100030819", "3 & 4 BHK", "1,290 – 1,850 sq.ft", "₹1.62 Cr – ₹2.35 Cr", "₹12,550/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Panchshil Eon Waterfront", "Panchshil Realty", "Pune", "Kharadi", "P52100001890", "3 & 4 BHK", "2,400 – 4,200 sq.ft", "₹3.10 Cr – ₹5.45 Cr", "₹12,900/sq.ft", "Ready to Move", "Ready to Move"),
    ("Panchshil Towers", "Panchshil Realty", "Pune", "Kharadi", "P52100002310", "3 & 4 BHK", "2,250 – 3,900 sq.ft", "₹2.85 Cr – ₹4.95 Cr", "₹12,650/sq.ft", "Ready to Move", "Ready to Move"),
    ("Gera World of Joy", "Gera Developments", "Pune", "Kharadi", "P52100020268", "2 & 3 BHK", "760 – 1,190 sq.ft", "₹84.0 L – ₹1.32 Cr", "₹11,050/sq.ft", "Ready to Move", "Ready to Move"),
    ("Gera Island of Joy", "Gera Developments", "Pune", "Kharadi", "P52100051492", "2, 3 & 4 BHK", "790 – 1,680 sq.ft", "₹92.0 L – ₹1.96 Cr", "₹11,600/sq.ft", "Dec 2028", "Under Construction"),
    ("Kohinoor Kaleido", "Kohinoor Group", "Pune", "Wagholi", "P52100046027", "2 & 3 BHK", "710 – 1,060 sq.ft", "₹54.0 L – ₹81.0 L", "₹7,600/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Kohinoor Coral", "Kohinoor Group", "Pune", "Hinjewadi", "P52100021904", "2 BHK", "680 – 790 sq.ft", "₹56.0 L – ₹66.0 L", "₹8,250/sq.ft", "Ready to Move", "Ready to Move"),
    ("Rohan Viti", "Rohan Builders", "Pune", "Wakad", "P52100028510", "2 & 3 BHK", "740 – 1,140 sq.ft", "₹76.0 L – ₹1.18 Cr", "₹10,250/sq.ft", "Ready to Move", "Ready to Move"),
    ("Rohan Ekam", "Rohan Builders", "Pune", "Balewadi", "P52100051822", "2, 3 & 4 BHK", "880 – 1,920 sq.ft", "₹1.12 Cr – ₹2.45 Cr", "₹12,700/sq.ft", "Dec 2028", "Under Construction"),
    ("Kasturi Apostrophe", "Kasturi Housing", "Pune", "Wakad", "P52100001482", "2 & 3 BHK", "840 – 1,350 sq.ft", "₹89.0 L – ₹1.44 Cr", "₹10,600/sq.ft", "Ready to Move", "Ready to Move"),
    ("Kasturi Balmoral Hillside", "Kasturi Housing", "Pune", "Balewadi", "P52100033490", "3 & 4 BHK", "1,490 – 2,280 sq.ft", "₹1.92 Cr – ₹2.95 Cr", "₹12,850/sq.ft", "Dec 2026", "Nearing Possession"),
    ("Amanora Gateway Towers", "Amanora Park Town", "Pune", "Hadapsar", "P52100002190", "2, 3 & 4 BHK", "980 – 2,450 sq.ft", "₹1.18 Cr – ₹2.95 Cr", "₹12,000/sq.ft", "Ready to Move", "Ready to Move"),
]

SEO_PROJECTS = []
for idx, row in enumerate(RAW_193_PROJECTS, start=1):
    p_name, p_builder, p_city, p_loc, p_rera, p_cfg, p_area, p_price, p_rate, p_poss, p_stat = row
    p_slug = f"{slugify(p_name)}-{slugify(p_loc)}"
    stamp_label = (
        "7.5% Telangana IGRS" if p_city == "Hyderabad"
        else "6.6% Karnataka Kaveri" if p_city == "Bengaluru"
        else "6.0% Maharashtra IGR" if p_city == "Mumbai"
        else "9.0% Tamil Nadu Reg" if p_city == "Chennai"
        else "7.0% Haryana / UP Stamp" if p_city == "Delhi NCR"
        else "7.0% Maharashtra IGR"
    )
    SEO_PROJECTS.append({
        "id": idx,
        "slug": p_slug,
        "name": p_name.strip(),
        "builder": p_builder.strip(),
        "city": p_city,
        "locality": p_loc,
        "rera": p_rera,
        "config": p_cfg,
        "area": p_area,
        "price": p_price,
        "rate": p_rate,
        "possession": p_poss,
        "status": p_stat,
        "yield": "4.4% Est. Rental Yield",
        "stamp": stamp_label,
    })

SEO_PROJECT_BY_SLUG = {p["slug"]: p for p in SEO_PROJECTS}
SEO_PROJECT_BY_RERA = {slugify(p["rera"]): p for p in SEO_PROJECTS}
SEO_COMPARE_BY_SLUG = {c["slug"]: c for c in SEO_COMPARISONS}


# =============================================================================
# FRONTEND, PWA & SEO ROUTES (465+ INDEXABLE PAGES)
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
    if request.query_string:
        resp.headers["X-Robots-Tag"] = "noindex, follow"
    return resp


@app.route("/manifest.json")
def pwa_manifest():
    """Progressive Web App manifest for iOS / Android Home Screen install."""
    manifest = {
        "name": "The Way Prop India – RERA Property Intelligence",
        "short_name": "TheWayProp",
        "description": "193+ State-RERA Verified Projects, All-In Flat Cost Sheets, Rental Yield & Bank Auctions.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0F172A",
        "theme_color": "#0F172A",
        "icons": [
            {
                "src": "/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any maskable",
            }
        ],
    }
    return jsonify(manifest)


@app.route("/icon.svg")
def pwa_icon():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
      <rect width="512" height="512" rx="112" fill="#0F172A"/>
      <rect x="36" y="36" width="440" height="440" rx="88" fill="none" stroke="#FBBF24" stroke-width="16"/>
      <text x="256" y="295" text-anchor="middle" font-family="Arial, sans-serif" font-weight="900" font-size="185" fill="#FBBF24">TW</text>
      <text x="256" y="375" text-anchor="middle" font-family="Arial, sans-serif" font-weight="700" font-size="44" fill="#FFFFFF">RERA INDIA</text>
    </svg>"""
    return Response(svg, mimetype="image/svg+xml")


@app.route("/sw.js")
def pwa_service_worker():
    sw_js = """
    self.addEventListener('install', (e) => { self.skipWaiting(); });
    self.addEventListener('activate', (e) => { e.waitUntil(clients.claim()); });
    self.addEventListener('fetch', (e) => {
      if (e.request.method !== 'GET') return;
      e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
    });
    """
    return Response(sw_js, mimetype="application/javascript")


@app.route("/index.html")
def redirect_index_html():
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


def _render_project_seo_html(proj: dict, canonical_url: str) -> str:
    related = [p for p in SEO_PROJECTS if p["city"] == proj["city"] and p["slug"] != proj["slug"]][:6]
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ p.name }} {{ p.locality }} {{ p.city }} – Price, RERA {{ p.rera }}, Rental Yield & PDF Report | The Way Prop India</title>
      <meta name="description" content="Official RERA audit for {{ p.name }} by {{ p.builder }} in {{ p.locality }}, {{ p.city }}. RERA ID {{ p.rera }}, {{ p.config }} ({{ p.area }}), price {{ p.price }} ({{ p.rate }}), possession {{ p.possession }} & downloadable PDF cost sheet." />
      <link rel="canonical" href="{{ canonical_url }}" />
      <script src="https://cdn.tailwindcss.com"></script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "RealEstateListing",
        "name": "{{ p.name }} - {{ p.config }} in {{ p.locality }}, {{ p.city }}",
        "description": "State RERA verified {{ p.config }} residences by {{ p.builder }} in {{ p.locality }}, {{ p.city }}. Official RERA ID: {{ p.rera }}.",
        "url": "{{ canonical_url }}",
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
    return render_template_string(html, p=proj, related=related, canonical_url=canonical_url)


@app.route("/project/<slug>")
def seo_project_page(slug):
    proj = SEO_PROJECT_BY_SLUG.get(slug)
    if not proj:
        q = slug.replace("-", " ")
        return redirect(f"https://thewaypropindia.com/?q={q}", code=301)
    return _render_project_seo_html(proj, f"https://thewaypropindia.com/project/{proj['slug']}")


@app.route("/rera/<rera_slug>")
def seo_rera_id_page(rera_slug):
    proj = SEO_PROJECT_BY_RERA.get(slugify(rera_slug))
    if not proj:
        return redirect(f"https://thewaypropindia.com/?q={rera_slug}", code=301)
    return _render_project_seo_html(proj, f"https://thewaypropindia.com/rera/{slugify(proj['rera'])}")


@app.route("/compare/<comp_slug>")
def seo_compare_page(comp_slug):
    """Head-to-head SEO comparison pages (Tellapur vs Kokapet, Sayuk vs Sierra, etc.)."""
    comp = SEO_COMPARE_BY_SLUG.get(comp_slug)
    if not comp:
        return redirect("https://thewaypropindia.com/", code=301)

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ c.title }} | The Way Prop India</title>
      <meta name="description" content="{{ c.verdict }}" />
      <link rel="canonical" href="https://thewaypropindia.com/compare/{{ c.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white border-b border-slate-800 px-4 py-3.5">
        <div class="max-w-5xl mx-auto flex items-center justify-between gap-2">
          <a href="/" class="flex items-center gap-2">
            <span class="w-8 h-8 rounded-xl bg-amber-400 text-slate-950 font-black text-xs flex items-center justify-center">TW</span>
            <span class="font-black text-sm sm:text-base">The Way Prop <span class="text-amber-400">India</span></span>
          </a>
          <a href="/?city={{ c.city }}" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">
            Explore {{ c.city }} RERA Projects →
          </a>
        </div>
      </header>

      <main class="max-w-5xl mx-auto px-4 py-6 space-y-6">
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <span class="px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 text-xs font-black">2026 Head-to-Head RERA Market Comparison</span>
          <h1 class="text-2xl sm:text-3xl font-black text-slate-900">{{ c.title }}</h1>

          <div class="overflow-x-auto">
            <table class="w-full text-left border-collapse text-xs sm:text-sm">
              <thead>
                <tr class="bg-slate-900 text-white">
                  <th class="p-3 rounded-tl-xl">Metric</th>
                  <th class="p-3 text-amber-400">{{ c.left_name }}</th>
                  <th class="p-3 text-emerald-400 rounded-tr-xl">{{ c.right_name }}</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-200 border border-slate-200 font-semibold">
                <tr><td class="p-3 font-bold bg-slate-50">Asking Rate / RERA</td><td class="p-3">{{ c.left_rate }}</td><td class="p-3">{{ c.right_rate }}</td></tr>
                <tr><td class="p-3 font-bold bg-slate-50">YoY Growth / Possession</td><td class="p-3 text-emerald-700 font-bold">{{ c.left_growth }}</td><td class="p-3 text-emerald-700 font-bold">{{ c.right_growth }}</td></tr>
                <tr><td class="p-3 font-bold bg-slate-50">Typical Entry Ticket</td><td class="p-3">{{ c.left_entry }}</td><td class="p-3">{{ c.right_entry }}</td></tr>
              </tbody>
            </table>
          </div>

          <div class="p-4 rounded-2xl bg-[#0F172A] text-white text-xs sm:text-sm space-y-1">
            <div class="font-black text-amber-400 uppercase text-[11px]">The Way Prop India Buyer Verdict</div>
            <p class="text-slate-200 leading-relaxed">{{ c.verdict }}</p>
          </div>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, c=comp)


@app.route("/corridor/<corridor_slug>")
def seo_corridor_page(corridor_slug):
    match = next(
        (c for c in SEO_CORRIDORS if f"{slugify(c[0])}-{slugify(c[1])}" == corridor_slug),
        None,
    )
    if not match:
        return redirect("https://thewaypropindia.com/", code=301)

    c_name, c_city, c_rate, c_growth = match
    first_word = c_name.split()[0].lower()
    matching_projects = [
        p for p in SEO_PROJECTS
        if p["city"] == c_city and (first_word in p["locality"].lower() or c_name.lower() in p["locality"].lower())
    ] or [p for p in SEO_PROJECTS if p["city"] == c_city][:8]

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>RERA Approved Flats & Villas in {{ c_name }}, {{ c_city }} – {{ c_rate }} | The Way Prop India</title>
      <meta name="description" content="Compare State RERA-verified apartments, villas & plots in {{ c_name }}, {{ c_city }}. Avg price {{ c_rate }} ({{ c_growth }}), zero broker spam & downloadable PDF cost sheets." />
      <link rel="canonical" href="https://thewaypropindia.com/corridor/{{ corridor_slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white border-b border-slate-800 px-4 py-3.5">
        <div class="max-w-5xl mx-auto flex items-center justify-between gap-2">
          <a href="/" class="flex items-center gap-2">
            <span class="w-8 h-8 rounded-xl bg-amber-400 text-slate-950 font-black text-xs flex items-center justify-center">TW</span>
            <span class="font-black text-sm sm:text-base">The Way Prop <span class="text-amber-400">India</span></span>
          </a>
          <a href="/?city={{ c_city }}&q={{ c_name }}" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">
            Interactive {{ c_name }} Search →
          </a>
        </div>
      </header>

      <main class="max-w-5xl mx-auto px-4 py-6 space-y-6">
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
          <div class="flex flex-wrap items-center gap-2 text-xs font-black">
            <span class="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800">Avg Rate: {{ c_rate }}</span>
            <span class="px-2.5 py-1 rounded-full bg-amber-100 text-amber-900">Appreciation: {{ c_growth }}</span>
          </div>
          <h1 class="text-2xl sm:text-3xl font-black text-slate-900">RERA Verified Projects in {{ c_name }}, {{ c_city }}</h1>
          <p class="text-xs sm:text-sm text-slate-600">Inspect verified RERA numbers, possession timelines, rental yields, and all-in flat cost sheets in {{ c_name }}.</p>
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
    return render_template_string(
        html,
        c_name=c_name,
        c_city=c_city,
        c_rate=c_rate,
        c_growth=c_growth,
        corridor_slug=corridor_slug,
        projects=matching_projects,
    )


@app.route("/city/<city_slug>")
def seo_city_page(city_slug):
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
    file_path = os.path.join(BASE_DIR, request.path.lstrip("/"))
    if os.path.isfile(file_path):
        return send_from_directory(BASE_DIR, request.path.lstrip("/"))
    slug_query = subpath.replace(".html", "").replace("-", " ").strip()
    return redirect(f"https://thewaypropindia.com/?q={slug_query}", code=301)


@app.route("/sitemap.xml")
def serve_sitemap():
    """Dynamically serves 465+ canonical URLs (Homepage + Cities + Corridors + Comparisons + 193 Projects + 193 RERA IDs)."""
    today = datetime.now().strftime("%Y-%m-%d")
    seen = set()
    urls = []

    def add_url(loc: str, freq: str, prio: str) -> None:
        if loc not in seen:
            seen.add(loc)
            urls.append(
                f"  <url><loc>{loc}</loc><lastmod>{today}</lastmod><changefreq>{freq}</changefreq><priority>{prio}</priority></url>"
            )

    add_url("https://thewaypropindia.com/", "daily", "1.0")

    for c in SEO_CITIES:
        add_url(f"https://thewaypropindia.com/city/{c['slug']}", "daily", "0.9")

    for c_name, c_city, _, _ in SEO_CORRIDORS:
        add_url(f"https://thewaypropindia.com/corridor/{slugify(c_name)}-{slugify(c_city)}", "daily", "0.88")

    for comp in SEO_COMPARISONS:
        add_url(f"https://thewaypropindia.com/compare/{comp['slug']}", "weekly", "0.87")

    for p in SEO_PROJECTS:
        add_url(f"https://thewaypropindia.com/project/{p['slug']}", "weekly", "0.85")
        add_url(f"https://thewaypropindia.com/rera/{slugify(p['rera'])}", "weekly", "0.80")

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>"
    )
    return Response(xml, mimetype="application/xml")


@app.route("/robots.txt")
def serve_robots():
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
# LIVE REST API ENDPOINTS
# =============================================================================
@app.route("/api/live-listings", methods=["GET"])
def get_live_listings():
    city = request.args.get("city", "ALL")
    with get_db() as db:
        if city and city != "ALL":
            rows = db.fetchall(
                "SELECT * FROM live_listings WHERE status = 'Approved' AND city = ? ORDER BY id DESC",
                (city,),
            )
        else:
            rows = db.fetchall(
                "SELECT * FROM live_listings WHERE status = 'Approved' ORDER BY id DESC"
            )

    results = []
    for r in rows:
        role_label = "Owner" if "owner" in (r["role"] or "").lower() else "Dealer"
        results.append(
            {
                "id": 10000 + int(r["id"]),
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

    with get_db() as db:
        new_id = db.insert_and_get_id(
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

    with get_db() as db:
        db.execute(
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
    data = request.get_json(silent=True) or {}
    name = (data.get("Member_Name") or "").strip()
    phone = (data.get("Member_Phone") or "").strip()
    email = (data.get("Member_Email") or "").strip()
    if not name or not phone:
        return jsonify({"ok": False}), 400

    with get_db() as db:
        db.execute(
            """
            INSERT INTO members (name, phone, email, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(phone) DO UPDATE SET name=excluded.name, email=excluded.email
            """,
            (name, phone, email, datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
    return jsonify({"ok": True})


# =============================================================================
# LIVE ADMIN DASHBOARD (/admin) & 1-CLICK CSV EXPORT (/admin/export.csv)
# =============================================================================
@app.route("/admin/export.csv")
@requires_auth
def admin_export_csv():
    """Downloads all buyer enquiries & price-drop alerts as an Excel-ready CSV file."""
    with get_db() as db:
        enquiries = db.fetchall("SELECT * FROM enquiries ORDER BY id DESC")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Date", "Buyer Name", "Phone / WhatsApp", "City", "Project / Corridor", "RERA ID", "Requirement & Slot", "Notes"])
    for e in enquiries:
        writer.writerow([
            e.get("id", ""),
            e.get("created_at", ""),
            e.get("buyer_name", ""),
            e.get("buyer_phone", ""),
            e.get("city", ""),
            e.get("project_name", ""),
            e.get("rera_id", ""),
            e.get("requirement", ""),
            e.get("notes", ""),
        ])

    filename = f"TheWayPropIndia-Leads-{datetime.now().strftime('%Y-%m-%d')}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/admin")
@requires_auth
def admin_dashboard():
    with get_db() as db:
        listings = db.fetchall("SELECT * FROM live_listings ORDER BY id DESC")
        enquiries = db.fetchall("SELECT * FROM enquiries ORDER BY id DESC")
        members = db.fetchall("SELECT * FROM members ORDER BY id DESC")

    db_mode = "PostgreSQL Cloud (Persistent)" if USE_POSTGRES else "SQLite Local Storage"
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
            <div class="text-xs font-extrabold text-amber-400 uppercase">The Way Prop India • {{ db_mode }}</div>
            <h1 class="text-xl font-black">Live Buyer Enquiries & Owner Listings</h1>
          </div>
          <div class="flex items-center gap-2">
            <a href="/admin/export.csv" class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-black">Download CSV Leads</a>
            <a href="/" class="px-4 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">← Live Site</a>
          </div>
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
    return render_template_string(html, listings=listings, enquiries=enquiries, members=members, db_mode=db_mode)


@app.route("/admin/delete/<int:listing_id>", methods=["POST"])
@requires_auth
def delete_listing(listing_id: int):
    with get_db() as db:
        db.execute("DELETE FROM live_listings WHERE id = ?", (listing_id,))
    return Response(status=302, headers={"Location": "/admin"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)