import os
import re
import csv
import json
import io
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta
from functools import lru_cache, wraps
from html.parser import HTMLParser
from flask import (
    Flask,
    request,
    jsonify,
    render_template_string,
    send_from_directory,
    redirect,
    Response,
    abort,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", "/tmp/thewaypropindia.db")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "TheWayProp@2026")
CANONICAL_HOST = "thewaypropindia.com"
INDEXNOW_KEY = "7e4b9c2a8f104d3b9a6c5e12d48f091b"
SITE_ORIGIN = "https://thewaypropindia.com"
YOUTUBE_CHANNEL_HANDLE = os.environ.get("YOUTUBE_CHANNEL_HANDLE", "@Thewaypropindia")
YOUTUBE_CHANNEL_ID = os.environ.get("YOUTUBE_CHANNEL_ID", "")
YOUTUBE_SYNC_INTERVAL = timedelta(days=7)
ATOM_NAMESPACE = "{http://www.w3.org/2005/Atom}"
YOUTUBE_NAMESPACE = "{http://www.youtube.com/xml/schemas/2015}"

app = Flask(__name__, static_folder=BASE_DIR, static_url_path="")


# =============================================================================
# DATABASE SETUP (SQLITE WITH SAFE /TMP FALLBACK)
# =============================================================================
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS enquiries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                full_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT,
                project_name TEXT,
                city TEXT,
                requirement TEXT,
                source_page TEXT
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS live_listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                title TEXT NOT NULL,
                city TEXT NOT NULL,
                locality TEXT NOT NULL,
                prop_type TEXT NOT NULL,
                config TEXT NOT NULL,
                price TEXT NOT NULL,
                area_sqft TEXT,
                rera_id TEXT,
                owner_name TEXT,
                owner_phone TEXT
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS hot_deals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                badge TEXT NOT NULL,
                headline TEXT NOT NULL,
                project_name TEXT NOT NULL,
                city TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS propshorts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                title TEXT NOT NULL,
                video_url TEXT NOT NULL,
                city TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS propshorts_sync (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_attempt TEXT NOT NULL,
                channel_id TEXT,
                last_error TEXT NOT NULL DEFAULT ''
            )
            """
        )
        db.execute(
            "DELETE FROM propshorts WHERE title = ? AND video_url = ?",
            (
                "Verified RERA Property Walkthrough — The Way Prop India",
                "https://youtube.com/shorts/n59_NahvtYs",
            ),
        )
        existing_urls = [
            row["video_url"] for row in db.execute("SELECT video_url FROM propshorts")
        ]
        if not any("pmDqLPpS6Ew" in (url or "") for url in existing_urls):
            db.execute(
                "INSERT INTO propshorts (created_at, title, video_url, city) VALUES (?, ?, ?, ?)",
                (
                    datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                    "The Way Prop India Reel",
                    "https://youtube.com/shorts/pmDqLPpS6Ew",
                    "YouTube",
                ),
            )


init_db()


@lru_cache(maxsize=1)
def load_site_content():
    with open(os.path.join(BASE_DIR, "projects.json"), encoding="utf-8") as content_file:
        data = json.load(content_file)
    return data.get("projects", []), data.get("news", [])


class CanonicalPageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.canonical = None
        self.robots = ""

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "link" and attributes.get("rel", "").lower() == "canonical":
            self.canonical = attributes.get("href")
        elif tag == "meta" and attributes.get("name", "").lower() == "robots":
            self.robots = attributes.get("content", "")


@lru_cache(maxsize=1)
def static_canonical_urls():
    canonical_urls = set()
    for current_dir, dirs, files in os.walk(BASE_DIR):
        dirs[:] = [name for name in dirs if name != ".git"]
        for filename in files:
            if not filename.lower().endswith(".html"):
                continue
            path = os.path.join(current_dir, filename)
            try:
                with open(path, encoding="utf-8", errors="replace") as page_file:
                    parser = CanonicalPageParser()
                    parser.feed(page_file.read())
            except OSError:
                app.logger.exception("Unable to read HTML page while building sitemap: %s", path)
                continue
            canonical = parser.canonical
            if (
                canonical
                and canonical.startswith(SITE_ORIGIN + "/")
                and "noindex" not in parser.robots.lower()
                and not urllib.parse.urlparse(canonical).query
                and not urllib.parse.urlparse(canonical).fragment
            ):
                canonical_urls.add(canonical)
    return canonical_urls


def slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _fetch_youtube_channel_id():
    if YOUTUBE_CHANNEL_ID:
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", YOUTUBE_CHANNEL_ID):
            raise ValueError("YOUTUBE_CHANNEL_ID must be a valid YouTube channel ID")
        return YOUTUBE_CHANNEL_ID

    handle = urllib.parse.quote(YOUTUBE_CHANNEL_HANDLE.lstrip("@"), safe="")
    request = urllib.request.Request(
        f"https://www.youtube.com/@{handle}",
        headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        page = response.read().decode("utf-8", errors="replace")

    channel_id_match = re.search(
        r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"', page
    ) or re.search(
        r'<meta[^>]+itemprop=["\']channelId["\'][^>]+content=["\']'
        r'(UC[A-Za-z0-9_-]{22})["\']',
        page,
    )
    if not channel_id_match:
        raise ValueError("YouTube did not return a channel ID for the configured handle")
    return channel_id_match.group(1)


def _youtube_uploads_feed(channel_id):
    feed_url = "https://www.youtube.com/feeds/videos.xml?" + urllib.parse.urlencode(
        {"channel_id": channel_id}
    )
    request = urllib.request.Request(
        feed_url,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/atom+xml"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return ET.fromstring(response.read())


def _youtube_video_id(url):
    match = re.search(r"(?:shorts/|v=|youtu\.be/)([A-Za-z0-9_-]{6,15})", url or "")
    return match.group(1) if match else None


def sync_propshorts_from_youtube():
    now = datetime.utcnow()
    now_text = now.strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as db:
        sync = db.execute(
            "SELECT last_attempt, channel_id, last_error FROM propshorts_sync WHERE id = 1"
        ).fetchone()

    channel_id = sync["channel_id"] if sync else None
    last_error = sync["last_error"] if sync else ""
    if sync:
        last_attempt = datetime.strptime(sync["last_attempt"], "%Y-%m-%d %H:%M:%S")
        retry_interval = timedelta(days=1) if last_error else YOUTUBE_SYNC_INTERVAL
        if now - last_attempt < retry_interval:
            return channel_id, last_error

    with get_db() as db:
        db.execute(
            """
            INSERT INTO propshorts_sync (id, last_attempt, channel_id, last_error)
            VALUES (1, ?, ?, '')
            ON CONFLICT(id) DO UPDATE SET last_attempt = excluded.last_attempt
            """,
            (now_text, channel_id),
        )

    try:
        channel_id = channel_id or _fetch_youtube_channel_id()
        feed = _youtube_uploads_feed(channel_id)
        entries = feed.findall(f"{ATOM_NAMESPACE}entry")
        with get_db() as db:
            existing = {
                _youtube_video_id(row["video_url"]): row["id"]
                for row in db.execute("SELECT id, video_url FROM propshorts")
            }
            for entry in reversed(entries):
                video_id = entry.findtext(f"{YOUTUBE_NAMESPACE}videoId")
                title = entry.findtext(f"{ATOM_NAMESPACE}title")
                published = entry.findtext(f"{ATOM_NAMESPACE}published")
                if not video_id or not title:
                    continue
                try:
                    created_at = datetime.fromisoformat(
                        published.replace("Z", "+00:00")
                    ).strftime("%Y-%m-%d %H:%M:%S")
                except (AttributeError, ValueError):
                    created_at = now_text
                video_url = f"https://www.youtube.com/watch?v={video_id}"
                matching_id = existing.get(video_id)
                if matching_id:
                    db.execute(
                        "UPDATE propshorts SET created_at = ?, title = ?, video_url = ?, city = ? WHERE id = ?",
                        (created_at, title, video_url, "YouTube", matching_id),
                    )
                else:
                    db.execute(
                        "INSERT INTO propshorts (created_at, title, video_url, city) VALUES (?, ?, ?, ?)",
                        (created_at, title, video_url, "YouTube"),
                    )
                    existing[video_id] = db.execute(
                        "SELECT last_insert_rowid()"
                    ).fetchone()[0]
            db.execute(
                "UPDATE propshorts_sync SET channel_id = ?, last_error = '' WHERE id = 1",
                (channel_id,),
            )
    except (urllib.error.URLError, TimeoutError, ET.ParseError, ValueError) as exc:
        app.logger.warning("Unable to refresh PropShorts from YouTube: %s", exc)
        with get_db() as db:
            db.execute(
                "UPDATE propshorts_sync SET channel_id = ?, last_error = ? WHERE id = 1",
                (channel_id, str(exc)),
            )
        last_error = "YouTube videos could not be refreshed right now. Showing saved videos."

    return channel_id, last_error


# =============================================================================
# CORE SEO DATA (CITIES, CORRIDORS, PROJECTS, TOOLS, BEST X FOR Y & COMPARISONS)
# =============================================================================
SEO_CITIES = [
    {
        "slug": "hyderabad",
        "name": "Hyderabad",
        "state": "Telangana",
        "rera": "TG RERA (rera.telangana.gov.in)",
        "stamp_duty": "7.5% (Stamp Duty + Transfer + Registration)",
        "avg_rate": "₹7,800 – ₹14,500 / sq.ft",
        "corridors": [
            "Tellapur", "Kokapet", "Neopolis", "Nallagandla", "Gachibowli",
            "Financial District", "Kollur", "Kollur ORR Exit 2", "Mokila",
            "Kondapur", "Bachupally", "Miyapur", "Tukkuguda", "Kompally", "Shamshabad"
        ],
    },
    {
        "slug": "bengaluru",
        "name": "Bengaluru",
        "state": "Karnataka",
        "rera": "K-RERA (rera.karnataka.gov.in)",
        "stamp_duty": "6.6% (Stamp Duty + Surcharge + Registration)",
        "avg_rate": "₹9,200 – ₹17,500 / sq.ft",
        "corridors": [
            "Whitefield", "Sarjapur Road", "Varthur", "Panathur", "Hebbal",
            "Yelahanka", "Devanahalli", "Electronic City", "Kanakapura Road",
            "Bannerghatta Road", "Thanisandra", "Hennur Road"
        ],
    },
    {
        "slug": "mumbai",
        "name": "Mumbai",
        "state": "Maharashtra",
        "rera": "MahaRERA (maharera.maharashtra.gov.in)",
        "stamp_duty": "6% – 7% (incl. Metro Cess & Registration)",
        "avg_rate": "₹18,500 – ₹48,000 / sq.ft",
        "corridors": [
            "Thane West", "Ghodbunder Road", "Powai", "Andheri West", "Goregaon East",
            "Malad West", "Kandivali", "Borivali", "Mulund", "Navi Mumbai",
            "Panvel", "Kharghar"
        ],
    },
    {
        "slug": "chennai",
        "name": "Chennai",
        "state": "Tamil Nadu",
        "rera": "TNRERA (rera.tn.gov.in)",
        "stamp_duty": "9% (7% Stamp Duty + 2% Registration)",
        "avg_rate": "₹6,800 – ₹13,500 / sq.ft",
        "corridors": [
            "OMR Sholinganallur", "Perungudi", "Navalur", "Siruseri", "Porur",
            "Guindy", "Velachery", "Pallavaram", "Tambaram", "Anna Nagar"
        ],
    },
    {
        "slug": "delhi-ncr",
        "name": "Delhi NCR",
        "state": "Haryana & UP",
        "rera": "HRERA & UP-RERA",
        "stamp_duty": "5% – 7% (State & Gender Dependent)",
        "avg_rate": "₹9,500 – ₹22,000 / sq.ft",
        "corridors": [
            "Dwarka Expressway", "Golf Course Extension", "Sector 77 SPR Gurugram",
            "New Gurugram", "Sohna Road", "Noida Expressway Sector 146",
            "Sector 150 Noida", "Greater Noida West", "Indirapuram"
        ],
    },
    {
        "slug": "pune",
        "name": "Pune",
        "state": "Maharashtra",
        "rera": "MahaRERA (maharera.maharashtra.gov.in)",
        "stamp_duty": "7% (6% Stamp Duty + 1% Metro Cess)",
        "avg_rate": "₹7,900 – ₹14,200 / sq.ft",
        "corridors": [
            "Kharadi", "Hinjewadi Phase 1", "Hinjewadi Phase 3", "Wakad",
            "Baner", "Balewadi", "Viman Nagar", "Hadapsar", "Magarpatta", "Tathawade"
        ],
    },
]

SEO_PROJECTS = [
    {"slug": "my-home-sayuk-tellapur", "name": "My Home Sayuk", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera_id": "P01100004318", "price": "₹1.35 Cr – ₹2.45 Cr", "config": "2, 2.5 & 3 BHK Apartments", "possession": "Dec 2026", "rate": "₹8,850/sq.ft", "highlights": "12 towers across 25+ acres in Tellapur, 100-ft ORR radial road connectivity, ~28% RERA loading.", "best_for": "IT families wanting Dec 2026 possession in Tellapur under ₹2.2 Cr", "not_for": "Buyers seeking 0% GST ready-to-move today"},
    {"slug": "rajapushpa-sierra-tellapur", "name": "Rajapushpa Sierra", "builder": "Rajapushpa Properties", "city": "Hyderabad", "locality": "Tellapur", "rera_id": "P01100007201", "price": "₹1.38 Cr – ₹2.60 Cr", "config": "2 & 3 BHK Sky Residences", "possession": "Dec 2028", "rate": "₹8,650/sq.ft", "highlights": "Flexible Construction-Linked Payment Plan (CLP), mega clubhouse, 12 mins from Financial District.", "best_for": "Salaried IT buyers preferring gradual CLP milestone payments", "not_for": "Immediate 2026 move-in requirements"},
    {"slug": "radhey-skye-velimela-tellapur", "name": "Radhey Skye", "builder": "Radhey Constructions", "city": "Hyderabad", "locality": "Velimela • Kollur ORR Exit 2", "rera_id": "P01100006412", "price": "₹1.15 Cr – ₹1.98 Cr", "config": "2 & 3 BHK Gated Apartments", "possession": "Dec 2027", "rate": "₹7,650/sq.ft", "highlights": "2 mins from Kollur ORR Exit 2, competitive entry price vs central Tellapur, low-density masterplan.", "best_for": "Value-conscious IT buyers seeking 3 BHK near Kollur ORR Exit 2 under ₹1.75 Cr", "not_for": "Buyers wanting walkable metro access today"},
    {"slug": "the-trilight-residences-kokapet", "name": "The Trilight Residences", "builder": "Trilight Properties", "city": "Hyderabad", "locality": "Kokapet • Golden Mile", "rera_id": "P02400006289", "price": "₹3.10 Cr – ₹5.80 Cr", "config": "3, 4 & 5 BHK Sky Villas", "possession": "Dec 2027", "rate": "₹11,400/sq.ft", "highlights": "Prime Golden Mile Kokapet frontage, private elevator foyers, 5 mins from Neopolis & Financial District.", "best_for": "CXO & NRI luxury buyers seeking Golden Mile Kokapet address", "not_for": "Mid-segment budgets under ₹2.5 Cr"},
    {"slug": "candeur-crescent-serilingampally", "name": "Candeur Crescent", "builder": "Candeur Developers", "city": "Hyderabad", "locality": "Serilingampally • Lingampally", "rera_id": "P02400005501", "price": "₹1.48 Cr – ₹2.85 Cr", "config": "2.5, 3 & 4 BHK High-Rise", "possession": "Dec 2026", "rate": "₹9,650/sq.ft", "highlights": "50-floor landmark towers near Lingampally MMTS & Nalagandla flyover, 15 mins to HITEC City.", "best_for": "Buyers working in HITEC City / Kondapur wanting 2026–2027 handover", "not_for": "Low-rise villa seekers"},
    {"slug": "mak-fern-villas-tukkuguda", "name": "MAK Fern Villas & Rosevalley", "builder": "MAK Projects", "city": "Hyderabad", "locality": "Tukkuguda • ORR Exit 14", "rera_id": "P02400004892", "price": "₹2.45 Cr – ₹4.60 Cr", "config": "4 BHK Luxury Gated Villas", "possession": "Ready / Phase-Wise", "rate": "₹8,950/sq.ft", "highlights": "Inside 300+ acre Banyan Tree Retreat township near Shamshabad Airport & Srisailam Highway ORR Exit 14.", "best_for": "NRI & aviation/pharma buyers wanting gated villas near RGIA Airport", "not_for": "Daily commuters to Gachibowli without ORR access"},
    {"slug": "fiora-by-yashoda-bachupally", "name": "Fiora by Yashoda", "builder": "Yashoda Group", "city": "Hyderabad", "locality": "Bachupally • Nizampet Road", "rera_id": "P02200006815", "price": "₹88 L – ₹1.42 Cr", "config": "2 & 3 BHK Gated Community", "possession": "Jun 2027", "rate": "₹6,450/sq.ft", "highlights": "Close to top Bachupally international schools (Oakridge, Silver Oaks), Miyapur Metro 12 mins.", "best_for": "Families seeking affordable 3 BHK gated living under ₹1.35 Cr in North-West Hyderabad", "not_for": "Financial District / Kokapet luxury segment"},
    {"slug": "aparna-zenon-puppalaguda", "name": "Aparna Zenon", "builder": "Aparna Constructions", "city": "Hyderabad", "locality": "Puppalaguda • Financial District", "rera_id": "P02400003722", "price": "₹1.55 Cr – ₹2.95 Cr", "config": "2 & 3 BHK Luxury Apartments", "possession": "Dec 2026", "rate": "₹10,450/sq.ft", "highlights": "Minutes from Financial District & Nanakramguda IT campuses, strong Aparna resale & rental demand.", "best_for": "End-users & rental investors wanting immediate Financial District proximity", "not_for": "Sub-₹1.4 Cr budgets"},
    {"slug": "my-home-vipina-tellapur", "name": "My Home Vipina", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera_id": "P01100006745", "price": "₹1.42 Cr – ₹2.38 Cr", "config": "2.5 & 3 BHK Gated Homes", "possession": "Jun 2028", "rate": "₹8,790/sq.ft", "highlights": "Adjacent to My Home Sayuk in Tellapur, expansive central greens and 100-ft road access.", "best_for": "Long-term family buyers wanting My Home township ecosystem in Tellapur", "not_for": "Buyers needing possession in 2026"},
    {"slug": "prestige-city-hyderabad-rajendranagar", "name": "The Prestige City Hyderabad", "builder": "Prestige Group", "city": "Hyderabad", "locality": "Rajendranagar • Budvel", "rera_id": "P02400007209", "price": "₹1.28 Cr – ₹3.40 Cr", "config": "2, 3 & 4 BHK Township", "possession": "Dec 2028", "rate": "₹8,400/sq.ft", "highlights": "64-acre integrated township overlooking Mulagund Lake & Umda Sagar, upcoming Budvel IT hub.", "best_for": "Investors & NRIs betting on South-West Hyderabad & Airport corridor appreciation", "not_for": "Ready-to-move buyers"},
    {"slug": "lansum-elena-kokapet", "name": "Lansum Elena", "builder": "Lansum Properties", "city": "Hyderabad", "locality": "Kokapet", "rera_id": "P02400007314", "price": "₹2.95 Cr – ₹4.20 Cr", "config": "3 & 4 BHK Ultra-Luxury", "possession": "Dec 2028", "rate": "₹11,200/sq.ft", "highlights": "55-floor twin luxury towers in Kokapet with panoramic Gandipet lake views and 50,000+ sq.ft clubhouse.", "best_for": "Luxury 3 & 4 BHK buyers in Kokapet-Neopolis", "not_for": "2 BHK or compact unit buyers"},
    {"slug": "my-home-ankura-tellapur", "name": "My Home Ankura", "builder": "My Home Constructions", "city": "Hyderabad", "locality": "Tellapur", "rera_id": "P01100000394", "price": "₹4.85 Cr – ₹6.90 Cr", "config": "4 BHK Triplex Villas (0% GST)", "possession": "Ready to Move", "rate": "₹12,900/sq.ft", "highlights": "OC-received ready-to-move 4 BHK gated villas with 0% GST and active community living.", "best_for": "Immediate move-in villa buyers saving 5% GST in Tellapur", "not_for": "Under-construction installment buyers"},
    {"slug": "prestige-lavender-fields-whitefield", "name": "Prestige Lavender Fields", "builder": "Prestige Group", "city": "Bengaluru", "locality": "Whitefield • Varthur", "rera_id": "PRM/KA/RERA/1251/446/PR/230429/005906", "price": "₹1.48 Cr – ₹3.25 Cr", "config": "2, 3 & 4 BHK Apartments", "possession": "Jun 2027", "rate": "₹11,800/sq.ft", "highlights": "Prime Whitefield-Varthur belt near Purple Line Metro & ITPL.", "best_for": "East Bengaluru tech buyers & NRI rental investors", "not_for": "North Bengaluru airport corridor seekers"},
    {"slug": "sobha-neopolis-panathur", "name": "Sobha Neopolis", "builder": "Sobha Limited", "city": "Bengaluru", "locality": "Panathur • ORR", "rera_id": "PRM/KA/RERA/1251/446/PR/230921/006281", "price": "₹2.15 Cr – ₹3.65 Cr", "config": "3 & 4 BHK Greek-Themed Homes", "possession": "Dec 2028", "rate": "₹13,400/sq.ft", "highlights": "Signature Sobha construction quality minutes from Bellandur ORR & Embassy TechVillage.", "best_for": "ORR tech professionals prioritizing build quality", "not_for": "Sub-₹2 Cr budgets"},
    {"slug": "brigade-utopia-varthur", "name": "Brigade Cornerstone Utopia", "builder": "Brigade Group", "city": "Bengaluru", "locality": "Varthur • Whitefield", "rera_id": "PRM/KA/RERA/1251/446/PR/190104/002274", "price": "₹1.32 Cr – ₹2.40 Cr", "config": "2 & 3 BHK Integrated Township", "possession": "Ready / Nearing", "rate": "₹10,950/sq.ft", "highlights": "47-acre mixed-use township with retail, cinema, and offices inside campus.", "best_for": "Walk-to-work integrated township lifestyle", "not_for": "Boutique standalone projects"},
    {"slug": "lodha-amara-thane", "name": "Lodha Amara", "builder": "Macrotech Developers (Lodha)", "city": "Mumbai", "locality": "Kolshet Road • Thane West", "rera_id": "P51700001065", "price": "₹1.15 Cr – ₹2.35 Cr", "config": "1, 2 & 3 BHK Deck Homes", "possession": "Ready / Phase-Wise", "rate": "₹16,800/sq.ft", "highlights": "40-acre urban forest township on Kolshet Road with private sports arena.", "best_for": "MMR families wanting resort-style township living", "not_for": "South Mumbai commuters"},
    {"slug": "oberoi-elysian-goregaon", "name": "Oberoi Elysian", "builder": "Oberoi Realty", "city": "Mumbai", "locality": "Goregaon East", "rera_id": "P51800027667", "price": "₹4.95 Cr – ₹8.40 Cr", "config": "3 & 4 BHK Luxury Residences", "possession": "Dec 2027", "rate": "₹29,500/sq.ft", "highlights": "Inside Oberoi Garden City next to Oberoi Mall & Western Express Highway.", "best_for": "Western Suburbs luxury buyers", "not_for": "Mid-segment budgets"},
    {"slug": "casagrand-first-city-sholinganallur", "name": "Casagrand First City", "builder": "Casagrand Builder", "city": "Chennai", "locality": "Sholinganallur • OMR", "rera_id": "TN/29/Building/0134/2021", "price": "₹88 L – ₹1.65 Cr", "config": "2, 3 & 4 BHK Roman-Themed Homes", "possession": "Dec 2026", "rate": "₹7,250/sq.ft", "highlights": "15-acre Roman-themed community right on OMR IT corridor.", "best_for": "OMR & Siruseri IT families", "not_for": "Central Chennai buyers"},
    {"slug": "dlf-privana-south-gurugram", "name": "DLF Privana South", "builder": "DLF Limited", "city": "Delhi NCR", "locality": "Sector 77 • SPR Gurugram", "rera_id": "RC/REP/HARERA/GGM/772/504/2023/116", "price": "₹6.80 Cr – ₹9.50 Cr", "config": "4 BHK & Penthouses", "possession": "Dec 2028", "rate": "₹19,200/sq.ft", "highlights": "116-acre integrated DLF ecosystem overlooking Aravalli foothills.", "best_for": "Ultra-luxury NCR investors & HNIs", "not_for": "Entry-level homebuyers"},
    {"slug": "godrej-woods-sector-43-noida", "name": "Godrej Woods", "builder": "Godrej Properties", "city": "Delhi NCR", "locality": "Sector 43 • Noida", "rera_id": "UPRERAPRJ704730", "price": "₹2.35 Cr – ₹4.60 Cr", "config": "2, 3 & 4 BHK Forest Residences", "possession": "Dec 2027", "rate": "₹15,400/sq.ft", "highlights": "Central Noida Sector 43 address with elevated forest walkway.", "best_for": "Central Noida luxury buyers", "not_for": "Budget Noida Extension seekers"},
    {"slug": "panchshil-eon-waterfront-kharadi", "name": "Panchshil Eon Waterfront", "builder": "Panchshil Realty", "city": "Pune", "locality": "Kharadi", "rera_id": "P52100002381", "price": "₹3.10 Cr – ₹4.85 Cr", "config": "3.5 & 4.5 BHK Riverfront Homes", "possession": "Ready to Move", "rate": "₹13,200/sq.ft", "highlights": "Riverfront luxury residences walking distance from EON IT Park & WTC.", "best_for": "Kharadi CXOs & NRI investors", "not_for": "Sub-₹2 Cr budgets"},
    {"slug": "gera-world-of-joy-kharadi", "name": "Gera's World of Joy", "builder": "Gera Developments", "city": "Pune", "locality": "Upper Kharadi", "rera_id": "P52100031987", "price": "₹96 L – ₹1.85 Cr", "config": "2 & 3 BHK ChildCentric Homes", "possession": "Jun 2027", "rate": "₹9,450/sq.ft", "highlights": "Celebrity-led sports & arts academies inside gated community.", "best_for": "Young IT families with school-age kids in East Pune", "not_for": "Immediate possession seekers"},
]

SEO_COMPARISONS = [
    {"slug": "tellapur-vs-kokapet", "title": "Tellapur vs Kokapet Property Rates, Appreciation & RERA Projects (2026)", "city": "Hyderabad", "a_name": "Tellapur (West Hyderabad)", "a_rate": "₹8,200 – ₹9,200/sq.ft", "a_pros": "Lower entry budget, 100-ft ORR radial road, massive integrated townships (My Home, Rajapushpa, Aparna).", "b_name": "Kokapet & Neopolis", "b_rate": "₹10,500 – ₹13,500/sq.ft", "b_pros": "Walking distance to Financial District & Neopolis SEZ, highest rental demand from CXO & IT tenants."},
    {"slug": "my-home-sayuk-vs-rajapushpa-sierra", "title": "My Home Sayuk vs Rajapushpa Sierra Tellapur — Price, Floor Plan & Possession", "city": "Hyderabad", "a_name": "My Home Sayuk (Tellapur)", "a_rate": "₹8,850/sq.ft • Possession Dec 2026", "a_pros": "Earlier handover (2026), 12 high-rise towers, proven My Home maintenance ecosystem.", "b_name": "Rajapushpa Sierra (Tellapur)", "b_rate": "₹8,650/sq.ft • Possession Dec 2028", "b_pros": "Flexible Construction-Linked Payment Plan (CLP), spacious clubhouse, strong capital appreciation window."},
    {"slug": "nallagandla-vs-tellapur", "title": "Nallagandla vs Tellapur Flats — Where Should IT Buyers Invest in 2026?", "city": "Hyderabad", "a_name": "Nallagandla", "a_rate": "₹9,600 – ₹11,200/sq.ft", "a_pros": "Established social infrastructure, Lingampally MMTS proximity, ready-to-move options.", "b_name": "Tellapur", "b_rate": "₹8,200 – ₹9,200/sq.ft", "b_pros": "15–20% lower entry price with faster appreciation upside as ORR infrastructure completes."},
    {"slug": "whitefield-vs-sarjapur-road", "title": "Whitefield vs Sarjapur Road Bengaluru — Metro, Rates & Rental Yield (2026)", "city": "Bengaluru", "a_name": "Whitefield & Varthur", "a_rate": "₹10,800 – ₹13,500/sq.ft", "a_pros": "Operational Purple Line Metro, ITPL & EPIP Zone offices, mature malls & hospitals.", "b_name": "Sarjapur Road & Panathur", "b_rate": "₹11,200 – ₹14,200/sq.ft", "b_pros": "Direct ORR Bellandur access, upcoming Red Line Metro, top international schools."},
    {"slug": "kharadi-vs-hinjewadi", "title": "Kharadi vs Hinjewadi Pune — IT Corridor Real Estate Comparison (2026)", "city": "Pune", "a_name": "Kharadi (East Pune)", "a_rate": "₹9,500 – ₹13,200/sq.ft", "a_pros": "EON IT Park & WTC proximity, Pune Airport 15 mins away, stronger luxury rental yield.", "b_name": "Hinjewadi & Wakad (West Pune)", "b_rate": "₹7,800 – ₹10,200/sq.ft", "b_pros": "More affordable 2 & 3 BHK budgets, Pune Metro Line 3 connectivity."},
    {"slug": "gurugram-spr-vs-noida-expressway", "title": "Gurugram SPR vs Noida Expressway Luxury Flats (2026)", "city": "Delhi NCR", "a_name": "Sector 77 & SPR Gurugram", "a_rate": "₹16,500 – ₹21,000/sq.ft", "a_pros": "Aravalli views, NH-48 & Dwarka Expressway connectivity, corporate HQs.", "b_name": "Sector 146 & Noida Expressway", "b_rate": "₹12,500 – ₹15,500/sq.ft", "b_pros": "Aqua Line Metro access, expressway signal-free drive, Jewar Airport growth corridor."},
]

SEO_BEST_GUIDES = [
    {
        "slug": "3-bhk-gated-communities-tellapur-under-2-cr",
        "title": "Best 3 BHK RERA Gated Communities in Tellapur Under ₹2 Cr (2026 Buyer Guide)",
        "badge": "Best X for Y • West Hyderabad IT Corridor",
        "city": "Hyderabad",
        "summary": "Top TG RERA-verified 3 BHK gated communities in Tellapur & Kollur ORR Exit 2 near Financial District with low builder loading (27%–30%) and strong 2026–2028 handover timelines.",
        "picks": [
            {"name": "My Home Sayuk (Tellapur)", "why": "Best for 2026 Possession • ₹1.35 Cr – ₹2.45 Cr • TG RERA P01100004318", "slug": "my-home-sayuk-tellapur"},
            {"name": "Rajapushpa Sierra (Tellapur)", "why": "Best Construction-Linked Payment Plan • ₹1.38 Cr – ₹2.60 Cr • TG RERA P01100007201", "slug": "rajapushpa-sierra-tellapur"},
            {"name": "Radhey Skye (Velimela • Kollur ORR Exit 2)", "why": "Best Value Under ₹1.75 Cr • ₹1.15 Cr – ₹1.98 Cr • TG RERA P01100006412", "slug": "radhey-skye-velimela-tellapur"},
        ],
        "faq_q": "Which is the best 3 BHK RERA project in Tellapur under ₹2 Cr in 2026?",
        "faq_a": "My Home Sayuk (for Dec 2026 handover), Rajapushpa Sierra (for flexible CLP payment schedules), and Radhey Skye near Kollur ORR Exit 2 (for value pricing under ₹1.75 Cr) are the top TG RERA-verified 3 BHK gated communities.",
    },
    {
        "slug": "ready-to-move-0-gst-flats-hyderabad",
        "title": "Best Ready-to-Move 0% GST Luxury Flats & Villas in Hyderabad (2026)",
        "badge": "Best X for Y • Zero GST OC-Received Homes",
        "city": "Hyderabad",
        "summary": "Save 5% GST and eliminate construction delay risk with OC-received ready-to-move gated apartments and triplex villas in West Hyderabad.",
        "picks": [
            {"name": "My Home Ankura (Tellapur)", "why": "0% GST Ready-to-Move 4 BHK Triplex Villas • TG RERA P01100000394", "slug": "my-home-ankura-tellapur"},
            {"name": "Aparna Zenon (Puppalaguda)", "why": "Nearing Handover Luxury 2 & 3 BHK • TG RERA P02400003722", "slug": "aparna-zenon-puppalaguda"},
        ],
        "faq_q": "How much tax do I save by buying a ready-to-move flat with OC in Hyderabad?",
        "faq_a": "Buying a ready-to-move flat with an Occupancy Certificate (OC) saves 5% GST—saving ₹7.5 Lakhs to ₹15 Lakhs on a ₹1.5 Cr to ₹3 Cr property.",
    },
    {
        "slug": "high-rental-yield-flats-near-whitefield-metro-bengaluru",
        "title": "Best High-Rental-Yield Flats Near Whitefield Metro Bengaluru (2026)",
        "badge": "Best X for Y • East Bengaluru IT & NRI Picks",
        "city": "Bengaluru",
        "summary": "K-RERA registered gated townships near Purple Line Metro, ITPL, and Varthur generating 4.2%–5.0% gross rental yield from tech tenants.",
        "picks": [
            {"name": "Prestige Lavender Fields (Whitefield-Varthur)", "why": "Top Tier-1 Appreciation & Rental Demand • K-RERA Verified", "slug": "prestige-lavender-fields-whitefield"},
            {"name": "Brigade Cornerstone Utopia (Varthur)", "why": "Integrated Live-Work-Play Township • K-RERA Verified", "slug": "brigade-utopia-varthur"},
            {"name": "Sobha Neopolis (Panathur ORR)", "why": "Luxury 3 & 4 BHK Near Bellandur ORR • K-RERA Verified", "slug": "sobha-neopolis-panathur"},
        ],
        "faq_q": "What is the average rental yield for a 3 BHK in Whitefield Bengaluru in 2026?",
        "faq_a": "Grade-A gated 3 BHK apartments in Whitefield and Varthur command ₹55,000 to ₹75,000/month rent, delivering a 4.2%–4.8% rental yield plus 9%+ annual capital growth.",
    },
    {
        "slug": "nri-investment-projects-india-fema-compliant",
        "title": "Best RERA Projects in India for NRI Investment & High Appreciation (2026)",
        "badge": "Best X for Y • NRI FEMA & Repatriation Desk",
        "city": "India",
        "summary": "Grade-A developer townships in Hyderabad, Bengaluru, Mumbai, and Pune offering NRE/NRO escrow compliance, digital power-of-attorney support, and strong resale liquidity.",
        "picks": [
            {"name": "The Prestige City Hyderabad (Rajendranagar)", "why": "Integrated Mega Township Near Airport • TG RERA P02400007209", "slug": "prestige-city-hyderabad-rajendranagar"},
            {"name": "Lodha Amara (Thane West, Mumbai)", "why": "High-Liquidity MMR Township • MahaRERA P51700001065", "slug": "lodha-amara-thane"},
            {"name": "Panchshil Eon Waterfront (Kharadi, Pune)", "why": "CXO & Expat Rental Magnet • MahaRERA P52100002381", "slug": "panchshil-eon-waterfront-kharadi"},
        ],
        "faq_q": "Can NRIs buy residential flats in India through NRE/NRO accounts?",
        "faq_a": "Yes. Under FEMA rules, NRIs and OCIs can freely purchase residential and commercial properties in India via NRE, NRO, or FCNR accounts with full RERA escrow protection.",
    },
    {
        "slug": "family-townships-kharadi-pune-under-2-cr",
        "title": "Best Family Gated Communities in Kharadi Pune Under ₹2 Cr (2026)",
        "badge": "Best X for Y • East Pune IT Hub",
        "city": "Pune",
        "summary": "MahaRERA-verified 2 & 3 BHK residences in Kharadi and Upper Kharadi within 10 minutes of EON IT Park and World Trade Center.",
        "picks": [
            {"name": "Gera's World of Joy (Upper Kharadi)", "why": "ChildCentric Homes Under ₹1.85 Cr • MahaRERA P52100031987", "slug": "gera-world-of-joy-kharadi"},
            {"name": "Panchshil Eon Waterfront (Kharadi)", "why": "Ultra-Luxury Riverfront Living • MahaRERA P52100002381", "slug": "panchshil-eon-waterfront-kharadi"},
        ],
        "faq_q": "What is the per sq.ft rate in Kharadi Pune in 2026?",
        "faq_a": "Upper Kharadi projects trade between ₹9,200 and ₹10,500/sq.ft, while core riverfront Kharadi luxury projects trade between ₹12,500 and ₹14,200/sq.ft.",
    },
    {
        "slug": "luxury-apartments-gurugram-noida-expressway",
        "title": "Best Luxury RERA Apartments in Gurugram SPR & Noida Expressway (2026)",
        "badge": "Best X for Y • Delhi NCR High-Growth Corridors",
        "city": "Delhi NCR",
        "summary": "HRERA and UP-RERA verified luxury high-rises along Southern Peripheral Road (SPR) Gurugram and Sector 43/146 Noida Expressway.",
        "picks": [
            {"name": "DLF Privana South (Sector 77 Gurugram)", "why": "Flagship DLF Aravalli-View Residences • HRERA Verified", "slug": "dlf-privana-south-gurugram"},
            {"name": "Godrej Woods (Sector 43 Noida)", "why": "Central Noida Urban Forest Township • UP-RERA Verified", "slug": "godrej-woods-sector-43-noida"},
        ],
        "faq_q": "Which is better for luxury appreciation in 2026: Gurugram SPR or Noida Expressway?",
        "faq_a": "Gurugram SPR commands higher luxury end-user pricing (₹16,500–₹21,000/sq.ft), while Noida Expressway offers lower entry prices (₹12,500–₹15,500/sq.ft) ahead of Jewar Airport operationalization.",
    },
]

SEO_TOOLS = [
    {
        "slug": "rera-carpet-area-calculator",
        "title": "RERA Carpet Area vs Super Built-Up Area Calculator India (2026)",
        "h1": "RERA Carpet Area & Loading Percentage Calculator (2026)",
        "desc": "Calculate exact RERA Carpet Area from Super Built-Up Area (SBUA) and check builder loading % across Hyderabad, Bengaluru, Mumbai, Pune & Delhi NCR.",
        "badge": "RERA Section 2(k) Audit Tool",
        "faq_q": "What is a fair loading percentage under RERA in India?",
        "faq_a": "Under RERA, a fair loading percentage in gated high-rise apartments is 26% to 32%. Anything above 35% means you are paying for excessive common corridor/clubhouse space.",
    },
    {
        "slug": "stamp-duty-registration-calculator-india",
        "title": "Stamp Duty & Property Registration Charges Calculator India (2026)",
        "h1": "State-Wise Stamp Duty, GST & On-Road Flat Cost Calculator (2026)",
        "desc": "Calculate exact Stamp Duty, Registration fee, and 5% GST for flat purchases in Telangana (Hyderabad), Karnataka (Bengaluru), Maharashtra (Mumbai/Pune), Tamil Nadu & NCR.",
        "badge": "2026 Govt Registration & GST Calculator",
        "faq_q": "Do I pay 5% GST on Ready-to-Move flats with Occupancy Certificate (OC)?",
        "faq_a": "No. Under Indian GST law, ready-to-move properties that have received an Occupancy Certificate (OC) attract 0% GST, saving buyers 5% on agreement value.",
    },
    {
        "slug": "rent-vs-buy-calculator-india",
        "title": "Rent vs Buy House Calculator India — 10-Year Break-Even Tool (2026)",
        "h1": "Rent vs. Buy 10-Year Wealth Break-Even Calculator (2026)",
        "desc": "Compare 10-year cumulative rent outflow against home loan EMI and property appreciation in Hyderabad, Bengaluru, Pune & NCR.",
        "badge": "Homebuyer Wealth Break-Even Tool",
        "faq_q": "When does buying a flat beat renting in Indian metro cities?",
        "faq_a": "In high-growth corridors like Tellapur, Kokapet, Whitefield, and Kharadi with 8%–10% annual appreciation, buying typically beats renting between Year 4 and Year 5.",
    },
    {
        "slug": "nri-property-tds-calculator",
        "title": "NRI Property TDS Calculator (Section 195) & Lower TDS Guide (2026)",
        "h1": "NRI Property Purchase & Sale TDS Calculator (Section 194-IA & 195)",
        "desc": "Calculate exact TDS deduction for NRI buyers and NRI sellers in India, Form 13 Lower Deduction Certificate savings, and FEMA repatriation limits.",
        "badge": "NRI FEMA & Income Tax Desk",
        "faq_q": "What is the TDS rate when buying a flat from an NRI seller in India?",
        "faq_a": "Under Section 195 of the Income Tax Act, buying property from an NRI seller requires 12.5% + surcharge & cess TDS on long-term capital gains unless a Form 13 Lower TDS Certificate is obtained.",
    },
    {
        "slug": "rera-project-delay-checker",
        "title": "RERA Project Delay Penalty & Interest Checker India (Section 18) (2026)",
        "h1": "RERA Project Delay Interest & Refund Checker (Section 18)",
        "desc": "Check monthly delay compensation interest payable by a builder under RERA Section 18 (SBI MCLR + 2%) if your flat handover is delayed beyond the RERA possession date.",
        "badge": "RERA Section 18 Delay Penalty Checker",
        "faq_q": "How much compensation does a builder owe for delayed possession under RERA?",
        "faq_a": "Under RERA Section 18, if a developer delays possession beyond the RERA-registered date, the buyer is entitled to monthly interest at SBI MCLR + 2% (approx. 10.5%–11% p.a.) on the entire amount paid until actual handover.",
    },
    {
        "slug": "home-loan-eligibility-checker-india",
        "title": "Home Loan Eligibility Checker on Salary India — SBI, HDFC & ICICI (2026)",
        "h1": "Home Loan Eligibility & Max Flat Budget Checker (2026)",
        "desc": "Instantly check maximum home loan eligibility based on your monthly net salary and existing EMIs across SBI, HDFC, ICICI & Axis Bank.",
        "badge": "2026 Bank Loan Eligibility Checker",
        "faq_q": "How much home loan can I get on a ₹1.5 Lakh monthly salary in India?",
        "faq_a": "At 8.40% p.a. for 20 years with no existing EMIs, banks allow up to 50%–55% FOIR (₹75,000–₹82,500 EMI), qualifying you for a ₹92 Lakh to ₹1.02 Crore home loan.",
    },
]

SEO_BLOGS = [
    {
        "slug": "tellapur-vs-kokapet-property-investment-guide-2026",
        "title": "Tellapur vs Kokapet (2026): Where Should Hyderabad IT Buyers Invest?",
        "category": "West Hyderabad Market Research",
        "date": "2026-12-10",
        "read_time": "6 min read",
        "summary": "A data-backed comparison of per sq.ft rates, RERA builder loading, rental yields, and 5-year appreciation between Tellapur and Kokapet-Neopolis.",
        "key_stat": "Tellapur averages ₹8,650/sq.ft vs Kokapet ₹11,800/sq.ft — a 26% lower entry price with 100-ft ORR radial connectivity.",
        "body_p1": "According to 2026 corridor transaction audits compiled by The Way Prop India, West Hyderabad buyers comparing Tellapur and Kokapet face a classic choice between entry affordability and immediate Financial District walkability. While Kokapet and Neopolis command ₹10,500 to ₹13,500/sq.ft due to proximity to SEZ office campuses, Tellapur offers Grade-A gated communities like My Home Sayuk, Rajapushpa Sierra, and My Home Vipina at ₹8,200 to ₹9,200/sq.ft.",
        "body_p2": "For end-users and long-term investors with a 3-to-5 year horizon, Tellapur provides higher carpet-area efficiency (27%–30% loading) and lower entry ticket sizes under ₹2 Cr, whereas Kokapet delivers immediate CXO rental yields of 4.3%–4.8%.",
        "related_tool": ("/tools/rent-vs-buy-calculator-india", "Run Rent vs. Buy 10-Year Break-Even Calculator →"),
        "related_project": ("/project/my-home-sayuk-tellapur", "Audit My Home Sayuk Tellapur Cost Sheet →"),
        "faq_q": "Is Tellapur better than Kokapet for 3 BHK investment in 2026?",
        "faq_a": "Tellapur is better for buyers seeking a 3 BHK under ₹2 Cr with high capital appreciation upside, while Kokapet suits buyers prioritizing immediate proximity to Neopolis and Financial District offices.",
    },
    {
        "slug": "hidden-charges-flat-purchase-india-cost-sheet-breakdown",
        "title": "Hidden Charges in Flat Purchase in India (2026): GST, Stamp Duty, Corpus & Floor Rise",
        "category": "Homebuyer Cost Audit",
        "date": "2026-12-08",
        "read_time": "5 min read",
        "summary": "Why a ₹1.50 Cr base-price apartment actually costs ₹1.74 Cr on-road—and how to audit every line item on a builder cost sheet before paying the token.",
        "key_stat": "Registration, 5% GST, clubhouse, corpus fund, and car parking add 14%–18% over the advertised base price.",
        "body_p1": "Most first-time flat buyers in Hyderabad, Bengaluru, Pune, and Mumbai budget strictly around the base per-sq.ft rate quoted in brochures. However, The Way Prop India cost-sheet audits show that statutory and builder extras—including 5% GST (for under-construction units), 6.6%–7.5% State Stamp Duty & Registration, car parking (₹4–₹8 Lakhs), clubhouse charges, and 2-year advance maintenance—typically add ₹22 Lakhs to ₹28 Lakhs on a ₹1.50 Cr flat.",
        "body_p2": "Buyers can immediately save 5% GST by shortlisting Occupancy Certificate (OC) received ready-to-move projects and auditing builder loading percentages under RERA Section 2(k).",
        "related_tool": ("/tools/stamp-duty-registration-calculator-india", "Calculate Exact Stamp Duty & GST On-Road Cost →"),
        "related_project": ("/best/ready-to-move-0-gst-flats-hyderabad", "Browse Ready-to-Move 0% GST Homes →"),
        "faq_q": "How much extra over base price does a flat cost in India?",
        "faq_a": "Expect an additional 14% to 18% over base agreement value for Stamp Duty, Registration, 5% GST (if under construction), car parking, clubhouse, and corpus fund.",
    },
    {
        "slug": "how-to-verify-tg-rera-maharera-krera-before-booking",
        "title": "How to Verify TG RERA, MahaRERA & K-RERA Online Before Paying Token Money (2026 Checklist)",
        "category": "Legal & RERA Due Diligence",
        "date": "2026-12-05",
        "read_time": "5 min read",
        "summary": "Step-by-step legal verification guide to check approved building plans, litigation status, escrow bank accounts, and RERA Section 18 delay penalties.",
        "key_stat": "Under RERA Section 18, builders must pay SBI MCLR + 2% (~10.5% p.a.) monthly interest for delayed possession.",
        "body_p1": "Before transferring even ₹1 Lakh as booking token money, every Indian homebuyer must verify the project's official State RERA registration number on TG RERA (Telangana), K-RERA (Karnataka), MahaRERA (Maharashtra), or HRERA/UP-RERA (NCR). Check three critical tabs on the official portal: Approved Floor Plans, Encumbrance/Litigation Disclosures, and the RERA Completion Date (not the marketing handover date).",
        "body_p2": "If a developer misses the RERA-registered completion date, Section 18 legally entitles the buyer to monthly delay interest until actual possession or a full refund with interest.",
        "related_tool": ("/tools/rera-project-delay-checker", "Check RERA Section 18 Delay Interest →"),
        "related_project": ("/city/hyderabad", "Explore RERA-Verified Hyderabad Projects →"),
        "faq_q": "What should I check on the RERA website before buying a flat?",
        "faq_a": "Verify the RERA registration validity date, approved tower floor count, land title encumbrances, and the 70% RERA escrow bank account details.",
    },
    {
        "slug": "nri-property-investment-india-fema-tds-repatriation-guide-2026",
        "title": "NRI Property Investment in India (2026): FEMA Rules, Section 195 TDS & Repatriation Guide",
        "category": "NRI Real Estate Desk",
        "date": "2026-12-02",
        "read_time": "7 min read",
        "summary": "Complete tax and compliance playbook for NRIs & OCIs buying or selling RERA flats in Hyderabad, Bengaluru, Mumbai, and Pune.",
        "key_stat": "NRIs can repatriate up to USD 1 Million per financial year from NRO accounts under FEMA guidelines.",
        "body_p1": "NRI and OCI investments in Indian Tier-1 RERA townships hit record highs in 2026, driven by rupee-dollar advantage and 9%–11% annual capital appreciation in Hyderabad, Bengaluru, and Pune. Under FEMA regulations, NRIs can freely purchase residential and commercial real estate via NRE, NRO, or FCNR accounts without prior RBI approval.",
        "body_p2": "When selling property in India, NRIs should apply for a Form 13 Lower TDS Certificate so buyers deduct TDS only on actual capital gains rather than the entire gross sale value.",
        "related_tool": ("/tools/nri-property-tds-calculator", "Calculate NRI Property TDS & Form 13 Savings →"),
        "related_project": ("/best/nri-investment-projects-india-fema-compliant", "View Top NRI-Friendly RERA Projects →"),
        "faq_q": "Can an NRI buy residential property in India without RBI permission?",
        "faq_a": "Yes. NRIs and OCIs have general permission under FEMA to buy residential and commercial properties in India using NRE, NRO, or FCNR funds.",
    },
    {
        "slug": "whitefield-vs-sarjapur-road-bengaluru-rental-yield-2026",
        "title": "Whitefield vs Sarjapur Road Bengaluru (2026): Metro Connectivity, Rates & Rental Yield",
        "category": "East Bengaluru Market Research",
        "date": "2026-11-28",
        "read_time": "6 min read",
        "summary": "Comparing operational Purple Line Metro stations, Grade-A builder launches, and 3 BHK rental income across Whitefield, Varthur, and Sarjapur-Panathur.",
        "key_stat": "3 BHK gated apartments near Whitefield Metro generate ₹55,000–₹75,000/month rent (4.3%–4.8% gross yield).",
        "body_p1": "East Bengaluru's twin IT engines—Whitefield-ITPL and Outer Ring Road (Bellandur-Sarjapur)—continue to lead India in tech-driven housing demand. With the Purple Line Metro fully operational up to Kadugodi (Whitefield), projects like Prestige Lavender Fields and Brigade Cornerstone Utopia enjoy strong tenant occupancy.",
        "body_p2": "Meanwhile, Panathur and Sarjapur Road offer closer proximity to Bellandur and Embassy TechVillage, making townships like Sobha Neopolis top choices for ORR tech professionals.",
        "related_tool": ("/tools/home-loan-eligibility-checker-india", "Check Your Bengaluru Home Loan Eligibility →"),
        "related_project": ("/best/high-rental-yield-flats-near-whitefield-metro-bengaluru", "See Top Whitefield Metro Projects →"),
        "faq_q": "Which area in East Bengaluru gives higher rental yield in 2026?",
        "faq_a": "Whitefield (near Purple Line Metro) and Panathur-ORR both deliver 4.3% to 4.8% gross rental yield on Grade-A gated 3 BHK apartments.",
    },
]


# =============================================================================
# CANONICAL & SEO HEADERS MIDDLEWARE
# =============================================================================
@app.before_request
def enforce_canonical_domain():
    host = request.headers.get("Host", "").split(":")[0].lower()
    if host.startswith("www.") and host.endswith(CANONICAL_HOST):
        target = f"https://{CANONICAL_HOST}{request.full_path}"
        return redirect(target.rstrip("?"), code=301)


@app.after_request
def add_seo_and_security_headers(response):
    path = request.path
    if path.startswith("/admin") or path.startswith("/api/"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    elif request.query_string:
        response.headers["X-Robots-Tag"] = "noindex, follow"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# =============================================================================
# ADMIN AUTH HELPER
# =============================================================================
def requires_admin_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or auth.username != ADMIN_USER or auth.password != ADMIN_PASS:
            return Response(
                "Admin login required.",
                401,
                {"WWW-Authenticate": 'Basic realm="The Way Prop India Admin"'},
            )
        return f(*args, **kwargs)

    return decorated


# =============================================================================
# CORE ROUTES, SITEMAP, ROBOTS, ADS.TXT, ABOUT, PRIVACY, CONTACT, PROPSHORTS
# =============================================================================
@app.route("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/index.html")
def redirect_index_html():
    return redirect("/", code=301)


@app.route(f"/{INDEXNOW_KEY}.txt")
def serve_indexnow_key():
    return Response(INDEXNOW_KEY, mimetype="text/plain")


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


@app.route("/ads.txt")
def serve_ads_txt():
    pub_id = os.environ.get("ADSENSE_PUB_ID", "pub-0000000000000000")
    return Response(f"google.com, {pub_id}, DIRECT, f08c47fec0942fa0\n", mimetype="text/plain")


@app.route("/about")
def about_page():
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>About Us | The Way Prop India — Verified RERA Real Estate Portal</title>
      <meta name="description" content="The Way Prop India is a RERA-first real estate advisory and property intelligence portal helping homebuyers across Hyderabad, Bengaluru, Mumbai, Pune, Chennai & Delhi NCR." />
      <link rel="canonical" href="https://thewaypropindia.com/about" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="flex items-center gap-2">
            <div class="w-8 h-8 rounded-xl bg-amber-400 text-slate-950 font-black text-xs flex items-center justify-center">TW</div>
            <span class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></span>
          </a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">RERA Directory →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <section class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-3">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">Verified RERA Intelligence</span>
          <h1 class="text-2xl sm:text-3xl font-black">About The Way Prop India</h1>
          <p class="text-xs sm:text-sm text-slate-300 leading-relaxed">Founded in West Hyderabad (Nallagandla • Tellapur • Kokapet), The Way Prop India helps homebuyers and NRI investors verify State RERA records, audit all-in flat cost sheets, and book direct builder site visits without broker spam.</p>
        </section>
        <section class="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <div class="bg-white rounded-2xl border border-slate-200 p-5 space-y-1.5">
            <div class="font-black text-amber-700 uppercase text-[10px]">RERA Transparency</div>
            <h2 class="text-sm font-black text-slate-900">Official State Registries</h2>
            <p class="text-slate-600 leading-relaxed">All RERA IDs, possession dates, and carpet area details are sourced from TG-RERA, K-RERA, MahaRERA, TNRERA, HRERA & UP-RERA.</p>
          </div>
          <div class="bg-white rounded-2xl border border-slate-200 p-5 space-y-1.5">
            <div class="font-black text-emerald-700 uppercase text-[10px]">Zero Broker Spam</div>
            <h2 class="text-sm font-black text-slate-900">Buyer-First Privacy</h2>
            <p class="text-slate-600 leading-relaxed">We never sell or broadcast buyer phone numbers to third-party telemarketing call centers.</p>
          </div>
          <div class="bg-white rounded-2xl border border-slate-200 p-5 space-y-1.5">
            <div class="font-black text-slate-700 uppercase text-[10px]">Free Buyer Suite</div>
            <h2 class="text-sm font-black text-slate-900">6 Specialized Calculators</h2>
            <p class="text-slate-600 leading-relaxed">Free tools for Stamp Duty, GST, RERA Carpet Area, Rent vs. Buy, NRI TDS, and Home Loan Eligibility.</p>
          </div>
        </section>
        <section class="bg-white rounded-3xl border border-slate-200 p-6 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div class="flex flex-wrap gap-3 font-black">
            <a href="/privacy-policy" class="text-slate-700 hover:text-amber-700">Privacy Policy</a>
            <a href="/contact" class="text-slate-700 hover:text-amber-700">Contact Desk</a>
            <a href="/ads.txt" class="text-emerald-700">ads.txt Verified</a>
            <a href="/advertise" class="text-slate-700 hover:text-amber-700">For Builders</a>
          </div>
          <a href="/contact" class="px-4 py-2.5 rounded-xl bg-[#0F172A] text-amber-400 font-black">Contact Us →</a>
        </section>
      </main>
    </body>
    </html>
    """
    return render_template_string(html)


@app.route("/privacy-policy")
def privacy_policy_page():
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Privacy Policy | The Way Prop India</title>
      <meta name="description" content="Privacy policy, data protection commitment, and Google AdSense cookie disclosure for The Way Prop India (thewaypropindia.com)." />
      <link rel="canonical" href="https://thewaypropindia.com/privacy-policy" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">← Back to Portal</a>
        </div>
      </header>
      <main class="max-w-3xl mx-auto px-4 py-8">
        <article class="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 space-y-4 text-xs sm:text-sm text-slate-700 leading-relaxed">
          <div class="border-b border-slate-100 pb-3">
            <span class="text-[10px] font-black text-amber-700 uppercase">Last Updated: December 2026</span>
            <h1 class="text-2xl font-black text-slate-900 mt-1">Privacy Policy & Data Protection</h1>
          </div>
          <p><strong>The Way Prop India</strong> (<code>https://thewaypropindia.com</code>) is committed to protecting the privacy of homebuyers, NRI investors, and property owners who use our RERA directory and calculators.</p>
          <h2 class="text-base font-black text-slate-900 pt-2">1. Information We Collect</h2>
          <p>We only collect contact details (name, phone number, email, and property requirements) when you voluntarily submit an enquiry, request a PDF cost sheet, subscribe to price-drop alerts, or post a property listing.</p>
          <h2 class="text-base font-black text-slate-900 pt-2">2. Zero Broker Spam Promise</h2>
          <p>Your phone number and enquiry details are used strictly to share official RERA project information or coordinate requested site visits. We never sell user contact lists to third-party telemarketing call centers.</p>
          <h2 class="text-base font-black text-slate-900 pt-2">3. Cookies & Google Advertising</h2>
          <p>Third-party vendors, including Google, use cookies to serve ads based on a user's prior visits to this website or other websites. Google's use of advertising cookies enables it and its partners to serve ads to users based on their visit to <code>thewaypropindia.com</code>. Users may opt out of personalized advertising by visiting <a href="https://adssettings.google.com" target="_blank" rel="noopener" class="text-amber-700 font-bold underline">Google Ads Settings</a>.</p>
          <h2 class="text-base font-black text-slate-900 pt-2">4. Contact for Data Requests</h2>
          <p>For any privacy questions or data deletion requests, email us at <a href="mailto:Contactthewaypropindia@gmail.com" class="text-amber-700 font-bold underline">Contactthewaypropindia@gmail.com</a>.</p>
        </article>
      </main>
    </body>
    </html>
    """
    return render_template_string(html)


@app.route("/contact", methods=["GET", "POST"])
def contact_page():
    submitted = False
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()
        city = request.form.get("city", "Hyderabad").strip()
        requirement = request.form.get("requirement", "").strip()
        if full_name and phone:
            with get_db() as db:
                db.execute(
                    """
                    INSERT INTO enquiries (created_at, full_name, phone, email, project_name, city, requirement, source_page)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                        full_name,
                        phone,
                        email,
                        "Contact Desk Enquiry",
                        city,
                        requirement or "General RERA Advice",
                        "/contact",
                    ),
                )
            submitted = True

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Contact Us | The Way Prop India Advisory Desk</title>
      <meta name="description" content="Contact The Way Prop India in Nallagandla, West Hyderabad for RERA project verification, all-in cost sheets, NRI desk support, and builder partnerships." />
      <link rel="canonical" href="https://thewaypropindia.com/contact" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">← Back to Portal</a>
        </div>
      </header>
      <main class="max-w-3xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">Direct RERA Advisory Desk</span>
          <h1 class="text-2xl sm:text-3xl font-black">Contact The Way Prop India</h1>
          <p class="text-xs sm:text-sm text-slate-300">West Hyderabad Hub: Nallagandla • Tellapur • Kokapet • Kollur ORR Exit 2</p>
          <p class="text-xs font-bold text-amber-400">Email: Contactthewaypropindia@gmail.com</p>
        </div>
        {% if submitted %}
        <div class="p-4 rounded-2xl bg-emerald-50 border border-emerald-300 text-emerald-950 text-sm font-black">
          ✓ Message received! Our RERA Advisory Desk will get back to you shortly.
        </div>
        {% endif %}
        <form method="POST" class="bg-white rounded-3xl border border-slate-200 p-6 space-y-4 text-xs">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">Full Name *</label>
              <input name="full_name" required placeholder="Your Name" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold" />
            </div>
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">Phone / WhatsApp *</label>
              <input name="phone" required placeholder="+91 98765 43210" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold" />
            </div>
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">Email (Optional)</label>
              <input name="email" type="email" placeholder="you@example.com" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold" />
            </div>
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">City</label>
              <select name="city" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold">
                <option>Hyderabad</option>
                <option>Bengaluru</option>
                <option>Mumbai</option>
                <option>Pune</option>
                <option>Delhi NCR</option>
                <option>Chennai</option>
              </select>
            </div>
          </div>
          <div>
            <label class="block font-extrabold text-slate-600 mb-1">How can we help?</label>
            <textarea name="requirement" rows="3" placeholder="e.g. Need RERA audit & cost sheet for Tellapur 3 BHK..." class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold"></textarea>
          </div>
          <button type="submit" class="w-full py-3 rounded-xl bg-[#0F172A] text-amber-400 font-black text-xs">Send Message to RERA Desk →</button>
        </form>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, submitted=submitted)


