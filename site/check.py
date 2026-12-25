"""Checks the public website in site/public before it goes online, with the standard library only.

1. Every local file a page names (in its tags, its styles and its script) is in site/public, found from the page's
   own folder as a browser finds it.
2. Nothing is loaded from another host: no script, stylesheet, font, image or frame from elsewhere. Links to other
   sites are fine, and use https.
3. Every link to a part of a page (#name) has a part with that id.
4. No email address or phone link is on a page: the public site carries no contact details. Nor are the names of
   brokers or of other companies' products, which the site does not use.
5. Every page names its language and has a title.
6. Every font in site/public/fonts has its licence beside it.
7. Every file in site/public is a page, a file a page uses, a font's licence, _headers, robots.txt or sitemap.xml:
   everything in that folder is public, so nothing else belongs there.
8. The site's address is the same everywhere it is written: the canonical link, og:url, og:image, robots.txt and
   sitemap.xml. Every other page but the 404 page has its own address under it, in its canonical link and og:url,
   and the sitemap lists it.
9. The content security policy in _headers allows exactly the pages' own scripts, by their SHA-256.

Run from the repository: python3 site/check.py. Cloudflare Pages runs it too, as the build command, so a site that
fails it is never published.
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
PAGES = ("index.html", "how-it-works/index.html", "404.html")  # 404.html is what the host shows for an address with no page
HEADERS = PUBLIC / "_headers"
SITE_FILES = ("_headers", "robots.txt", "sitemap.xml")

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
LINK_LOADS = {"icon", "preload", "stylesheet", "manifest", "apple-touch-icon", "modulepreload", "prefetch"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)")
SCRIPT = re.compile(r"<script(\s[^>]*)?>(.*?)</script\s*>", re.S | re.I)
SCRIPT_PATH = re.compile(r"['\"`](/?(?:fonts|logo)/[\w.-]+)['\"`]")
IGNORED = {".DS_Store"}  # macOS writes these into folders; .gitignore keeps them out of the repository


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.loaded, self.links, self.ids, self.styles, self.text = [], [], set(), [], []
        self.meta, self.canonical, self.lang, self.title = {}, None, None, ""
        self._in = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "html":
            self.lang = a.get("lang")
        if tag in LOADS and a.get(LOADS[tag]):
            self.loaded.append(a[LOADS[tag]])
        if tag == "link" and a.get("href"):
            rels = set((a.get("rel") or "").lower().split())
            if rels & LINK_LOADS:
                self.loaded.append(a["href"])
            if "canonical" in rels:
                self.canonical = a["href"]
        if tag == "meta" and a.get("content") is not None:
            self.meta[(a.get("property") or a.get("name") or "").lower()] = a["content"]
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if a.get("style"):
            self.styles.append(a["style"])
        if tag in ("style", "script", "title"):
            self._in = tag

    def handle_endtag(self, tag):
        if tag == self._in:
            self._in = None

    def handle_data(self, data):
        if self._in == "style":
            self.styles.append(data)
        elif self._in == "title":
            self.title += data
        elif self._in is None:
            self.text.append(data)


def local(path, page="index.html"):
    """The file in site/public that a path on a page names, as a browser finds it: /fonts/a.woff2 from the top of the
    site, fonts/a.woff2 beside the page, and a folder, such as / or how-it-works/, as its index.html. None when there
    is no such file, or the path leads out of site/public."""
    clean = path.split("#", 1)[0].split("?", 1)[0]
    if not clean.startswith("/"):
        clean = page.rpartition("/")[0] + "/" + clean
    clean = clean.lstrip("/")
    if clean == "" or clean.endswith("/"):
        clean += "index.html"
    found, root = (PUBLIC / clean).resolve(), PUBLIC.resolve()
    return found if root in found.parents and found.is_file() else None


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


def check_page(name, problems, used):
    """The checks for one page. Returns what the address checks and the security policy need from it."""
    html = (PUBLIC / name).read_text(encoding="utf-8")
    page = Page()
    page.feed(html)
    for css in page.styles:
        page.loaded.extend(CSS_URL.findall(css))
    scripts = [body for attrs, body in SCRIPT.findall(html) if "src=" not in (attrs or "")]
    page.loaded.extend(p for body in scripts for p in SCRIPT_PATH.findall(body))

    for ref in page.loaded:
        url = urlparse(ref)
        if ref.startswith("data:"):
            continue
        if url.scheme or ref.startswith("//"):
            problems.append(f"{name}: loaded from another host: {ref}")
        elif not local(ref, name):
            problems.append(f"{name}: named but not in site/public: {ref}")
        else:
            used.add(local(ref, name))

    for ref in page.links:
        url = urlparse(ref)
        if ref.startswith("#"):
            if ref[1:] and ref[1:] not in page.ids:
                problems.append(f"{name}: links to a part that is not on the page: {ref}")
        elif url.scheme in ("mailto", "tel"):
            problems.append(f"{name}: a contact link, which the public site does not carry: {ref}")
        elif url.scheme == "http":
            problems.append(f"{name}: a link that is not https: {ref}")
        elif not url.scheme and not ref.startswith("//"):
            if local(ref, name):
                used.add(local(ref, name))
            else:
                problems.append(f"{name}: links to a file that is not in site/public: {ref}")

    words = " ".join(page.text) + " " + " ".join(scripts)
    for found in EMAIL.findall(words):
        problems.append(f"{name}: an email address on the page: {found}")
    for kept_off in NAMES_KEPT_OFF:
        if re.search(re.escape(kept_off), words, re.I):
            problems.append(f"{name}: a name the public site does not use: {kept_off}")
    if not page.lang:
        problems.append(f"{name}: the page does not name its language (<html lang>)")
    if not page.title.strip():
        problems.append(f"{name}: the page has no title")
    return page, script_hashes(html), len(scripts)


def check_address(home, problems, used):
    """The site's address, as the canonical link names it, is the one in og:url, og:image, robots.txt and the sitemap."""
    address = home.canonical
    if not address:
        problems.append("index.html has no canonical link, the site's address")
        return
    if not (address.startswith("https://") and address.endswith("/")):
        problems.append(f"the canonical link should be the site's https address, ending in /: {address}")
        return
    if home.meta.get("og:url") != address:
        problems.append(f"og:url should be the canonical address {address}, not {home.meta.get('og:url')}")
    image = home.meta.get("og:image", "")
    if not image.startswith(address):
        problems.append(f"og:image should be on the site's own address {address}: {image or 'missing'}")
    elif not local(image[len(address):]):
        problems.append(f"og:image names a file that is not in site/public: {image}")
    else:
        used.add(local(image[len(address):]))
    robots, sitemap = PUBLIC / "robots.txt", PUBLIC / "sitemap.xml"
    if robots.is_file() and f"Sitemap: {address}sitemap.xml" not in robots.read_text(encoding="utf-8"):
        problems.append(f"robots.txt should name the sitemap as Sitemap: {address}sitemap.xml")
    if sitemap.is_file() and f"<loc>{address}</loc>" not in sitemap.read_text(encoding="utf-8"):
        problems.append(f"sitemap.xml should list the site's address <loc>{address}</loc>")


