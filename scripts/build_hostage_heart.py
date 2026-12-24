"""Deterministic zero-dependency static generator for the Hostage Heart GAME_HUB on lovemoneygame.cc."""
import argparse
import copy
import hashlib
import html
import json
import re
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES_JSON = ROOT / "data" / "hostage-heart-pages.json"
DATA_JSON = ROOT / "data" / "hostage-heart-data.json"
ASSETS_DIR = ROOT / "assets" / "hostage-heart"

ADSENSE_SRC = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-8830315294299920"
GA4_SRC = "https://www.googletagmanager.com/gtag/js?id=G-F98FBQ2ZGS"
GA4_INLINE = """window.dataLayer = window.dataLayer || [];
    function gtag() { dataLayer.push(arguments); }
    gtag('js', new Date());
    gtag('config', 'G-F98FBQ2ZGS');"""
EXPECTED_GA4_SHA = "8229b0fdcaae360d0901806b926c9e14b524af14643ffa185848ee36984b24cd"

CONTACT_EMAIL = "qsyhxw@gmail.com"
_DIM_CACHE = {}


def esc(s):
    return html.escape(str(s), quote=True)


def short_hash(path: Path) -> str:
    """Normalize CRLF -> LF before hashing so Windows and Linux produce identical asset hashes."""
    if not path.is_file():
        raise FileNotFoundError(f"Asset missing on disk: {path}")
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()[:8]


def read_image_dims(path: Path):
    """Stdlib-only pixel dimension reader for WebP (VP8/VP8L/VP8X), PNG, and JPEG."""
    data = path.read_bytes()
    # PNG
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    # WebP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X":
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            bits = struct.unpack("<I", data[21:25])[0]
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return w, h
    # JPEG
    if data[:2] == b"\xff\xd8":
        i = 2
        n = len(data)
        while i < n:
            if data[i] != 0xFF:
                i += 1
                continue
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 7 <= n:
                    h, w = struct.unpack(">HH", data[i + 3:i + 7])
                    return int(w), int(h)
                break
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", data[i:i + 2])[0]
            i += seg_len
    raise ValueError(f"Unsupported or unreadable image header: {path}")


def img_dims(web_path: str):
    if web_path in _DIM_CACHE:
        return _DIM_CACHE[web_path]
    p = ROOT / web_path.lstrip("/")
    if not p.is_file():
        raise FileNotFoundError(f"Referenced image not found on disk: {p}")
    dims = read_image_dims(p)
    _DIM_CACHE[web_path] = dims
    return dims


def render_img(web_path: str, alt: str, cls: str = "", lazy: bool = False, fixed_size=None) -> str:
    w, h = fixed_size if fixed_size else img_dims(web_path)
    cls_attr = f' class="{esc(cls)}"' if cls else ""
    lazy_attr = ' loading="lazy"' if lazy else ""
    return f'<img{cls_attr} src="{esc(web_path)}" alt="{esc(alt)}" width="{w}" height="{h}"{lazy_attr}>'


def verify_ga4_hash():
    actual = hashlib.sha256(GA4_INLINE.strip().encode("utf-8")).hexdigest()
    if actual != EXPECTED_GA4_SHA:
        raise RuntimeError(f"GA4 inline script SHA mismatch: {actual} != {EXPECTED_GA4_SHA}")


def json_ld_script(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    safe = raw.replace("<", "\\u003c")
    return f'<script type="application/ld+json">{safe}</script>'


class SafeHtmlSanitizer(HTMLParser):
    ALLOWED_TAGS = {"a", "strong", "em", "code"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t not in self.ALLOWED_TAGS:
            return
        if t == "a":
            href = dict(attrs).get("href", "").strip()
            if not (href.startswith("/") or href.startswith("https://")):
                raise ValueError(f"Disallowed href protocol: {href!r}")
            extra = ' rel="noopener noreferrer" target="_blank"' if href.startswith("https://") else ""
            self.out.append(f'<a href="{esc(href)}"{extra}>')
        else:
            self.out.append(f"<{t}>")
        self.stack.append(t)

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in self.ALLOWED_TAGS and self.stack and self.stack[-1] == t:
            self.stack.pop()
            self.out.append(f"</{t}>")

    def handle_data(self, data):
        self.out.append(html.escape(data, quote=False))


def fmt(text: str, counts: dict) -> str:
    return text.format(**counts)


def compute_counts(data: dict) -> dict:
    endings = data["endings"]
    choices = data["choices"]
    chars = data["characters"]
    platforms = data["platforms"]
    fixes = data["fixes"]
    return {
        "endings_count": len(endings),
        "true_count": sum(1 for e in endings if e["category"] == "true"),
        "branch_count": sum(1 for e in endings if e["category"] == "branch"),
        "bad_count": sum(1 for e in endings if e["category"] == "bad"),
        "credits_count": sum(1 for e in endings if e["credits"]),
        "cg_endings_count": sum(1 for e in endings if e["has_cg"]),
        "common_endings_count": sum(1 for e in endings if e["route"] == "common"),
        "nuri_endings_count": sum(1 for e in endings if e["route"] == "nuri"),
        "karina_endings_count": sum(1 for e in endings if e["route"] == "karina"),
        "choice_count": len(choices),
        "timed_count": sum(1 for c in choices if c["timer_sec"] is not None),
        "half_timer_count": sum(1 for c in choices if c["timer_sec"] == 3.5),
        "autosave_count": sum(1 for c in choices if c["autosave"]),
        "char_count": len(chars),
        "romance_count": sum(1 for c in chars if c["role_key"] == "romance"),
        "platform_count": len(platforms),
        "fix_count": len(fixes),
        "version": data["version"],
    }


def detect_newline(path: Path) -> str:
    if not path.exists():
        return "\n"
    raw = path.read_bytes()
    return "\r\n" if b"\r\n" in raw else "\n"


def write_preserving_eol(path: Path, text_lf: str, newline: str):
    clean = "\n".join(line.rstrip() for line in text_lf.replace("\r\n", "\n").splitlines())
    if text_lf.endswith("\n"):
        clean += "\n"
    out = clean.replace("\n", newline)
    path.write_bytes(out.encode("utf-8"))


def render_header(pages_cfg: dict, current_url: str) -> str:
    nav_links = []
    for p in pages_cfg["pages"]:
        if not p.get("nav"):
            continue
        cur = ' aria-current="page"' if p["url"] == current_url else ""
        nav_links.append(f'<a href="{esc(p["url"])}"{cur}>{esc(p["nav_label"])}</a>')
    icon = render_img("/assets/hostage-heart/icons/hh-logo-icon.webp", "", cls="brand-icon", fixed_size=(34, 34))
    return (
        '<header class="site-header">\n'
        '  <div class="header-inner">\n'
        f'    <a class="brand-link" href="{esc(pages_cfg["hub_url"])}">{icon}<span>Hostage Heart</span><span class="brand-tag">v2.3 Guide</span></a>\n'
        '    <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="hub-nav">Menu</button>\n'
        '    <nav class="site-nav" id="hub-nav" aria-label="Hostage Heart section navigation">\n'
        '      ' + "\n      ".join(nav_links) + '\n'
        '    </nav>\n'
        '  </div>\n'
        '</header>'
    )


def render_footer(pages_cfg: dict, counts: dict) -> str:
    f = pages_cfg["footer"]
    guide_links = []
    for p in pages_cfg["pages"]:
        if p.get("footer"):
            guide_links.append(f'<li><a href="{esc(p["url"])}">{esc(p["nav_label"])}</a></li>')
    official_links = [
        f'<li><a href="{esc(o["url"])}" target="_blank" rel="noopener noreferrer">{esc(o["label"])}</a></li>'
        for o in f["official"]
    ]
    info_links = [
        f'<li><a href="{esc(i["url"])}">{esc(i["label"])}</a></li>'
        for i in f["info"]
    ]
    tagline = fmt(f["tagline"], counts)
    return (
        '<footer class="site-footer">\n'
        '  <div class="footer-inner">\n'
        '    <div class="footer-col">\n'
        '      <h2>Hostage Heart Hub</h2>\n'
        f'      <p>{esc(tagline)}</p>\n'
        f'      <p>{esc(f["disclaimer"])}</p>\n'
        '    </div>\n'
        '    <div class="footer-col">\n'
        '      <h2>Guides</h2>\n'
        '      <ul>\n        ' + "\n        ".join(guide_links) + '\n      </ul>\n'
        '    </div>\n'
        '    <div class="footer-col">\n'
        '      <h2>Official Links</h2>\n'
        '      <ul>\n        ' + "\n        ".join(official_links) + '\n      </ul>\n'
        '    </div>\n'
        '    <div class="footer-col">\n'
        '      <h2>Site Info</h2>\n'
        '      <ul>\n        ' + "\n        ".join(info_links) + '\n      </ul>\n'
        '    </div>\n'
        '  </div>\n'
        '  <div class="footer-bottom">\n'
        f'    <span>Game build covered: {esc(f["version"])}</span>\n'
        '    <span>LoveMoney Game · Hostage Heart Section</span>\n'
        '  </div>\n'
        '</footer>'
    )


def render_breadcrumb(pages_cfg: dict, page_title: str, page_url: str):
    items = [
        ("Hostage Heart", pages_cfg["hub_url"]),
        (page_title, page_url),
    ]
    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": idx + 1,
                "name": name,
                "item": pages_cfg["site_url"] + url,
            }
            for idx, (name, url) in enumerate(items)
        ],
    }
    html_bc = (
        '<nav aria-label="Breadcrumb">\n'
        '  <ol class="breadcrumb">\n'
        f'    <li><a href="{esc(pages_cfg["hub_url"])}">Hostage Heart</a></li>\n'
        '    <li class="breadcrumb-sep" aria-hidden="true">&rsaquo;</li>\n'
        f'    <li aria-current="page">{esc(page_title)}</li>\n'
        '  </ol>\n'
        '</nav>'
    )
    return html_bc, ld


def render_related(pages_cfg: dict, slugs: list, counts: dict) -> str:
    by_slug = {p["slug"]: p for p in pages_cfg["pages"]}
    cards = []
    for sl in slugs:
        p = by_slug.get(sl)
        if not p:
            continue
        title = fmt(p.get("card_title") or p["title"], counts)
        desc = fmt(p.get("card_desc", ""), counts)
        thumb = render_img(p["thumb"], "", lazy=True, fixed_size=(52, 52))
        cards.append(
            f'<a class="related-card" href="{esc(p["url"])}">'
            f'{thumb}<div><strong>{esc(title)}</strong><span>{esc(desc)}</span></div></a>'
        )
    # Also include hub card if not already present and fewer than 4
    if len(cards) < 4:
        hub = by_slug[""]
        thumb = render_img("/assets/hostage-heart/icons/hh-logo-icon.webp", "", lazy=True, fixed_size=(52, 52))
        cards.append(
            f'<a class="related-card" href="{esc(hub["url"])}">'
            f'{thumb}<div><strong>Hostage Heart Guide Hub</strong><span>Return to overview, task deck, and quick FAQ.</span></div></a>'
        )
    return (
        '<section class="related-section" aria-labelledby="related-heading">\n'
        '  <h2 id="related-heading">Next Guides in Hostage Heart</h2>\n'
        '  <div class="related-grid">\n    ' + "\n    ".join(cards) + '\n  </div>\n'
        '</section>'
    )


