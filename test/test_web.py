"""PatchSmith's web page (web/), built as GitHub publishes it (.github/workflows/pages.yml).

Usage: python -I test/test_web.py <test_folder_that_does_not_exist>
- the version and the download link are the current ones; links, anchors and pictures exist;
- the two languages have the same structure, point to each other and have a title and a description of the right length;
- the engines' tested games are the ones of the README, so the page does not promise anything else;
- nothing is loaded from other sites (fonts, scripts, statistics): whoever opens the page only contacts GitHub;
- every scene of the comparison has its two pictures and its button; the pictures of the READMEs exist.
Writes only in the test folder; no network.
"""
import html.parser
import json
import os
import re
import sys
import xml.etree.ElementTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "web"))

import build  # noqa: E402
from patchsmith import __version__  # noqa: E402

OUTCOMES = []
REPOSITORY = "https://github.com/shottocode/PatchSmith"
TRAILER = "https://youtu.be/jhWttFpXKeY"
DOWNLOAD = "%s/releases/download/v%s/PatchSmith-%s-windows.zip" % (REPOSITORY, __version__, __version__)


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


class Page(html.parser.HTMLParser):
    """Tags, links, ids, metadata, table rows and structured data of a page."""

    def __init__(self, path):
        super().__init__()
        self.tags, self.links, self.loaded, self.ids, self.meta = [], [], [], set(), {}
        self.alternates, self.images, self.rows, self.data, self.title = {}, [], [], "", ""
        self._inside = None
        with open(path, encoding="utf-8") as f:
            self.text = f.read()
        self.feed(self.text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append(tag)
        self._inside = "json" if a.get("type") == "application/ld+json" else tag
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "a":
            self.links.append(a["href"])
        if tag == "meta":
            self.meta[a.get("name") or a.get("property")] = a.get("content")
        if tag == "link" and a["rel"] in ("alternate", "canonical"):
            self.alternates[a.get("hreflang", "canonical")] = a["href"]
        elif tag in ("link", "script", "img", "iframe", "source") and (a.get("href") or a.get("src")):
            self.loaded.append(a.get("href") or a.get("src"))
        if tag == "img":
            self.images.append(a)
        if tag == "tr":
            self.rows.append([])
        if tag in ("td", "th"):
            self.rows[-1].append("")

    def handle_endtag(self, tag):
        self._inside = None if tag in ("title", "script", "table") else self._inside
        if tag == "table":
            self.rows.append([])

    def handle_data(self, data):
        if self._inside == "title":
            self.title += data
        elif self._inside == "json":
            self.data += data
        elif self.rows and self.rows[-1]:
            self.rows[-1][-1] += data


def test_page(output, lang, name):
    path = os.path.join(output, name)
    page, folder = Page(path), os.path.dirname(path)
    downloads = [u for u in page.links if u.endswith(".zip")]
    data = json.loads(page.data)
    check("%s: the version and the download are the current ones (%s)" % (name, __version__),
          downloads == [DOWNLOAD] * 2 and data["downloadUrl"] == DOWNLOAD and data["softwareVersion"] == __version__
          and "{{" not in page.text)
    missing = [u for u in page.loaded + [u for u in page.links if not u.startswith(("https://", "#"))]
               if not os.path.exists(os.path.join(folder, u))]
    anchors = [u for u in page.links if u.startswith("#") and u[1:] not in page.ids]
    check("%s: files and anchors exist (missing: %s)" % (name, missing + anchors), not missing and not anchors)
    elsewhere = [u for u in page.loaded if re.match(r"(?:https?:)?//", u)]
    others = [u for u in page.links if u.startswith("http") and not u.startswith(REPOSITORY) and u != TRAILER]
    check("%s: nothing loaded from other sites, links only to the project and its trailer (%s)"
          % (name, elsewhere + others), not elsewhere and not others)
    picture = page.meta["og:image"][len(build.ADDRESS):]
    check("%s: title (%d), description (%d), language and picture for search engines and social networks"
          % (name, len(page.title), len(page.meta["description"])),
          20 < len(page.title) <= 60 and 70 < len(page.meta["description"]) <= 160
          and '<html lang="%s">' % lang in page.text and os.path.isfile(os.path.join(output, picture)))
    check("%s: Google Search Console's tag (without it the site is no longer verified)" % name,
          page.meta.get("google-site-verification"))
    check("%s: every picture has its text and its size" % name,
          all("alt" in i and i.get("width") and i.get("height") for i in page.images))
    scenes = re.findall(r'<div class="scene(?: on)?">\s*<img src="([^"]+)-en\.webp"[^>]*>\s*'
                        r'<img class="after" src="([^"]+)-it\.webp"', page.text)
    dots = re.search(r'<div class="scenes" hidden>(.*?)</div>', page.text).group(1)
    check("%s: comparison: %d scenes, each with the original, the translation and its button" % (name, len(scenes)),
          len(scenes) == 3 and all(a == b for a, b in scenes) and page.text.count('class="scene on"') == 1
          and len(re.findall(r'<button type="button" aria-label="[^"]+"', dots)) == len(scenes))
    expected = dict({k: build.address(v) for k, v in build.PAGES.items()}, canonical=build.address(name))
    expected["x-default"] = build.address(build.PAGES["en"])
    check("%s: it points to the other language" % name, page.alternates == expected)
    return page


def games(rows):
    """{engine: tested games} of the page's table."""
    return {" ".join(r[0].split()): [g.strip() for g in r[3].split(",") if g.strip()] for r in rows if len(r) == 4}


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    output = build.build(os.path.join(base, "page"))
    pages = {lang: test_page(output, lang, name) for lang, name in build.PAGES.items()}
    check("the two languages have the same structure", pages["en"].tags == pages["it"].tags)
    tested = {lang: games(p.rows[1:]) for lang, p in pages.items()}
    check("the two languages have the same engines and tested games",
          list(tested["en"].values()) == list(tested["it"].values()) and len(tested["en"]) == 13)
    for lang, readme in (("en", "README.md"), ("it", "LEGGIMI.md")):
        with open(os.path.join(ROOT, readme), encoding="utf-8") as f:
            text = f.read()
        unknown = [g for names in tested[lang].values() for g in names if g not in text]
        check("%s: the tested games are the ones of %s (others: %s)" % (lang, readme, unknown), not unknown)
        check("%s links the page" % readme, build.address(build.PAGES[lang]) in text)
        pictures = re.findall(r"!\[[^\]]+\]\(([^)]+)\)", text)
        check("%s: its pictures exist (%s)" % (readme, ", ".join(pictures)),
              pictures and all(os.path.isfile(os.path.join(ROOT, p)) for p in pictures))
    with open(os.path.join(output, "style.css"), encoding="utf-8") as f:
        style = f.read()
    check("the style loads nothing", "url(" not in style and "@import" not in style)
    with open(os.path.join(output, "forge.js"), encoding="utf-8") as f:
        fire = f.read()
    check("the moving fire: in both pages, still for whoever asks for less motion, loads nothing",
          all("forge.js" in p.text for p in pages.values()) and "prefers-reduced-motion: reduce" in fire
          and not re.search(r"https?:|fetch\(|XMLHttp|import", fire))
    stops = re.findall(r"initial-value: (\d+)%|to { --x: (\d+)%", style)
    sliders = {re.search(r'type="range"[^>]* value="(\d+)"', p.text).group(1) for p in pages.values()}
    stops = {a or b for a, b in stops} | sliders
    check("comparison: the slider starts where the line stops (%s)" % ", ".join(sorted(stops)), len(stops) == 1)
    tree = xml.etree.ElementTree.parse(os.path.join(output, "sitemap.xml"))
    places = [e.text for e in tree.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    check("sitemap: the two pages", places == [build.address(p) for p in build.PAGES.values()])
    check("only the page's files are published", not [f for _r, _d, files in os.walk(output) for f in files
                                                      if f.endswith((".py", ".pyc"))])
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d of %d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1]))
