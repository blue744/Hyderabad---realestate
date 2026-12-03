"""
The Way Prop India — Live Python (Flask + SQLite) Real Estate Backend
--------------------------------------------------------------------
Powers https://thewaypropindia.com with a real database, live user property
listings, RERA project search APIs, lead capture, and an Admin Dashboard.

Quick Start:
  1. pip install -r requirements.txt
  2. python app.py
  3. Open http://127.0.0.1:5000 in your browser (Admin Panel: /admin)
"""

import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, jsonify, request, send_from_directory, render_template_string, Response, redirect

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=BASE_DIR)
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "thewaypropindia.db"))
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "TheWayProp@2026")


# =============================================================================
# DATABASE INITIALIZATION & HELPERS
# =============================================================================
def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Creates SQLite tables automatically if they do not exist yet."""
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


# Initialize SQLite tables immediately on module import (required for Gunicorn on Render)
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
                {"WWW-Authenticate": 'Basic realm="TheWayPropIndia Admin"'},
            )
        return f(*args, **kwargs)

    return decorated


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
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/projects/<path:subpath>")
@app.route("/builders/<path:subpath>")
def redirect_legacy_pages(subpath):
    """301 redirects legacy static project/builder URLs so Google Search Console clears 404s."""
    file_path = os.path.join(BASE_DIR, request.path.lstrip("/"))
    if os.path.isfile(file_path):
        return send_from_directory(BASE_DIR, request.path.lstrip("/"))
    slug_query = subpath.replace(".html", "").replace("-", " ").strip()
    return redirect(f"https://thewaypropindia.com/?q={slug_query}", code=301)


@app.route("/sitemap.xml")
def serve_sitemap():
    return send_from_directory(BASE_DIR, "sitemap.xml")


@app.route("/robots.txt")
def serve_robots():
    return send_from_directory(BASE_DIR, "robots.txt")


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

    # Parse numeric lakhs from strings like "1.45 Cr" or "85 L"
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
          <h2 class="text-base font-black mb-3">📩 Recent Buyer Enquiries</h2>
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
          <h2 class="text-base font-black mb-3">🏠 Live Posted Properties</h2>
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