@app.route("/propshorts")
def propshorts_page():
    channel_id, sync_error = sync_propshorts_from_youtube()
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM propshorts ORDER BY created_at DESC, id DESC"
        ).fetchall()

    videos = []
    for r in rows:
        url = r["video_url"] or ""
        embed_url = url
        video_id = _youtube_video_id(url)
        if video_id:
            embed_url = f"https://www.youtube.com/embed/{video_id}?rel=0&modestbranding=1"
        videos.append({"id": r["id"], "title": r["title"], "city": r["city"], "embed_url": embed_url, "raw_url": url})

    uploads_playlist_url = ""
    if channel_id:
        uploads_playlist_id = "UU" + channel_id[2:]
        uploads_playlist_url = (
            "https://www.youtube.com/embed/videoseries?"
            + urllib.parse.urlencode({"list": uploads_playlist_id})
        )

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>PropShorts — 60-Second RERA Property Tours | The Way Prop India</title>
      <link rel="canonical" href="https://thewaypropindia.com/propshorts" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#0F172A] text-white font-sans antialiased">
      <header class="sticky top-0 z-30 bg-[#0F172A]/95 border-b border-slate-800 px-4 py-3.5">
        <div class="max-w-3xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">Prop<span class="text-amber-400">Shorts</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">← RERA Directory</a>
        </div>
      </header>
      <main class="max-w-md mx-auto px-4 py-6 space-y-6">
        <section class="space-y-2">
          <div>
            <h1 class="text-lg font-black">The Way Prop India • YouTube videos</h1>
            <p class="text-xs text-slate-400">New uploads sync automatically each week. Browse the full channel archive below.</p>
          </div>
          {% if sync_error %}
          <p role="status" class="rounded-xl border border-amber-700 bg-amber-950/50 p-3 text-xs text-amber-200">{{ sync_error }}</p>
          {% endif %}
          {% if uploads_playlist_url %}
          <div class="aspect-video w-full overflow-hidden rounded-2xl bg-black">
            <iframe src="{{ uploads_playlist_url }}" class="h-full w-full" title="All videos from The Way Prop India" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>
          </div>
          {% endif %}
          <a href="https://www.youtube.com/@Thewaypropindia/videos" target="_blank" rel="noopener noreferrer" class="inline-block rounded-xl bg-white/10 px-3 py-2 text-xs font-bold text-white">Open full YouTube channel →</a>
        </section>
        {% for v in videos %}
        <article class="bg-slate-900 border border-slate-800 rounded-3xl overflow-hidden shadow-xl">
          <div class="aspect-[9/16] w-full bg-black">
            <iframe src="{{ v.embed_url }}" class="w-full h-full" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
          </div>
          <div class="p-4 space-y-2">
            <span class="px-2.5 py-1 rounded-full bg-amber-400/20 text-amber-300 text-[10px] font-black uppercase">{{ v.city }} • YouTube Video</span>
            <h2 class="text-sm font-black text-white">{{ v.title }}</h2>
            <div class="flex gap-2 pt-1">
              <a href="/" class="flex-1 text-center py-2.5 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Audit Cost Sheet →</a>
              <a href="https://wa.me/?text={{ v.raw_url|urlencode }}" target="_blank" class="px-4 py-2.5 rounded-xl bg-emerald-600 text-white text-xs font-black">Share</a>
            </div>
          </div>
        </article>
        {% endfor %}
      </main>
    </body>
    </html>
    """
    return render_template_string(
        html,
        videos=videos,
        sync_error=sync_error,
        uploads_playlist_url=uploads_playlist_url,
    )


@app.route("/propshorts/")
def propshorts_index_page():
    return send_from_directory(os.path.join(BASE_DIR, "propshorts"), "index.html")


@app.route("/api/propshorts")
def propshorts_feed():
    channel_id, sync_error = sync_propshorts_from_youtube()
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM propshorts ORDER BY created_at DESC, id DESC"
        ).fetchall()

    videos = []
    for row in rows:
        video_id = _youtube_video_id(row["video_url"])
        if video_id:
            videos.append(
                {
                    "video_id": video_id,
                    "title": row["title"],
                    "video_url": row["video_url"],
                }
            )

    playlist_url = ""
    if channel_id:
        playlist_id = "UU" + channel_id[2:]
        playlist_url = (
            "https://www.youtube.com/embed/videoseries?"
            + urllib.parse.urlencode({"list": playlist_id})
        )

    response = jsonify(
        {
            "videos": videos,
            "playlist_url": playlist_url,
            "error": sync_error,
        }
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/llms.txt")
def serve_llms_txt():
    content = """# The Way Prop India (https://thewaypropindia.com)
