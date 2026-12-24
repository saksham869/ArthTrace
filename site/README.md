# The website

ArthTrace's public website. The folder `public/` is the whole site: one page, `index.html`, with its fonts, the logo's mark and `_headers`. There is no build step and no framework, and the page loads nothing from another host. This README and `check.py` stay outside `public/`, since everything in that folder is public.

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

## Put it online

Any host of plain files serves `site/public` as it is. Connect the host to this repository on GitHub and give it these settings; each push to `main` then puts the new site online.

| Setting | Value |
|---|---|
| Root, output or publish directory | `site/public` |
| Build command | none |
| Start page | `index.html` |

Before a push, run `python3 site/check.py`. CI runs it on every push too.

## Security headers

Cloudflare Pages and Netlify read `public/_headers` and send its headers with every file. On another host, set the same headers in its settings; without them the page works as it does on your computer.

- `Content-Security-Policy`: the page runs only its own script, allowed by the script's SHA-256, and takes styles, fonts and pictures only from the site itself. No other site can show it in a frame, and it sends no forms anywhere.
- `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`: the usual protections for a page on its own.
- `Permissions-Policy`: no camera, microphone, location, payment or USB.
- `Strict-Transport-Security`: browsers use HTTPS for the site for a year after their first visit.

When the script changes, its SHA-256 changes. `check.py` then fails and prints the new value for `script-src` in `_headers`. A host that applies the old value blocks the changed script, and the page shows only its words.

## What check.py checks

1. Every file the page names, in its tags, its styles and its script, is in `public/`.
2. Nothing is loaded from another host. Links to other sites use https.
3. Every link to a part of the page has a part with that id.
4. No email address, phone link or name the site does not use (brokers, and other companies' products).
5. Every font has its licence beside it.
6. Every file in `public/` is one the page uses, a font's licence or `_headers`.
7. The content security policy allows exactly the page's own script, keeps `default-src 'none'` and lets no site frame the page.

## Changing it

- The words are in `index.html`. A chapter's scene and camera are in `CAMS` in the script, and the scenes themselves in `SCENES`.
- What the site says follows the company's rules: every claim matches what can be shown, anything not built yet is marked planned, every public figure carries its source, the sample run says its files are made up, the founder is Satyam Mishra, and the page carries no email address or phone number. `check.py` checks the files, the links, the contact details and the names; the rest is for whoever edits the words.
- Accessibility: the chapters are real text, and the scene and its labels are hidden from screen readers. Pause the motion stops everything that moves on its own; the scenes still change as the page is scrolled. With reduced motion asked for, the scenes stand still and the words never fade. Without WebGL the page shows its words on a still starfield, and without JavaScript it shows its words on black. An automatic check (axe) found nothing at 1440 and 390 pixels wide.
- Fonts: Instrument Serif for the headlines, Instrument Sans for the text, JetBrains Mono for the labels and Unbounded for the name. None of these files has ₹, so ₹ alone comes from Inter (`rupee-text.woff2`) and IBM Plex Mono (`rupee-mono.woff2`), each file as published. Every font's licence is beside it in `public/fonts/`.