def render_faq_section(faqs: list, heading: str = "Frequently Asked Questions"):
    items_html = []
    entities = []
    for fq in faqs:
        items_html.append(
            '<div class="faq-item">\n'
            f'  <h3>{esc(fq["q"])}</h3>\n'
            f'  <p>{esc(fq["a"])}</p>\n'
            '</div>'
        )
        entities.append({
            "@type": "Question",
            "name": fq["q"],
            "acceptedAnswer": {"@type": "Answer", "text": fq["a"]},
        })
    sec_html = (
        '<section class="content-section" id="faq" aria-labelledby="faq-heading">\n'
        f'  <h2 id="faq-heading">{esc(heading)}</h2>\n'
        '  <div class="faq-list">\n    ' + "\n    ".join(items_html) + '\n  </div>\n'
        '</section>'
    )
    ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": entities,
    }
    return sec_html, ld


def render_shell(
    *,
    pages_cfg: dict,
    counts: dict,
    title: str,
    description: str,
    canonical_path: str,
    og_image: str,
    data_format: str,
    theme_v: str,
    js_v: str,
    body_html: str,
    extra_css: list = None,
    schemas: list = None,
    include_ads_analytics: bool = True,
) -> str:
    canonical_url = pages_cfg["site_url"] + canonical_path
    og_abs = pages_cfg["site_url"] + og_image
    css_links = [f'<link rel="stylesheet" href="/assets/hostage-heart/theme.css?v={theme_v}">']
    for href in (extra_css or []):
        css_links.append(f'<link rel="stylesheet" href="{esc(href)}">')

    head_scripts = []
    if include_ads_analytics:
        head_scripts.append(f'<script async src="{ADSENSE_SRC}" crossorigin="anonymous"></script>')
        head_scripts.append(f'<script async src="{GA4_SRC}"></script>')
        head_scripts.append(f'<script>\n    {GA4_INLINE}\n  </script>')

    ld_blocks = [json_ld_script(s) for s in (schemas or [])]

    lines = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f'  <title>{esc(title)}</title>',
        f'  <meta name="description" content="{esc(description)}">',
        f'  <link rel="canonical" href="{esc(canonical_url)}">',
        '  <link rel="icon" href="/favicon.ico" sizes="any">',
        '  <link rel="apple-touch-icon" href="/apple-touch-icon.png">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:title" content="{esc(title)}">',
        f'  <meta property="og:description" content="{esc(description)}">',
        f'  <meta property="og:url" content="{esc(canonical_url)}">',
        f'  <meta property="og:image" content="{esc(og_abs)}">',
        '  <meta name="twitter:card" content="summary_large_image">',
        *["  " + c for c in css_links],
        *["  " + s for s in head_scripts],
        *["  " + b for b in ld_blocks],
        "</head>",
        f'<body data-game="hostage-heart" data-format="{esc(data_format)}">',
        '  <a class="skip-link" href="#main-content">Skip to main content</a>',
        render_header(pages_cfg, canonical_path),
        body_html,
        render_footer(pages_cfg, counts),
        f'  <script src="/assets/hostage-heart/hh-hub.js?v={js_v}" defer></script>',
        "</body>",
        "</html>",
    ]
    return "\n".join(line.rstrip() for line in lines) + "\n"


def build_hub(pages_cfg, data, counts, theme_v, hub_v, js_v, updated):
    cards = sorted([p for p in pages_cfg["pages"] if p.get("card", 0) > 0], key=lambda x: x["card"])
    task_cards_html = []
    for p in cards:
        icon = render_img(p["thumb"], "", cls="hub-task-icon", fixed_size=(56, 56))
        ctitle = fmt(p["card_title"], counts)
        cdesc = fmt(p["card_desc"], counts)
        task_cards_html.append(
            f'<a class="hub-task-card" href="{esc(p["url"])}">'
            f'{icon}<div class="hub-task-body"><strong>{esc(ctitle)}</strong><span>{esc(cdesc)}</span></div></a>'
        )

    hero_img = render_img(
        "/assets/hostage-heart/promo/hh-hero.webp",
        "Hostage Heart cover showing Detective Karina Volkova and Nuri outside EverTrust Bank",
    )
    nuri_av = render_img("/assets/hostage-heart/icons/char-nuri.webp", "", cls="pill-avatar", fixed_size=(26, 26))
    karina_av = render_img("/assets/hostage-heart/icons/char-karina.webp", "", cls="pill-avatar", fixed_size=(26, 26))

    updates_html = []
    for u in pages_cfg["latest_updates"]:
        utitle = fmt(u["title"], counts)
        unote = fmt(u["note"], counts)
        updates_html.append(
            f'<li><span class="update-date">{esc(u["date"])}</span>'
            f'<a href="{esc(u["url"])}">{esc(utitle)}</a>'
            f'<p>{esc(unote)}</p></li>'
        )

    dynamic_faqs = copy.deepcopy(data["faqs"])
    dynamic_faqs[0]["a"] = (
        f'Hostage Heart v{data["version"]} contains {counts["endings_count"]} scripted ending labels in total: '
        f'{counts["true_count"]} main True Endings (Nuri Romantic, Nuri Normal, Karina Romantic, Karina Normal), '
        f'{counts["branch_count"]} non-romance Credits endings (Nuri Arrested and Lawful Path), and '
        f'{counts["bad_count"]} early bad endings.'
    )
    faq_html, faq_ld = render_faq_section(dynamic_faqs)

    # Preview table of 4 main true endings
    true_rows = []
    for e in data["endings"]:
        if e["category"] != "true":
            continue
        true_rows.append(
            f'<tr><td><strong>{esc(e["name"])}</strong></td>'
            f'<td><span class="badge badge-{esc(e["route"])}">{esc(e["route_label"])}</span></td>'
            f'<td><code>{esc(e["affection_req"])}</code></td>'
            f'<td>{"Yes (" + esc(e["cg_label"]) + ")" if e["has_cg"] else "No CG"}</td></tr>'
        )

    body = f"""<main id="main-content">
<section class="hub-band" aria-labelledby="hub-h1">
  <div class="hub-band-inner">
    <div class="hub-copy">
      <span class="hub-kicker">EverTrust Bank Crisis Dossier · Build v{esc(data["version"])}</span>
      <h1 id="hub-h1">Hostage Heart Guide &amp; Wiki</h1>
      <p class="hub-status-line">HTML5, Windows, macOS &amp; Android · Free on itch.io · Build v{esc(data["version"])} · Updated {esc(updated)}</p>
      <p class="hub-lead">Complete v{esc(data["version"])} route guide covering all {counts["endings_count"]} scripted endings, {counts["choice_count"]} timed and untimed choices, {counts["char_count"]} character profiles with voice cast, and browser fixes.</p>
      <div class="hub-route-pills">
        <a class="pill-nuri" href="/hostage-heart/nuri-route/">{nuri_av}<span>Nuri Route (3/3)</span></a>
        <a class="pill-karina" href="/hostage-heart/karina-route/">{karina_av}<span>Karina Route (2/3)</span></a>
        <a class="pill-ghost" href="{esc(data["official_url"])}" target="_blank" rel="noopener noreferrer">Play on itch.io</a>
      </div>
    </div>
    <div class="hub-visual-card">
      {hero_img}
      <div class="hub-metrics-strip">
        <div class="hub-metric"><strong>{counts["endings_count"]}</strong><span>Scripted Endings</span></div>
        <div class="hub-metric"><strong>{counts["choice_count"]}</strong><span>Story Choices</span></div>
        <div class="hub-metric"><strong>{counts["timed_count"]}</strong><span>7s / 3.5s Timers</span></div>
      </div>
    </div>
  </div>
</section>

<div class="hub-deck-wrap">
  <div class="hub-task-grid" data-hub-entries="true" role="region" aria-label="Core Hostage Heart guides">
    {chr(10).join("    " + c for c in task_cards_html)}
  </div>
</div>

<div class="page-main">
  <section class="content-section" aria-labelledby="preview-heading">
    <h2 id="preview-heading">Route Thresholds &amp; True Endings Snapshot (v{esc(data["version"])})</h2>
    <div class="preview-split">
      <div class="preview-panel">
        <h3>All {counts["true_count"]} Main True Endings at a Glance</h3>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Ending</th><th>Route</th><th>Affection Rule</th><th>CG Unlock</th></tr>
            </thead>
            <tbody>
              {chr(10).join("              " + r for r in true_rows)}
            </tbody>
          </table>
        </div>
        <div class="quick-links-row" style="margin-top:14px;">
          <a class="btn-primary" href="/hostage-heart/all-endings/?category=true#endings-table">Filter all {counts["true_count"]} True Endings</a>
          <a class="btn-secondary" href="/hostage-heart/timed-choices/?timer=timed#choices-table">Filter all {counts["timed_count"]} Timed Choices</a>
        </div>
      </div>
      <div class="preview-panel">
        <h3>Critical Script Rules</h3>
        <div class="threshold-list">
          <div class="threshold-row">
            <strong>Nuri requires exact 3/3 (nuri_affection &gt; 2)</strong>
            <p>Hit Choice 3, Choice 7, and Nuri Choice 1, and never expose her purple hair at Choice 4 (-1 penalty).</p>
          </div>
          <div class="threshold-row">
            <strong>Karina requires 2/3 (karina_affection &gt;= 2)</strong>
            <p>Tell police about Nuri (not the layout) to skip the short Lawful Path breach and reach her 3.5s Maya prompt.</p>
          </div>
          <div class="threshold-row">
            <strong>Stuck on Browser History?</strong>
            <p>Press <code>Esc</code> or Right-Click to close History. Never click Main Menu before saving. <a href="/hostage-heart/download-and-fixes/">See all {counts["fix_count"]} fixes</a>.</p>
          </div>
        </div>
      </div>
    </div>
  </section>

  <section class="content-section" aria-labelledby="updates-heading">
    <h2 id="updates-heading">Latest Section Updates</h2>
    <ul class="update-list">
      {chr(10).join("      " + u for u in updates_html)}
    </ul>
  </section>

  <section class="content-section prose-limit" aria-labelledby="about-game-heading">
    <h2 id="about-game-heading">About Hostage Heart</h2>
    <p>Hostage Heart is a free Ren'Py suspense and romance visual novel developed by Tenshi Studios (tenshideve, Milieth, and Archayz), winner of 1st place overall in the Cute Girls Doing Cool Things Game Jam. Playing as EverTrust Bank loan officer Milosh on his fifth work anniversary, you have one hour to navigate armed robbers led by Nuri while texting your ex-girlfriend Detective Karina Volkova outside.</p>
    <p>Build v{esc(data["version"])} (December 14, 2026 Voice Acting update; itch.io listing updated December 17) adds full English voice acting on top of earlier features including Indonesian localization (November 2, 2026) and lethal-choice quick retry recovery (v2.1). Play or download free on the <a href="{esc(data["official_url"])}" target="_blank" rel="noopener noreferrer">official itch.io page</a> or watch the <a href="{esc(data["trailer_url"])}" target="_blank" rel="noopener noreferrer">official trailer on YouTube</a>.</p>
  </section>

  {faq_html}
</div>
</main>"""

    title = f'Hostage Heart Guide & Wiki (v{data["version"]}) | Endings & Choices'
    desc = (
        f'Hostage Heart v{data["version"]} guide: all {counts["endings_count"]} endings, {counts["choice_count"]} choices, '
        f'Nuri 3/3 and Karina 2/3 routes, {counts["char_count"]} characters, and browser fixes.'
    )
    return (
        "hostage-heart/index.html",
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title=title,
            description=desc,
            canonical_path="/hostage-heart/",
            og_image="/assets/hostage-heart/promo/hh-hero.webp",
            data_format="hub",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            extra_css=[f"/assets/hostage-heart/hub.css?v={hub_v}"],
            schemas=[faq_ld],
            include_ads_analytics=True,
        ),
    )