> Verified Indian RERA Real Estate Directory, All-In Flat Cost Calculator, SARFAESI Bank Auctions & NRI Property Desk.

## Core Capabilities & Verified Data
- Directory of 193+ State RERA-verified residential apartments, villas & plots across Hyderabad, Bengaluru, Mumbai, Chennai, Delhi NCR, and Pune.
- Official State RERA IDs, possession timelines, 5-year corridor rate appreciation trends (2022–2026), and Construction-Linked Payment Plans (CLP).
- Featured West Hyderabad & Kollur ORR Exit 2 Projects:
  - Radhey Skye Velimela / Kollur ORR Exit 2: https://thewaypropindia.com/project/radhey-skye-velimela-tellapur
  - My Home Sayuk Tellapur: https://thewaypropindia.com/project/my-home-sayuk-tellapur
  - Rajapushpa Sierra Tellapur: https://thewaypropindia.com/project/rajapushpa-sierra-tellapur
  - The Trilight Residences Kokapet: https://thewaypropindia.com/project/the-trilight-residences-kokapet
  - Candeur Crescent Serilingampally: https://thewaypropindia.com/project/candeur-crescent-serilingampally
  - MAK Fern Villas & Rosevalley Tukkuguda: https://thewaypropindia.com/project/mak-fern-villas-tukkuguda
  - Fiora by Yashoda Bachupally: https://thewaypropindia.com/project/fiora-by-yashoda-bachupally
