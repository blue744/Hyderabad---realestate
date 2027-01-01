import html
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ROOT / "projects"
ORIGIN = "https://thewaypropindia.com"


class ProjectPageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonical = ""
        self.robots = ""
        self.heading = []
        self.in_heading = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel", "").lower() == "canonical":
            self.canonical = attrs.get("href", "")
        elif tag == "meta" and attrs.get("name", "").lower() == "robots":
            self.robots = attrs.get("content", "")
        elif tag == "h1" and not self.heading:
            self.in_heading = True

    def handle_data(self, data):
        if self.in_heading:
            self.heading.append(data)

    def handle_endtag(self, tag):
        if tag == "h1":
            self.in_heading = False


def collect_projects():
    projects = []
    for path in PROJECTS.glob("*.html"):
        if path.name == "index.html":
            continue
        parser = ProjectPageParser()
        parser.feed(path.read_text(encoding="utf-8"))
        name = " ".join("".join(parser.heading).split())
        expected = f"{ORIGIN}/projects/{path.name}"
        if name and parser.canonical == expected and "noindex" not in parser.robots.lower():
            projects.append((name, f"/projects/{path.name}"))
    return sorted(projects, key=lambda project: (project[0].casefold(), project[1]))


def main():
    projects = collect_projects()
    if not projects:
        raise ValueError("No canonical project pages found; refusing to publish an empty directory.")
    links = "\n".join(
        f'        <li><a href="{html.escape(path, quote=True)}">{html.escape(name)}</a></li>'
        for name, path in projects
    )
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Real Estate Project Directory | The Way Prop India</title>
  <meta name="description" content="Browse real estate project pages across India, including Hyderabad projects by My Home and Rajapushpa.">
  <meta name="robots" content="index, follow, max-image-preview:large">
  <link rel="canonical" href="{ORIGIN}/projects/index.html">
  <link rel="icon" href="/favicon.ico">
  <style>
    *{{box-sizing:border-box}}body{{margin:0;background:#f4f6fa;color:#172033;font:16px/1.6 "Inter","Segoe UI",sans-serif}}
    header{{background:#101827;color:#fff;padding:18px}}header a{{color:#f3c768;text-decoration:none;font-weight:800}}
    main{{width:min(1100px,calc(100% - 32px));margin:32px auto 60px}}
    h1{{font-size:clamp(30px,5vw,44px);line-height:1.15;letter-spacing:-.03em}}p{{color:#526075}}
    .builders{{display:flex;flex-wrap:wrap;gap:12px;margin:20px 0 30px}}.builders a{{color:#765211;font-weight:700}}
    ul{{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:10px}}
    li a{{display:block;height:100%;padding:14px 16px;background:#fff;border:1px solid #dfe5ed;border-radius:12px;color:#172033;text-decoration:none;font-weight:700}}
    li a:hover{{border-color:#b38326;text-decoration:underline}}a:focus-visible{{outline:3px solid #b38326;outline-offset:3px}}
  </style>
</head>
<body>
  <header><a href="/">The Way Prop India</a></header>
  <main>
    <p><a href="/">Home</a> / Project directory</p>
    <h1>Explore real estate projects</h1>
    <p>Browse {len(projects)} project pages. Details are indicative; verify current pricing, availability, approvals and registration with the developer and relevant authorities.</p>
    <nav class="builders" aria-label="Featured builders">
      <a href="/builders/my-home-constructions.html">My Home Constructions projects →</a>
      <a href="/builders/rajapushpa-properties.html">Rajapushpa Properties projects →</a>
    </nav>
    <ul>
{links}
    </ul>
  </main>
</body>
</html>
"""
    (PROJECTS / "index.html").write_text(page, encoding="utf-8")
    print(f"Wrote {len(projects)} project links to projects/index.html")


if __name__ == "__main__":
    main()
