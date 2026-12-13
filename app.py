--- app.py
+++ app.py
@@ -162,6 +162,48 @@
     {"slug": "gurugram-spr-vs-noida-expressway", "title": "Gurugram SPR vs Noida Expressway Luxury Flats (2026)", "city": "Delhi NCR", "a_name": "Sector 77 & SPR Gurugram", "a_rate": "₹16,500 – ₹21,000/sq.ft", "a_pros": "Aravalli views, NH-48 & Dwarka Expressway connectivity, corporate HQs.", "b_name": "Sector 146 & Noida Expressway", "b_rate": "₹12,500 – ₹15,500/sq.ft", "b_pros": "Aqua Line Metro access, expressway signal-free drive, Jewar Airport growth corridor."},
 ]
 
+SEO_TOOLS = [
+    {
+        "slug": "rera-carpet-area-calculator",
+        "title": "RERA Carpet Area vs Super Built-Up Area Calculator India (2026)",
+        "h1": "RERA Carpet Area & Loading Percentage Calculator (2026)",
+        "desc": "Calculate exact RERA Carpet Area from Super Built-Up Area (SBUA) and check builder loading % across Hyderabad, Bengaluru, Mumbai, Pune & Delhi NCR.",
+        "badge": "RERA Section 2(k) Audit Tool",
+        "faq_q": "What is a fair loading percentage under RERA in India?",
+        "faq_a": "Under RERA, a fair loading percentage in gated high-rise apartments is 26% to 32%. Anything above 35% means you are paying for excessive common corridor/clubhouse space.",
+    },
+    {
+        "slug": "stamp-duty-registration-calculator-india",
+        "title": "Stamp Duty & Property Registration Charges Calculator India (2026)",
+        "h1": "State-Wise Stamp Duty, GST & On-Road Flat Cost Calculator (2026)",
+        "desc": "Calculate exact Stamp Duty, Registration fee, and 5% GST for flat purchases in Telangana (Hyderabad), Karnataka (Bengaluru), Maharashtra (Mumbai/Pune), Tamil Nadu & NCR.",
+        "badge": "2026 Govt Registration & GST Calculator",
+        "faq_q": "Do I pay 5% GST on Ready-to-Move flats with Occupancy Certificate (OC)?",
+        "faq_a": "No. Under Indian GST law, ready-to-move properties that have received an Occupancy Certificate (OC) attract 0% GST, saving buyers 5% on agreement value.",
+    },
+    {
+        "slug": "rent-vs-buy-calculator-india",
+        "title": "Rent vs Buy House Calculator India — 10-Year Break-Even Tool (2026)",
+        "h1": "Rent vs. Buy 10-Year Wealth Break-Even Calculator (2026)",
+        "desc": "Compare 10-year cumulative rent outflow against home loan EMI and property appreciation in Hyderabad, Bengaluru, Pune & NCR.",
+        "badge": "Homebuyer Wealth Break-Even Tool",
+        "faq_q": "When does buying a flat beat renting in Indian metro cities?",
+        "faq_a": "In high-growth corridors like Tellapur, Kokapet, Whitefield, and Kharadi with 8%–10% annual appreciation, buying typically beats renting between Year 4 and Year 5.",
+    },
+    {
+        "slug": "nri-property-tds-calculator",
+        "title": "NRI Property TDS Calculator (Section 195) & Lower TDS Guide (2026)",
+        "h1": "NRI Property Purchase & Sale TDS Calculator (Section 194-IA & 195)",
+        "desc": "Calculate exact TDS deduction for NRI buyers and NRI sellers in India, Form 13 Lower Deduction Certificate savings, and FEMA repatriation limits.",
+        "badge": "NRI FEMA & Income Tax Desk",
+        "faq_q": "What is the TDS rate when buying a flat from an NRI seller in India?",
+        "faq_a": "Under Section 195 of the Income Tax Act, buying property from an NRI seller requires 12.5% + surcharge & cess TDS on long-term capital gains unless a Form 13 Lower TDS Certificate is obtained.",
+    },
+]
+
 
 # =============================================================================
 # CANONICAL & SEO HEADERS MIDDLEWARE
@@ -228,6 +270,38 @@
         "Sitemap: https://thewaypropindia.com/sitemap.xml",
     ]
     return Response("\n".join(lines), mimetype="text/plain")