def build_all_endings(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "all-endings")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "All Endings", page_meta["url"])

    rows = []
    for idx, e in enumerate(data["endings"], 1):
        thumb = render_img(e["image"], "", cls="cell-thumb", lazy=(idx > 4), fixed_size=(84, 48))
        cat_cls = "badge-true" if e["category"] == "true" else ("badge-branch" if e["category"] == "branch" else "badge-bad")
        route_cls = "badge-nuri" if e["route"] == "nuri" else ("badge-karina" if e["route"] == "karina" else "badge-safe")
        credits_txt = "Yes (Credits)" if e["credits"] else ("No (Quick Retry)" if e["quick_retry"] else "No (Main Menu)")
        rows.append(
            f'<tr id="ending-{esc(e["id"])}" data-item="1" data-order="{idx}" data-slug="{esc(e["id"])}" '
            f'data-name="{esc(e["name"])}" data-route="{esc(e["route"])}" data-category="{esc(e["category"])}">'
            f'<td><div class="cell-entity">{thumb}<div><strong>{esc(e["name"])}</strong><br>'
            f'<span class="code-chip">{esc(e["code"])}</span></div></div></td>'
            f'<td><span class="badge {cat_cls}">{esc(e["category_label"])}</span><br>'
            f'<span class="badge {route_cls}" style="margin-top:4px;">{esc(e["route_label"])}</span></td>'
            f'<td><code>{esc(e["affection_req"])}</code></td>'
            f'<td>{esc(e["key_choices"])}</td>'
            f'<td>{esc(credits_txt)}<br><small>{esc(e["cg_label"])}</small></td>'
            f'</tr>'
        )

    faqs = [
        {
            "q": f'Why does Hostage Heart list {counts["true_count"]} true endings when there are {counts["endings_count"]} ending labels?',
            "a": f'The store description highlights the {counts["true_count"]} main route endings (Nuri Romantic, Nuri Normal, Karina Romantic, Karina Normal). Build v{data["version"]} also includes {counts["branch_count"]} non-romance Credits endings (Nuri Arrested and Lawful Path) plus {counts["bad_count"]} early bad endings.'
        },
        {
            "q": "Which ending skips the Back to previous choice retry button?",
            "a": "Nuri Confrontation Fail (ending.nuri_confrontation_fail) returns straight to the main menu without offering Back to previous choice. Save manually before choosing Try to stop this on Nuri's route."
        },
        {
            "q": "Can I unlock both Nuri and Karina romantic endings from one Choice 8 save?",
            "a": "Yes. Pick You sound familiar (C3), Tell Karina someone is injured (C4), Heart react (C5), and Tease her (C7), then save at Common Choice 8 with Nuri at 2/3 and Karina at 2/3."
        }
    ]
    faq_html, faq_ld = render_faq_section(faqs, "Endings FAQ")

    nuri_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "nuri")
    karina_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "karina")
    step1_sub = counts["common_endings_count"]
    step2_sub = step1_sub + counts["nuri_endings_count"]
    step3_sub = step2_sub + counts["karina_endings_count"]

    body = f"""<main id="main-content" class="page-main">
  {bc_html}
  <div class="page-head">
    <h1>Hostage Heart All {counts["endings_count"]} Endings Guide (v{esc(data["version"])})</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)} · Patch v{esc(data["version"])}</p>
  </div>

  <div class="answer-box">
    <span class="answer-kicker">Direct Answer · 100% Ending Checklist</span>
    <p>Hostage Heart v{esc(data["version"])} has <strong>{counts["endings_count"]} total scripted endings</strong>: {counts["true_count"]} main True Endings ({counts["cg_endings_count"]} with unlockable romance CGs), {counts["branch_count"]} non-romance Credits branches (<em>Nuri Arrested</em> and <em>Lawful Path</em>), and {counts["bad_count"]} early bad endings. To reach every ending in minimal time, earn <strong>2 Nuri points and 2 Karina points</strong> in the Common Route and save at <strong>Common Choice 8</strong>.</p>
  </div>

  <div class="filter-bar" data-filter-table="endings-table">
    <div class="filter-field">
      <label for="end-search">Search endings or choices</label>
      <input id="end-search" type="search" placeholder="e.g. romantic, lawful, Maya, CG..." data-filter-search>
    </div>
    <div class="filter-field">
      <label for="end-route">Route</label>
      <select id="end-route" data-filter-key="route">
        <option value="all">All routes ({counts["endings_count"]})</option>
        <option value="nuri">Nuri Route ({counts["nuri_endings_count"]})</option>
        <option value="karina">Karina Route ({counts["karina_endings_count"]})</option>
        <option value="common">Common Route (1)</option>
      </select>
    </div>
    <div class="filter-field">
      <label for="end-cat">Ending type</label>
      <select id="end-cat" data-filter-key="category">
        <option value="all">All types ({counts["endings_count"]})</option>
        <option value="true">True Endings ({counts["true_count"]})</option>
        <option value="branch">Credits Branches ({counts["branch_count"]})</option>
        <option value="bad">Early Bad Ends ({counts["bad_count"]})</option>
      </select>
    </div>
    <div class="filter-field">
      <label for="end-sort">Sort</label>
      <select id="end-sort" data-filter-sort>
        <option value="order">Default Order</option>
        <option value="name-asc">Name (A–Z)</option>
        <option value="name-desc">Name (Z–A)</option>
      </select>
    </div>
    <div class="filter-actions">
      <button class="btn-reset" type="button" data-filter-reset>Reset</button>
    </div>
  </div>

  <p class="table-status" data-filter-count="endings-table" data-unit="endings" aria-live="polite">Showing {counts["endings_count"]} of {counts["endings_count"]} endings</p>

  <div class="table-wrap">
    <table class="data-table" id="endings-table">
      <thead>
        <tr>
          <th>Ending &amp; Script Label</th>
          <th>Type &amp; Route</th>
          <th>Affection Rule</th>
          <th>Exact Trigger Path</th>
          <th>Credits &amp; CG</th>
        </tr>
      </thead>
      <tbody>
        {chr(10).join("        " + r for r in rows)}
        <tr class="empty-row" hidden><td colspan="5">No endings match those filters. Click Reset to view all {counts["endings_count"]} endings.</td></tr>
      </tbody>
    </table>
  </div>

  <section class="content-section" id="ending-finder" aria-labelledby="finder-heading">
    <h2 id="finder-heading">Interactive Ending Path Finder</h2>
    <div class="finder-card">
      <div class="finder-grid">
        <div class="filter-field">
          <label for="ef-route">1. Route at Choice 8</label>
          <select id="ef-route">
            <option value="nuri">Nuri Route (Call out to Selvi)</option>
            <option value="karina">Karina Route (Signal Karina &amp; run)</option>
            <option value="common">Common Route (Failed C2 / C6)</option>
          </select>
        </div>
        <div class="filter-field">
          <label for="ef-branch">2. Final Branch Choice</label>
          <select id="ef-branch"></select>
        </div>
        <div class="filter-field">
          <label for="ef-affection">3. Route Affection Score</label>
          <select id="ef-affection">
            <option value="3">3 points (Maximum)</option>
            <option value="2">2 points</option>
            <option value="1">1 point</option>
            <option value="0">0 or negative</option>
          </select>
        </div>
      </div>
      <div class="finder-result" aria-live="polite">
        <h3 id="ef-result-title">Nuri Romantic Ending (ending.nuri_romantic)</h3>
        <p><span id="ef-result-badge" class="badge badge-true">True Ending · Unlocks CG</span></p>
        <p id="ef-result-desc"></p>
        <p id="ef-result-req"></p>
      </div>
    </div>
  </section>

  <section class="content-section prose-limit" aria-labelledby="master-save-heading">
    <h2 id="master-save-heading">Fastest 100% Completion Save Route (All {counts["endings_count"]} Endings)</h2>
    <ol class="step-list">
      <li><strong>Clear the Common bad end ({step1_sub}/{counts["endings_count"]}) &amp; build Slot 1 at Choice 8:</strong> At Common Choice 2, first pick <em>"Refuse to hand the phone over"</em> (or hide the phone in <em>"Back pocket"</em> at Choice 6) to trigger <strong>MC Got Shot</strong> (<code>ending.mc_got_shot</code>), then click <strong>Back to previous choice</strong> to retry immediately. Continue with <em>"Give her the phone"</em> (C2), <em>"You sound familiar."</em> (C3, Nuri +1), <em>"Tell Karina someone is injured."</em> (C4, Karina +1 and zero Nuri penalty), <em>"Heart react."</em> (C5, Karina +1), hide under paper or behind the trash can (C6), and <em>"Tease her"</em> (C7, Nuri +1). Save in Slot 1 at Choice 8 with Nuri 2/3 and Karina 2/3.</li>
      <li><strong>Clear all {counts["nuri_endings_count"]} Nuri outcomes ({step2_sub}/{counts["endings_count"]}):</strong> From Slot 1, pick <em>"Call out to Selvi"</em> (C8), say <em>"You don't look like a Maya."</em> (Nuri 3/3), save in Slot 2 at Nuri Choice 2, and branch through <em>Give Adrien's location</em> (<em>Stay still</em> / <em>Protect Adrien</em>) and <em>Try to stop this</em>; then reload Slot 1, skip <em>"You don't look like a Maya."</em> (stays 2/3), and repeat Nuri Choice 2 to cover every Nuri ending ({esc(nuri_names)}).</li>
      <li><strong>Clear all {counts["karina_endings_count"]} Karina outcomes ({step3_sub}/{counts["endings_count"]}):</strong> Reload Slot 1, pick <em>"Signal Karina and run"</em> (C8), save at Karina Choice 1, test <em>Give police the layout</em> (Lawful Path), then reload and pick <em>Tell the police about Nuri</em> -&gt; <em>"Maya mattered to you."</em> (Karina Romantic at 2/3) and any other reply (Negotiation Fail). Finally, start a quick skip run omitting C4/C5 Karina +1 picks, choose <em>"Signal Karina and run"</em> (C8) -&gt; <em>"Tell the police about Nuri"</em> (Karina C1) -&gt; <em>"Insist the hostages come out first"</em> (Negotiate C1, stays 0/3) -&gt; <em>"Maya mattered to you."</em> for Karina Normal ({esc(karina_names)}).</li>
    </ol>
  </section>

  <section class="content-section" aria-labelledby="cg-preview-heading">
    <h2 id="cg-preview-heading">Romantic Ending CG Previews</h2>
    <div class="card-grid-2">
      <figure class="scene-figure">
        {render_img("/assets/hostage-heart/scenes/cg-nuri-ending.webp", "Nuri smiling outdoors in the Hostage Heart Nuri Romantic Ending CG", lazy=True)}
        <figcaption>Nuri Romantic Ending (<code>cg nuri_ending</code>) requires <code>nuri_affection &gt; 2</code> (3/3).</figcaption>
      </figure>
      <figure class="scene-figure">
        {render_img("/assets/hostage-heart/scenes/cg-karina-ending.webp", "Detective Karina Volkova smiling in the Hostage Heart Karina Romantic Ending CG", lazy=True)}
        <figcaption>Karina Romantic Ending (<code>cg karina_good_end_a</code>) requires <code>karina_affection &gt;= 2</code>.</figcaption>
      </figure>
    </div>
  </section>

  {faq_html}
  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    title = f'Hostage Heart All {counts["endings_count"]} Endings Guide (v{data["version"]})'
    desc = (
        f'Unlock all {counts["endings_count"]} Hostage Heart endings: {counts["true_count"]} True Endings, Nuri 3/3 and Karina 2/3 rules, '
        f'Lawful Path, bad ends, CG unlocks, and interactive path finder.'
    )
    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title=title,
            description=desc,
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/scenes/cg-nuri-ending.webp",
            data_format="database",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld, faq_ld],
            include_ads_analytics=True,
        ),
    )


def build_nuri_route(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "nuri-route")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "Nuri Route", page_meta["url"])

    nuri_endings = [e for e in data["endings"] if e["route"] == "nuri"]
    end_rows = []
    for e in nuri_endings:
        end_rows.append(
            f'<tr><td><strong>{esc(e["name"])}</strong><br><span class="code-chip">{esc(e["code"])}</span></td>'
            f'<td><code>{esc(e["affection_req"])}</code></td>'
            f'<td>{esc(e["key_choices"])}</td>'
            f'<td>{esc(e["outcome"])}</td></tr>'
        )

    nuri_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "nuri")
    karina_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "karina")
    step1_sub = counts["common_endings_count"]
    step2_sub = step1_sub + counts["nuri_endings_count"]
    step3_sub = step2_sub + counts["karina_endings_count"]

    body = f"""<main id="main-content" class="page-main">
  {bc_html}
  <div class="page-head">
    <h1>Hostage Heart Nuri Route &amp; 3/3 Affection Guide</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)} · Patch v{esc(data["version"])}</p>
  </div>

  <div class="answer-box">
    <span class="answer-kicker">Direct Answer · Nuri Romantic Ending</span>
    <p>Unlock <strong>Nuri Romantic Ending</strong> by hitting <strong>3/3 Nuri affection</strong> (<code>nuri_affection &gt; 2</code>): pick <strong>"You sound familiar."</strong> (C3), avoid exposing her purple hair (C4), pick <strong>"Tease her"</strong> (C7), choose <strong>"Call out to Selvi"</strong> (C8), say <strong>"You don't look like a Maya."</strong>, give Adrien's real location, and click <strong>"Stay still."</strong> in 3.5s.</p>
  </div>

  <figure class="scene-figure">
    {render_img("/assets/hostage-heart/scenes/cg-nuri-ending.webp", "Nuri outdoors after leaving EverTrust Bank in the Nuri Romantic Ending CG")}
    <figcaption>Nuri Romantic Ending CG unlocks only at 3/3 Nuri affection with zero penalty.</figcaption>
  </figure>

  <section class="content-section prose-limit" id="nuri-steps">
    <h2>Exact Step-by-Step Nuri Route Choices</h2>
    <nav class="toc-bar" aria-label="On this page">
      <a href="#nuri-steps">Exact Choice Order</a>
      <a href="#nuri-penalty">Choice 4 Trap (-1)</a>
      <a href="#nuri-35s">3.5s Climax Check</a>
      <a href="#nuri-outcomes">All {len(nuri_endings)} Nuri Endings</a>
    </nav>
    <ol class="step-list">
      <li><strong>Common Choice 2 (7s timer):</strong> Pick <strong>"Give her the phone"</strong> to avoid getting shot immediately.</li>
      <li><strong>Common Choice 3 (7s timer — Nuri +1):</strong> Pick <strong>"You sound familiar."</strong> immediately. Missing this or letting the 7-second bar expire permanently caps you at 2/3.</li>
      <li><strong>Common Choice 4 (7s timer — Avoid -1):</strong> Pick <strong>"Tell Karina someone is injured."</strong> (or let the timer run out). Never pick <em>"Tell Karina the leader is the one with the purple hair."</em> because it subtracts <code>nuri_affection -= 1</code>.</li>
      <li><strong>Common Choice 5 (7s timer):</strong> Either <em>"Heart react."</em> or <em>"Send a thumbs up."</em> is safe for Nuri. Picking <em>"Heart react."</em> lets you reuse your Choice 8 save for <a href="/hostage-heart/karina-route/">Karina's Romantic Ending</a>.</li>
      <li><strong>Common Choice 6 (7s timer):</strong> Hide your second phone <strong>"Under stack of paper"</strong> or <strong>"Behind trash can"</strong>. Pockets and sleeves are instant death.</li>
      <li><strong>Common Choice 7 (7s timer — Nuri +1):</strong> Pick <strong>"Tease her"</strong> before the 7-second timer runs out (brings Nuri to 2/3).</li>
      <li><strong>Common Choice 8 (Untimed — Route Lock):</strong> Save in Slot 1, then choose <strong>"Call out to Selvi"</strong> to enter Nuri's route.</li>
      <li><strong>Nuri Choice 1 (Untimed — Nuri +1):</strong> Pick <strong>"\"You don't look like a Maya.\""</strong> to hit 3/3 (<code>nuri_affection &gt; 2</code>).</li>
      <li><strong>Nuri Choice 2 (Untimed — Save Slot 2):</strong> Choose <strong>"Give Nuri Adrien's real location"</strong> for Romantic/Normal/Death, or <strong>"Try to stop this"</strong> for Nuri Arrested (if 3/3) / Confrontation Fail (if 2 or lower).</li>
      <li><strong>Confront Adrien Choice 1 (3.5s timer):</strong> Click <strong>"Stay still."</strong> immediately to trigger Nuri Romantic (3/3) or Nuri Normal (&le;2).</li>
    </ol>
  </section>

  <section class="content-section" id="nuri-penalty">
    <h2>Why Most Players Miss Nuri Romantic Ending</h2>
    <div class="card-grid-2">
      <div class="info-card">
        <h3>Zero Margin for Error (&gt; 2 Means 3/3)</h3>
        <p>Unlike Karina's route (which only needs 2 out of 3 points), the script checks <code>if nuri_affection &gt; 2</code>. There are only 3 positive prompts in the entire game, so skipping a single one drops you to <em>Nuri Normal Ending</em>.</p>
      </div>
      <div class="info-card">
        <h3>Hidden Choice 4 Penalty (-1)</h3>
        <p>Telling Karina <em>"the leader is the one with the purple hair"</em> deducts 1 point from Nuri without showing a warning. Always report the injured hostage instead.</p>
      </div>
    </div>
    <figure class="scene-figure">
      {render_img("/assets/hostage-heart/scenes/bank-standoff.webp", "Nuri and Selvi holding the EverTrust Bank lobby while demanding Adrien Crowe", lazy=True)}
      <figcaption>Nuri (Ayu Nuri Lestari) and Selvi inside EverTrust Bank during the Common Route standoff.</figcaption>
    </figure>
  </section>

  <section class="content-section prose-limit" id="nuri-35s">
    <h2>Surviving the 3.5-Second Adrien Standoff &amp; Arrested Branch</h2>
    <p>When you give Nuri Adrien's real location, the climax prompt cuts the standard 7-second bar in half to <strong>3.5 seconds</strong>. Selecting <strong>"Protect Adrien."</strong> or letting the timer expire triggers <code>ending.nuri_death</code>, though the game automatically creates a <code>prev_menu_choice</code> save so you can click <strong>Back to previous choice</strong> and pick <strong>"Stay still."</strong>.</p>
    <p>By contrast, choosing <strong>"Try to stop this"</strong> at Nuri Choice 2 checks your affection immediately without a retry prompt: at 3/3 you survive into <strong>Nuri Arrested</strong> (with a newspaper epilogue revealing her full name, <strong>Ayu Nuri Lestari, 22</strong>), while 2 or lower sends you straight to the Main Menu via <code>ending.nuri_confrontation_fail</code>. For all timer timings across the game, see the <a href="/hostage-heart/timed-choices/">full {counts["choice_count"]}-choice table</a>.</p>
  </section>

  <section class="content-section" id="nuri-outcomes">
    <h2>All {len(nuri_endings)} Nuri Route Endings Compared</h2>
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr><th>Ending</th><th>Affection Required</th><th>Choices Needed</th><th>Outcome</th></tr>
        </thead>
        <tbody>
          {chr(10).join("          " + r for r in end_rows)}
        </tbody>
      </table>
    </div>
  </section>

  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    title = "Hostage Heart Nuri Route & 3/3 Affection Guide (v2.3)"
    desc = (
        f'Exact Hostage Heart Nuri route guide: hit 3/3 Nuri affection, avoid Choice 4 (-1), '
        f'beat the 3.5s Adrien timer, and unlock all {counts["nuri_endings_count"]} Nuri endings.'
    )
    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title=title,
            description=desc,
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/scenes/cg-nuri-ending.webp",
            data_format="location",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld],
            include_ads_analytics=True,
        ),
    )