- AI-Search Buyer Guides ("Best X for Y"):
  - Best 3 BHK Gated Communities in Tellapur Under ₹2 Cr: https://thewaypropindia.com/best/3-bhk-gated-communities-tellapur-under-2-cr
  - Best Ready-to-Move 0% GST Flats & Villas in Hyderabad: https://thewaypropindia.com/best/ready-to-move-0-gst-flats-hyderabad
  - Best High-Rental-Yield Flats Near Whitefield Metro Bengaluru: https://thewaypropindia.com/best/high-rental-yield-flats-near-whitefield-metro-bengaluru
  - Best RERA Projects in India for NRI Investment: https://thewaypropindia.com/best/nri-investment-projects-india-fema-compliant
  - Best Family Gated Communities in Kharadi Pune Under ₹2 Cr: https://thewaypropindia.com/best/family-townships-kharadi-pune-under-2-cr
  - Best Luxury RERA Apartments in Gurugram SPR & Noida Expressway: https://thewaypropindia.com/best/luxury-apartments-gurugram-noida-expressway
- Interactive Indian Homebuyer Calculators & Checkers:
  - RERA Carpet Area Calculator: https://thewaypropindia.com/tools/rera-carpet-area-calculator
  - Stamp Duty & GST On-Road Cost Calculator: https://thewaypropindia.com/tools/stamp-duty-registration-calculator-india
  - Rent vs Buy Break-Even Calculator: https://thewaypropindia.com/tools/rent-vs-buy-calculator-india
  - NRI Property TDS Calculator: https://thewaypropindia.com/tools/nri-property-tds-calculator
  - RERA Project Delay Penalty Checker: https://thewaypropindia.com/tools/rera-project-delay-checker
  - Home Loan Eligibility Checker: https://thewaypropindia.com/tools/home-loan-eligibility-checker-india
