<!-- ... existing code ... -->
    for comp in SEO_COMPARISONS:
        add_url(f"https://thewaypropindia.com/compare/{comp['slug']}", "weekly", "0.87")

    add_url("https://thewaypropindia.com/advertise", "monthly", "0.80")

    for p in SEO_PROJECTS:
        add_url(f"https://thewaypropindia.com/project/{p['slug']}", "weekly", "0.85")
        add_url(f"https://thewaypropindia.com/rera/{slugify(p['rera'])}", "weekly", "0.80")
<!-- ... existing code ... -->
@app.route("/trends")
@app.route("/trends.html")
def redirect_trends_seo():
    return redirect("https://thewaypropindia.com/?tab=trends", code=301)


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
<!-- ... existing code ... -->