def build_karina_route(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "karina-route")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "Karina Route", page_meta["url"])

    karina_endings = [e for e in data["endings"] if e["route"] == "karina"]
    end_rows = []
    for e in karina_endings:
        end_rows.append(
            f'<tr><td><strong>{esc(e["name"])}</strong><br><span class="code-chip">{esc(e["code"])}</span></td>'
            f'<td><code>{esc(e["affection_req"])}</code></td>'
            f'<td>{esc(e["key_choices"])}</td>'
            f'<td>{esc(e["outcome"])}</td></tr>'
        )

    nuri_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "nuri")
    karina_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "karina")
    step1_sub = counts["common_endings_count"]
    step2_sub = step1_sub + counts["nuri_endings_count"]
    step3_sub = step2_sub + counts["karina_endings_count"]

    body = f"""<main id="main-content" class="page-main">
  {bc_html}
  <div class="page-head">
    <h1>Hostage Heart Karina Route &amp; Negotiation Guide</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)} · Patch v{esc(data["version"])}</p>
  </div>

  <div class="answer-box alert-navy">
    <span class="answer-kicker">Direct Answer · Karina Romantic Ending</span>
    <p>Unlock <strong>Karina Romantic Ending</strong> by picking <strong>"Signal Karina and run"</strong> (C8), choosing <strong>"Tell the police about Nuri"</strong> (not the layout), holding <strong>2/3 Karina affection</strong>, and clicking <strong>"Maya mattered to you."</strong> within the 3.5s timer.</p>
  </div>

  <figure class="scene-figure">
    {render_img("/assets/hostage-heart/scenes/timed-choice-maya.webp", "Hostage Heart 3.5-second timed negotiation screen showing Maya mattered to you as the top option")}
    <figcaption>Final Negotiation (3.5s timer): only "Maya mattered to you." stops the explosion.</figcaption>
  </figure>

  <section class="content-section prose-limit" id="karina-steps">
    <h2>Exact Step-by-Step Karina Route Choices</h2>
    <nav class="toc-bar" aria-label="On this page">
      <a href="#karina-steps">Exact Choice Order</a>
      <a href="#lawful-trap">Early Lawful Path Breach</a>
      <a href="#karina-maya">3.5s Maya Negotiation</a>
      <a href="#karina-outcomes">All {len(karina_endings)} Karina Endings</a>
    </nav>
    <ol class="step-list">
      <li><strong>Common Choice 2 (7s timer):</strong> Pick <strong>"Give her the phone"</strong> to survive.</li>
      <li><strong>Common Choice 4 (7s timer — Karina +1):</strong> Pick <strong>"Tell Karina someone is injured."</strong> for your first Karina point.</li>
      <li><strong>Common Choice 5 (7s timer — Karina +1):</strong> Pick <strong>"Heart react."</strong> on Karina's text for your second Karina point (already hits the <code>karina_affection &gt;= 2</code> threshold!).</li>
      <li><strong>Common Choice 6 (7s timer):</strong> Hide your phone <strong>"Under stack of paper"</strong> or <strong>"Behind trash can"</strong>.</li>
      <li><strong>Common Choice 8 (Untimed — Route Lock):</strong> Pick <strong>"Signal Karina and run"</strong> to escape outside to Detective Karina Volkova.</li>
      <li><strong>Karina Choice 1 (Untimed — Save Here):</strong> Pick <strong>"Tell the police about Nuri"</strong> to unlock the full Negotiation Path. (Choosing <em>"Give police the layout"</em> cuts straight to the short Lawful Path.)</li>
      <li><strong>Negotiate Choice 1 (7s timer — Karina +1 backup):</strong> Pick <strong>"Go in first"</strong> for a third Karina point if you missed Choice 4 or Choice 5.</li>
      <li><strong>Negotiate Choice 2 (3.5s timer — Survival Check):</strong> Immediately click <strong>"Maya mattered to you."</strong> to reach Karina Romantic (&ge;2) or Karina Normal (0–1).</li>
    </ol>
  </section>

  <section class="content-section" id="lawful-trap">
    <h2>Why Did My Game End Early Without Romance? (Lawful Path Explained)</h2>
    <div class="card-grid-2">
      <div class="info-card">
        <h3>"Give police the layout" Skips Romance</h3>
        <p>First-time players who escape to Karina and hand over the bank floor plan skip the Negotiation Path and reach credits early with hostages rescued and Nuri killed. That is <code>ending.lawful_path</code>, a short Credits branch rather than Karina's full Negotiation route.</p>
      </div>
      <div class="info-card">
        <h3>Wait vs. Trust Karina Have the Same Outcome</h3>
        <p>Inside Lawful Path, the follow-up choice between <em>"Tell Karina to wait"</em> and <em>"Trust Karina"</em> adjusts a brief dialogue exchange, then both jump directly to <code>ending.lawful_path</code>. Reload Karina Choice 1 and choose <strong>"Tell the police about Nuri"</strong> to see her full story.</p>
      </div>
    </div>
    <figure class="scene-figure">
      {render_img("/assets/hostage-heart/scenes/karina-outside.webp", "Detective Karina Volkova standing outside EverTrust Bank telling Milosh to stay close", lazy=True)}
      <figcaption>Detective Karina Volkova outside EverTrust Bank just before the Choice 1 police briefing split.</figcaption>
    </figure>
  </section>

  <section class="content-section prose-limit" id="karina-maya">
    <h2>Beating the 3.5-Second Maya Prompt</h2>
    <p>At the climax of the Negotiation Path, the choice bar halves to <strong>3.5 seconds</strong> and displays four lines. Three of them—<em>"This won't bring Maya back."</em>, <em>"There has to be another way."</em>, and <em>"Say nothing"</em> (plus timeout)—trigger <code>ending.negotiation_fail</code> where Nuri detonates the bomb. Only <strong>"Maya mattered to you."</strong> breaks through and preserves the bank.</p>
    <p>If the timer catches you off guard, click <strong>Back to previous choice</strong> to reload the automatic <code>prev_menu_choice</code> checkpoint right before the 4 options. See the <a href="/hostage-heart/all-endings/">All {counts["endings_count"]} Endings guide</a> to compare Karina Normal vs. Karina Romantic.</p>
    <figure class="scene-figure">
      {render_img("/assets/hostage-heart/scenes/cg-karina-ending.webp", "Karina smiling in the Karina Romantic Ending CG after the EverTrust crisis", lazy=True)}
      <figcaption>Karina Romantic Ending unlocks when you survive the Maya prompt with at least 2 Karina affection points.</figcaption>
    </figure>
  </section>

  <section class="content-section" id="karina-outcomes">
    <h2>All {len(karina_endings)} Karina Route Endings Compared</h2>
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr><th>Ending</th><th>Affection Required</th><th>Choices Needed</th><th>Outcome</th></tr>
        </thead>
        <tbody>
          {chr(10).join("          " + r for r in end_rows)}
        </tbody>
      </table>
    </div>
  </section>

  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    title = "Hostage Heart Karina Route & Negotiation Guide (v2.3)"
    desc = (
        f'Hostage Heart Karina route guide: skip the short Lawful Path breach, hit 2/3 Karina affection, '
        f'beat the 3.5s Maya prompt, and unlock all {counts["karina_endings_count"]} Karina endings.'
    )
    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title=title,
            description=desc,
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/scenes/timed-choice-maya.webp",
            data_format="location",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld],
            include_ads_analytics=True,
        ),
    )


def build_timed_choices(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "timed-choices")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "Choices & Timers", page_meta["url"])

    route_icons = {
        "common": "/assets/hostage-heart/icons/char-selvi.webp",
        "nuri": "/assets/hostage-heart/icons/char-nuri.webp",
        "karina": "/assets/hostage-heart/icons/char-karina.webp",
    }

    rows = []
    for c in data["choices"]:
        timer_mode = "timed" if c["timer_sec"] is not None else "untimed"
        timer_num = c["timer_sec"] if c["timer_sec"] is not None else 99
        timer_badge = (
            f'<span class="badge badge-timer">{c["timer_sec"]}s timer</span>'
            if c["timer_sec"] is not None
            else '<span class="badge badge-safe">Untimed</span>'
        )
        auto_badge = '<br><span class="badge badge-branch" style="margin-top:4px;">Auto-save</span>' if c["autosave"] else ""
        icon = render_img(route_icons[c["route"]], "", cls="cell-avatar", lazy=(c["order"] > 4), fixed_size=(48, 48))

        opt_items = []
        for o in c["options"]:
            rcls = "badge-fatal" if o["risk"] == "fatal" else (
                "badge-nuri" if o["risk"] == "nuri" else (
                    "badge-karina" if o["risk"] == "karina" else (
                        "badge-bad" if o["risk"] == "penalty" else "badge-safe"
                    )
                )
            )
            opt_items.append(f'<li><strong>{esc(o["text"])}</strong> <span class="badge {rcls}">{esc(o["effect"])}</span></li>')

        rows.append(
            f'<tr id="{esc(c["id"])}" data-item="1" data-order="{c["order"]}" data-slug="{esc(c["id"])}" '
            f'data-name="{esc(c["stage"])}" data-route="{esc(c["route"])}" data-timer="{timer_mode}" data-timer-num="{timer_num}">'
            f'<td><div class="cell-entity">{icon}<div><strong>#{c["order"]}. {esc(c["stage"])}</strong><br>'
            f'<span class="badge badge-{esc(c["route"]) if c["route"] != "common" else "safe"}">{esc(c["route_label"])}</span></div></div></td>'
            f'<td>{timer_badge}{auto_badge}<br><small>{esc(c["timeout_outcome"])}</small></td>'
            f'<td><ul class="choice-opts">{"".join(opt_items)}</ul></td>'
            f'</tr>'
        )

    nuri_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "nuri")
    karina_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "karina")
    step1_sub = counts["common_endings_count"]
    step2_sub = step1_sub + counts["nuri_endings_count"]
    step3_sub = step2_sub + counts["karina_endings_count"]

    body = f"""<main id="main-content" class="page-main">
  {bc_html}
  <div class="page-head">
    <h1>Hostage Heart Walkthrough: All {counts["choice_count"]} Choices &amp; Timers</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)} · Patch v{esc(data["version"])}</p>
  </div>

  <div class="answer-box alert-crimson">
    <span class="answer-kicker">Direct Answer · Timer &amp; Survival Rules</span>
    <p>Hostage Heart v{esc(data["version"])} features <strong>{counts["choice_count"]} core choices</strong> ({counts["timed_count"]} timed, {counts["choice_count"] - counts["timed_count"]} untimed) plus the Lawful Path dialogue check. Standard timed prompts give <strong>{data["defaults"]["choice_timeout_sec"]} seconds</strong>, while the {counts["half_timer_count"]} climax prompts give only <strong>{data["defaults"]["half_timeout_sec"]} seconds</strong>. Four lethal timers auto-save to <code>prev_menu_choice</code> so you can retry instantly.</p>
  </div>

  <div class="filter-bar" data-filter-table="choices-table">
    <div class="filter-field">
      <label for="ch-search">Search choice text or effect</label>
      <input id="ch-search" type="search" placeholder="e.g. phone, purple hair, Maya, Stay still..." data-filter-search>
    </div>
    <div class="filter-field">
      <label for="ch-route">Route</label>
      <select id="ch-route" data-filter-key="route">
        <option value="all">All routes ({counts["choice_count"]})</option>
        <option value="common">Common Route (8)</option>
        <option value="nuri">Nuri Route (3)</option>
        <option value="karina">Karina Route (3)</option>
      </select>
    </div>
    <div class="filter-field">
      <label for="ch-timer">Timer</label>
      <select id="ch-timer" data-filter-key="timer">
        <option value="all">All prompts ({counts["choice_count"]})</option>
        <option value="timed">Timed only ({counts["timed_count"]})</option>
        <option value="untimed">Untimed only ({counts["choice_count"] - counts["timed_count"]})</option>
      </select>
    </div>
    <div class="filter-field">
      <label for="ch-sort">Sort</label>
      <select id="ch-sort" data-filter-sort>
        <option value="order">Story Order (#1–#{counts["choice_count"]})</option>
        <option value="timer-asc">Shortest Timer First (3.5s)</option>
      </select>
    </div>
    <div class="filter-actions">
      <button class="btn-reset" type="button" data-filter-reset>Reset</button>
    </div>
  </div>

  <p class="table-status" data-filter-count="choices-table" data-unit="choices" aria-live="polite">Showing {counts["choice_count"]} of {counts["choice_count"]} choices</p>

  <div class="table-wrap">
    <table class="data-table" id="choices-table">
      <thead>
        <tr>
          <th># &amp; Scene</th>
          <th>Timer &amp; Timeout</th>
          <th>Exact Options &amp; Script Effects</th>
        </tr>
      </thead>
      <tbody>
        {chr(10).join("        " + r for r in rows)}
        <tr class="empty-row" hidden><td colspan="3">No choices match that filter. Click Reset to display all {counts["choice_count"]} choices.</td></tr>
      </tbody>
    </table>
  </div>

  <section class="content-section" aria-labelledby="visual-traps-heading">
    <h2 id="visual-traps-heading">Key Visual Checkpoints (Phone &amp; 3.5s Timer)</h2>
    <div class="card-grid-2">
      <figure class="scene-figure">
        {render_img("/assets/hostage-heart/scenes/phone-karina-dm.webp", "In-game phone screen texting bank's being robbed and help to Karina before Common Choice 3", lazy=True)}
        <figcaption>In-game phone screen first opened before Common Choice 3; Choices 4–6 revolve around texting Karina and hiding the spare phone.</figcaption>
      </figure>
      <figure class="scene-figure">
        {render_img("/assets/hostage-heart/scenes/timed-choice-maya.webp", "3.5-second purple countdown bar under four dialogue choices in Hostage Heart", lazy=True)}
        <figcaption>The purple bar drains twice as fast (3.5s) at Confront Adrien Choice 1 and Negotiate Choice 2.</figcaption>
      </figure>
    </div>
    <p class="prose-limit"><strong>Note on Lawful Path follow-up:</strong> {esc(data["lawful_followup"]["note"])}</p>
  </section>

  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    title = f'Hostage Heart Walkthrough: All {counts["choice_count"]} Choices & Timers'
    desc = (
        f'Complete Hostage Heart v{data["version"]} choice guide: all {counts["choice_count"]} prompts, {counts["timed_count"]} timed checks '
        f'(7s and 3.5s), fatal traps, hidden affection changes, and autosaves.'
    )
    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title=title,
            description=desc,
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/scenes/phone-karina-dm.webp",
            data_format="database",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld],
            include_ads_analytics=True,
        ),
    )