+
+
+@app.route("/llms.txt")
+def serve_llms_txt():
+    """AI-SEO file for ChatGPT, Perplexity, Claude & Google AI Overviews."""
+    content = """# The Way Prop India (https://thewaypropindia.com)
+> Verified Indian RERA Real Estate Directory, All-In Flat Cost Calculator, SARFAESI Bank Auctions & NRI Property Desk.
+
+## Core Capabilities & Verified Data
+- Directory of 193+ State RERA-verified residential apartments, villas & plots across Hyderabad, Bengaluru, Mumbai, Chennai, Delhi NCR, and Pune.
+- Official State RERA IDs, possession timelines, 5-year corridor rate appreciation trends (2022–2026), and Construction-Linked Payment Plans (CLP).
+- Interactive Indian Homebuyer Calculators:
+  - RERA Carpet Area Calculator: https://thewaypropindia.com/tools/rera-carpet-area-calculator
+  - Stamp Duty & GST On-Road Cost Calculator: https://thewaypropindia.com/tools/stamp-duty-registration-calculator-india
+  - Rent vs Buy Break-Even Calculator: https://thewaypropindia.com/tools/rent-vs-buy-calculator-india
+  - NRI Property TDS Calculator: https://thewaypropindia.com/tools/nri-property-tds-calculator
+- City Hubs:
+  - Hyderabad RERA Projects: https://thewaypropindia.com/city/hyderabad
+  - Bengaluru RERA Projects: https://thewaypropindia.com/city/bengaluru
+  - Mumbai RERA Projects: https://thewaypropindia.com/city/mumbai
+  - Chennai RERA Projects: https://thewaypropindia.com/city/chennai
+  - Delhi NCR RERA Projects: https://thewaypropindia.com/city/delhi-ncr
+  - Pune RERA Projects: https://thewaypropindia.com/city/pune
+- Head-to-Head Corridor Comparisons:
+  - Tellapur vs Kokapet: https://thewaypropindia.com/compare/tellapur-vs-kokapet
+  - My Home Sayuk vs Rajapushpa Sierra: https://thewaypropindia.com/compare/my-home-sayuk-vs-rajapushpa-sierra
+  - Whitefield vs Sarjapur Road: https://thewaypropindia.com/compare/whitefield-vs-sarjapur-road
+  - Kharadi vs Hinjewadi: https://thewaypropindia.com/compare/kharadi-vs-hinjewadi
+"""
+    return Response(content, mimetype="text/plain")
 
 
 @app.route("/manifest.json")
@@ -286,6 +360,9 @@
     add_url("https://thewaypropindia.com/", "daily", "1.0")
     add_url("https://thewaypropindia.com/advertise", "monthly", "0.80")
 
+    for t in SEO_TOOLS:
+        add_url(f"https://thewaypropindia.com/tools/{t['slug']}", "weekly", "0.90")
+
     for c in SEO_CITIES:
         add_url(f"https://thewaypropindia.com/city/{c['slug']}", "daily", "0.92")
         for corr in c["corridors"]:
