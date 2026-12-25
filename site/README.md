# The website

ArthTrace's public website, live at https://arthtrace.pages.dev. The folder `public/` is the whole site: the page `index.html`, the page `404.html` for an address with no page, their fonts, the logo's mark, the link preview `social.jpg`, `robots.txt`, `sitemap.xml` and `_headers`. There is no framework, and no page loads anything from another host. This README and `check.py` stay outside `public/`, since everything in that folder is public.

## What it shows

A scroll story on black, in tens of thousands of points drawn with WebGL. Each chapter of the story is a `<div class="chap" data-cam="...">`, and each has a scene; one scene turns into the next as the page is scrolled.

| Chapter | Headline | Scene |
|---|---|---|
| `hero` | Every financial number, traced to where it came from. | `logo` |
| `world` | Money leaves records everywhere. | `ring` |
| `signals` | Thousands of rows. Dozens of formats. | `streaks` |
| `isolation` | For years, every check was built on its own. | `silos` |
| `converge` | What if one engine could prove every number? | `funnel` |
| `engine` | This is the ArthTrace engine. | `core9` |
| `reveal` | One engine. Multiple financial modules. One evidence infrastructure. | `disc` |
| `principle` | AI interprets. Rules calculate. Evidence verifies. Humans decide. | `disc` |
| `layers` | Four layers. One shared kernel. | `layers` |
| `modules` | Six modules on one engine. | `orbit` |
| `proof` | Built and tested. Ready for real records. | `disc` |
| `phases`, `phase1` to `phase5` | Five phases. Each one earns the next. | `rings0` to `rings5` |
| `global` | Shared infrastructure. Each country's own rules. | `globe` |
| `finale` | Financial evidence infrastructure, built for decades. | `disc` |

Below the story are the sections `platform` (what is built and what comes next in each layer), `engine` (a map of the engine that opens every part), `market` (figures with their sources), `run` (a real run of made-up files), `for-whom`, `services`, `security`, `company` and the footer.

## Look at it on your computer

```bash
cd site/public
python3 -m http.server 8080
```

Then open http://localhost:8080. Opened straight from the disk, the page shows its words, but the browser keeps the fonts and the logo's points from it.

## How it is published

Cloudflare Pages builds the site from this repository on GitHub. Each push to `main` that changes a file under `site/` publishes the new site within a minute; other pushes leave it as it is.

| Setting in Cloudflare Pages | Value |
|---|---|
| Project | `arthtrace`, at https://arthtrace.pages.dev |
| Production branch | `main` |
| Root directory | `site` |
| Build command | `python3 check.py` |
| Build output directory | `public` |
| Build watch paths | include `site/*` |

The build command is the site check: when it fails, the build fails and the last good site stays online. The build log shows what failed. Cloudflare reaches the repository through its Workers and Pages app on GitHub; that app needs access to this repository only.

## The address

The site's address is written in five places: the canonical link and `og:url` in `index.html`, `og:image`, the `Sitemap:` line in `robots.txt`, and the `<loc>` in `sitemap.xml`. When the site moves to a domain of its own, change all five; `check.py` fails until they agree. `social.jpg`, 1200 by 630 pixels, is the picture a link to the site shows on LinkedIn and elsewhere.

## Security headers

Cloudflare Pages reads `public/_headers` and sends its headers with every file, the 404 page included.

- `Content-Security-Policy`: the pages run only their own script, allowed by the script's SHA-256, and take styles, fonts and pictures only from the site itself. No other site can show them in a frame, and they send no forms anywhere. A script from another host, such as Cloudflare Web Analytics, is blocked until the policy allows it.
- `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`: the usual protections for a site on its own.
- `Permissions-Policy`: no camera, microphone, location, payment or USB.
- `Strict-Transport-Security`: browsers use HTTPS for the site for a year after their first visit.

When the script changes, its SHA-256 changes. `check.py` then fails and prints the new value for `script-src` in `_headers`, and Cloudflare does not publish until it is set.

## What check.py checks

1. Every file a page names, in its tags, its styles and its script, is in `public/`.
2. Nothing is loaded from another host. Links to other sites use https.
3. Every link to a part of a page has a part with that id.
4. No email address, phone link or name the site does not use (brokers, and other companies' products).
5. Every page names its language and has a title.
6. Every font has its licence beside it.
7. Every file in `public/` is a page, a file a page uses, a font's licence, `_headers`, `robots.txt` or `sitemap.xml`.
8. The site's address is the same in all five places.
9. The content security policy allows exactly the pages' own scripts, keeps `default-src 'none'` and lets no site frame the pages.

## Changing it

- The words are in `index.html`. A chapter's scene and camera are in `CAMS` in the script, and the scenes themselves in `SCENES`.
- `404.html` stands alone: its fonts, logo and links start with `/`, so it works at any address.
- What the site says follows the company's rules: every claim matches what can be shown, anything not built yet is marked planned, every public figure carries its source, the sample run says its files are made up, the founder is Satyam Mishra, and the site carries no email address or phone number. `check.py` checks the files, the links, the contact details and the names; the rest is for whoever edits the words.
- Accessibility: the chapters are real text, and the scene and its labels are hidden from screen readers. Pause the motion stops everything that moves on its own; the scenes still change as the page is scrolled. With reduced motion asked for, the scenes stand still and the words never fade. Without WebGL the page shows its words on a still starfield, and without JavaScript it shows its words on black. An automatic check (axe) found nothing on either page at 1440 and 390 pixels wide.
- Fonts: Instrument Serif for the headlines, Instrument Sans for the text, JetBrains Mono for the labels and Unbounded for the name. None of these files has ₹, so ₹ alone comes from Inter (`rupee-text.woff2`) and IBM Plex Mono (`rupee-mono.woff2`), each file as published. Every font's licence is beside it in `public/fonts/`.