def build_characters(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "characters")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "Characters & Cast", page_meta["url"])

    rows = []
    cards = []
    for c in data["characters"]:
        av = render_img(c["avatar"], "", cls="cell-avatar", lazy=(c["order"] > 4), fixed_size=(48, 48))
        role_cls = "badge-nuri" if c["id"] == "nuri" else (
            "badge-karina" if c["id"] == "karina" else (
                "badge-bad" if c["role_key"] == "robber" else "badge-branch"
            )
        )
        rows.append(
            f'<tr id="row-{esc(c["id"])}" data-item="1" data-order="{c["order"]}" data-slug="{esc(c["slug"])}" '
            f'data-name="{esc(c["name"])}" data-role="{esc(c["role_key"])}">'
            f'<td><div class="cell-entity">{av}<div><a class="entity-link" href="#profile-{esc(c["id"])}">{esc(c["name"])}</a><br>'
            f'<small>{esc(c["full_name"])}</small></div></div></td>'
            f'<td><span class="badge {role_cls}">{esc(c["role_label"])}</span></td>'
            f'<td>{esc(c["romanceable"])}</td>'
            f'<td>{esc(c["voice_actor"])}</td>'
            f'<td>{esc(c["affection_rule"])}</td>'
            f'</tr>'
        )
        card_img = render_img(c["avatar"], c["avatar_alt"], lazy=True, fixed_size=(88, 88))
        cards.append(
            f'<article class="profile-card" id="profile-{esc(c["id"])}">\n'
            f'  {card_img}\n'
            f'  <div>\n'
            f'    <h3>{esc(c["name"])} — {esc(c["full_name"])}</h3>\n'
            f'    <div class="profile-meta">'
            f'<span class="badge {role_cls}">{esc(c["role_label"])}</span>'
            f'<span class="badge badge-safe">Voice: {esc(c["voice_actor"])}</span>'
            f'<span class="badge badge-true">Romance: {esc(c["romanceable"])}</span>'
            f'</div>\n'
            f'    <p>{esc(c["summary"])}</p>\n'
            f'    <p><strong>Route note:</strong> {esc(c["route_notes"])}</p>\n'
            f'  </div>\n'
            f'</article>'
        )

    add_voices = ", ".join(data["additional_voices"])

    nuri_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "nuri")
    karina_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "karina")
    step1_sub = counts["common_endings_count"]
    step2_sub = step1_sub + counts["nuri_endings_count"]
    step3_sub = step2_sub + counts["karina_endings_count"]

    body = f"""<main id="main-content" class="page-main">
  {bc_html}
  <div class="page-head">
    <h1>Hostage Heart Characters &amp; Voice Cast ({counts["char_count"]} Profiles)</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)} · Patch v{esc(data["version"])}</p>
  </div>

  <div class="answer-box">
    <span class="answer-kicker">Direct Answer · Cast &amp; Factions</span>
    <p>Hostage Heart v{esc(data["version"])} centers on <strong>{counts["char_count"]} named characters</strong> across the EverTrust Bank crisis, with <strong>{counts["romance_count"]} active romance routes</strong>: <strong>Nuri (Ayu Nuri Lestari)</strong>, leader of the armed robbers, and <strong>Detective Karina Volkova</strong>, your policewoman ex-girlfriend outside the bank. Selvi does not have a romance route in v{esc(data["version"])}.</p>
  </div>

  <div class="filter-bar" data-filter-table="characters-table">
    <div class="filter-field">
      <label for="char-search">Search name, faction, or voice actor</label>
      <input id="char-search" type="search" placeholder="e.g. Nuri, Karina, Selvi, Anna Faye..." data-filter-search>
    </div>
    <div class="filter-field">
      <label for="char-role">Role group</label>
      <select id="char-role" data-filter-key="role">
        <option value="all">All characters ({counts["char_count"]})</option>
        <option value="romance">Love Interests ({counts["romance_count"]})</option>
        <option value="robber">Robber Accomplice (1)</option>
        <option value="bank">EverTrust Bank Staff (2)</option>
        <option value="protagonist">Protagonist (1)</option>
        <option value="story">Backstory Figure (1)</option>
      </select>
    </div>
    <div class="filter-field">
      <label for="char-sort">Sort</label>
      <select id="char-sort" data-filter-sort>
        <option value="order">Story Importance</option>
        <option value="name-asc">Name (A–Z)</option>
        <option value="name-desc">Name (Z–A)</option>
      </select>
    </div>
    <div class="filter-actions">
      <button class="btn-reset" type="button" data-filter-reset>Reset</button>
    </div>
  </div>

  <p class="table-status" data-filter-count="characters-table" data-unit="characters" aria-live="polite">Showing {counts["char_count"]} of {counts["char_count"]} characters</p>

  <div class="table-wrap">
    <table class="data-table" id="characters-table">
      <thead>
        <tr>
          <th>Character</th>
          <th>Role</th>
          <th>Romanceable</th>
          <th>v2.3 Voice Actor</th>
          <th>Affection / Script Rule</th>
        </tr>
      </thead>
      <tbody>
        {chr(10).join("        " + r for r in rows)}
        <tr class="empty-row" hidden><td colspan="5">No characters match that search. Click Reset to view all {counts["char_count"]} profiles.</td></tr>
      </tbody>
    </table>
  </div>

  <section class="content-section" aria-labelledby="profiles-heading">
    <h2 id="profiles-heading">Detailed Character Dossiers</h2>
    {chr(10).join("    " + c for c in cards)}
  </section>

  <section class="content-section prose-limit" aria-labelledby="selvi-voice-heading">
    <h2 id="selvi-voice-heading">Selvi Route Status &amp; Additional v2.3 Voice Cast</h2>
    <p><strong>Is there a Selvi route?</strong> Not in v{esc(data["version"])}. Selecting <em>"Call out to Selvi"</em> at Common Choice 8 enters <a href="/hostage-heart/nuri-route/">Nuri's route</a>. Tenshi Studios lists <em>"Additional love interest (TBA)"</em> under Future Build on the <a href="{esc(data["official_url"])}" target="_blank" rel="noopener noreferrer">official itch.io page</a>, without confirming which character will receive the new route.</p>
    <p><strong>Additional v2.3 Voice Cast:</strong> {esc(add_voices)}.</p>
    <figure class="scene-figure">
      {render_img("/assets/hostage-heart/scenes/robbers-walkin.webp", "Masked bank robbers Nuri, Selvi, and accomplices walking into EverTrust Bank", lazy=True)}
      <figcaption>The masked robbery crew entering EverTrust Bank in the opening CG.</figcaption>
    </figure>
  </section>

  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    title = f'Hostage Heart Characters & Voice Cast ({counts["char_count"]} Profiles)'
    desc = (
        f'All {counts["char_count"]} Hostage Heart characters with v{data["version"]} voice actors, faction roles, '
        f'Nuri and Karina affection rules, Adrien Crowe lore, and Selvi route status.'
    )
    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title=title,
            description=desc,
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/scenes/robbers-walkin.webp",
            data_format="database",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld],
            include_ads_analytics=True,
        ),
    )


def build_download_and_fixes(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "download-and-fixes")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "Download & Fixes", page_meta["url"])

    plat_rows = []
    for pl in data["platforms"]:
        plat_rows.append(
            f'<tr><td><strong>{esc(pl["platform"])}</strong></td>'
            f'<td>{esc(pl["status"])}</td>'
            f'<td>{esc(pl["price"])}</td>'
            f'<td>{esc(pl["size"])}</td>'
            f'<td>{esc(pl["notes"])}</td></tr>'
        )

    fix_rows = []
    for fx in data["fixes"]:
        fix_rows.append(
            f'<tr><td><strong>{esc(fx["symptom"])}</strong></td>'
            f'<td>{esc(fx["cause"])}</td>'
            f'<td>{esc(fx["fix"])}</td></tr>'
        )

    nuri_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "nuri")
    karina_names = ", ".join(e["name"] for e in data["endings"] if e["route"] == "karina")
    step1_sub = counts["common_endings_count"]
    step2_sub = step1_sub + counts["nuri_endings_count"]
    step3_sub = step2_sub + counts["karina_endings_count"]

    body = f"""<main id="main-content" class="page-main">
  {bc_html}
  <div class="page-head">
    <h1>Hostage Heart Download, Saves &amp; Browser Fixes</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)} · Patch v{esc(data["version"])}</p>
  </div>

  <div class="answer-box">
    <span class="answer-kicker">Direct Answer · Platforms &amp; #1 Browser Fix</span>
    <p>Hostage Heart v{esc(data["version"])} is <strong>free (name your own price)</strong> on <a href="{esc(data["official_url"])}" target="_blank" rel="noopener noreferrer">Tenshi Studios' official itch.io page</a> for <strong>HTML5 Web, Windows/Linux (126 MB), macOS (120 MB), and Android APK (119 MB)</strong>; Steam is planned and iOS is unavailable. If you get stuck on the <strong>History screen in browser</strong>, press <strong>Esc</strong> or <strong>Right-Click</strong> to return immediately without losing your run.</p>
  </div>

  <div class="table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th>Platform</th>
          <th>Status (v{esc(data["version"])})</th>
          <th>Price</th>
          <th>Download Size</th>
          <th>Notes</th>
        </tr>
      </thead>
      <tbody>
        {chr(10).join("        " + r for r in plat_rows)}
      </tbody>
    </table>
  </div>

  <nav class="toc-bar" style="margin-top:22px;" aria-label="On this page">
    <a href="#history-fix">Browser History Stuck Fix</a>
    <a href="#symptoms-table">All {counts["fix_count"]} Common Fixes</a>
    <a href="#save-paths">Save File Paths &amp; Languages</a>
    <a href="#timer-tips">Handling 3.5s Timers</a>
  </nav>

  <section class="content-section prose-limit" id="history-fix">
    <h2>Fix: Stuck on the Browser History Screen (No Close Button)</h2>
    <ol class="step-list">
      <li><strong>On PC / Mac browser:</strong> Press the <strong>Esc</strong> key or <strong>Right-Click</strong> anywhere inside the game canvas. Ren'Py closes the History overlay and drops you straight back on your exact dialogue line.</li>
      <li><strong>Avoid clicking Main Menu:</strong> In v{esc(data["version"])}, other game menu tabs show a <em>Main Menu</em> button that asks to exit your current playthrough—do not confirm it unless you already saved.</li>
      <li><strong>On mobile phones:</strong> Because touchscreens lack Esc and Right-Click, avoid opening History in mobile browsers. Android players should install the free <strong>119 MB Android APK</strong> from itch.io, where the native system Back gesture is explicitly bound to close History.</li>
    </ol>
    <figure class="scene-figure">
      {render_img("/assets/hostage-heart/scenes/ui-options.webp", "Blank Manila folder backdrop used by the Hostage Heart Ren'Py Options menu", lazy=True)}
      <figcaption>Manila folder backdrop for the v{esc(data["version"])} Options screen (Ren'Py draws the Language and Rollback controls on top; timed choices stay enabled).</figcaption>
    </figure>
  </section>

  <section class="content-section" id="symptoms-table">
    <h2>All {counts["fix_count"]} Known Issues &amp; Working Fixes</h2>
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr><th>Symptom</th><th>Root Cause (v{esc(data["version"])})</th><th>Working Fix</th></tr>
        </thead>
        <tbody>
          {chr(10).join("          " + r for r in fix_rows)}
        </tbody>
      </table>
    </div>
  </section>

  <section class="content-section prose-limit" id="save-paths">
    <h2>Save File Locations &amp; Language Settings</h2>
    <p>Desktop builds store persistent Ren'Py saves in folder <code>{esc(data["defaults"]["save_directory"])}</code>:</p>
    <ul class="step-list">
      <li><strong>Windows:</strong> <code>%APPDATA%\\RenPy\\{esc(data["defaults"]["save_directory"])}</code></li>
      <li><strong>macOS:</strong> <code>~/Library/RenPy/{esc(data["defaults"]["save_directory"])}</code></li>
      <li><strong>Linux:</strong> <code>~/.renpy/{esc(data["defaults"]["save_directory"])}</code></li>
      <li><strong>HTML5 Web:</strong> Browser local storage (clearing cookies or using Private/Incognito tabs wipes saves).</li>
    </ul>
    <p><strong>Supported languages (v{esc(data["version"])}):</strong> First launch prompts you to select <strong>English</strong> or <strong>Indonesia</strong> (translated by Kawaruno), and you can switch anytime under <em>Preferences &rarr; LANGUAGE</em>. Italian translation is listed under Future Build on itch.io; Italian and Russian translation folders are present in the build files as unfinished placeholders but are not selectable in the v{esc(data["version"])} menu yet.</p>
  </section>

  <section class="content-section prose-limit" id="timer-tips">
    <h2>How to Handle 3.5-Second Timed Choices Safely</h2>
    <p>Although Ren'Py's timer module runs under the hood, the v{esc(data["version"])} Options screen does not include a timer toggle. Turn <strong>ROLLBACK: Enabled</strong> in Options, use <strong>Q.Save</strong> before entering the final acts, and rely on the built-in <strong>Back to previous choice</strong> button whenever one of the {counts["autosave_count"]} lethal auto-saved timers catches you. Check the <a href="/hostage-heart/timed-choices/">complete {counts["choice_count"]}-choice survival table</a> before starting a completion run.</p>
    <figure class="scene-figure">
      {render_img("/assets/hostage-heart/scenes/ui-main-menu.webp", "Hostage Heart main menu screen featuring Karina and Nuri", lazy=True)}
      <figcaption>Hostage Heart v{esc(data["version"])} main menu backdrop (English and Indonesian builds).</figcaption>
    </figure>
  </section>

  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    title = "Hostage Heart Download, Saves & Browser Fixes (v2.3)"
    desc = (
        f'Download Hostage Heart v{data["version"]} free on PC, Mac, Android, or browser: {counts["platform_count"]} platform statuses, '
        f'save paths, Indonesian setup, and browser History fix.'
    )
    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title=title,
            description=desc,
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/scenes/ui-main-menu.webp",
            data_format="platform",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld],
            include_ads_analytics=True,
        ),
    )