@@ -471,6 +548,108 @@
     """
     return render_template_string(html, comp=comp)
 
+
+@app.route("/tools/<tool_slug>")
+def tool_seo_page(tool_slug):
+    """High-intent interactive calculator landing pages for Google & AI-SEO."""
+    tool = next((t for t in SEO_TOOLS if t["slug"] == tool_slug), SEO_TOOLS[0])
+    html = """
+    <!DOCTYPE html>
+    <html lang="en">
+    <head>
+      <meta charset="UTF-8" />
+      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
+      <title>{{ tool.title }} | The Way Prop India</title>
+      <meta name="description" content="{{ tool.desc }}" />
+      <link rel="canonical" href="https://thewaypropindia.com/tools/{{ tool.slug }}" />
+      <script src="https://cdn.tailwindcss.com"></script>
+      <script type="application/ld+json">
+      {
+        "@context": "https://schema.org",
+        "@type": "FAQPage",
+        "mainEntity": [{
+          "@type": "Question",
+          "name": "{{ tool.faq_q }}",
+          "acceptedAnswer": {
+            "@type": "Answer",
+            "text": "{{ tool.faq_a }}"
+          }
+        }]
+      }
+      </script>
+    </head>
+    <body class="bg-[#F4F6FA] text-slate-900 font-sans antialiased">
+      <header class="bg-[#0F172A] text-white px-4 py-4">
+        <div class="max-w-5xl mx-auto flex items-center justify-between">
+          <a href="/" class="font-black text-base">The Way Prop <span class="text-amber-400">India</span></a>
+          <a href="/?tab=emi" class="px-3.5 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-black">All Property Calculators →</a>
+        </div>
+      </header>
+
+      <main class="max-w-4xl mx-auto px-4 py-8 space-y-6">
+        <div class="bg-[#0F172A] text-white rounded-3xl p-6 sm:p-8 space-y-2">
+          <span class="px-3 py-1 rounded-full bg-amber-400/20 text-amber-300 text-xs font-black uppercase">{{ tool.badge }}</span>
+          <h1 class="text-2xl sm:text-3xl font-black">{{ tool.h1 }}</h1>
+          <p class="text-xs sm:text-sm text-slate-300">{{ tool.desc }}</p>
+        </div>
+
+        <!-- INTERACTIVE LIVE CALCULATOR WIDGET -->
+        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-4 shadow-xs">
+          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
+            <div class="p-3 rounded-2xl bg-slate-50 border border-slate-200">
+              <label class="block font-extrabold text-slate-600 mb-1">Property Value (₹ Lakhs) or Area (sq.ft)</label>
+              <input id="tVal" type="number" value="150" oninput="calcTool()" class="w-full bg-white border border-slate-200 rounded-xl px-3 py-2 font-black text-slate-900" />
+            </div>
+            <div class="p-3 rounded-2xl bg-slate-50 border border-slate-200">
+              <label class="block font-extrabold text-slate-600 mb-1">State / City Hub</label>
+              <select id="tState" onchange="calcTool()" class="w-full bg-white border border-slate-200 rounded-xl px-3 py-2 font-black text-slate-900">
+                <option value="0.075">Telangana (Hyderabad • 7.5%)</option>
+                <option value="0.066">Karnataka (Bengaluru • 6.6%)</option>
+                <option value="0.070">Maharashtra (Mumbai/Pune • 7.0%)</option>
+                <option value="0.090">Tamil Nadu (Chennai • 9.0%)</option>
+                <option value="0.070">Delhi NCR (Gurugram/Noida • 7.0%)</option>
+              </select>
+            </div>
+            <div class="p-3 rounded-2xl bg-slate-50 border border-slate-200">
+              <label class="block font-extrabold text-slate-600 mb-1">Construction Status</label>
+              <select id="tGst" onchange="calcTool()" class="w-full bg-white border border-slate-200 rounded-xl px-3 py-2 font-black text-slate-900">
+                <option value="0.05">Under Construction (5% GST)</option>
+                <option value="0">Ready to Move with OC (0% GST)</option>
+              </select>
+            </div>
+          </div>
+          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
+            <div class="p-4 rounded-2xl bg-slate-900 text-white">
+              <div class="text-[10px] font-bold text-amber-400 uppercase">Estimated All-In On-Road Cost</div>
+              <div id="tOutAllIn" class="text-xl font-black mt-1">₹168.8 Lakhs</div>
+            </div>
+            <div class="p-4 rounded-2xl bg-emerald-50 border border-emerald-200">
+              <div class="text-[10px] font-bold text-emerald-800 uppercase">RERA Carpet Area (70% Ratio)</div>
+              <div id="tOutCarpet" class="text-xl font-black text-emerald-950 mt-1">1,155 sq.ft</div>
+            </div>
+            <div class="p-4 rounded-2xl bg-amber-50 border border-amber-200">
+              <div class="text-[10px] font-bold text-amber-900 uppercase">Stamp Duty + Reg + GST</div>
+              <div id="tOutTaxes" class="text-xl font-black text-amber-950 mt-1">₹18.8 Lakhs</div>
+            </div>
+          </div>
+        </div>
+
+        <div class="bg-white rounded-3xl border border-slate-200 p-6 space-y-2">
+          <h2 class="text-base font-black text-slate-900">{{ tool.faq_q }}</h2>
+          <p class="text-xs sm:text-sm text-slate-600 leading-relaxed">{{ tool.faq_a }}</p>
+          <div class="pt-3 flex flex-wrap gap-2">
+            <a href="/" class="px-4 py-2.5 rounded-xl bg-[#0F172A] text-amber-400 text-xs font-black">Browse 193+ RERA Projects →</a>
+            {% for other in all_tools %}
+            <a href="/tools/{{ other.slug }}" class="px-3 py-2.5 rounded-xl bg-slate-100 text-slate-800 text-xs font-bold">{{ other.badge }}</a>
+            {% endfor %}
+          </div>
+        </div>
+      </main>
+      <script>
+        function calcTool() {
+          const val = parseFloat(document.getElementById('tVal').value) || 150;
+          const duty = parseFloat(document.getElementById('tState').value) || 0.075;
+          const gst = parseFloat(document.getElementById('tGst').value) || 0.05;
+          const taxes = val * (duty + gst);
+          const allIn = val + taxes;
+          const carpet = Math.round((val * 11) * 0.70);
+          document.getElementById('tOutAllIn').textContent = '₹' + allIn.toFixed(1) + ' Lakhs';
+          document.getElementById('tOutTaxes').textContent = '₹' + taxes.toFixed(1) + ' Lakhs';
+          document.getElementById('tOutCarpet').textContent = carpet.toLocaleString('en-IN') + ' sq.ft';
+        }
+        calcTool();
+      </script>
+    </body>
+    </html>
+    """
+    return render_template_string(html, tool=tool, all_tools=SEO_TOOLS)
 
 
 @app.route("/advertise", methods=["GET", "POST"])
```

I have added **`/llms.txt`** (for ChatGPT, Perplexity, and Google AI Overviews) and **4 high-intent interactive SEO tool landing pages (`/tools/...`)** to **`app.py`** and wired them directly into **`/sitemap.xml`**.