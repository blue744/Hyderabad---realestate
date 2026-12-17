# ... existing code ...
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
        if db.execute("SELECT COUNT(*) FROM propshorts").fetchone()[0] == 0:
            db.execute(
                "INSERT INTO propshorts (created_at, title, video_url, city) VALUES (?, ?, ?, ?)",
                (
                    datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                    "Verified RERA Property Walkthrough — The Way Prop India",
                    "https://youtube.com/shorts/n59_NahvtYs",
                    "Hyderabad",
                ),
            )


init_db()
# ... existing code ...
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
    with get_db() as db:
        rows = db.execute("SELECT * FROM propshorts ORDER BY id DESC LIMIT 30").fetchall()

    videos = []
    for r in rows:
        url = r["video_url"] or ""
        embed_url = url
        m = re.search(r"(?:shorts/|v=|youtu\.be/)([A-Za-z0-9_-]{6,15})", url)
        if m:
            embed_url = f"https://www.youtube.com/embed/{m.group(1)}?rel=0&modestbranding=1"
        videos.append({"id": r["id"], "title": r["title"], "city": r["city"], "embed_url": embed_url, "raw_url": url})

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
        {% for v in videos %}
        <article class="bg-slate-900 border border-slate-800 rounded-3xl overflow-hidden shadow-xl">
          <div class="aspect-[9/16] w-full bg-black">
            <iframe src="{{ v.embed_url }}" class="w-full h-full" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
          </div>
          <div class="p-4 space-y-2">
            <span class="px-2.5 py-1 rounded-full bg-amber-400/20 text-amber-300 text-[10px] font-black uppercase">{{ v.city }} • Verified RERA Short</span>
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
    return render_template_string(html, videos=videos)


@app.route("/llms.txt")
# ... existing code ...
    add_url("https://thewaypropindia.com/", "daily", "1.0")
    add_url("https://thewaypropindia.com/propshorts", "daily", "0.92")
    add_url("https://thewaypropindia.com/advertise", "monthly", "0.80")
    add_url("https://thewaypropindia.com/about", "monthly", "0.75")
    add_url("https://thewaypropindia.com/privacy-policy", "monthly", "0.70")
    add_url("https://thewaypropindia.com/contact", "monthly", "0.80")
    add_url("https://thewaypropindia.com/blog", "weekly", "0.90")
# ... existing code ...