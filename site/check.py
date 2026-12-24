"""Checks the public website in site/public before it goes online, with the standard library only.

1. Every local file the page names (in its tags, its styles and its script) is in site/public.
2. Nothing is loaded from another host: no script, stylesheet, font, image or frame from elsewhere. Links to other
   sites are fine, and use https.
3. Every link to a part of the page (#name) has a part with that id.
4. No email address or phone link is on the page: the public site carries no contact details. Nor are the names of
   brokers or of other companies' products, which the site does not use.
5. Every font in site/public/fonts has its licence beside it.
6. Every file in site/public is one the page uses, a font's licence or _headers: everything in that folder is public,
   so nothing else belongs there.
7. The content security policy in _headers allows exactly the page's own scripts, by their SHA-256.

Run from the repository: python3 site/check.py
"""

import base64
import hashlib
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

SITE = Path(__file__).resolve().parent
PUBLIC = SITE / "public"
PAGE = PUBLIC / "index.html"
HEADERS = PUBLIC / "_headers"

# Which licence covers which font file. rupee-text.woff2 is Inter's latin-ext file and rupee-mono.woff2 IBM Plex
# Mono's, each as published, used for the rupee sign alone.
FONT_LICENCES = {
    "instrument-sans-400.woff2": "LICENSE-Instrument-Sans.txt",
    "instrument-sans-500.woff2": "LICENSE-Instrument-Sans.txt",
    "instrument-sans-600.woff2": "LICENSE-Instrument-Sans.txt",
    "instrument-serif-400.woff2": "LICENSE-Instrument-Serif.txt",
    "jetbrains-mono-400.woff2": "LICENSE-JetBrains-Mono.txt",
    "unbounded-600.woff2": "LICENSE-Unbounded.txt",
    "rupee-text.woff2": "LICENSE-Inter.txt",
    "rupee-mono.woff2": "LICENSE-IBM-Plex-Mono.txt",
}

# Names the public site does not use: brokers, and other companies' products.
NAMES_KEPT_OFF = ["Razorpay", "Vulcan", "Zerodha", "Groww", "Upstox", "design partner"]

LOADS = {"img": "src", "script": "src", "source": "src", "iframe": "src", "video": "src", "audio": "src", "embed": "src"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)")
SCRIPT = re.compile(r"<script(\s[^>]*)?>(.*?)</script\s*>", re.S | re.I)
SCRIPT_PATH = re.compile(r"['\"`]((?:fonts|logo)/[\w.-]+)['\"`]")
IGNORED = {".DS_Store"}  # macOS writes these into folders; .gitignore keeps them out of the repository


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.loaded, self.links, self.ids, self.styles, self.text = [], [], set(), [], []
        self._in = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag in LOADS and a.get(LOADS[tag]):
            self.loaded.append(a[LOADS[tag]])
        if tag == "link" and a.get("href"):
            self.loaded.append(a["href"])
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if a.get("style"):
            self.styles.append(a["style"])
        if tag in ("style", "script"):
            self._in = tag

    def handle_endtag(self, tag):
        if tag == self._in:
            self._in = None

    def handle_data(self, data):
        if self._in == "style":
            self.styles.append(data)
        elif self._in is None:
            self.text.append(data)


def local(path):
    return PUBLIC / path.split("#", 1)[0].split("?", 1)[0]


def script_hashes(html):
    """The SHA-256 a browser takes of each inline script: of its text, with line ends as the HTML parser leaves them."""
    hashes = []
    for attrs, body in SCRIPT.findall(html):
        if "src=" in (attrs or ""):
            continue
        body = body.replace("\r\n", "\n").replace("\r", "\n")
        hashes.append("'sha256-" + base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode() + "'")
    return hashes


def read_headers(path):
    """_headers as Cloudflare Pages and Netlify read it: a path on its own line, then its headers, indented."""
    rules, current = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            current = rules.setdefault(line.strip(), {})
        elif current is not None and ":" in line:
            name, value = line.strip().split(":", 1)
            current[name.strip().lower()] = value.strip()
    return rules


def main():
    problems = []
    html = PAGE.read_text(encoding="utf-8")
    page = Page()
    page.feed(html)
    for css in page.styles:
        page.loaded.extend(CSS_URL.findall(css))
    scripts = [body for attrs, body in SCRIPT.findall(html) if "src=" not in (attrs or "")]
    page.loaded.extend(p for body in scripts for p in SCRIPT_PATH.findall(body))

    used = set()
    for ref in page.loaded:
        url = urlparse(ref)
        if ref.startswith("data:"):
            continue
        if url.scheme or ref.startswith("//"):
            problems.append(f"loaded from another host: {ref}")
        elif not local(ref).is_file():
            problems.append(f"named but not in site/public: {ref}")
        else:
            used.add(local(ref).resolve())

    for ref in page.links:
        url = urlparse(ref)
        if ref.startswith("#"):
            if ref[1:] and ref[1:] not in page.ids:
                problems.append(f"links to a part that is not on the page: {ref}")
        elif url.scheme in ("mailto", "tel"):
            problems.append(f"a contact link, which the public site does not carry: {ref}")
        elif url.scheme == "http":
            problems.append(f"a link that is not https: {ref}")
        elif not url.scheme:
            if local(ref).is_file():
                used.add(local(ref).resolve())
            else:
                problems.append(f"links to a file that is not in site/public: {ref}")

    words = " ".join(page.text) + " " + " ".join(scripts)
    for found in EMAIL.findall(words):
        problems.append(f"an email address on the page: {found}")
    for name in NAMES_KEPT_OFF:
        if re.search(re.escape(name), words, re.I):
            problems.append(f"a name the public site does not use: {name}")

    fonts = PUBLIC / "fonts"
    licences = set()
    for font in sorted(fonts.glob("*.woff2")):
        licence = FONT_LICENCES.get(font.name)
        if not licence:
            problems.append(f"a font with no licence named for it in check.py: {font.name}")
        elif not (fonts / licence).is_file():
            problems.append(f"{font.name} has no licence beside it: {licence}")
        else:
            licences.add((fonts / licence).resolve())

    expected = {PAGE.resolve(), HEADERS.resolve()} | used | licences
    for f in sorted(PUBLIC.rglob("*")):
        if f.is_file() and f.name not in IGNORED and f.resolve() not in expected:
            problems.append(f"a file the page does not use, in the public folder: {f.relative_to(PUBLIC)}")

    if not HEADERS.is_file():
        problems.append("site/public/_headers is missing")
    else:
        csp = read_headers(HEADERS).get("/*", {}).get("content-security-policy")
        if not csp:
            problems.append("_headers has no Content-Security-Policy for /*")
        else:
            directives = {d.split()[0]: d.split()[1:] for d in (x.strip() for x in csp.split(";")) if d}
            allowed = sorted(t for t in directives.get("script-src", []) if t.startswith("'sha256-"))
            want = sorted(script_hashes(html))
            if allowed != want:
                problems.append("the content security policy does not allow the page's script as it is now; in _headers, set "
                                f"script-src {' '.join(want)}")
            for name, value in (("default-src", ["'none'"]), ("frame-ancestors", ["'none'"])):
                if directives.get(name) != value:
                    problems.append(f"the content security policy should keep {name} {' '.join(value)}")

    if problems:
        print("site check failed:")
        for p in problems:
            print("  " + p)
        return 1
    print(f"site check passed: {len(used)} files the page uses, {len(page.links)} links, {len(licences)} font licences, "
          f"{len(scripts)} script allowed by its hash")
    return 0


if __name__ == "__main__":
    sys.exit(main())