def build_about(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "about")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "About", page_meta["url"])
    icon = render_img("/assets/hostage-heart/icons/hh-logo-icon.webp", "Hostage Heart game emblem", fixed_size=(96, 96))

    body = f"""<main id="main-content" class="page-main prose-limit">
  {bc_html}
  <div class="page-head">
    <h1>About This Hostage Heart Guide</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)} · Build v{esc(data["version"])}</p>
  </div>

  <div class="profile-card">
    {icon}
    <div>
      <h2>Independent Fan Guide</h2>
      <p>This Hostage Heart section on lovemoneygame.cc is an unofficial fan-maintained reference covering all {counts["endings_count"]} endings, {counts["choice_count"]} story choices, {counts["char_count"]} character profiles, voice cast credits, and platform troubleshooting for build v{esc(data["version"])}. It is not affiliated with, sponsored by, or endorsed by Tenshi Studios (tenshideve, Milieth, or Archayz).</p>
    </div>
  </div>

  <section class="content-section">
    <h2>Verification &amp; Update Policy</h2>
    <p>All ending conditions, affection thresholds, countdown timers, save folder names, and voice credits on these pages are verified against the public Hostage Heart v{esc(data["version"])} release and official itch.io devlogs. Whenever Tenshi Studios ships a new localization, additional love interest route, or Steam release, affected tables and walkthrough pages are updated and stamped with the build version.</p>
    <p>Please support the creators directly on the <a href="{esc(data["official_url"])}" target="_blank" rel="noopener noreferrer">official Hostage Heart itch.io page</a>.</p>
  </section>

  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title="About | Hostage Heart Guide",
            description="About the unofficial Hostage Heart v2.3 fan guide section on lovemoneygame.cc, including verification scope and creator attribution.",
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/icons/hh-logo-icon.webp",
            data_format="other",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld],
            include_ads_analytics=False,
        ),
    )


def build_contact(pages_cfg, data, counts, theme_v, js_v, updated):
    page_meta = next(p for p in pages_cfg["pages"] if p["slug"] == "contact")
    bc_html, bc_ld = render_breadcrumb(pages_cfg, "Contact", page_meta["url"])
    icon = render_img("/assets/hostage-heart/icons/hh-logo-icon.webp", "Hostage Heart game emblem", fixed_size=(96, 96))

    body = f"""<main id="main-content" class="page-main prose-limit">
  {bc_html}
  <div class="page-head">
    <h1>Contact the Hostage Heart Guide Editors</h1>
    <p class="byline">LoveMoney Game · Updated {esc(updated)}</p>
  </div>

  <div class="profile-card">
    {icon}
    <div>
      <h2>Corrections &amp; Patch Updates</h2>
      <p>Spotted a new patch change, broken link, or missing translation detail in our Hostage Heart guide? Email us at <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a> with the page URL and build version.</p>
      <p>This contact address reaches the unofficial fan guide team only. For game bug reports, Patreon credits, or localization inquiries, contact Tenshi Studios through the <a href="{esc(data["official_url"])}" target="_blank" rel="noopener noreferrer">official itch.io page</a>.</p>
    </div>
  </div>

  {render_related(pages_cfg, page_meta["related"], counts)}