def check_listed(pages, address, problems, used):
    """Every page but the home page and the 404 page has its own address under the site's: its canonical link and
    og:url name it, its og:image is on the site, and the sitemap lists it, so a search engine finds it."""
    sitemap = PUBLIC / "sitemap.xml"
    listed = sitemap.read_text(encoding="utf-8") if sitemap.is_file() else ""
    for name, page in pages.items():
        if name in ("index.html", "404.html"):
            continue
        own = address + (name[: -len("index.html")] if name.endswith("index.html") else name[: -len(".html")])
        if page.canonical != own:
            problems.append(f"{name}: its canonical link should be its own address {own}, not {page.canonical}")
        if page.meta.get("og:url") != own:
            problems.append(f"{name}: og:url should be its own address {own}, not {page.meta.get('og:url')}")
        image = page.meta.get("og:image", "")
        if image and not (image.startswith(address) and local(image[len(address):])):
            problems.append(f"{name}: og:image should be a file on the site's own address {address}: {image}")
        elif image:
            used.add(local(image[len(address):]))
        if f"<loc>{own}</loc>" not in listed:
            problems.append(f"sitemap.xml should list {name} at its address, as <loc>{own}</loc>")


def main():
    problems, used, hashes, scripts = [], set(), [], 0
    pages = {}
    for name in PAGES:
        if not (PUBLIC / name).is_file():
            problems.append(f"site/public/{name} is missing")
            continue
        pages[name], page_hashes, n = check_page(name, problems, used)
        hashes += page_hashes
        scripts += n
    if "index.html" in pages:
        check_address(pages["index.html"], problems, used)
        address = pages["index.html"].canonical or ""
        if address.startswith("https://") and address.endswith("/"):
            check_listed(pages, address, problems, used)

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

    expected = {(PUBLIC / n).resolve() for n in PAGES + SITE_FILES} | used | licences
    for f in sorted(PUBLIC.rglob("*")):
        if f.is_file() and f.name not in IGNORED and f.resolve() not in expected:
            problems.append(f"a file no page uses, in the public folder: {f.relative_to(PUBLIC)}")

    if not HEADERS.is_file():
        problems.append("site/public/_headers is missing")
    else:
        csp = read_headers(HEADERS).get("/*", {}).get("content-security-policy")
        if not csp:
            problems.append("_headers has no Content-Security-Policy for /*")
        else:
            directives = {d.split()[0]: d.split()[1:] for d in (x.strip() for x in csp.split(";")) if d}
            allowed = sorted(t for t in directives.get("script-src", []) if t.startswith("'sha256-"))
            want = sorted(set(hashes))
            if allowed != want:
                problems.append("the content security policy does not allow the pages' scripts as they are now; in _headers, "
                                f"set script-src {' '.join(want)}")
            for name, value in (("default-src", ["'none'"]), ("frame-ancestors", ["'none'"])):
                if directives.get(name) != value:
                    problems.append(f"the content security policy should keep {name} {' '.join(value)}")

    if problems:
        print("site check failed:")
        for p in problems:
            print("  " + p)
        return 1
    print(f"site check passed: {len(pages)} pages, {len(used)} files they use, {len(licences)} font licences, "
          f"{scripts} script allowed by its hash, one address everywhere")
    return 0


if __name__ == "__main__":
    sys.exit(main())