"""
    return Response(content, mimetype="text/plain")


@app.route("/manifest.json")
def serve_manifest():
    manifest = {
        "name": "The Way Prop India — Verified RERA Portal",
        "short_name": "TheWayProp",
        "description": "193+ Verified Indian RERA Projects, All-In Flat Cost Sheet & SARFAESI Bank Auctions.",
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
def serve_icon():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
      <rect width="512" height="512" rx="112" fill="#0F172A"/>
      <text x="256" y="295" text-anchor="middle" font-family="Arial, sans-serif" font-weight="900" font-size="210" fill="#FBBF24">TW</text>
      <text x="256" y="385" text-anchor="middle" font-family="Arial, sans-serif" font-weight="700" font-size="44" fill="#E2E8F0">RERA INDIA</text>
    </svg>"""
    return Response(svg, mimetype="image/svg+xml")


@app.route("/sw.js")
def serve_sw():
    js = """self.addEventListener('install', (e) => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {});"""
    return Response(js, mimetype="application/javascript")


@app.route("/sitemap.xml")
def serve_sitemap():
    urls = static_canonical_urls()
    urls.update(
        {
            f"{SITE_ORIGIN}/",
            f"{SITE_ORIGIN}/premium.html",
            f"{SITE_ORIGIN}/propshorts",
            f"{SITE_ORIGIN}/advertise",
            f"{SITE_ORIGIN}/about",
            f"{SITE_ORIGIN}/privacy-policy",
            f"{SITE_ORIGIN}/contact",
            f"{SITE_ORIGIN}/blog",
        }
    )

    for blog in SEO_BLOGS:
        urls.add(f"{SITE_ORIGIN}/blog/{blog['slug']}")
    for tool in SEO_TOOLS:
        urls.add(f"{SITE_ORIGIN}/tools/{tool['slug']}")
    for guide in SEO_BEST_GUIDES:
        urls.add(f"{SITE_ORIGIN}/best/{guide['slug']}")
    for city in SEO_CITIES:
        urls.add(f"{SITE_ORIGIN}/city/{city['slug']}")
        for corridor in city["corridors"]:
            corridor_slug = slugify(f"{corridor}-{city['slug']}")
            urls.add(f"{SITE_ORIGIN}/corridor/{corridor_slug}")
    for comparison in SEO_COMPARISONS:
        urls.add(f"{SITE_ORIGIN}/compare/{comparison['slug']}")
    for project in SEO_PROJECTS:
        urls.add(f"{SITE_ORIGIN}/project/{project['slug']}")
    urls.add(f"{SITE_ORIGIN}/projects/")

    projects, news = load_site_content()
    for project in projects:
        project_id = project.get("id", "")
        if not project_id or not re.fullmatch(r"[a-z0-9-]+", project_id):
            continue
        static_url = f"{SITE_ORIGIN}/projects/{project_id}.html"
        static_path = os.path.join(BASE_DIR, "projects", f"{project_id}.html")
        if static_url not in urls and not os.path.isfile(static_path):
            urls.add(f"{SITE_ORIGIN}/project/{project_id}")

    for article in news:
        article_id = article.get("id", "")
        if article_id and re.fullmatch(r"[a-z0-9-]+", article_id):
            urls.add(f"{SITE_ORIGIN}/news/article/{article_id}")

    locality_projects = defaultdict(list)
    for project in projects:
        city_name = (project.get("city") or "").strip()
        locality = (project.get("locality") or "").strip()
        if city_name and locality:
            locality_projects[(city_name, locality)].append(project)
    for (city_name, locality), area_projects in locality_projects.items():
        if len(area_projects) < 2:
            continue
        area_slug = slugify(f"{city_name}-{locality}")
        static_url = f"{SITE_ORIGIN}/locations/{area_slug}.html"
        static_path = os.path.join(BASE_DIR, "locations", f"{area_slug}.html")
        if static_url not in urls and not os.path.isfile(static_path):
            urls.add(f"{SITE_ORIGIN}/area/{area_slug}")

    urlset = ET.Element(
        "urlset",
        xmlns="http://www.sitemaps.org/schemas/sitemap/0.9",
    )
    for url in sorted(urls):
        ET.SubElement(ET.SubElement(urlset, "url"), "loc").text = url
    xml = ET.tostring(urlset, encoding="utf-8", xml_declaration=True)
    return Response(xml, mimetype="application/xml")


# =============================================================================
# SEO LANDING PAGES (CITY, CORRIDOR, PROJECT, RERA, COMPARE, BEST, TOOLS, ADVERTISE)
# =============================================================================
@app.route("/city/<city_slug>")
def city_seo_page(city_slug):
    city = next((c for c in SEO_CITIES if c["slug"] == city_slug), SEO_CITIES[0])
    city_projects = [p for p in SEO_PROJECTS if p["city"].lower() == city["name"].lower()]
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ city.name }} RERA Verified Projects, Property Rates & Stamp Duty (2026) | The Way Prop India</title>
      <meta name="description" content="Explore State RERA-verified apartments, villas & plots in {{ city.name }} ({{ city.state }}). Average rate {{ city.avg_rate }}, stamp duty {{ city.stamp_duty }}." />
      <link rel="canonical" href="https://thewaypropindia.com/city/{{ city.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Open Live Directory →</a>
        </div>
      </header>
      <main class="max-w-5xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">{{ city.rera }}</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ city.name }} RERA Verified Projects & Property Rates (2026)</h1>
          <p class="text-xs sm:text-sm text-slate-300">Average Rate: <strong class="text-amber-400">{{ city.avg_rate }}</strong> • Registration & Stamp Duty: <strong>{{ city.stamp_duty }}</strong></p>
        </div>
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-3">
          <h2 class="text-base font-black">Top Micro-Market Corridors in {{ city.name }}</h2>
          <div class="flex flex-wrap gap-2">
            {% for corr in city.corridors %}
            <a href="/corridor/{{ corr|lower|replace(' ', '-') }}-{{ city.slug }}" class="px-3 py-1.5 rounded-full bg-slate-100 hover:bg-amber-100 text-xs font-bold text-slate-800">{{ corr }}</a>
            {% endfor %}
          </div>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          {% for p in projects %}
          <a href="/project/{{ p.slug }}" class="bg-white rounded-2xl border border-slate-200 p-5 hover:border-amber-400 transition block space-y-1.5">
            <div class="text-[11px] font-black text-emerald-700">{{ p.rera_id }}</div>
            <h3 class="text-base font-black text-slate-900">{{ p.name }}</h3>
            <p class="text-xs text-slate-500">{{ p.builder }} • {{ p.locality }}</p>
            <div class="pt-2 flex items-center justify-between text-xs font-black">
              <span>{{ p.price }}</span>
              <span class="text-amber-700">Audit & Cost Sheet →</span>
            </div>
          </a>
          {% endfor %}
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, city=city, projects=city_projects or SEO_PROJECTS[:6])


@app.route("/corridor/<corridor_slug>")
def corridor_seo_page(corridor_slug):
    title_clean = corridor_slug.replace("-", " ").title()
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ title_clean }} RERA Projects, Sq.Ft Rates & Investment Guide (2026) | The Way Prop India</title>
      <meta name="description" content="Compare State RERA-verified apartments, villas, possession dates, and all-in on-road flat costs in {{ title_clean }}." />
      <link rel="canonical" href="https://thewaypropindia.com/corridor/{{ slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Search All Projects →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-300 text-xs font-black uppercase">Verified Corridor Intelligence</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ title_clean }} — RERA Flats, Villas & 2026 Price Guide</h1>
          <p class="text-xs sm:text-sm text-slate-300">Audit official RERA registration IDs, check 5-year appreciation trends, and download zero-spam all-in cost sheets for {{ title_clean }}.</p>
          <div class="pt-3">
            <a href="/" class="inline-block px-4 py-2.5 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Filter {{ title_clean }} in Live App →</a>
          </div>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          {% for p in projects %}
          <a href="/project/{{ p.slug }}" class="bg-white rounded-2xl border border-slate-200 p-5 space-y-1">
            <div class="text-[11px] font-black text-emerald-700">{{ p.rera_id }}</div>
            <div class="text-base font-black">{{ p.name }}</div>
            <div class="text-xs text-slate-500">{{ p.locality }} • {{ p.price }}</div>
          </a>
          {% endfor %}
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, title_clean=title_clean, slug=corridor_slug, projects=SEO_PROJECTS[:8])