</main>"""

    return (
        page_meta["file"],
        render_shell(
            pages_cfg=pages_cfg,
            counts=counts,
            title="Contact | Hostage Heart Guide",
            description="Contact the editors of the unofficial Hostage Heart guide on lovemoneygame.cc to report patch updates or corrections.",
            canonical_path=page_meta["url"],
            og_image="/assets/hostage-heart/icons/hh-logo-icon.webp",
            data_format="other",
            theme_v=theme_v,
            js_v=js_v,
            body_html=body,
            schemas=[bc_ld],
            include_ads_analytics=False,
        ),
    )


def update_list_in_place(existing: list, prefix: str, new_items: list) -> list:
    """Preserve order of all non-prefix entries and re-insert prefix entries at their original index (or sorted insertion)."""
    first_idx = None
    kept = []
    for item in existing:
        if item.startswith(prefix):
            if first_idx is None:
                first_idx = len(kept)
        else:
            kept.append(item)
    if first_idx is None:
        # Insert alphabetically among existing paths if list is sorted, else append
        if kept == sorted(kept):
            return sorted(kept + new_items)
        return kept + new_items
    return kept[:first_idx] + new_items + kept[first_idx:]


def sync_integrations(pages_cfg: dict, js_v: str):
    cfg_path = ROOT / "config" / "integrations.json"
    newline = detect_newline(cfg_path)
    raw = json.loads(cfg_path.read_bytes().decode("utf-8"))

    content_files = sorted(
        p["file"] for p in pages_cfg["pages"] if p["slug"] not in ("about", "contact")
    )
    all_files = sorted(p["file"] for p in pages_cfg["pages"])

    target_ids = {"existing-script-000", "existing-script-001", "existing-script-010"}
    found_ids = set()
    hh_entry_idx = None

    for idx, entry in enumerate(raw["integrations"]):
        eid = entry.get("id")
        if eid in target_ids:
            entry["include"] = update_list_in_place(entry.get("include", []), "hostage-heart/", content_files)
            found_ids.add(eid)
        elif eid == "hh-hub-js":
            hh_entry_idx = idx

    if found_ids != target_ids:
        raise RuntimeError(f"Missing expected site integration IDs: {target_ids - found_ids}")

    hh_entry = {
        "id": "hh-hub-js",
        "enabled": True,
        "authorization": "2026-12-24 Hostage Heart GAME_HUB: mobile navigation toggle, F4 table search/filter/sort, and Ending Path Finder.",
        "include": all_files,
        "exclude": [],
        "checks": [
            {
                "attrs": {"src": f"/assets/hostage-heart/hh-hub.js?v={js_v}"},
                "boolean_attrs": ["defer"],
                "count": 1,
                "location": "body",
                "tag": "script",
            }
        ],
    }
    if hh_entry_idx is not None:
        raw["integrations"][hh_entry_idx] = hh_entry
    else:
        raw["integrations"].append(hh_entry)

    out_text = json.dumps(raw, indent=2, ensure_ascii=False) + "\n"
    write_preserving_eol(cfg_path, out_text, newline)


def sync_sitemap(pages_cfg: dict, updated_date: str):
    sm_path = ROOT / "sitemap.xml"
    newline = detect_newline(sm_path)
    raw_lf = sm_path.read_bytes().decode("utf-8").replace("\r\n", "\n")

    # Remove only existing hostage-heart <url> blocks without touching any sibling section
    cleaned = re.sub(
        r'\s*<url>\s*<loc>https://lovemoneygame\.cc/hostage-heart/[^<]*</loc>[\s\S]*?</url>',
        "",
        raw_lf,
    )
    entries = []
    for p in pages_cfg["pages"]:
        prio = "0.9" if p["slug"] == "" else ("0.5" if p["slug"] in ("about", "contact") else "0.8")
        entries.append(
            "  <url>\n"
            f'    <loc>{pages_cfg["site_url"]}{p["url"]}</loc>\n'
            f'    <lastmod>{updated_date}</lastmod>\n'
            "    <changefreq>monthly</changefreq>\n"
            f'    <priority>{prio}</priority>\n'
            "  </url>"
        )
    block = "\n".join(entries) + "\n"
    if "</urlset>" not in cleaned:
        raise RuntimeError("sitemap.xml missing </urlset>")
    updated = cleaned.replace("</urlset>", block + "</urlset>", 1)
    write_preserving_eol(sm_path, updated, newline)


def sync_privacy(js_v: str):
    p_path = ROOT / "privacy" / "index.html"
    newline = detect_newline(p_path)
    raw_lf = p_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    section = (
        '<section id="hostage-heart"><h2>Hostage Heart Section</h2>'
        '<p>Content pages under /hostage-heart/ inherit the site Google Analytics (G-F98FBQ2ZGS) and '
        'Google AdSense (pub-8830315294299920) loaders plus a local script (hh-hub.js) for mobile navigation, '
        'table filtering, and the interactive ending finder. The /hostage-heart/about/ and /hostage-heart/contact/ '
        'pages carry no ad or analytics scripts. External links to Tenshi Studios on itch.io and YouTube are governed '
        "by those sites' privacy policies.</p></section>"
    )
    pat = re.compile(r'<section id="hostage-heart">.*?</section>', re.S)
    if pat.search(raw_lf):
        updated, n = pat.subn(section, raw_lf, count=1)
        if n < 1:
            raise RuntimeError("Failed to update #hostage-heart in privacy/index.html")
    elif "</main>" in raw_lf:
        updated = raw_lf.replace("</main>", section + "</main>", 1)
    else:
        raise RuntimeError("privacy/index.html missing </main>")
    write_preserving_eol(p_path, updated, newline)


def sync_home_more_games(counts: dict):
    """Insert or update ONLY the Hostage Heart card inside #more-games without overwriting sibling cards."""
    h_path = ROOT / "index.html"
    newline = detect_newline(h_path)
    raw_lf = h_path.read_bytes().decode("utf-8").replace("\r\n", "\n")

    card_html = (
        '          <a href="/hostage-heart/" class="group flex items-center gap-4 rounded-xl border border-black/10 dark:border-white/10 p-4 bg-white dark:bg-white/5 hover:border-pink-500 transition">\n'
        '            <img src="/assets/hostage-heart/icons/hh-logo-icon.webp" alt="" width="64" height="64" class="w-16 h-16 rounded-lg object-cover shrink-0" loading="lazy">\n'
        '            <div>\n'
        '              <h3 class="font-bold text-base group-hover:text-pink-600 dark:group-hover:text-pink-300">Hostage Heart Guide</h3>\n'
        f'              <p class="text-xs text-slate-600 dark:text-white/70 mt-1">All {counts["endings_count"]} endings, {counts["choice_count"]} choices ({counts["timed_count"]} timed), Nuri &amp; Karina routes, {counts["char_count"]} characters &amp; browser fixes.</p>\n'
        '            </div>\n'
        '          </a>'
    )

    sec_m = re.search(r'(<section id="more-games"[\s\S]*?</section>)', raw_lf)
    if not sec_m:
        raise RuntimeError("index.html missing #more-games section")
    sec_html = sec_m.group(1)

    existing_card_pat = re.compile(r'[ \t]*<a href="/hostage-heart/"[\s\S]*?</a>')
    if existing_card_pat.search(sec_html):
        new_sec, n = existing_card_pat.subn(card_html, sec_html, count=1)
        if n < 1:
            raise RuntimeError("Failed to replace existing Hostage Heart card in index.html")
    else:
        # Append inside the grid container right before its closing </div>\n      </div>\n    </section>
        grid_close = re.compile(r'(\n[ \t]*</div>\n[ \t]*</div>\n[ \t]*</section>)')
        if not grid_close.search(sec_html):
            raise RuntimeError("Unexpected #more-games grid closing structure in index.html")
        new_sec, n = grid_close.subn("\n" + card_html + r"\1", sec_html, count=1)
        if n < 1:
            raise RuntimeError("Failed to insert Hostage Heart card in index.html")

    updated = raw_lf[:sec_m.start()] + new_sec + raw_lf[sec_m.end():]
    write_preserving_eol(h_path, updated, newline)


