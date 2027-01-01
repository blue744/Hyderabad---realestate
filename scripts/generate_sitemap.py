import os
import xml.etree.ElementTree as ET
from html.parser import HTMLParser


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_ORIGIN = "https://thewaypropindia.com"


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


def collect_static_canonicals():
    urls = set()
    for current_dir, dirs, files in os.walk(BASE_DIR):
        dirs[:] = [name for name in dirs if name != ".git"]
        for filename in files:
            if not filename.lower().endswith(".html"):
                continue
            page_path = os.path.join(current_dir, filename)
            with open(page_path, encoding="utf-8", errors="replace") as page_file:
                parser = CanonicalPageParser()
                parser.feed(page_file.read())
            canonical = parser.canonical or ""
            if (
                canonical.startswith(SITE_ORIGIN + "/")
                and "noindex" not in parser.robots.lower()
                and "?" not in canonical
                and "#" not in canonical
            ):
                urls.add(canonical)
    return sorted(urls)


def main():
    urlset = ET.Element(
        "urlset",
        xmlns="http://www.sitemaps.org/schemas/sitemap/0.9",
    )
    for url in collect_static_canonicals():
        ET.SubElement(ET.SubElement(urlset, "url"), "loc").text = url
    ET.indent(urlset, space="  ")
    output = os.path.join(BASE_DIR, "sitemap.xml")
    ET.ElementTree(urlset).write(output, encoding="utf-8", xml_declaration=True)
    print(f"Wrote {len(urlset)} canonical static URLs to sitemap.xml")


if __name__ == "__main__":
    main()