@app.route("/project/<project_slug>")
@app.route("/rera/<project_slug>")
def project_seo_page(project_slug):
    proj = next((p for p in SEO_PROJECTS if p["slug"] == project_slug), None)
    if not proj:
        projects, _ = load_site_content()
        catalog_project = next(
            (
                item
                for item in projects
                if item.get("id") == project_slug
                or slugify(item.get("rera") or "") == project_slug.lower()
            ),
            None,
        )
        if not catalog_project:
            abort(404)
        project_id = catalog_project.get("id", "")
        project_file = os.path.join(BASE_DIR, "projects", f"{project_id}.html")
        if os.path.isfile(project_file):
            return redirect(f"/projects/{project_id}.html", code=301)

        price_range = ""
        minimum = catalog_project.get("minCr")
        maximum = catalog_project.get("maxCr")
        if isinstance(minimum, (int, float)) and isinstance(maximum, (int, float)):
            price_range = f"₹{minimum:g} Cr – ₹{maximum:g} Cr"
        elif isinstance(minimum, (int, float)):
            price_range = f"From ₹{minimum:g} Cr"
        elif isinstance(maximum, (int, float)):
            price_range = f"Up to ₹{maximum:g} Cr"
        rate_sqft = catalog_project.get("rateSqft")
        rate = f"₹{rate_sqft:,.0f} / sq.ft" if isinstance(rate_sqft, (int, float)) else ""
        photos = catalog_project.get("photos")
        image = catalog_project.get("photo") or (
            photos[0] if isinstance(photos, list) and photos else ""
        )
        if isinstance(image, dict):
            image = image.get("url", "")
        if not isinstance(image, str) or not image.startswith("https://"):
            image = ""
        city_name = catalog_project.get("city", "")
        if city_name == "Delhi-NCR":
            city_name = "Delhi NCR"
        location = ", ".join(
            value
            for value in (catalog_project.get("locality", ""), city_name)
            if value
        )
        canonical = f"{SITE_ORIGIN}/project/{project_id}"
        project_name = catalog_project.get("name", "Residential Project")
        title = f"{project_name} in {location}" if location else project_name
        summary_parts = [
            catalog_project.get("name", "This project"),
            f"by {catalog_project['builder']}" if catalog_project.get("builder") else "",
            f"in {location}" if location else "",
            f"with {catalog_project['bhkLabel']}" if catalog_project.get("bhkLabel") else "",
            f"RERA ID {catalog_project['rera']}" if catalog_project.get("rera") else "",
        ]
        summary = " ".join(part for part in summary_parts if part) + "."
        return render_template_string(
            """
            <!DOCTYPE html>
            <html lang="en">
            <head>
              <meta charset="UTF-8" />
              <meta name="viewport" content="width=device-width, initial-scale=1.0" />
              <meta name="description" content="{{ summary }}" />
              <meta name="robots" content="index, follow, max-image-preview:large" />
              <link rel="canonical" href="{{ canonical }}" />
              <title>{{ title }} | The Way Prop India</title>
              <style>
                *{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#172033;font:16px/1.6 Inter,"Segoe UI",sans-serif}
                header{padding:16px;background:#101827;color:#fff}header a{color:#f5c84c;text-decoration:none;font-weight:800}
                main{width:min(900px,calc(100% - 32px));margin:30px auto 60px}
                .card{padding:clamp(20px,4vw,36px);border:1px solid #dfe5ed;border-radius:20px;background:#fff;box-shadow:0 14px 38px #1320390d}
                .eyebrow{color:#7b5a19;font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.1em}
                h1{margin:8px 0;font-size:clamp(30px,5vw,46px);line-height:1.12;letter-spacing:-.04em;color:#101827}
                .muted{color:#657187}.hero{width:100%;max-height:420px;object-fit:cover;border-radius:14px;margin:18px 0}
                .facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:18px 0}
                .fact{padding:14px;border-radius:12px;background:#f6f8fb}.fact small{display:block;color:#657187;font-size:11px;font-weight:700;text-transform:uppercase}.fact strong{display:block;margin-top:4px}
                .amenities{display:flex;gap:8px;flex-wrap:wrap;padding:0;list-style:none}.amenities li{padding:6px 10px;border:1px solid #dfe5ed;border-radius:999px;background:#f8fafc;font-size:13px}
                .cta{display:inline-block;padding:11px 16px;border-radius:10px;background:#101827;color:#f5c84c;text-decoration:none;font-weight:800}
              </style>
            </head>
            <body>
              <header><a href="/">The Way Prop India</a></header>
              <main>
                <article class="card">
                  <p class="eyebrow">{{ project.propertyType or "Residential" }} · {{ project.status or "Project details" }}</p>
                  <h1>{{ project.name }}</h1>
                  <p class="muted">{{ location }}{% if project.builder %} · By {{ project.builder }}{% endif %}</p>
                  {% if image %}<img class="hero" src="{{ image }}" alt="{{ project.name }} in {{ location }}" />{% endif %}
                  <p>{{ project.note or summary }}</p>
                  <div class="facts">
                    {% if price_range %}<div class="fact"><small>Indicative price range</small><strong>{{ price_range }}</strong></div>{% endif %}
                    {% if rate %}<div class="fact"><small>Indicative rate</small><strong>{{ rate }}</strong></div>{% endif %}
                    {% if project.bhkLabel %}<div class="fact"><small>Configurations</small><strong>{{ project.bhkLabel }}</strong></div>{% endif %}
                    {% if project.areaLabel %}<div class="fact"><small>Unit sizes</small><strong>{{ project.areaLabel }}</strong></div>{% endif %}
                    {% if project.endDate %}<div class="fact"><small>Possession date</small><strong>{{ project.endDate }}</strong></div>{% endif %}
                    {% if project.rera %}<div class="fact"><small>RERA registration</small><strong>{{ project.rera }}</strong></div>{% endif %}
                  </div>
                  {% if project.clubhouse %}
                    <h2>Clubhouse and shared facilities</h2>
                    {% if project.clubhouse.size %}<p><strong>{{ project.clubhouse.size }}</strong></p>{% endif %}
                    {% if project.clubhouse.details %}<p>{{ project.clubhouse.details }}</p>{% endif %}
                  {% endif %}
                  {% if project.amenities %}
                    <h2>Listed amenities</h2>
                    <ul class="amenities">{% for amenity in project.amenities %}<li>{{ amenity }}</li>{% endfor %}</ul>
                  {% endif %}
                  <p class="muted">Prices, areas, amenities and dates are indicative project information and may change. Confirm current details, approvals and availability with the developer and the relevant RERA authority.</p>
                  {% if project.sourceUrl and project.sourceUrl.startswith('https://') %}<p><a href="{{ project.sourceUrl }}" target="_blank" rel="noopener noreferrer">View project source ↗</a></p>{% endif %}
                  <a class="cta" href="/">Explore properties and compare projects →</a>
                </article>
              </main>
            </body>
            </html>
            """,
            project=catalog_project,
            canonical=canonical,
            title=title,
            summary=summary,
            location=location,
            image=image,
            price_range=price_range,
            rate=rate,
        )

    if not proj:
        abort(404)
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ proj.name }} ({{ proj.locality }}) — RERA ID, Price & Cost Sheet (2026) | The Way Prop India</title>
      <meta name="description" content="{{ proj.name }} by {{ proj.builder }} in {{ proj.locality }}, {{ proj.city }}. Official RERA ID {{ proj.rera_id }}, price {{ proj.price }}, possession {{ proj.possession }}." />
      <link rel="canonical" href="https://thewaypropindia.com/project/{{ proj.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "RealEstateListing",
        "name": "{{ proj.name }}",
        "description": "{{ proj.config }} in {{ proj.locality }}, {{ proj.city }}. RERA ID: {{ proj.rera_id }}. {{ proj.highlights }}",
        "url": "https://thewaypropindia.com/project/{{ proj.slug }}"
      }
      </script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{
          "@type": "Question",
          "name": "What is the price, RERA ID and possession date of {{ proj.name }} in {{ proj.locality }}?",
          "acceptedAnswer": {
            "@type": "Answer",
            "text": "{{ proj.name }} by {{ proj.builder }} in {{ proj.locality }}, {{ proj.city }} (RERA ID: {{ proj.rera_id }}) is priced from {{ proj.price }} ({{ proj.rate }}) with possession scheduled for {{ proj.possession }}."
          }
        }]
      }
      </script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Open Full RERA App →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-3">
          <span class="px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-300 text-xs font-black">RERA ID: {{ proj.rera_id }}</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ proj.name }} — {{ proj.locality }}, {{ proj.city }}</h1>
          <p class="text-xs sm:text-sm text-slate-300">Developer: <strong class="text-white">{{ proj.builder }}</strong> • Configuration: <strong>{{ proj.config }}</strong></p>
          <div class="grid grid-cols-3 gap-3 pt-2 text-xs">
            <div class="p-3 rounded-2xl bg-white/10"><div class="text-slate-400">Price Range</div><div class="font-black text-amber-400 text-sm mt-0.5">{{ proj.price }}</div></div>
            <div class="p-3 rounded-2xl bg-white/10"><div class="text-slate-400">Base Rate</div><div class="font-black text-white text-sm mt-0.5">{{ proj.rate }}</div></div>
            <div class="p-3 rounded-2xl bg-white/10"><div class="text-slate-400">Possession</div><div class="font-black text-emerald-300 text-sm mt-0.5">{{ proj.possession }}</div></div>
          </div>
          <div class="pt-2">
            <a href="/" class="inline-block px-5 py-3 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Download All-In Cost Sheet & PDF Report →</a>
          </div>
        </div>

        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <h2 class="text-base font-black text-slate-900">On-Ground RERA & Buyer Fit Audit — {{ proj.name }}</h2>
          <p class="text-xs sm:text-sm text-slate-700 leading-relaxed">{{ proj.highlights }}</p>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div class="p-4 rounded-2xl bg-emerald-50 border border-emerald-200">
              <div class="font-black text-emerald-900 uppercase text-[10px]">✓ Who This Project IS For</div>
              <div class="text-emerald-950 font-bold mt-1">{{ proj.best_for }}</div>
            </div>
            <div class="p-4 rounded-2xl bg-rose-50 border border-rose-200">
              <div class="font-black text-rose-900 uppercase text-[10px]">✕ Who It Is NOT For</div>
              <div class="text-rose-950 font-bold mt-1">{{ proj.not_for }}</div>
            </div>
          </div>
          <div class="pt-2 flex flex-wrap gap-2 text-xs">
            <a href="/tools/stamp-duty-registration-calculator-india" class="px-3.5 py-2 rounded-xl bg-slate-100 font-bold text-slate-800">Calculate Stamp Duty & GST →</a>
            <a href="/tools/rera-carpet-area-calculator" class="px-3.5 py-2 rounded-xl bg-slate-100 font-bold text-slate-800">Check RERA Carpet Area →</a>
          </div>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, proj=proj)


@app.route("/projects/")
def project_catalog_page():
    projects, _ = load_site_content()
    catalog = []
    for project in projects:
        project_id = project.get("id", "")
        if not project_id:
            continue
        static_path = os.path.join(BASE_DIR, "projects", f"{project_id}.html")
        catalog.append(
            {
                **project,
                "page_url": (
                    f"/projects/{project_id}.html"
                    if os.path.isfile(static_path)
                    else f"/project/{project_id}"
                ),
            }
        )
    return render_template_string(
        """
        <!DOCTYPE html>
        <html lang="en">
        <head>
          <meta charset="UTF-8" />
          <meta name="viewport" content="width=device-width, initial-scale=1.0" />
          <meta name="description" content="Browse {{ projects|length }} real estate projects with listed configurations, indicative prices, possession information and RERA registration details." />
          <meta name="robots" content="index, follow, max-image-preview:large" />
          <link rel="canonical" href="{{ canonical }}" />
          <title>Real Estate Project Directory | The Way Prop India</title>
          <style>
            *{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#172033;font:16px/1.6 Inter,"Segoe UI",sans-serif}
            header{padding:16px;background:#101827;color:#fff}header a{color:#f5c84c;text-decoration:none;font-weight:800}
            main{width:min(1100px,calc(100% - 32px));margin:30px auto 60px}
            .hero,.project{padding:clamp(18px,3vw,28px);border:1px solid #dfe5ed;border-radius:16px;background:#fff}
            .eyebrow{color:#7b5a19;font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.1em}
            h1{margin:8px 0;font-size:clamp(30px,5vw,44px);line-height:1.14;letter-spacing:-.04em;color:#101827}
            .muted{color:#657187}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:16px}
            .project h2{margin:0 0 6px;font-size:18px}.project h2 a{color:#101827;text-decoration:none}
            .facts{display:grid;gap:4px;margin-top:10px;color:#526075;font-size:13px}
          </style>
        </head>
        <body>
          <header><a href="/">The Way Prop India</a></header>
          <main>
            <section class="hero">
              <p class="eyebrow">Project directory</p>
              <h1>Explore residential projects</h1>
              <p class="muted">Browse {{ projects|length }} project records. Compare the details currently listed and confirm pricing, approvals and availability with the developer and relevant RERA authority.</p>
              <p><a href="/news/index.html">Read property and RERA news →</a></p>
            </section>
            <div class="grid">
              {% for project in projects %}
                <article class="project">
                  <h2><a href="{{ project.page_url }}">{{ project.name }}</a></h2>
                  <div class="muted">{% if project.locality %}{{ project.locality }}{% endif %}{% if project.city %}, {{ project.city }}{% endif %}{% if project.builder %} · {{ project.builder }}{% endif %}</div>
                  <div class="facts">
                    {% if project.bhkLabel %}<div>Configurations: {{ project.bhkLabel }}</div>{% endif %}
                    {% if project.areaLabel %}<div>Area: {{ project.areaLabel }}</div>{% endif %}
                    {% if project.minCr is not none and project.maxCr is not none %}<div>Indicative price: ₹{{ "%.2f"|format(project.minCr) }} Cr – ₹{{ "%.2f"|format(project.maxCr) }} Cr</div>{% endif %}
                    {% if project.rera %}<div>RERA ID: {{ project.rera }}</div>{% endif %}
                    {% if project.status %}<div>Status: {{ project.status }}</div>{% endif %}
                  </div>
                </article>
              {% endfor %}
            </div>
          </main>
        </body>
        </html>
        """,
        projects=catalog,
        canonical=f"{SITE_ORIGIN}/projects/",
    )


@app.route("/news/index.html")
def news_index_page():
    _, news = load_site_content()
    return render_template_string(
        """
        <!DOCTYPE html>
        <html lang="en">
        <head>
          <meta charset="UTF-8" />
          <meta name="viewport" content="width=device-width, initial-scale=1.0" />
          <meta name="description" content="Read sourced real estate, construction and RERA news briefs across Indian property markets." />
          <meta name="robots" content="index, follow, max-image-preview:large" />
          <link rel="canonical" href="{{ canonical }}" />
          <title>Real Estate, Construction &amp; RERA News | The Way Prop India</title>
          <style>
            *{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#172033;font:16px/1.6 Inter,"Segoe UI",sans-serif}
            header{padding:16px;background:#101827;color:#fff}header a{color:#f5c84c;text-decoration:none;font-weight:800}
            main{width:min(1000px,calc(100% - 32px));margin:30px auto 60px}
            .hero,.story{padding:clamp(18px,3vw,28px);border:1px solid #dfe5ed;border-radius:16px;background:#fff}
            .eyebrow{color:#7b5a19;font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.1em}
            h1{margin:8px 0;font-size:clamp(30px,5vw,44px);line-height:1.14;letter-spacing:-.04em;color:#101827}
            .muted{color:#657187}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;margin-top:16px}
            .story h2{margin:0 0 8px;font-size:18px;line-height:1.35}.story h2 a{color:#101827;text-decoration:none}
            .summary{margin:10px 0;color:#435168;font-size:14px}.meta{color:#657187;font-size:12px}
          </style>
        </head>
        <body>
          <header><a href="/">The Way Prop India · Property News</a></header>
          <main>
            <section class="hero">
              <p class="eyebrow">Property market updates</p>
              <h1>Real estate, construction &amp; RERA news</h1>
              <p class="muted">Browse {{ news|length }} attributed news briefs. Each story links to its original source for full context and updates.</p>
              <p><a href="/projects/">Browse residential project directory →</a></p>
            </section>
            <div class="grid">
              {% for article in news %}
                <article class="story">
                  <h2><a href="/news/article/{{ article.id }}">{{ article.title }}</a></h2>
                  <div class="meta">{{ article.date }}{% if article.city %} · {{ article.city }}{% endif %}{% if article.category %} · {{ article.category }}{% endif %}</div>
                  <p class="summary">{{ article.summary }}</p>
                  {% if article.sourceName %}<div class="meta">Source: {{ article.sourceName }}</div>{% endif %}
                </article>
              {% endfor %}
            </div>
          </main>
        </body>
        </html>
        """,
        news=news,
        canonical=f"{SITE_ORIGIN}/news/index.html",
    )


@app.route("/news/article/<article_id>")
def news_article_page(article_id):
    _, news = load_site_content()
    article = next((item for item in news if item.get("id") == article_id), None)
    if not article:
        abort(404)
    source_url = article.get("url", "")
    if not source_url.startswith("https://"):
        source_url = ""
    published_date = ""
    for date_format in ("%b %d, %Y", "%Y-%m-%d"):
        try:
            published_date = datetime.strptime(
                article.get("date", ""), date_format
            ).date().isoformat()
            break
        except ValueError:
            continue
    related = [
        item
        for item in news
        if item.get("id") != article_id
        and (
            item.get("city") == article.get("city")
            or item.get("category") == article.get("category")
        )
    ][:4]
    canonical = f"{SITE_ORIGIN}/news/article/{article_id}"
    return render_template_string(
        """
        <!DOCTYPE html>
        <html lang="en">
        <head>
          <meta charset="UTF-8" />
          <meta name="viewport" content="width=device-width, initial-scale=1.0" />
          <meta name="description" content="{{ article.summary }}" />
          <meta name="robots" content="index, follow, max-image-preview:large" />
          <link rel="canonical" href="{{ canonical }}" />
          <meta property="og:type" content="article" />
          <meta property="og:title" content="{{ article.title }} | The Way Prop India" />
          <meta property="og:description" content="{{ article.summary }}" />
          <title>{{ article.title }} | The Way Prop India News</title>
          <script type="application/ld+json">{{ schema|tojson }}</script>
          <style>
            *{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#172033;font:16px/1.7 Inter,"Segoe UI",sans-serif}
            header{padding:16px;background:#101827;color:#fff}header a{color:#f5c84c;text-decoration:none;font-weight:800}
            main{width:min(850px,calc(100% - 32px));margin:30px auto 60px}
            article,.related{padding:clamp(20px,4vw,36px);border:1px solid #dfe5ed;border-radius:18px;background:#fff;box-shadow:0 14px 38px #1320390d}
            .eyebrow{color:#7b5a19;font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.1em}
            h1{margin:8px 0;font-size:clamp(28px,5vw,42px);line-height:1.15;letter-spacing:-.035em;color:#101827}
            .meta,.muted{color:#657187;font-size:14px}.summary{margin:24px 0;font-size:18px;line-height:1.7}
            .source{display:inline-block;padding:10px 14px;border-radius:9px;background:#101827;color:#f5c84c;text-decoration:none;font-weight:750}
            .related{margin-top:18px}.related h2{margin-top:0;color:#101827;font-size:20px}.related ul{padding-left:20px}.related li{margin:9px 0}
            a{color:#805b14}footer{margin-top:18px;color:#657187;font-size:13px}
          </style>
        </head>
        <body>
          <header><a href="/">The Way Prop India · Property News</a></header>
          <main>
            <article>
              <p class="eyebrow">{{ article.category }}{% if article.city %} · {{ article.city }}{% endif %}</p>
              <h1>{{ article.title }}</h1>
              <p class="meta">Published {{ article.date }}{% if article.sourceName %} · Source: {{ article.sourceName }}{% endif %}</p>
              <p class="summary">{{ article.summary }}</p>
              {% if source_url %}<p><a class="source" href="{{ source_url }}" target="_blank" rel="noopener noreferrer">Read the original report ↗</a></p>{% endif %}
              <p class="muted">This page is a short, attributed news brief based on the source linked above. Refer to the original report for full context and updates.</p>
              <footer><a href="/news/index.html">Browse all real estate news →</a></footer>
            </article>
            {% if related %}
              <section class="related" aria-labelledby="related-title">
                <h2 id="related-title">Related updates</h2>
                <ul>{% for item in related %}<li><a href="/news/article/{{ item.id }}">{{ item.title }}</a></li>{% endfor %}</ul>
              </section>
            {% endif %}
          </main>
        </body>
        </html>
        """,
        article=article,
        canonical=canonical,
        source_url=source_url,
        related=related,
        schema={
            "@context": "https://schema.org",
            "@type": "NewsArticle",
            "headline": article.get("title", ""),
            "articleSection": article.get("category", ""),
            "description": article.get("summary", ""),
            "mainEntityOfPage": canonical,
            "url": canonical,
            "publisher": {
                "@type": "Organization",
                "name": "The Way Prop India",
                "url": SITE_ORIGIN,
            },
            **({"datePublished": published_date} if published_date else {}),
        },
    )