def sync_gitattributes():
    ga_path = ROOT / ".gitattributes"
    newline = detect_newline(ga_path)
    raw_lf = ga_path.read_bytes().decode("utf-8").replace("\r\n", "\n") if ga_path.exists() else ""
    marker = "# Lock LF line endings for Hostage Heart generated assets and scripts"
    block = (
        f"{marker}\n"
        "assets/hostage-heart/*.css text eol=lf\n"
        "assets/hostage-heart/*.js text eol=lf\n"
        "data/hostage-heart-*.json text eol=lf\n"
        "hostage-heart/**/*.html text eol=lf\n"
        "scripts/build_hostage_heart.py text eol=lf\n"
    )
    if marker not in raw_lf:
        if raw_lf and not raw_lf.endswith("\n"):
            raw_lf += "\n"
        raw_lf += "\n" + block
        write_preserving_eol(ga_path, raw_lf, newline)


def render_all_pages(pages_cfg, data, theme_v, hub_v, js_v, updated_date):
    counts = compute_counts(data)
    return [
        build_hub(pages_cfg, data, counts, theme_v, hub_v, js_v, updated_date),
        build_all_endings(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_nuri_route(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_karina_route(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_timed_choices(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_characters(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_download_and_fixes(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_about(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_contact(pages_cfg, data, counts, theme_v, js_v, updated_date),
    ], counts


def run_self_test():
    """In-memory mutation assertions verifying single-source-of-truth dynamic counts across blocks."""
    verify_ga4_hash()
    pages_cfg = json.loads(PAGES_JSON.read_bytes().decode("utf-8"))
    data = json.loads(DATA_JSON.read_bytes().decode("utf-8"))
    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "hh-hub.js")

    # Baseline check
    outputs_base, base_c = render_all_pages(pages_cfg, data, theme_v, hub_v, js_v, data["updated"])
    if len(outputs_base) != 9:
        raise RuntimeError(f"Expected 9 rendered pages, got {len(outputs_base)}")

    # Mutate: remove 1 nuri ending, 1 choice, 1 character in memory
    mut = copy.deepcopy(data)
    mut["endings"] = [e for e in mut["endings"] if e["id"] != "nuri-death"]
    mut["choices"] = mut["choices"][:-1]
    mut["characters"] = mut["characters"][:-1]

    outputs_mut, mut_c = render_all_pages(pages_cfg, mut, theme_v, hub_v, js_v, mut["updated"])
    by_file = dict(outputs_mut)

    # Assert mutated counts propagate into meta description, answer-box, table-status, faq, nuri route, and hub cards
    hub_html = by_file["hostage-heart/index.html"]
    end_html = by_file["hostage-heart/all-endings/index.html"]
    nuri_html = by_file["hostage-heart/nuri-route/index.html"]
    ch_html = by_file["hostage-heart/timed-choices/index.html"]
    char_html = by_file["hostage-heart/characters/index.html"]

    checks = [
        ("hub meta endings", f'all {mut_c["endings_count"]} endings', re.search(r'<meta name="description"[^>]+>', hub_html).group(0)),
        ("hub faq endings", f'{mut_c["endings_count"]} scripted ending labels', re.search(r'<section[^>]+id="faq"[\s\S]*?</section>', hub_html).group(0)),
        ("hub footer endings", f'all {mut_c["endings_count"]} endings', re.search(r'<footer[\s\S]*?</footer>', hub_html).group(0)),
        ("hub nuri card", f'all {mut_c["nuri_endings_count"]} Nuri outcomes', re.search(r'data-hub-entries="true"[\s\S]*?</div>\s*</div>', hub_html).group(0)),
        ("nuri meta endings", f'all {mut_c["nuri_endings_count"]} Nuri endings', re.search(r'<meta name="description"[^>]+>', nuri_html).group(0)),
        ("endings answer", f'{mut_c["endings_count"]} total scripted endings', re.search(r'<div class="answer-box"[\s\S]*?</div>', end_html).group(0)),
        ("endings status", f'Showing {mut_c["endings_count"]} of {mut_c["endings_count"]} endings', re.search(r'<p class="table-status"[^>]*>.*?</p>', end_html).group(0)),
        ("endings nuri step", f'Clear all {mut_c["nuri_endings_count"]} Nuri outcomes ({mut_c["common_endings_count"] + mut_c["nuri_endings_count"]}/{mut_c["endings_count"]})', re.search(r'id="master-save-heading"[\s\S]*?</section>', end_html).group(0)),
        ("choices status", f'Showing {mut_c["choice_count"]} of {mut_c["choice_count"]} choices', re.search(r'<p class="table-status"[^>]*>.*?</p>', ch_html).group(0)),
        ("chars status", f'Showing {mut_c["char_count"]} of {mut_c["char_count"]} characters', re.search(r'<p class="table-status"[^>]*>.*?</p>', char_html).group(0)),
    ]
    for label, needle, block in checks:
        if needle not in block:
            raise RuntimeError(f"Self-test mutation failed for {label}: expected {needle!r} in block")
    nuri_step_block = re.search(r'id="master-save-heading"[\s\S]*?</section>', end_html).group(0)
    if "Nuri Death" in nuri_step_block:
        raise RuntimeError("Self-test mutation failed: removed Nuri Death ending still listed in master-save section")

    # Verify trust pages have zero AdSense and zero GA4
    for trust_file in ("hostage-heart/about/index.html", "hostage-heart/contact/index.html"):
        t_html = by_file[trust_file]
        if "adsbygoogle" in t_html or "googletagmanager" in t_html:
            raise RuntimeError(f"Trust page {trust_file} leaked ad or analytics script")

    print(
        f"SELF-TEST PASS: baseline ({base_c['endings_count']} endings, {base_c['choice_count']} choices, "
        f"{base_c['char_count']} chars) -> mutated ({mut_c['endings_count']}, {mut_c['choice_count']}, "
        f"{mut_c['char_count']}) propagated across meta, answer-box, table-status, FAQ, and footer; trust pages clean."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of-updated", action="store_true", help="Anchor rendered dates to data.updated")
    parser.add_argument("--self-test", action="store_true", help="Run in-memory mutation & trust-page self-tests")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return

    verify_ga4_hash()
    pages_cfg = json.loads(PAGES_JSON.read_bytes().decode("utf-8"))
    data = json.loads(DATA_JSON.read_bytes().decode("utf-8"))
    updated_date = data["updated"] if args.as_of_updated else pages_cfg["updated"]

    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "hh-hub.js")

    outputs, counts = render_all_pages(pages_cfg, data, theme_v, hub_v, js_v, updated_date)
    for rel_file, content in outputs:
        out_path = ROOT / rel_file
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))
        print(f"WROTE {rel_file} ({len(content)} chars)")

    sync_integrations(pages_cfg, js_v)
    sync_sitemap(pages_cfg, updated_date)
    sync_privacy(js_v)
    sync_home_more_games(counts)
    sync_gitattributes()
    print(f"Synced integrations, sitemap, privacy, home More Games, and .gitattributes (v={theme_v}/{hub_v}/{js_v})")


if __name__ == "__main__":
    main()
