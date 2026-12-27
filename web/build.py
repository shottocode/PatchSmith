"""Builds PatchSmith's page (https://shottocode.github.io/PatchSmith/) into an empty folder.

Usage: python -I web/build.py <output_folder_that_does_not_exist>
The pages are web/index.html (English) and web/it/index.html (Italian). Here {{version}} becomes the version in
patchsmith/__init__.py, so the download button always points to the latest release, and the pictures of the window come
from docs/img. GitHub does it at every push to main that changes the page or the version (.github/workflows/pages.yml).
"""
import os
import re
import shutil
import sys

WEB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(WEB)
ADDRESS = "https://shottocode.github.io/PatchSmith/"
PAGES = {"en": "index.html", "it": "it/index.html"}
WINDOWS = ("window-en.png", "window-it.png")


def version():
    with open(os.path.join(ROOT, "patchsmith", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'^__version__ = "([\d.]+)"', f.read(), re.M).group(1)


def address(page):
    return ADDRESS + page[:-len("index.html")]


def sitemap():
    links = "".join('<xhtml:link rel="alternate" hreflang="%s" href="%s"/>' % (lang, address(page))
                    for lang, page in PAGES.items())
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n%s</urlset>\n'
            % "".join("<url><loc>%s</loc>%s</url>\n" % (address(page), links) for page in PAGES.values()))


def build(output):
    shutil.copytree(WEB, output, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    for name in WINDOWS:
        shutil.copy2(os.path.join(ROOT, "docs", "img", name), os.path.join(output, "img", name))
    for page in PAGES.values():
        path = os.path.join(output, page)
        with open(path, encoding="utf-8") as f:
            text = f.read().replace("{{version}}", version())
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    with open(os.path.join(output, "sitemap.xml"), "w", encoding="utf-8", newline="\n") as f:
        f.write(sitemap())
    return output


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print("PatchSmith %s page in %s" % (version(), build(os.path.abspath(sys.argv[1]))))