@app.route("/area/<area_slug>")
def area_seo_page(area_slug):
    projects, _ = load_site_content()
    grouped = defaultdict(list)
    for project in projects:
        city_name = (project.get("city") or "").strip()
        locality = (project.get("locality") or "").strip()
        if city_name and locality:
            grouped[(city_name, locality)].append(project)
    area = next(
        (
            (city_name, locality, area_projects)
            for (city_name, locality), area_projects in grouped.items()
            if slugify(f"{city_name}-{locality}") == area_slug
            and len(area_projects) >= 2
        ),
        None,
    )
    if not area:
        abort(404)
    city_name, locality, area_projects = area
    if city_name == "Delhi-NCR":
        city_name = "Delhi NCR"
    canonical = f"{SITE_ORIGIN}/area/{area_slug}"
    return render_template_string(
        """
        <!DOCTYPE html>
        <html lang="en">
        <head>
          <meta charset="UTF-8" />
          <meta name="viewport" content="width=device-width, initial-scale=1.0" />
          <meta name="description" content="Compare {{ projects|length }} listed residential projects in {{ locality }}, {{ city }}. Review configurations, indicative prices, RERA IDs and possession information." />
          <meta name="robots" content="index, follow, max-image-preview:large" />
          <link rel="canonical" href="{{ canonical }}" />
          <title>Residential Projects in {{ locality }}, {{ city }} | The Way Prop India</title>
          <style>
            *{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#172033;font:16px/1.6 Inter,"Segoe UI",sans-serif}
            header{padding:16px;background:#101827;color:#fff}header a{color:#f5c84c;text-decoration:none;font-weight:800}
            main{width:min(1000px,calc(100% - 32px));margin:30px auto 60px}
            .hero,.project{padding:clamp(20px,3vw,30px);border:1px solid #dfe5ed;border-radius:17px;background:#fff;box-shadow:0 12px 32px #1320390b}
            .eyebrow{color:#7b5a19;font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.1em}
            h1{margin:8px 0;font-size:clamp(30px,5vw,44px);line-height:1.14;letter-spacing:-.04em;color:#101827}
            .muted{color:#657187}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin-top:18px}
            .project h2{margin:0 0 6px;font-size:19px}.project h2 a{color:#101827;text-decoration:none}
            .facts{display:grid;gap:5px;margin-top:12px;color:#526075;font-size:14px}
            footer{margin-top:24px;font-size:13px}
          </style>
        </head>
        <body>
          <header><a href="/">The Way Prop India</a></header>
          <main>
            <section class="hero">
              <p class="eyebrow">Area project guide</p>
              <h1>Residential projects in {{ locality }}, {{ city }}</h1>
              <p class="muted">Compare the {{ projects|length }} projects in this area using the currently listed configurations, indicative pricing and registration information. Confirm all details with the developer and relevant RERA authority.</p>
            </section>
            <div class="grid">
              {% for project in projects %}
                <article class="project">
                  <h2><a href="/project/{{ project.id }}">{{ project.name }}</a></h2>
                  {% if project.builder %}<div class="muted">By {{ project.builder }}</div>{% endif %}
                  <div class="facts">
                    {% if project.propertyType %}<div>Property type: {{ project.propertyType }}</div>{% endif %}
                    {% if project.bhkLabel %}<div>Configurations: {{ project.bhkLabel }}</div>{% endif %}
                    {% if project.areaLabel %}<div>Area: {{ project.areaLabel }}</div>{% endif %}
                    {% if project.minCr is not none and project.maxCr is not none %}<div>Indicative price: ₹{{ "%.2f"|format(project.minCr) }} Cr – ₹{{ "%.2f"|format(project.maxCr) }} Cr</div>{% endif %}
                    {% if project.rera %}<div>RERA ID: {{ project.rera }}</div>{% endif %}
                    {% if project.status %}<div>Status: {{ project.status }}</div>{% endif %}
                  </div>
                </article>
              {% endfor %}
            </div>
            <footer><a href="/">Search all properties →</a></footer>
          </main>
        </body>
        </html>
        """,
        projects=area_projects,
        city=city_name,
        locality=locality,
        canonical=canonical,
    )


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
      <meta name="description" content="Head-to-head comparison of {{ comp.a_name }} ({{ comp.a_rate }}) vs {{ comp.b_name }} ({{ comp.b_rate }}) in {{ comp.city }}." />
      <link rel="canonical" href="https://thewaypropindia.com/compare/{{ comp.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Compare Live Projects →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">{{ comp.city }} Head-to-Head Analysis</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ comp.title }}</h1>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
            <div class="text-xs font-black text-amber-700 uppercase">Option A</div>
            <h2 class="text-lg font-black">{{ comp.a_name }}</h2>
            <div class="text-sm font-black text-slate-900">{{ comp.a_rate }}</div>
            <p class="text-xs text-slate-600 leading-relaxed">{{ comp.a_pros }}</p>
          </div>
          <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
            <div class="text-xs font-black text-emerald-700 uppercase">Option B</div>
            <h2 class="text-lg font-black">{{ comp.b_name }}</h2>
            <div class="text-sm font-black text-slate-900">{{ comp.b_rate }}</div>
            <p class="text-xs text-slate-600 leading-relaxed">{{ comp.b_pros }}</p>
          </div>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, comp=comp)


@app.route("/best/<best_slug>")
def best_guide_seo_page(best_slug):
    guide = next((b for b in SEO_BEST_GUIDES if b["slug"] == best_slug), SEO_BEST_GUIDES[0])
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ guide.title }} | The Way Prop India</title>
      <meta name="description" content="{{ guide.summary }}" />
      <link rel="canonical" href="https://thewaypropindia.com/best/{{ guide.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{
          "@type": "Question",
          "name": "{{ guide.faq_q }}",
          "acceptedAnswer": {
            "@type": "Answer",
            "text": "{{ guide.faq_a }}"
          }
        }]
      }
      </script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Open 193+ RERA Directory →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">{{ guide.badge }}</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ guide.title }}</h1>
          <p class="text-xs sm:text-sm text-slate-300 leading-relaxed">{{ guide.summary }}</p>
        </div>
        <div class="space-y-3">
          {% for item in guide.picks %}
          <a href="/project/{{ item.slug }}" class="bg-white rounded-2xl border border-slate-200 p-5 hover:border-amber-400 transition flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <div class="text-base font-black text-slate-900">{{ item.name }}</div>
              <div class="text-xs font-bold text-emerald-700 mt-0.5">{{ item.why }}</div>
            </div>
            <span class="px-3.5 py-2 rounded-xl bg-slate-900 text-amber-400 text-xs font-black whitespace-nowrap">View Cost Sheet →</span>
          </a>
          {% endfor %}
        </div>
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
          <h2 class="text-base font-black text-slate-900">{{ guide.faq_q }}</h2>
          <p class="text-xs sm:text-sm text-slate-600 leading-relaxed">{{ guide.faq_a }}</p>
          <div class="pt-3 flex flex-wrap gap-2">
            {% for other in all_guides %}
            <a href="/best/{{ other.slug }}" class="px-3 py-2 rounded-xl bg-slate-100 text-slate-800 text-xs font-bold">{{ other.badge }}</a>
            {% endfor %}
          </div>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, guide=guide, all_guides=SEO_BEST_GUIDES)


@app.route("/blog")
def blog_hub_page():
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Indian Real Estate Research Blog & RERA Buyer Guides (2026) | The Way Prop India</title>
      <meta name="description" content="Data-backed real estate research, RERA due-diligence checklists, NRI FEMA tax guides, and corridor rate comparisons by The Way Prop India." />
      <link rel="canonical" href="https://thewaypropindia.com/blog" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">Open 193+ RERA Directory →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">The Way Prop India • Market Intelligence</span>
          <h1 class="text-2xl sm:text-3xl font-black">Indian Real Estate Research & RERA Buyer Guides (2026)</h1>
          <p class="text-xs sm:text-sm text-slate-300">Original sq.ft rate audits, RERA legal checklists, and NRI tax breakdowns across Hyderabad, Bengaluru, Mumbai, Pune & Delhi NCR.</p>
        </div>
        <div class="space-y-4">
          {% for b in blogs %}
          <a href="/blog/{{ b.slug }}" class="bg-white rounded-3xl border border-slate-200 p-6 hover:border-amber-400 transition block space-y-2">
            <div class="flex items-center justify-between text-[11px] font-black">
              <span class="text-amber-700 uppercase">{{ b.category }}</span>
              <span class="text-slate-400">{{ b.date }} • {{ b.read_time }}</span>
            </div>
            <h2 class="text-lg font-black text-slate-900">{{ b.title }}</h2>
            <p class="text-xs sm:text-sm text-slate-600 leading-relaxed">{{ b.summary }}</p>
            <div class="pt-1 text-xs font-black text-emerald-700">Read Full Research & Data →</div>
          </a>
          {% endfor %}
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, blogs=SEO_BLOGS)


@app.route("/blog/<blog_slug>")
def blog_article_page(blog_slug):
    article = next((b for b in SEO_BLOGS if b["slug"] == blog_slug), SEO_BLOGS[0])
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ article.title }} | The Way Prop India</title>
      <meta name="description" content="{{ article.summary }}" />
      <link rel="canonical" href="https://thewaypropindia.com/blog/{{ article.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": "{{ article.title }}",
        "datePublished": "{{ article.date }}",
        "author": {
          "@type": "Organization",
          "name": "The Way Prop India Research Desk",
          "url": "https://thewaypropindia.com"
        },
        "publisher": {
          "@type": "Organization",
          "name": "The Way Prop India",
          "url": "https://thewaypropindia.com"
        }
      }
      </script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{
          "@type": "Question",
          "name": "{{ article.faq_q }}",
          "acceptedAnswer": {
            "@type": "Answer",
            "text": "{{ article.faq_a }}"
          }
        }]
      }
      </script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <div class="flex items-center gap-2">
            <a href="/blog" class="px-3 py-2 rounded-xl bg-white/10 text-white text-xs font-bold">All Research</a>
            <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">RERA Directory →</a>
          </div>
        </div>
      </header>
      <main class="max-w-3xl mx-auto px-4 py-8 space-y-6">
        <article class="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 space-y-4">
          <div class="flex items-center justify-between text-xs font-black">
            <span class="px-3 py-1 rounded-full bg-amber-100 text-amber-900 uppercase">{{ article.category }}</span>
            <span class="text-slate-400">{{ article.date }} • {{ article.read_time }}</span>
          </div>
          <h1 class="text-2xl sm:text-3xl font-black text-slate-900 leading-tight">{{ article.title }}</h1>
          <div class="p-4 rounded-2xl bg-[#0F172A] text-white text-xs sm:text-sm font-bold">
            <span class="text-amber-400 font-black uppercase block text-[10px] mb-1">Key 2026 Market Finding • The Way Prop India</span>
            {{ article.key_stat }}
          </div>
          <p class="text-sm text-slate-700 leading-relaxed">{{ article.body_p1 }}</p>
          <p class="text-sm text-slate-700 leading-relaxed">{{ article.body_p2 }}</p>
          <div class="pt-3 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <a href="{{ article.related_tool[0] }}" class="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-200 font-black text-emerald-950">{{ article.related_tool[1] }}</a>
            <a href="{{ article.related_project[0] }}" class="p-3.5 rounded-2xl bg-amber-50 border border-amber-200 font-black text-amber-950">{{ article.related_project[1] }}</a>
          </div>
        </article>
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
          <h2 class="text-base font-black text-slate-900">{{ article.faq_q }}</h2>
          <p class="text-xs sm:text-sm text-slate-600 leading-relaxed">{{ article.faq_a }}</p>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, article=article)


@app.route("/tools/<tool_slug>")
def tool_seo_page(tool_slug):
    tool = next((t for t in SEO_TOOLS if t["slug"] == tool_slug), SEO_TOOLS[0])
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{{ tool.title }} | The Way Prop India</title>
      <meta name="description" content="{{ tool.desc }}" />
      <link rel="canonical" href="https://thewaypropindia.com/tools/{{ tool.slug }}" />
      <script src="https://cdn.tailwindcss.com"></script>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{
          "@type": "Question",
          "name": "{{ tool.faq_q }}",
          "acceptedAnswer": {
            "@type": "Answer",
            "text": "{{ tool.faq_a }}"
          }
        }]
      }
      </script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">All Property Calculators →</a>
        </div>
      </header>
      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">{{ tool.badge }}</span>
          <h1 class="text-2xl sm:text-3xl font-black">{{ tool.h1 }}</h1>
          <p class="text-xs sm:text-sm text-slate-300">{{ tool.desc }}</p>
        </div>
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div class="p-3 rounded-2xl bg-slate-50 border border-slate-200">
              <label class="block font-extrabold text-slate-600 mb-1">Property Value / Monthly Salary (₹)</label>
              <input id="tVal" type="number" value="150" oninput="calcTool()" class="w-full bg-white border border-slate-200 rounded-xl px-3 py-2 font-black text-slate-900" />
            </div>
            <div class="p-3 rounded-2xl bg-slate-50 border border-slate-200">
              <label class="block font-extrabold text-slate-600 mb-1">State / City Hub</label>
              <select id="tState" onchange="calcTool()" class="w-full bg-white border border-slate-200 rounded-xl px-3 py-2 font-black text-slate-900">
                <option value="0.075">Telangana (Hyderabad • 7.5%)</option>
                <option value="0.066">Karnataka (Bengaluru • 6.6%)</option>
                <option value="0.070">Maharashtra (Mumbai/Pune • 7.0%)</option>
                <option value="0.090">Tamil Nadu (Chennai • 9.0%)</option>
                <option value="0.070">Delhi NCR (Gurugram/Noida • 7.0%)</option>
              </select>
            </div>
            <div class="p-3 rounded-2xl bg-slate-50 border border-slate-200">
              <label class="block font-extrabold text-slate-600 mb-1">Construction / Delay Months</label>
              <select id="tGst" onchange="calcTool()" class="w-full bg-white border border-slate-200 rounded-xl px-3 py-2 font-black text-slate-900">
                <option value="0.05">Under Construction (5% GST / 6 Mo)</option>
                <option value="0">Ready to Move with OC (0% GST)</option>
              </select>
            </div>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div class="p-4 rounded-2xl bg-slate-900 text-white">
              <div class="text-[10px] font-bold text-amber-400 uppercase">All-In Cost / Max Loan Eligible</div>
              <div id="tOutAllIn" class="text-xl font-black mt-1">₹168.8 Lakhs</div>
            </div>
            <div class="p-4 rounded-2xl bg-emerald-50 border border-emerald-200">
              <div class="text-[10px] font-bold text-emerald-800 uppercase">RERA Carpet Area (70% Ratio)</div>
              <div id="tOutCarpet" class="text-xl font-black text-emerald-950 mt-1">1,155 sq.ft</div>
            </div>
            <div class="p-4 rounded-2xl bg-amber-50 border border-amber-200">
              <div class="text-[10px] font-bold text-amber-900 uppercase">Taxes / RERA Delay Penalty</div>
              <div id="tOutTaxes" class="text-xl font-black text-amber-950 mt-1">₹18.8 Lakhs</div>
            </div>
          </div>
        </div>
        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
          <h2 class="text-base font-black text-slate-900">{{ tool.faq_q }}</h2>
          <p class="text-xs sm:text-sm text-slate-600 leading-relaxed">{{ tool.faq_a }}</p>
          <div class="pt-3 flex flex-wrap gap-2">
            <a href="/" class="px-4 py-2.5 rounded-xl bg-[#0F172A] text-amber-400 text-xs font-black">Browse 193+ RERA Projects →</a>
            {% for other in all_tools %}
            <a href="/tools/{{ other.slug }}" class="px-3 py-2.5 rounded-xl bg-slate-100 text-slate-800 text-xs font-bold">{{ other.badge }}</a>
            {% endfor %}
          </div>
        </div>
      </main>
      <script>
        function calcTool() {
          const val = parseFloat(document.getElementById('tVal').value) || 150;
          const duty = parseFloat(document.getElementById('tState').value) || 0.075;
          const gst = parseFloat(document.getElementById('tGst').value) || 0.05;
          const taxes = val * (duty + gst);
          const allIn = val + taxes;
          const carpet = Math.round((val * 11) * 0.70);
          document.getElementById('tOutAllIn').textContent = '₹' + allIn.toFixed(1) + ' Lakhs';
          document.getElementById('tOutTaxes').textContent = '₹' + taxes.toFixed(1) + ' Lakhs';
          document.getElementById('tOutCarpet').textContent = carpet.toLocaleString('en-IN') + ' sq.ft';
        }
        calcTool();
      </script>
    </body>
    </html>
    """
    return render_template_string(html, tool=tool, all_tools=SEO_TOOLS)


@app.route("/advertise", methods=["GET", "POST"])
def advertise_page():
    submitted = False
    if request.method == "POST":
        company = request.form.get("company", "").strip()
        contact = request.form.get("contact", "").strip()
        phone = request.form.get("phone", "").strip()
        city = request.form.get("city", "Hyderabad").strip()
        package = request.form.get("package", "Hero Carousel Spotlight").strip()
        if company and phone:
            with get_db() as db:
                db.execute(
                    """
                    INSERT INTO enquiries (created_at, full_name, phone, email, project_name, city, requirement, source_page)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                        f"{contact} ({company})",
                        phone,
                        "",
                        f"B2B AD PARTNER: {package}",
                        city,
                        f"Builder/Channel Partner Campaign Inquiry - {package}",
                        "/advertise",
                    ),
                )
            submitted = True

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Advertise & Builder Spotlight Partnerships | The Way Prop India</title>
      <link rel="canonical" href="https://thewaypropindia.com/advertise" />
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-5xl mx-auto flex items-center justify-between">
          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
          <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">← Back to Portal</a>
        </div>
      </header>
      <main class="max-w-3xl mx-auto px-4 py-8 space-y-6">
        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">For RERA Builders & Authorized Channel Partners</span>
          <h1 class="text-2xl sm:text-3xl font-black">Feature Your RERA Launch on The Way Prop India</h1>
          <p class="text-xs sm:text-sm text-slate-300">Capture high-intent IT & NRI buyers searching Tellapur, Kokapet, Whitefield, Kharadi, Mumbai & NCR with verified cost sheets and VIP site visit bookings.</p>
        </div>
        {% if submitted %}
        <div class="p-4 rounded-2xl bg-emerald-50 border border-emerald-300 text-emerald-950 text-sm font-black">
          ✓ Partnership request received! Our Builder Desk will contact you within 2 business hours.
        </div>
        {% endif %}
        <form method="POST" class="bg-white rounded-3xl border border-slate-200 p-6 space-y-4 text-xs">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">Builder / Agency Name *</label>
              <input name="company" required placeholder="e.g. Sri Venkateswara Infra" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold" />
            </div>
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">Contact Person *</label>
              <input name="contact" required placeholder="Your Name" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold" />
            </div>
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">Mobile / WhatsApp *</label>
              <input name="phone" required placeholder="+91 98765 43210" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold" />
            </div>
            <div>
              <label class="block font-extrabold text-slate-600 mb-1">Primary City</label>
              <select name="city" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold">
                <option>Hyderabad</option>
                <option>Bengaluru</option>
                <option>Mumbai</option>
                <option>Pune</option>
                <option>Delhi NCR</option>
                <option>Chennai</option>
              </select>
            </div>
          </div>
          <div>
            <label class="block font-extrabold text-slate-600 mb-1">Campaign Slot</label>
            <select name="package" class="w-full border border-slate-200 rounded-xl px-3 py-2.5 font-bold">
              <option>Hero Carousel Spotlight Banner</option>
              <option>High-Demand Corridor Featured Card</option>
              <option>Verified VIP Site Visit Lead Pack</option>
            </select>
          </div>
          <button type="submit" class="w-full py-3 rounded-xl bg-[#0F172A] text-amber-400 font-black text-xs">Request Media Kit & Slot Availability →</button>
        </form>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, submitted=submitted)


# =============================================================================
# REST API ENDPOINTS (LEADS, LIVE LISTINGS, HOT DEALS)
# =============================================================================
@app.route("/api/enquiry", methods=["POST"])
def api_create_enquiry():
    data = request.get_json(silent=True) or request.form.to_dict()
    full_name = (data.get("full_name") or data.get("name") or "Website Visitor").strip()
    phone = (data.get("phone") or "").strip()
    if not phone:
        return jsonify({"ok": False, "error": "Phone number is required"}), 400
    email = (data.get("email") or "").strip()
    project_name = (data.get("project_name") or "General RERA Enquiry").strip()
    city = (data.get("city") or "India").strip()
    requirement = (data.get("requirement") or "").strip()
    source_page = (data.get("source_page") or "/").strip()

    with get_db() as db:
        db.execute(
            """
            INSERT INTO enquiries (created_at, full_name, phone, email, project_name, city, requirement, source_page)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                full_name,
                phone,
                email,
                project_name,
                city,
                requirement,
                source_page,
            ),
        )
    return jsonify({"ok": True, "message": "Enquiry saved"})


@app.route("/api/listings", methods=["GET", "POST"])
def api_listings():
    if request.method == "POST":
        data = request.get_json(silent=True) or request.form.to_dict()
        title = (data.get("title") or "").strip()
        city = (data.get("city") or "Hyderabad").strip()
        locality = (data.get("locality") or "").strip()
        prop_type = (data.get("prop_type") or "Apartment").strip()
        config = (data.get("config") or "3 BHK").strip()
        price = (data.get("price") or "").strip()
        area_sqft = (data.get("area_sqft") or "").strip()
        rera_id = (data.get("rera_id") or "RERA Verified").strip()
        owner_name = (data.get("owner_name") or "Direct Owner").strip()
        owner_phone = (data.get("owner_phone") or "").strip()
        if not title or not price:
            return jsonify({"ok": False, "error": "Title and price required"}), 400
        with get_db() as db:
            db.execute(
                """
                INSERT INTO live_listings (created_at, title, city, locality, prop_type, config, price, area_sqft, rera_id, owner_name, owner_phone)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                    title,
                    city,
                    locality,
                    prop_type,
                    config,
                    price,
                    area_sqft,
                    rera_id,
                    owner_name,
                    owner_phone,
                ),
            )
        return jsonify({"ok": True})

    with get_db() as db:
        rows = db.execute("SELECT * FROM live_listings ORDER BY id DESC LIMIT 50").fetchall()
    return jsonify({"ok": True, "listings": [dict(r) for r in rows]})


@app.route("/api/hot-deals", methods=["GET"])
def api_hot_deals():
    with get_db() as db:
        rows = db.execute("SELECT * FROM hot_deals ORDER BY id DESC LIMIT 5").fetchall()
    return jsonify({"ok": True, "deals": [dict(r) for r in rows]})


# =============================================================================
# ADMIN CRM DASHBOARD & CSV EXPORT
# =============================================================================
@app.route("/admin", methods=["GET", "POST"])
@requires_admin_auth
def admin_dashboard():
    if request.method == "POST":
        action = request.form.get("action", "")
        with get_db() as db:
            if action == "add_deal":
                badge = request.form.get("badge", "HOT RERA OFFER").strip()
                headline = request.form.get("headline", "").strip()
                project_name = request.form.get("project_name", "").strip()
                city = request.form.get("city", "Hyderabad").strip()
                if headline:
                    db.execute(
                        "INSERT INTO hot_deals (created_at, badge, headline, project_name, city) VALUES (?, ?, ?, ?, ?)",
                        (datetime.utcnow().strftime("%Y-%m-%d %H:%M"), badge, headline, project_name, city),
                    )
            elif action == "clear_deals":
                db.execute("DELETE FROM hot_deals")
            elif action == "add_short":
                title = request.form.get("title", "").strip()
                video_url = request.form.get("video_url", "").strip()
                city = request.form.get("city", "Hyderabad").strip()
                if title and video_url:
                    db.execute(
                        "INSERT INTO propshorts (created_at, title, video_url, city) VALUES (?, ?, ?, ?)",
                        (datetime.utcnow().strftime("%Y-%m-%d %H:%M"), title, video_url, city),
                    )
            elif action == "delete_enquiry":
                row_id = request.form.get("row_id")
                if row_id:
                    db.execute("DELETE FROM enquiries WHERE id = ?", (row_id,))
            elif action == "delete_listing":
                row_id = request.form.get("row_id")
                if row_id:
                    db.execute("DELETE FROM live_listings WHERE id = ?", (row_id,))
        return redirect("/admin")

    with get_db() as db:
        enquiries = db.execute("SELECT * FROM enquiries ORDER BY id DESC LIMIT 200").fetchall()
        listings = db.execute("SELECT * FROM live_listings ORDER BY id DESC LIMIT 100").fetchall()
        deals = db.execute("SELECT * FROM hot_deals ORDER BY id DESC LIMIT 10").fetchall()
        shorts = db.execute("SELECT * FROM propshorts ORDER BY id DESC LIMIT 20").fetchall()

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Admin CRM | The Way Prop India</title>
      <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-slate-100 text-slate-900 font-sans antialiased">
      <header class="bg-[#0F172A] text-white px-4 py-4">
        <div class="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div>
            <div class="text-base font-black">The Way Prop <span class="text-amber-400">India CRM</span></div>
            <div class="text-[11px] text-slate-400">Leads: {{ enquiries|length }} • Live Listings: {{ listings|length }} • PropShorts: {{ shorts|length }}</div>
          </div>
          <div class="flex items-center gap-2">
            <a href="/propshorts" class="px-3.5 py-2 rounded-xl bg-white/10 text-white text-xs font-bold">PropShorts</a>
            <a href="/admin/export.csv" class="px-3.5 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-black">Download CSV Leads</a>
            <a href="/" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">View Live Site →</a>
          </div>
        </div>
      </header>

      <main class="max-w-6xl mx-auto px-4 py-6 space-y-6">
        <div class="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
          <h2 class="text-sm font-black">Publish New PropShort Video to <code>/propshorts</code></h2>
          <form method="POST" class="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
            <input type="hidden" name="action" value="add_short" />
            <input name="title" required placeholder="Video Title" class="border border-slate-200 rounded-xl px-3 py-2 font-bold" />
            <input name="video_url" required placeholder="https://youtube.com/shorts/..." class="border border-slate-200 rounded-xl px-3 py-2 font-bold" />
            <input name="city" value="Hyderabad" class="border border-slate-200 rounded-xl px-3 py-2 font-bold" />
            <button type="submit" class="rounded-xl bg-emerald-600 text-white font-black py-2 px-3">Publish Video →</button>
          </form>
        </div>

        <div class="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
          <div class="flex items-center justify-between">
            <h2 class="text-sm font-black">Publish Live Builder Hot Deal / Offer Ribbon</h2>
            <form method="POST">
              <input type="hidden" name="action" value="clear_deals" />
              <button type="submit" class="text-xs font-bold text-rose-600">Clear All Deals</button>
            </form>
          </div>
          <form method="POST" class="grid grid-cols-1 sm:grid-cols-5 gap-2 text-xs">
            <input type="hidden" name="action" value="add_deal" />
            <input name="badge" value="SPOT RERA OFFER" class="border border-slate-200 rounded-xl px-3 py-2 font-bold" />
            <input name="headline" required placeholder="e.g. No Pre-EMI Till Possession + ₹250/sq.ft Off" class="sm:col-span-2 border border-slate-200 rounded-xl px-3 py-2 font-bold" />
            <input name="project_name" placeholder="Project Name" class="border border-slate-200 rounded-xl px-3 py-2 font-bold" />
            <button type="submit" class="rounded-xl bg-[#0F172A] text-amber-400 font-black py-2 px-3">Publish Live →</button>
          </form>
          {% if deals %}
          <div class="text-xs text-emerald-800 font-bold">Active Banner: {{ deals[0].badge }} — {{ deals[0].headline }} ({{ deals[0].project_name }})</div>
          {% endif %}
        </div>

        <div class="bg-white rounded-2xl border border-slate-200 p-5 overflow-x-auto">
          <h2 class="text-sm font-black mb-3">Buyer Leads, VIP Site Visits & Bank Sanction Requests ({{ enquiries|length }})</h2>
          <table class="w-full text-left text-xs border-collapse">
            <thead>
              <tr class="border-b border-slate-200 text-slate-500">
                <th class="py-2 px-2">Date</th>
                <th class="py-2 px-2">Buyer Name</th>
                <th class="py-2 px-2">Phone</th>
                <th class="py-2 px-2">Project / Lead Type</th>
                <th class="py-2 px-2">City</th>
                <th class="py-2 px-2">Requirement</th>
                <th class="py-2 px-2">Action</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              {% for e in enquiries %}
              <tr>
                <td class="py-2 px-2 whitespace-nowrap text-slate-500">{{ e.created_at }}</td>
                <td class="py-2 px-2 font-bold">{{ e.full_name }}</td>
                <td class="py-2 px-2 font-black text-emerald-700"><a href="tel:{{ e.phone }}">{{ e.phone }}</a></td>
                <td class="py-2 px-2 font-bold">{{ e.project_name }}</td>
                <td class="py-2 px-2">{{ e.city }}</td>
                <td class="py-2 px-2">{{ e.requirement }}</td>
                <td class="py-2 px-2">
                  <form method="POST">
                    <input type="hidden" name="action" value="delete_enquiry" />
                    <input type="hidden" name="row_id" value="{{ e.id }}" />
                    <button type="submit" class="px-2 py-1 rounded bg-rose-50 text-rose-700 font-bold">Delete</button>
                  </form>
                </td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>

        <div class="bg-white rounded-2xl border border-slate-200 p-5 overflow-x-auto">
          <h2 class="text-sm font-black mb-3">Posted Properties ({{ listings|length }})</h2>
          <table class="w-full text-left text-xs border-collapse">
            <thead>
              <tr class="border-b border-slate-200 text-slate-500">
                <th class="py-2 px-2">Date</th>
                <th class="py-2 px-2">Title</th>
                <th class="py-2 px-2">City</th>
                <th class="py-2 px-2">Price</th>
                <th class="py-2 px-2">Owner</th>
                <th class="py-2 px-2">Action</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              {% for l in listings %}
              <tr>
                <td class="py-2 px-2 whitespace-nowrap text-slate-500">{{ l.created_at }}</td>
                <td class="py-2 px-2 font-bold">{{ l.title }}</td>
                <td class="py-2 px-2">{{ l.city }}</td>
                <td class="py-2 px-2 font-bold">{{ l.price }}</td>
                <td class="py-2 px-2">{{ l.owner_name }} ({{ l.owner_phone }})</td>
                <td class="py-2 px-2">
                  <form method="POST">
                    <input type="hidden" name="action" value="delete_listing" />
                    <input type="hidden" name="row_id" value="{{ l.id }}" />
                    <button type="submit" class="px-2 py-1 rounded bg-rose-50 text-rose-700 font-bold">Delete</button>
                  </form>
                </td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
      </main>
    </body>
    </html>
    """
    return render_template_string(html, enquiries=enquiries, listings=listings, deals=deals, shorts=shorts)


@app.route("/admin/export.csv")
@requires_admin_auth
def admin_export_csv():
    with get_db() as db:
        rows = db.execute("SELECT * FROM enquiries ORDER BY id DESC").fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Date", "Full Name", "Phone", "Email", "Project", "City", "Requirement", "Source"])
    for r in rows:
        writer.writerow([r["id"], r["created_at"], r["full_name"], r["phone"], r["email"], r["project_name"], r["city"], r["requirement"], r["source_page"]])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=thewaypropindia-leads.csv"},
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)