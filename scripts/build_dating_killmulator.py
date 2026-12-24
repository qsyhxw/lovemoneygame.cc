"""Deterministic static generator for the Dating Killmulator GAME_HUB on lovemoneygame.cc."""
import argparse
import hashlib
import html
import json
import re
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from more_games_sync import upsert_more_game

ROOT = Path(__file__).resolve().parent.parent
PAGES_JSON = ROOT / "data" / "dating-killmulator-pages.json"
DATA_JSON = ROOT / "data" / "dating-killmulator-data.json"
ASSETS_DIR = ROOT / "assets" / "dating-killmulator"

ADSENSE_SRC = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-8830315294299920"
GA4_SRC = "https://www.googletagmanager.com/gtag/js?id=G-F98FBQ2ZGS"
GA4_INLINE = """window.dataLayer = window.dataLayer || [];
    function gtag() { dataLayer.push(arguments); }
    gtag('js', new Date());
    gtag('config', 'G-F98FBQ2ZGS');"""
EXPECTED_GA4_SHA = "8229b0fdcaae360d0901806b926c9e14b524af14643ffa185848ee36984b24cd"

_DIM_CACHE = {}


def esc(s):
    return html.escape(str(s), quote=True)


def short_hash(path: Path) -> str:
    """Normalize CRLF -> LF before hashing so Windows and Linux produce identical asset hashes."""
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()[:8]


def read_image_dims(path: Path):
    """Stdlib-only pixel dimension reader for WebP (VP8/VP8L/VP8X), PNG, and JPEG."""
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X":
            return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            bits = struct.unpack("<I", data[21:25])[0]
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if data[:2] == b"\xff\xd8":
        i, n = 2, len(data)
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
            i += struct.unpack(">H", data[i:i + 2])[0]
    raise ValueError(f"Unsupported or unreadable image header: {path}")


def img_dims(web_path: str):
    """Read real pixel width/height from local asset file (single source of truth)."""
    if web_path in _DIM_CACHE:
        return _DIM_CACHE[web_path]
    rel = web_path.lstrip("/")
    p = ROOT / rel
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


def format_height(height_cm):
    """Derive imperial feet/inches directly from centimeter source of truth."""
    if height_cm is None:
        return "Unknown"
    total_inches = round(height_cm / 2.54)
    feet, inches = divmod(total_inches, 12)
    return f'{height_cm} cm ({feet}\'{inches}")'


class SafeFaqHtmlSanitizer(HTMLParser):
    """Allow only safe inline tags (a, strong, em, code) and relative/HTTPS hrefs in FAQ HTML."""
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
                raise ValueError(f"Disallowed FAQ href protocol: {href!r}")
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


def sanitize_faq_html(raw_html: str) -> str:
    parser = SafeFaqHtmlSanitizer()
    parser.feed(raw_html)
    parser.close()
    return "".join(parser.out)


def json_ld_script(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    safe = raw.replace("<", "\\u003c")
    return f'<script type="application/ld+json">{safe}</script>'


def verify_ga4_hash():
    actual = hashlib.sha256(GA4_INLINE.strip().encode("utf-8")).hexdigest()
    if actual != EXPECTED_GA4_SHA:
        raise RuntimeError(f"GA4 inline script SHA mismatch: {actual} != {EXPECTED_GA4_SHA}")


def fmt_tokens(text: str, counts: dict) -> str:
    return text.format(**counts)


def render_head(title, desc, canonical, og_img, theme_v, hub_v=None, include_ads=True, schemas=None):
    head_blocks = []
    if include_ads:
        head_blocks.append(f'  <script async src="{ADSENSE_SRC}" crossorigin="anonymous"></script>')
    head_blocks.append(f"""  <script async src="{GA4_SRC}"></script>
  <script>
    {GA4_INLINE}
  </script>""")
    ads_block = "\n".join(head_blocks)
    hub_css = f'\n  <link rel="stylesheet" href="/assets/dating-killmulator/hub.css?v={hub_v}">' if hub_v else ""
    schema_html = "\n  ".join(json_ld_script(s) for s in (schemas or []))
    if schema_html:
        schema_html = "\n  " + schema_html
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(desc)}">
  <meta name="robots" content="index,follow">
  <link rel="canonical" href="{esc(canonical)}">
{ads_block}
  <link rel="icon" type="image/png" href="/favicon-96x96.png" sizes="96x96">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <link rel="shortcut icon" href="/favicon.ico">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
  <link rel="stylesheet" href="/assets/dating-killmulator/theme.css?v={theme_v}">{hub_css}
  <meta property="og:type" content="article">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(desc)}">
  <meta property="og:url" content="{esc(canonical)}">
  <meta property="og:image" content="https://lovemoneygame.cc{esc(og_img)}">
  <meta name="twitter:card" content="summary_large_image">{schema_html}
</head>"""


def render_header(pages_cfg, current_slug):
    nav_links = []
    for p in pages_cfg["pages"]:
        if p.get("nav"):
            cur = ' aria-current="page"' if p["slug"] == current_slug else ""
            nav_links.append(f'<a href="{esc(p["url"])}"{cur}>{esc(p["nav_label"])}</a>')
    nav_html = "\n        ".join(nav_links)
    brand_img = render_img("/assets/dating-killmulator/icons/dk-logo-icon.webp", "", cls="dk-brand-icon", fixed_size=(34, 34))
    return f"""  <a class="dk-skip-link" href="#main-content">Skip to content</a>
  <header class="dk-header">
    <div class="dk-header-inner">
      <a class="dk-brand" href="/dating-killmulator/">
        {brand_img}
        <span>Dating Killmulator<span class="dk-brand-sub">Guides &amp; Character Database</span></span>
      </a>
      <button type="button" class="dk-menu-btn" aria-expanded="false" aria-controls="dk-primary-nav">Menu</button>
      <nav id="dk-primary-nav" class="dk-nav" aria-label="Dating Killmulator navigation">
        {nav_html}
      </nav>
    </div>
  </header>"""


def render_breadcrumbs(page_obj):
    if page_obj["slug"] == "" or page_obj.get("plain"):
        return ""
    return f"""    <nav class="dk-breadcrumbs" aria-label="Breadcrumb">
      <a href="/dating-killmulator/">Dating Killmulator</a>
      <span aria-hidden="true">›</span>
      <span class="dk-bc-mid">{esc(page_obj["section"])}</span>
      <span class="dk-bc-mid" aria-hidden="true">›</span>
      <span aria-current="page">{esc(page_obj["title"])}</span>
    </nav>"""


def breadcrumb_schema(site_url, page_obj):
    items = [
        {"@type": "ListItem", "position": 1, "name": "Dating Killmulator", "item": f"{site_url}/dating-killmulator/"},
        {"@type": "ListItem", "position": 2, "name": page_obj["title"], "item": f"{site_url}{page_obj['url']}"}
    ]
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}


def faq_schema(faqs):
    entities = []
    for f in faqs:
        safe_html = sanitize_faq_html(f["a"])
        plain_a = html.unescape(re.sub(r"<[^>]+>", "", safe_html)).strip()
        entities.append({
            "@type": "Question",
            "name": f["q"],
            "acceptedAnswer": {"@type": "Answer", "text": plain_a}
        })
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": entities}


def render_faq_section(faqs, heading="Frequently Asked Questions"):
    items = []
    for f in faqs:
        safe_a = sanitize_faq_html(f["a"])
        items.append(f"""      <details>
        <summary>{esc(f["q"])}</summary>
        <p>{safe_a}</p>
      </details>""")
    return f"""    <section id="faq" class="dk-faq">
      <h2>{esc(heading)}</h2>
{chr(10).join(items)}
    </section>"""


def render_related(pages_cfg, current_page):
    if current_page.get("plain") or not current_page.get("related"):
        return ""
    by_slug = {p["slug"]: p for p in pages_cfg["pages"]}
    cards = []
    for slug in current_page["related"]:
        target = by_slug.get(slug)
        if not target:
            continue
        icon_html = render_img(target["thumb"], "", cls="dk-char-avatar", lazy=True, fixed_size=(48, 48))
        cards.append(f"""        <a class="dk-related-card" href="{esc(target['url'])}">
          {icon_html}
          <span>{esc(target['title'])}</span>
        </a>""")
    if current_page["slug"] != "":
        hub_icon = render_img("/assets/dating-killmulator/icons/dk-logo-icon.webp", "", cls="dk-char-avatar", lazy=True, fixed_size=(48, 48))
        cards.append(f"""        <a class="dk-related-card" href="/dating-killmulator/">
          {hub_icon}
          <span>Dating Killmulator Hub</span>
        </a>""")
    return f"""    <section class="dk-related" aria-labelledby="related-heading">
      <h2 id="related-heading">Next Guides</h2>
      <div class="dk-related-grid">
{chr(10).join(cards)}
      </div>
    </section>"""


def render_footer(pages_cfg, js_v, updated_date):
    ft = pages_cfg["footer"]
    guides_col = [p for p in pages_cfg["pages"] if p.get("footer") and p["section"] in ("Database", "Guides")]
    support_col = [p for p in pages_cfg["pages"] if p.get("footer") and p["section"] == "Support"]
    updates = pages_cfg["latest_updates"][:3]

    guides_li = "\n          ".join(f'<li><a href="{esc(p["url"])}">{esc(p["title"])}</a></li>' for p in guides_col)
    support_li = "\n          ".join(f'<li><a href="{esc(p["url"])}">{esc(p["title"])}</a></li>' for p in support_col)
    official_li = "\n          ".join(
        f'<li><a href="{esc(o["url"])}" rel="noopener noreferrer" target="_blank">{esc(o["label"])}</a></li>'
        for o in ft["official"]
    )
    updates_li = "\n          ".join(
        f'<li><a href="{esc(u["url"])}">{esc(u["title"])}</a></li>'
        for u in updates
    )
    info_links = "\n        ".join(f'<a href="{esc(i["url"])}">{esc(i["label"])}</a>' for i in ft["info"])
    return f"""  <footer class="site-footer" data-reg="dating-killmulator">
    <div class="dk-footer-inner">
      <div>
        <h2>Dating Killmulator Guide</h2>
        <p>{esc(ft["tagline"])}</p>
        <p>{esc(ft["disclaimer"])}</p>
      </div>
      <div>
        <h3>Core Guides</h3>
        <ul>
          {guides_li}
        </ul>
      </div>
      <div>
        <h3>Support &amp; Official</h3>
        <ul>
          {support_li}
          {official_li}
        </ul>
      </div>
      <div>
        <h3>Latest Updates ({esc(ft["version"])})</h3>
        <ul>
          {updates_li}
        </ul>
      </div>
    </div>
    <div class="dk-footer-bottom">
      <span>Updated {esc(updated_date)} · Hosted on lovemoneygame.cc</span>
      <nav class="dk-footer-info" aria-label="Zone information">
        {info_links}
      </nav>
    </div>
  </footer>
  <script defer src="/assets/dating-killmulator/dk-hub.js?v={js_v}"></script>
</body>
</html>"""


def build_hub(pages_cfg, data, counts, theme_v, hub_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "")
    chars = data["characters"]
    main_chars = [c for c in chars if c["category"] == "main"]

    task_pages = sorted([p for p in pages_cfg["pages"] if p.get("card", 0) > 0], key=lambda x: x["card"])
    task_cards = []
    for tp in task_pages:
        icon_html = render_img(tp["thumb"], "", cls="dk-task-icon", fixed_size=(52, 52))
        desc_text = fmt_tokens(tp["card_desc"], counts)
        task_cards.append(f"""      <a class="dk-task-card" href="{esc(tp['url'])}">
        {icon_html}
        <span>
          <span class="dk-task-title">{esc(tp['title'])}</span>
          <span class="dk-task-desc">{esc(desc_text)}</span>
        </span>
      </a>""")

    main_rows = []
    for c in main_chars:
        av = render_img(c["icon"], "", cls="dk-char-avatar", lazy=True, fixed_size=(48, 48))
        main_rows.append(f"""          <tr>
            <td><div class="dk-char-cell">{av}<a href="{esc(c['route_anchor'])}">{esc(c['name'])}</a></div></td>
            <td>{esc(c['occupation'])}</td>
            <td>{esc(c['mbti'])}</td>
            <td>{esc(c['summary'])}</td>
          </tr>""")

    updates_li = []
    for u in pages_cfg["latest_updates"]:
        updates_li.append(f"""        <li>
          <span class="dk-update-date">{esc(u['date'])}</span>
          <a href="{esc(u['url'])}"><strong>{esc(u['title'])}</strong></a>
          <span>{esc(u['note'])}</span>
        </li>""")

    faqs = [{"q": f["q"], "a": fmt_tokens(f["a"], counts)} for f in pages_cfg["hub_faq"]]
    title = "Dating Killmulator Guide & Wiki: Routes, Endings & Cast"
    desc = (
        f"Unofficial Dating Killmulator guide covering all {counts['char_count']} characters, "
        f"{counts['main_count']} official main routes, {counts['endings_count']} major branches, "
        f"Ch. 1–14 walkthrough, PlayFab cloud saves, and Part 2."
    )
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [faq_schema(faqs)]
    hero_img = render_img(
        "/assets/dating-killmulator/promo/dk-hero.webp",
        "Dating Killmulator key art showing Cain Montgomery in front of polaroid clues labeled Liar, Italian, and Murder",
    )

    body = f"""{render_head(title, desc, canonical, page['thumb'], theme_v, hub_v=hub_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-hub" data-format="hub">
{render_header(pages_cfg, "")}
  <main id="main-content" class="dk-main">
    <section class="dk-hero">
      <div>
        <h1>Dating Killmulator Guide &amp; Wiki</h1>
        <p class="dk-hero-status">HTML5 · PC · Android · Free (+ Optional DLC) · {esc(data['version'])} · Updated {esc(updated_date)} · Unofficial</p>
        <p class="dk-hero-lead">Complete fan reference for Coolom Games' dark romantic-comedy visual novel: {counts['char_count']} profiled characters, {counts['main_count']} official main routes, {counts['endings_count']} major story branches, Caleb's Season 2 flag, and official PlayFab save recovery.</p>
        <a class="dk-btn" href="{esc(data['official']['itch_part1'])}" rel="noopener noreferrer" target="_blank">Play Free on Official itch.io</a>
      </div>
      <figure class="dk-hero-media">
        {hero_img}
      </figure>
    </section>

    <div class="dk-task-grid" aria-label="Core Dating Killmulator guides">
{chr(10).join(task_cards)}
    </div>

    <section aria-labelledby="main-routes-preview">
      <h2 id="main-routes-preview">Main Romance Routes Snapshot ({counts['main_count']} Official Season 2 Mains)</h2>
      <p>Your PlayFab account carries four official flags from Part 1 (Chapters 1–14) into Part 2 (Chapter 15+): custom character name, character bar color, whether you killed Caleb in Chapter 5, and which of the {counts['main_count']} Main leads below you selected.</p>
      <div class="dk-table-wrap">
        <table class="dk-table">
          <thead>
            <tr>
              <th>Main Lead</th>
              <th>Role / Occupation</th>
              <th>MBTI</th>
              <th>Route Focus (Community-Reported)</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(main_rows)}
          </tbody>
        </table>
      </div>
      <p>Need the full cast beyond the {counts['main_count']} mains? Open the <a href="/dating-killmulator/characters/">searchable {counts['char_count']}-character database</a> or jump straight to the <a href="/dating-killmulator/endings/">all endings &amp; Caleb branch guide</a>.</p>
    </section>

    <section aria-labelledby="latest-updates">
      <h2 id="latest-updates">Latest Guide Updates</h2>
      <ul class="dk-updates-list">
{chr(10).join(updates_li)}
      </ul>
    </section>

    <section aria-labelledby="about-game" class="dk-prose">
      <h2 id="about-game">About Dating Killmulator (Part 1 &amp; Part 2)</h2>
      <p>Created by three-person indie team Coolom Games (Núria Antonell, Unai Estavillo, and Martí Estivill) in Construct, <strong>Dating Killmulator</strong> pairs satirical dating-sim choices with murder mysteries and minigames. The free base game includes 8–9 hours of story across Part 1 (Chapters 1–14), with 2 hours of optional paid DLC and a separate Part 2 release starting at Chapter 15 ("Judgement Day").</p>
      <p>The December 2026 Huge Optimization Update refreshed the browser, desktop, and Android builds ahead of the final major update expected in early 2027. Check <a href="/dating-killmulator/platforms/">Where to Play &amp; Part 2</a> for download sizes and <a href="/dating-killmulator/how-to-save/">How to Save</a> to protect your PlayFab progress.</p>
    </section>

{render_faq_section(faqs)}
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_characters(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "characters")
    chars = data["characters"]
    total = counts["char_count"]
    main_cnt = counts["main_count"]
    side_cnt = counts["side_count"]
    ant_cnt = counts["ant_count"]

    debut_map = {"Chapter 1": 1, "Early Chapters": 2, "Chapter 3": 3, "Mid Chapters": 6, "Chapter 8": 8}
    rows_html = []
    for idx, c in enumerate(chars, start=1):
        av = render_img(c["icon"], "", cls="dk-char-avatar", fixed_size=(48, 48))
        h_label = format_height(c.get("height_cm"))
        rows_html.append(f"""          <tr id="char-{esc(c['id'])}" data-char-id="{esc(c['id'])}" data-name="{esc(c['name'])}" data-category="{esc(c['category'])}" data-status="{esc(c['status'])}" data-debut-order="{debut_map.get(c['debut'], 99)}" data-default-order="{idx}">
            <td>
              <div class="dk-char-cell">
                {av}
                <a href="{esc(c['route_anchor'])}">{esc(c['name'])}</a>
              </div>
            </td>
            <td>{esc(c['role'])}</td>
            <td>{esc(c['age'])}</td>
            <td>{esc(h_label)}</td>
            <td>{esc(c['occupation'])}</td>
            <td>{esc(c['debut'])}</td>
            <td>{esc(c['status'])}</td>
          </tr>""")

    cards_html = []
    for c in chars:
        av = render_img(c["icon"], "", cls="dk-char-avatar", lazy=True, fixed_size=(48, 48))
        h_label = format_height(c.get("height_cm"))
        cards_html.append(f"""        <article id="profile-{esc(c['id'])}" class="dk-card">
          <div class="dk-card-head">
            {av}
            <div>
              <h3>{esc(c['name'])}</h3>
              <span class="dk-badge">{esc(c['role'])}</span>
            </div>
          </div>
          <p>{esc(c['summary'])}</p>
          <p><strong>Height:</strong> {esc(h_label)} · <strong>Debut:</strong> {esc(c['debut'])} · <strong>Status:</strong> {esc(c['status'])} · <a href="#char-{esc(c['id'])}">Jump to table row</a></p>
        </article>""")

    faqs = [
        {
            "q": "How many romanceable main characters are in Dating Killmulator?",
            "a": f"There are {main_cnt} official Main love interests whose routes carry into Part 2: Cain Montgomery, Abel Conti, and Florian Seth. See our <a href=\"/dating-killmulator/routes/\">Routes &amp; Choices guide</a> for route tips."
        },
        {
            "q": "What is Florian Seth's past identity?",
            "a": "Florian Seth's earlier name is listed as Dainis Seth (community-reported), with background hints connecting him to World War II and subtle ties to Ned Morti."
        },
        {
            "q": "Why are Caleb and José listed as Deceased?",
            "a": "Both characters are marked Deceased by the end of Season 1 (community-reported): Caleb is shot into a coma in Chapter 5 where you decide his fate, and José dies later in Season 1."
        }
    ]

    title = f"Dating Killmulator Characters: All {total} Profiles, Names & Roles"
    desc = f"Searchable database of all {total} Dating Killmulator characters ({main_cnt} main routes, {side_cnt} supporting, {ant_cnt} antagonists) with portraits, ages, heights, and debuts."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]
    lineup_img = render_img(
        "/assets/dating-killmulator/store-ui/quiz-main.webp",
        "Official Dating Killmulator lineup showing the three main love interests Abel Conti, Cain Montgomery, and Florian Seth",
        lazy=True,
    )

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/quiz-main.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="database">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator Characters: All {total} Profiles &amp; Names</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)} · {esc(data['version'])}</span><span class="dk-badge">{total} Characters</span></p>

    <div class="dk-answer-box">
      <p><strong>Dating Killmulator</strong> features {total} core profiled characters across Part 1 and Part 2: <strong>{main_cnt} Main Love Interests</strong> (Cain Montgomery, Abel Conti, Florian Seth), <strong>{side_cnt} Supporting Cast</strong> (Emily, Harper Badda, Maya, Ned Morti), and <strong>{ant_cnt} Antagonists</strong> (Caleb and José Gutiérrez). Use the search and group filters below to compare stats, debuts, and profile links.</p>
    </div>

    <div class="dk-filter-bar" role="region" aria-label="Filter characters">
      <label for="dk-char-search">Search name, role, or trait
        <input id="dk-char-search" type="search" placeholder="e.g. Cain, Student, Deceased...">
      </label>
      <label for="dk-char-category">Filter by group
        <select id="dk-char-category">
          <option value="all">All groups ({total})</option>
          <option value="main">Main Love Interests ({main_cnt})</option>
          <option value="side">Supporting Cast ({side_cnt})</option>
          <option value="antagonist">Antagonists ({ant_cnt})</option>
        </select>
      </label>
      <label for="dk-char-sort">Sort order
        <select id="dk-char-sort">
          <option value="default">Story prominence</option>
          <option value="name">Name (A–Z)</option>
          <option value="debut">Chapter debut</option>
          <option value="status">Alive / Deceased</option>
        </select>
      </label>
    </div>
    <p id="dk-char-count" class="dk-filter-status" aria-live="polite">Showing {total} of {total} characters</p>

    <div class="dk-table-wrap">
      <table id="dk-char-table" class="dk-table">
        <thead>
          <tr>
            <th>Character</th>
            <th>Group / Role</th>
            <th>Age</th>
            <th>Height (Metric / Est. Imperial)</th>
            <th>Occupation</th>
            <th>Debut</th>
            <th>Status (Community-Reported)</th>
          </tr>
        </thead>
        <tbody>
{chr(10).join(rows_html)}
          <tr id="dk-char-empty" hidden>
            <td colspan="7">No characters match your current filter. Clear the search box or switch the group filter back to All groups.</td>
          </tr>
        </tbody>
      </table>
    </div>

    <figure class="dk-figure">
      {lineup_img}
      <figcaption>The {main_cnt} official Season 1 and Season 2 Main leads: Abel Conti (left), Cain Montgomery (center), and Florian Seth (right).</figcaption>
    </figure>

    <h2 id="character-profiles">Character Profiles &amp; Story Roles</h2>
    <p>Detailed profiles below summarize each character's personality, relationships, and key anchors (profile traits reflect community-reported data as of {esc(updated_date)}; imperial heights are computed from centimeter figures).</p>
    <div class="dk-card-grid">
{chr(10).join(cards_html)}
    </div>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_routes(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "routes")
    main_cnt = counts["main_count"]
    faqs = [
        {
            "q": "What Love Meter percentage should I aim for before late Season 1?",
            "a": "Aiming for roughly 75%+ with your chosen lead before Chapters 9–10 is a widely used community-reported target to avoid missing affinity-gated dialogue options (exact official threshold formulas have not been published by Coolom Games)."
        },
        {
            "q": "Can I switch routes mid-game without restarting from Chapter 1?",
            "a": "Because Dating Killmulator uses automatic PlayFab cloud accounts rather than manual save slots, splitting dialogue points across multiple leads increases the risk of failing late affinity checks. Commit to one Main per run, or set Skip speed to maximum in Settings when replaying."
        },
        {
            "q": "How do dialogue tone choices affect Love Meter progression?",
            "a": "Community-reported playthroughs indicate that supportive, route-aligned replies raise Love Meter standing while hostile or dismissive answers drop it. Staying consistent with one lead's preferences is the safest approach to reach their Season 1 finale."
        }
    ]
    title = "Dating Killmulator Routes & Choices: Cain, Abel & Florian"
    desc = f"Dialogue strategy and Love Meter tips for all {main_cnt} official Main routes (Cain, Abel, and Florian) in Dating Killmulator."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    meter_img = render_img(
        "/assets/dating-killmulator/frames/dk-love-meter-profile.webp",
        "In-game Dating Killmulator character profile binder showing Cain Montgomery's heart Love Meter at 109%, birthday 19/04, and route switcher icons on the left",
    )
    cain_img = render_img(
        "/assets/dating-killmulator/frames/dk-gameplay-romance.webp",
        "Close-up dialogue scene with Cain Montgomery inside a tiled hallway in Dating Killmulator",
        lazy=True,
    )
    abel_img = render_img(
        "/assets/dating-killmulator/frames/dk-abel-route-scene.webp",
        "In-game dialogue scene with Abel Conti in a tiled restroom wearing his black burn sleeve and blood-stained shirt",
        lazy=True,
    )
    florian_img = render_img(
        "/assets/dating-killmulator/frames/dk-gameplay-dialogue.webp",
        "Florian Seth standing with crossed arms in front of a burning building with purple dialogue box in Dating Killmulator",
        lazy=True,
    )
    cain_av = render_img("/assets/dating-killmulator/icons/char-cain.webp", "", cls="dk-char-avatar", fixed_size=(48, 48))
    abel_av = render_img("/assets/dating-killmulator/icons/char-abel.webp", "", cls="dk-char-avatar", fixed_size=(48, 48))
    florian_av = render_img("/assets/dating-killmulator/icons/char-florian.webp", "", cls="dk-char-avatar", fixed_size=(48, 48))

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/frames/dk-love-meter-profile.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="location">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator Routes &amp; Choices Guide (Cain, Abel &amp; Florian)</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)} · {esc(data['version'])}</span><span class="dk-badge">{main_cnt} Official Main Routes</span></p>

    <div class="dk-answer-box">
      <p><strong>Quick Strategy:</strong> Official PlayFab Part 2 carry-over tracks {main_cnt} Main leads—<strong>Cain Montgomery</strong>, <strong>Abel Conti</strong>, and <strong>Florian Seth</strong>. Track your percentage in the in-game Love Meter binder below; community-reported playthroughs recommend focusing on one lead and aiming for roughly ~75%+ before Chapter 9 to keep affinity-gated dialogue accessible.</p>
    </div>

    <figure class="dk-figure">
      {meter_img}
      <figcaption>The in-game character binder tracks each Main lead's Love Meter percentage (heart bar) and lets you switch between Cain, Abel, and Florian profiles.</figcaption>
    </figure>

    <nav class="dk-toc" aria-label="On this page">
      <a href="#route-comparison">Route Comparison</a>
      <a href="#cain">Cain Route</a>
      <a href="#abel">Abel Route</a>
      <a href="#florian">Florian Route</a>
      <a href="#affinity-rules">Affinity &amp; Replay Tips</a>
      <a href="#faq">FAQ</a>
    </nav>

    <h2 id="route-comparison">Main Route Strategy Comparison (Community-Reported)</h2>
    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Official Main Lead</th>
            <th>Core Personality</th>
            <th>Recommended Choices (Community-Reported)</th>
            <th>Choices to Avoid (Community-Reported)</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><div class="dk-char-cell">{cain_av}<a href="#cain">Cain Montgomery</a></div></td>
            <td>Calm, protective, jealous millionaire killer</td>
            <td>Check on his injuries, match his directness, show loyalty during crises</td>
            <td>Treating him with disgust or brushing off his backstory cues</td>
          </tr>
          <tr>
            <td><div class="dk-char-cell">{abel_av}<a href="#abel">Abel Conti</a></div></td>
            <td>Impulsive, playful, hot-headed student</td>
            <td>Be bold and unapologetic, match his dark humor, back him against rivals</td>
            <td>Acting overly clingy/obsessed or lecturing him with moral clichés</td>
          </tr>
          <tr>
            <td><div class="dk-char-cell">{florian_av}<a href="#florian">Florian Seth</a></div></td>
            <td>Composed, cryptic, obsessive tactician</td>
            <td>Engage his calm framing, gently probe his facade, stay attentive to his hints</td>
            <td>Dismissing him aggressively or ignoring suspicious cues</td>
          </tr>
        </tbody>
      </table>
    </div>

    <h2 id="cain">Cain Montgomery Route &amp; Choices</h2>
    <div class="dk-prose">
      <p>Cain's route centers on mutual loyalty and direct trust beneath his millionaire facade (community-reported route priorities below):</p>
      <ol>
        <li><strong>Early chapters (Ch. 1–4):</strong> Pick direct, supportive replies when Cain intervenes against José or Caleb.</li>
        <li><strong>Chapter 5 standoff:</strong> Stay aligned with Cain during the Caleb encounter; the turn-based fight is community-reported as a scripted loss.</li>
        <li><strong>Chapter 9 ('Red Flags') affinity check:</strong> Aim for a high Cain Love Meter (community-reported target ~75%+) so his gated backstory option remains accessible.</li>
        <li><strong>Chapter 13–14 finale:</strong> Select Cain as your Main so your PlayFab account carries <code>Main = Cain</code> into Part 2.</li>
      </ol>
    </div>
    <figure class="dk-figure">
      {cain_img}
      <figcaption>Cain Montgomery close-up dialogue scene in Dating Killmulator.</figcaption>
    </figure>

    <h2 id="abel">Abel Conti Route &amp; Choices</h2>
    <div class="dk-prose">
      <p>Abel dislikes both over-planning and clingy behavior—he responds best to a protagonist who matches his chaotic energy head-on (community-reported route priorities below):</p>
      <ol>
        <li><strong>Match his boldness:</strong> Pick confident, playful comebacks when Abel jokes or pushes boundaries.</li>
        <li><strong>Handle rivals decisively:</strong> Abel strongly resents José and Emily for mistreating the protagonist; backing him boosts standing.</li>
        <li><strong>Chapter 12 ('Words of Love'):</strong> Abel clashes sharply with Ned over his burn sleeve—avoid siding against Abel during this confrontation.</li>
      </ol>
    </div>
    <figure class="dk-figure">
      {abel_img}
      <figcaption>Abel Conti dialogue scene showing his signature black burn sleeve and tense restroom confrontation.</figcaption>
    </figure>

    <h2 id="florian">Florian Seth Route &amp; Choices</h2>
    <div class="dk-prose">
      <p>Florian presents himself as the calm, modest voice of reason while hiding calculating motives (community-reported route priorities below):</p>
      <ol>
        <li><strong>Read between the lines:</strong> When Florian comments on his past or family, choose curious, perceptive replies instead of brusque accusations.</li>
        <li><strong>Group activities:</strong> Engage Florian's analytical framing during group scenes to keep his Love Meter climbing ahead of the Season 1 finale.</li>
        <li><strong>Do not mistake calm for indifference:</strong> Dismissing Florian aggressively drops his standing quickly on his route.</li>
      </ol>
    </div>
    <figure class="dk-figure">
      {florian_img}
      <figcaption>Florian Seth standing with crossed arms in front of a burning building during a key dialogue scene.</figcaption>
    </figure>

    <h2 id="affinity-rules">Affinity Checkpoints &amp; Fast Replay Tips</h2>
    <div class="dk-prose">
      <ul>
        <li><strong>Protect your progress first:</strong> Link your Custom User ID to an email account via <a href="/dating-killmulator/how-to-save/">How to Save</a> before starting a second route run.</li>
        <li><strong>Speed up second runs:</strong> Open the in-game Settings menu and set the <strong>Skip speed</strong> slider to maximum to fast-forward through already-read text.</li>
        <li><strong>Check Caleb's impact:</strong> Your Chapter 5 decision on Caleb is tracked independently of your Main choice—see <a href="/dating-killmulator/endings/#caleb-choice">What to Do With Caleb</a>.</li>
      </ul>
    </div>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_endings(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "endings")
    endings = data["endings"]
    main_cnt = counts["main_count"]
    endings_cnt = counts["endings_count"]
    rows = []
    for e in endings:
        rows.append(f"""          <tr>
            <td><strong>{esc(e['name'])}</strong></td>
            <td><span class="dk-badge">{esc(e['evidence'])}</span></td>
            <td>{esc(e['chapter'])}</td>
            <td>{esc(e['requirement'])}</td>
            <td>{esc(e['carryover'])}</td>
          </tr>""")

    faqs = [
        {
            "q": "Does killing or sparing Caleb carry over into Part 2?",
            "a": "Yes. Official PlayFab Season 2 account creation explicitly stores 'Did you kill Caleb?' as a Yes/No carry-over flag alongside your chosen Main lead."
        },
        {
            "q": "Why was my dialogue option locked in Chapter 9?",
            "a": "Chapter 9 ('Red Flags') is community-reported to include an affinity-gated reply during Cain's backstory reveal. Raising Cain's Love Meter (community-reported target ~75%+) before Chapter 9 keeps that dialogue option accessible."
        },
        {
            "q": "Which romance endings carry into Dating Killmulator Part 2?",
            "a": f"Coolom Games' official Support Portal lists exactly {main_cnt} Main carry-over routes for Part 2: Cain, Abel, and Florian."
        }
    ]

    title = "Dating Killmulator All Endings, Ch. 9 Twist & Caleb Choice"
    desc = f"All {endings_cnt} major Dating Killmulator branches explained: {main_cnt} official Main finales (Cain, Abel, Florian), Chapter 9 twist, and the Chapter 5 Caleb carry-over flag."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    caleb_img = render_img(
        "/assets/dating-killmulator/store-ui/quiz-caleb.webp",
        "Official Dating Killmulator art of bruised investigator Caleb seated in a chair",
    )
    battle_img = render_img(
        "/assets/dating-killmulator/frames/dk-gameplay-cast.webp",
        "Turn-based pixel battle between Cain and Caleb showing Knife Attack, Trauma Dump, Breakdance, and Bombastic Side Eye commands",
        lazy=True,
    )
    camp_img = render_img(
        "/assets/dating-killmulator/frames/dk-part2-camp-cain-florian.webp",
        "Dating Killmulator Part 2 scene at Kawanakua Camp showing Cain and Florian outside Cabin 01",
        lazy=True,
    )

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/quiz-caleb.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="location">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator All Endings, Chapter 9 Explained &amp; Caleb Choice</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)} · {esc(data['version'])}</span><span class="dk-badge">{endings_cnt} Major Branches</span></p>

    <div class="dk-answer-box">
      <p><strong>Ending Summary:</strong> Season 1 (Chapters 1–14) leads into {main_cnt} official Part 2 romance routes—<strong>Cain, Abel, or Florian</strong>—plus two critical story checkpoints: the official <strong>Chapter 5 Caleb kill/spare carry-over flag</strong> and the community-reported <strong>Chapter 9 ('Red Flags') arson twist</strong>.</p>
    </div>

    <figure class="dk-figure">
      {caleb_img}
      <figcaption>Caleb's fate in Chapter 5 is one of the four official flags stored on your PlayFab account for Part 2.</figcaption>
    </figure>

    <nav class="dk-toc" aria-label="On this page">
      <a href="#endings-table">All Branches Table</a>
      <a href="#caleb-choice">What to Do With Caleb</a>
      <a href="#chapter-9-ending">Chapter 9 Ending Explained</a>
      <a href="#season-1-finale">Season 1 Finale &amp; Part 2</a>
      <a href="#faq">FAQ</a>
    </nav>

    <h2 id="endings-table">All {endings_cnt} Major Endings &amp; Story Branches</h2>
    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Ending / Branch</th>
            <th>Evidence Basis</th>
            <th>Chapter</th>
            <th>Unlock Condition</th>
            <th>Story / Part 2 Impact</th>
          </tr>
        </thead>
        <tbody>
{chr(10).join(rows)}
        </tbody>
      </table>
    </div>

    <h2 id="caleb-choice">What to Do With Caleb (Chapter 5 Kill vs. Spare)</h2>
    <div class="dk-prose">
      <p>Two parts of the Caleb arc trip up most players:</p>
      <ol>
        <li><strong>Play through the pixel battle:</strong> The turn-based encounter where Caleb takes reduced damage is community-reported as a <strong>scripted loss</strong> rather than a bug. Finishing the fight advances the chapter normally.</li>
        <li><strong>Kill vs. Spare in Chapter 5 ('A Gunshot'):</strong> After Caleb is shot and comatose, you choose whether to finish him off or spare him. Official Support Portal data confirms this choice is saved permanently as the Season 2 flag <code>Did you kill Caleb? (Yes / No)</code>.</li>
      </ol>
    </div>
    <figure class="dk-figure">
      {battle_img}
      <figcaption>The pixel turn-based showdown between Cain and Caleb; finishing the scripted encounter leads into the Chapter 5 decision.</figcaption>
    </figure>

    <h2 id="chapter-9-ending">Chapter 9 ('Red Flags') Ending Summary (Community-Reported)</h2>
    <div class="dk-prose">
      <p>Set on the final day of university before summer break, Chapter 9 delivers Season 1's major lore twist:</p>
      <ol>
        <li><strong>Affinity-gated Cain dialogue:</strong> During Cain's personal confession, an extra dialogue response unlocks with high Cain affinity (community-reported target ~75%+); lower affinity leaves him heartbroken.</li>
        <li><strong>The arson reveal:</strong> The chapter closes with a message from the protagonist's mother revealing that <strong>Cain's parents hired the protagonist's father to set Abel's house on fire</strong>, tying the protagonist's family directly to Abel's trauma.</li>
      </ol>
    </div>

    <h2 id="season-1-finale">Season 1 Finale (Chapters 13–14) &amp; Part 2 Carry-Over</h2>
    <div class="dk-prose">
      <p>Chapters 13–14 resolve Emily's confession and lock your primary romance with <strong>Cain, Abel, or Florian</strong>. When you open <a href="/dating-killmulator/platforms/#part-1-vs-part-2">Dating Killmulator Part 2 (Chapter 15, 'Judgement Day')</a>, your PlayFab account imports four official values: character name, character bar color, <code>Did you kill Caleb?</code>, and your chosen Main lead.</p>
    </div>
    <figure class="dk-figure">
      {camp_img}
      <figcaption>Part 2 continues your chosen PlayFab flags into the new Kawanakua Camp storyline.</figcaption>
    </figure>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_walkthrough(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "walkthrough")
    chapters = data["chapters"]
    rows = []
    for ch in chapters:
        rows.append(f"""          <tr>
            <td><strong>{esc(ch['num'])}</strong></td>
            <td>{esc(ch['title'])}</td>
            <td>{esc(ch['focus'])}</td>
            <td>{esc(ch['checkpoint'])}</td>
          </tr>""")

    faqs = [
        {
            "q": "Why am I missing dialogue options in late Season 1 chapters?",
            "a": "Missing earlier affinity gains with your chosen lead can leave late-chapter dialogue options locked (community-reported). Focus key replies on one lead (Cain, Abel, or Florian) and check our <a href=\"/dating-killmulator/routes/\">Routes &amp; Choices guide</a> for character priorities."
        },
        {
            "q": "Is the Chapter 4/5 fight against Caleb impossible to win?",
            "a": "Playthrough reports confirm Caleb takes heavily reduced damage because the battle is scripted for you to lose. Finish the encounter to reach the Chapter 5 story branch."
        },
        {
            "q": "Where do I continue after Chapter 14?",
            "a": "Chapter 15 ('Judgement Day') starts in Dating Killmulator Part 2, hosted on a separate official itch.io page. Open <a href=\"/dating-killmulator/platforms/\">Where to Play &amp; Part 2</a> for the official link and carry-over setup."
        }
    ]

    title = "Dating Killmulator Walkthrough: Ch. 1–14, Ch. 3, 4 & 9"
    desc = "Dating Killmulator walkthrough covering Ch. 1 badges, minigames, Ch. 3 & 4 Caleb encounters, the Ch. 5 scripted fight, Ch. 9 twist, and Part 2 handoff."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    campus_img = render_img(
        "/assets/dating-killmulator/frames/dk-gameplay-choices.webp",
        "Emily and José talking outside Montgomery University in Dating Killmulator",
    )
    minigame_img = render_img(
        "/assets/dating-killmulator/frames/dk-minigame-painting.webp",
        "In-game Dating Killmulator timed painting quiz minigame asking to match The Swing with four answer buttons",
        lazy=True,
    )
    battle_img = render_img(
        "/assets/dating-killmulator/frames/dk-gameplay-cast.webp",
        "Cain fighting Caleb in Dating Killmulator's pixel turn-based combat screen",
        lazy=True,
    )
    part2_img = render_img(
        "/assets/dating-killmulator/frames/dk-harper-maya-part2.webp",
        "Dating Killmulator Part 2 dialogue scene showing Maya and redesigned Harper Badda",
        lazy=True,
    )

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/frames/dk-gameplay-choices.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="location">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator Walkthrough (Chapters 1–14 &amp; Key Stuck Points)</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)} · {esc(data['version'])}</span><span class="dk-badge">Part 1 Full Flow</span></p>

    <div class="dk-answer-box">
      <p><strong>Fast Walkthrough Route (Community-Reported):</strong> Pick <strong>No makeup</strong> in Chapter 1 for extra morning scenes and the bathroom badge, focus on one Main lead from Chapter 2 onward, play through the <strong>scripted loss</strong> against Caleb in Chapters 4–5, and aim for a high Love Meter (~75%+) before Chapter 9 ('Red Flags').</p>
    </div>

    <figure class="dk-figure">
      {campus_img}
      <figcaption>Early campus chapters introduce Emily, José, and your first relationship flags before Caleb's investigation escalates.</figcaption>
    </figure>

    <nav class="dk-toc" aria-label="On this page">
      <a href="#chapter-roadmap">Chapter Map</a>
      <a href="#chapter-1">Ch. 1 &amp; Minigames</a>
      <a href="#chapter-3-4">Ch. 3 &amp; Ch. 4 Guide</a>
      <a href="#chapter-5">Ch. 5 Caleb Fight</a>
      <a href="#chapter-9">Ch. 9 Red Flags</a>
      <a href="#chapter-14">Ch. 14 &amp; Part 2</a>
    </nav>

    <h2 id="chapter-roadmap">Part 1 &amp; Part 2 Chapter Checkpoints</h2>
    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Chapter</th>
            <th>Title</th>
            <th>Main Focus</th>
            <th>Key Checkpoint / Stuck Point</th>
          </tr>
        </thead>
        <tbody>
{chr(10).join(rows)}
        </tbody>
      </table>
    </div>

    <h2 id="chapter-1">Chapter 1 ('Love at First Stab?') &amp; Interactive Minigames</h2>
    <div class="dk-prose">
      <ol>
        <li><strong>Makeup prompt (Community-Reported):</strong> Choosing <strong>No makeup</strong> leaves morning time to meet Sugarball, select <strong>Investigate</strong> on the bathroom noise for the <em>Investigate the bathroom</em> badge, and watch the morning news. Picking <strong>Slow makeup</strong> unlocks the <em>Go all in on your makeup</em> badge instead.</li>
        <li><strong>Bus stop with Emily:</strong> Emily insults you regardless of makeup; picking <strong>Insult</strong> lowers Emily's standing (<code>- Emily</code>) and steers the talk toward Abel.</li>
        <li><strong>Timed quiz minigames:</strong> Chapters mix visual-novel dialogue with timed minigames such as matching famous paintings (for example, selecting <em>The swing</em> for Jean-Honoré Fragonard's painting).</li>
      </ol>
    </div>
    <figure class="dk-figure">
      {minigame_img}
      <figcaption>Timed minigame screen asking players to match a famous painting with its title before the counter runs out.</figcaption>
    </figure>

    <h2 id="chapter-3-4">Chapter 3 ('A Match Made in Hell') &amp; Chapter 4 ('Singin' in the Rain')</h2>
    <div class="dk-prose">
      <ol>
        <li><strong>Chapter 3 police questioning:</strong> Investigator Caleb presses the protagonist about Cain and Abel. Refusing to comply escalates Caleb's hostility if you are protecting Cain or Abel.</li>
        <li><strong>Chapter 4 armed confrontation:</strong> Caleb corners you without his CIA lanyard and pulls a gun, forcing Cain to drop his knife. Stay consistent with your chosen Main lead's dialogue priorities.</li>
      </ol>
    </div>

    <h2 id="chapter-5">Chapter 5 ('A Gunshot'): Scripted Fight &amp; Caleb Choice</h2>
    <div class="dk-prose">
      <p>When the pixel turn-based fight against Caleb starts, attacks deal minimal damage—community playthroughs confirm <strong>this fight is scripted to be lost</strong>, not a bug. Finish the encounter to reach the Chapter 5 decision on Caleb's fate, which is stored as an official Part 2 carry-over flag (see <a href="/dating-killmulator/endings/#caleb-choice">What to Do With Caleb</a>).</p>
    </div>
    <figure class="dk-figure">
      {battle_img}
      <figcaption>Play through the turn-based Caleb battle—losing it is intentional and advances the Chapter 5 decision.</figcaption>
    </figure>

    <h2 id="chapter-9">Chapter 9 ('Red Flags'): Avoiding the Locked Backstory Choice</h2>
    <div class="dk-prose">
      <p>Before university breaks for summer, Chapter 9 checks Cain's Love Meter during his backstory reveal (community-reported target ~75%+ to unlock the extra reply). Immediately afterward, your mother's message reveals the arson twist connecting your father to Abel's house fire.</p>
    </div>

    <h2 id="chapter-14">Chapter 14 Finale &amp; Continuing into Part 2 (Ch. 15)</h2>
    <div class="dk-prose" id="part-2-bridge">
      <p>In Chapter 14, Emily's confession exposes her betrayal and your Season 1 Main route locks in. Part 2 (Chapter 15, 'Judgement Day') picks up with updated character visuals—including Maya and redesigned Harper Badda—and imports your PlayFab flags. Bind your email via <a href="/dating-killmulator/how-to-save/">How to Save &amp; Account Fix</a> before switching pages.</p>
    </div>
    <figure class="dk-figure">
      {part2_img}
      <figcaption>Part 2 Chapter 15 introduces updated character art for supporting cast members including Maya and Harper.</figcaption>
    </figure>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_how_to_save(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "how-to-save")
    symptoms = data["save_symptoms"]
    rows = []
    for s in symptoms:
        rows.append(f"""          <tr>
            <td><strong>{esc(s['symptom'])}</strong></td>
            <td>{esc(s['cause'])}</td>
            <td>{esc(s['fix'])}</td>
          </tr>""")

    faqs = [
        {
            "q": "Can I create multiple manual save files in Dating Killmulator?",
            "a": "No. Dating Killmulator runs on Construct with automatic PlayFab cloud saving rather than manual save slots. To replay another route, bind your account first or use a separate email account, and set Skip speed to max in Settings."
        },
        {
            "q": "I lost my User ID and never linked an email—can support recover it?",
            "a": "Per Coolom Games' official Support Portal, accounts without an email or Gem purchase cannot be recovered. You can create a new synced account using the 4-question Season 1 Quiz on the Support Portal, subject to its per-device account creation limit."
        },
        {
            "q": "Should I ever share my Custom User ID in Discord or comments?",
            "a": "No. The in-game Account screen explicitly warns 'DO NOT LEAK' because anyone with your Custom ID can log into your PlayFab profile."
        }
    ]

    title = "Dating Killmulator How to Save: Cloud Account & User ID"
    desc = "Fix missing save buttons in Dating Killmulator: find your Custom User ID, convert it to an email login on the official Support Portal, and recover lost runs."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    step1_img = render_img(
        "/assets/dating-killmulator/store-ui/userid-step1.webp",
        "Dating Killmulator main menu with a blue circle highlighting the Account button on the right sidebar",
    )
    step2_img = render_img(
        "/assets/dating-killmulator/store-ui/userid-step2.webp",
        "Dating Killmulator Account screen highlighting the Click Here to Show Your ID button under the player profile card",
        lazy=True,
    )
    portal_img = render_img(
        "/assets/dating-killmulator/store-ui/official-support-portal.webp",
        "Official Dating Killmulator Account Support portal showing View Account, Lost Account, Convert User ID, and Season 2 Account options",
        lazy=True,
    )

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/userid-step1.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="fix">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator How to Save: Cloud Account, User ID &amp; Recovery</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)} · {esc(data['version'])}</span><span class="dk-badge">Official PlayFab Flow</span></p>

    <div class="dk-answer-box">
      <p><strong>Applies to:</strong> Missing manual Save button, lost browser progress after clearing cookies, or transferring Part 1 saves to another device / Part 2.</p>
      <ol>
        <li>Open Dating Killmulator and click <strong>ACCOUNT</strong> on the right side of the main menu.</li>
        <li>Click <strong>"CLICK HERE TO SHOW YOUR ID"</strong> beneath your avatar card and copy your private Custom User ID.</li>
        <li>Open the <a href="{esc(data['official']['support'])}" rel="noopener noreferrer" target="_blank">Official Dating Killmulator Support Portal</a> and choose <strong>Convert my User ID to an email account</strong>.</li>
        <li>Set an email, username (3–20 characters), and password (min. 6 characters) so your cloud progress syncs across browser, PC, Android, and Part 2.</li>
      </ol>
    </div>

    <h2 id="symptoms-table">Save &amp; Account Symptoms Quick Fix Table</h2>
    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Symptom</th>
            <th>Likely Cause</th>
            <th>Exact Fix</th>
          </tr>
        </thead>
        <tbody>
{chr(10).join(rows)}
        </tbody>
      </table>
    </div>

    <h2 id="find-user-id">Step-by-Step: Finding &amp; Binding Your Custom User ID</h2>
    <div class="dk-prose">
      <p>Guest sessions save automatically through PlayFab while your browser storage stays intact, but clearing cookies or switching devices disconnects a guest ID. Follow these two official steps to lock your save to an email login:</p>
    </div>
    <figure class="dk-figure">
      {step1_img}
      <figcaption>Step 1: On the main title screen, open the ACCOUNT icon above the yellow PLAY button.</figcaption>
    </figure>
    <figure class="dk-figure">
      {step2_img}
      <figcaption>Step 2: Click the black bar beneath your profile picture to reveal your Custom User ID (keep it private—do not share it).</figcaption>
    </figure>

    <h2 id="lost-account-quiz">Lost Your Guest Save? Use the Official Season 1 Quiz</h2>
    <div class="dk-prose">
      <p>If you cleared cookies without linking an email and never bought Gems, Coolom Games' Support Portal lets you create a new Part 2-ready email account by answering a short Season 1 quiz (note that the portal enforces a per-device account creation limit). Choose <strong>I lost my account (no purchases) → I only had a User ID</strong> (or <strong>Create an account only for Season 2</strong>) and complete the four carry-over prompts:</p>
      <ol>
        <li><strong>Character name:</strong> Enter the name you used for the protagonist.</li>
        <li><strong>Character bar color:</strong> Cyan, Yellow, Pink, Red, or Purple.</li>
        <li><strong>Did you kill Caleb?</strong> Yes or No.</li>
        <li><strong>What Main did you choose?</strong> Cain, Abel, or Florian.</li>
      </ol>
      <p>If you previously purchased Gems, select <strong>I lost my account (I bought gems)</strong> on the <a href="{esc(data['official']['support'])}" rel="noopener noreferrer" target="_blank">Official Support Portal</a> and submit the purchase email instead.</p>
    </div>
    <figure class="dk-figure">
      {portal_img}
      <figcaption>The official Support Portal handles User ID conversion, Gem-purchase recovery, and Season 2 quiz accounts.</figcaption>
    </figure>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_platforms(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "platforms")
    plats = data["platforms"]
    rows = []
    for pl in plats:
        rows.append(f"""          <tr>
            <td><strong>{esc(pl['platform'])}</strong></td>
            <td>{esc(pl['availability'])}</td>
            <td>{esc(pl['price'])}</td>
            <td>{esc(pl['size'])}</td>
            <td>{esc(pl['notes'])}</td>
          </tr>""")

    faqs = [
        {
            "q": "Is the itch.io browser version the full game or a demo?",
            "a": "It is the full 8–9 hour Part 1 game. Coolom Games explicitly notes on itch.io that the default browser version is always updated first and generally works best."
        },
        {
            "q": "Is Dating Killmulator on Steam yet?",
            "a": "Not yet released as of December 2026. Coolom Games confirmed in the itch.io devlog comments that the Steam version is still in development and Part 2 will likely be a separate release."
        },
        {
            "q": "What languages does Dating Killmulator Part 1 support?",
            "a": "Official Part 1 itch.io listings confirm four languages: English, Spanish (Castilian), Portuguese (Brazil), and Catalan (Valencian). Part 2 language options may differ as chapters roll out."
        }
    ]

    title = "Where to Play Dating Killmulator: Platforms, Part 2 & Mobile"
    desc = "Official Dating Killmulator Part 1 platforms and file sizes: HTML5 browser, Windows, macOS, Linux, Android, Steam status, paid DLC, and Part 1 vs. Part 2."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    itch_img = render_img(
        "/assets/dating-killmulator/store-ui/itch-store-page.webp",
        "Official Coolom Games itch.io page for Dating Killmulator showing the title banner and Run Full Game browser launch button",
        lazy=True,
    )
    part2_start_img = render_img(
        "/assets/dating-killmulator/frames/dk-live-part2-start.webp",
        "Dating Killmulator Part 2 live web version pixel beach loading screen showing build version 1.0.3.43",
        lazy=True,
    )

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/itch-store-page.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="platform">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Where to Play Dating Killmulator: Platforms, Mobile &amp; Part 2</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)} · {esc(data['version'])}</span><span class="dk-badge">Part 1 Free + Optional DLC</span></p>

    <div class="dk-answer-box">
      <p><strong>Best Way to Play:</strong> Play the full 8–9 hour Part 1 game free in your web browser on <a href="{esc(data['official']['itch_part1'])}" rel="noopener noreferrer" target="_blank">Coolom Games' official itch.io page</a>—the developers recommend the HTML5 version because it receives patches immediately. Standalone Part 1 downloads are also free for Windows, macOS, Linux, and Android.</p>
    </div>

    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Platform (Part 1 Builds)</th>
            <th>Status</th>
            <th>Price</th>
            <th>Download Size</th>
            <th>Notes</th>
          </tr>
        </thead>
        <tbody>
{chr(10).join(rows)}
        </tbody>
      </table>
    </div>

    <h2 id="part-1-vs-part-2">Part 1 vs. Part 2 &amp; Paid DLC Explained</h2>
    <div class="dk-prose">
      <ul>
        <li><strong>Dating Killmulator (Part 1 — Chapters 1–14):</strong> Free 8–9 hour complete Season 1 on <a href="{esc(data['official']['itch_part1'])}" rel="noopener noreferrer" target="_blank">itch.io (Part 1)</a>, plus ~2 hours of optional paid DLC and spin-off bonus stories.</li>
        <li><strong>Dating Killmulator Part 2 (Chapter 15+):</strong> Launched March 25, 2026 on a separate official page (<a href="{esc(data['official']['itch_part2'])}" rel="noopener noreferrer" target="_blank">itch.io Part 2</a>), continuing from Chapter 15 ("Judgement Day").</li>
        <li><strong>December 2026 Huge Optimization Update:</strong> Released December 12, 2026 to improve browser and Android performance ahead of the final major update expected in early 2027.</li>
      </ul>
    </div>

    <figure class="dk-figure">
      {itch_img}
      <figcaption>Official Coolom Games itch.io launch header for Dating Killmulator (4.8/5 across 2,210+ ratings).</figcaption>
    </figure>

    <h2 id="device-tips">Browser vs. Android &amp; Cross-Device Progress</h2>
    <div class="dk-prose">
      <p>The Part 1 Android APK (226 MB) is labeled <em>Requires Modern Devices</em>; older phones may experience memory slowdowns, which the December 2026 optimization patch specifically targeted. If you switch between PC browser and Android—or move from Part 1 to Part 2—bind your Custom User ID to an email login first via our <a href="/dating-killmulator/how-to-save/">How to Save &amp; Account Fix guide</a>.</p>
    </div>
    <figure class="dk-figure">
      {part2_start_img}
      <figcaption>Dating Killmulator Part 2 web build running directly in a desktop browser.</figcaption>
    </figure>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_about(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "about")
    title = "About This Dating Killmulator Guide | lovemoneygame.cc"
    desc = "Editorial scope, verification sources, and non-affiliation notice for the Dating Killmulator guide section on lovemoneygame.cc."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    emblem = render_img("/assets/dating-killmulator/icons/dk-logo-icon.webp", "Dating Killmulator guide emblem", cls="dk-char-avatar", fixed_size=(64, 64))
    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/promo/dk-hero.webp", theme_v, include_ads=False)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="other">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main dk-prose">
    <h1>About This Dating Killmulator Guide</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)} · {esc(data['version'])}</span></p>
    <p>{emblem}</p>
    <p>This Dating Killmulator section on <strong>lovemoneygame.cc</strong> is an independent, unofficial fan guide created to organize character data, route requirements, chapter checkpoints, ending branches, and cloud-save steps in one place. We are not affiliated with, sponsored by, or endorsed by <strong>Coolom Games</strong>.</p>
    <h2>What This Section Covers</h2>
    <ul>
      <li><a href="/dating-killmulator/characters/">Characters Database</a>: All {counts['char_count']} profiled main leads, supporting students, and antagonists.</li>
      <li><a href="/dating-killmulator/routes/">Routes &amp; Choices</a>: Love Meter tips and dialogue priorities for all {counts['main_count']} official Mains (Cain, Abel, and Florian).</li>
      <li><a href="/dating-killmulator/endings/">All Endings</a>: {counts['endings_count']} major branches including the Chapter 9 twist and the Chapter 5 Caleb carry-over flag.</li>
      <li><a href="/dating-killmulator/walkthrough/">Walkthrough</a>: Key chapter checkpoints from Chapter 1 through Chapter 14 and Part 2 handoff.</li>
      <li><a href="/dating-killmulator/how-to-save/">How to Save</a> &amp; <a href="/dating-killmulator/platforms/">Platforms</a>: Official PlayFab account binding, recovery quiz steps, and platform downloads.</li>
    </ul>
    <h2>How Facts Are Checked</h2>
    <p>Platform availability, file sizes, update dates, and PlayFab account recovery rules are verified directly from Coolom Games' official itch.io pages, devlogs, and official Support Portal ({esc(data['version'])}, checked {esc(updated_date)}). Community-reported route tips and character trivia are clearly labeled separately from official carry-over rules. Spot an error? Reach us via our <a href="/dating-killmulator/contact/">Contact page</a>.</p>
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def build_contact(pages_cfg, data, counts, theme_v, js_v, updated_date):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "contact")
    title = "Contact Dating Killmulator Guide | lovemoneygame.cc"
    desc = "Report outdated Dating Killmulator patch details, broken links, or character/route corrections to the lovemoneygame.cc editorial team."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    emblem = render_img("/assets/dating-killmulator/icons/dk-logo-icon.webp", "Dating Killmulator contact badge", cls="dk-char-avatar", fixed_size=(64, 64))
    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/promo/dk-hero.webp", theme_v, include_ads=False)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="other">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main dk-prose">
    <h1>Contact Dating Killmulator Guide</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(updated_date)}</span></p>
    <p>{emblem}</p>
    <p>Send Dating Killmulator corrections, patch updates, or site feedback to <a href="mailto:contact@megabonk.org?subject=%5Bdating-killmulator%5D%20Guide%20correction">contact@megabonk.org</a>.</p>
    <h2>Helpful Details to Include</h2>
    <ul>
      <li>The exact page URL on lovemoneygame.cc/dating-killmulator/</li>
      <li>The game build or chapter (Part 1, Part 2, or platform build)</li>
      <li>A supporting official devlog link or screenshot when reporting changed mechanics or file sizes</li>
    </ul>
    <p>For game account recovery or Gem purchase issues, use the official <a href="{esc(data['official']['support'])}" rel="noopener noreferrer" target="_blank">Coolom Games Support Portal</a>—this fan guide cannot access PlayFab accounts.</p>
  </main>
{render_footer(pages_cfg, js_v, updated_date)}"""
    return page["file"], body


def detect_newline(path: Path) -> str:
    return "\r\n" if b"\r\n" in path.read_bytes() else "\n"


def write_preserving_eol(path: Path, text_lf: str, newline: str):
    out = text_lf.replace("\r\n", "\n")
    if newline == "\r\n":
        out = out.replace("\n", "\r\n")
    path.write_bytes(out.encode("utf-8"))


def sync_integrations(pages_cfg, js_v):
    cfg_path = ROOT / "config" / "integrations.json"
    newline = detect_newline(cfg_path)
    cfg = json.loads(cfg_path.read_bytes().decode("utf-8"))

    ad_pages = sorted(p["file"] for p in pages_cfg["pages"] if not p.get("no_ads"))
    all_dk_pages = sorted(p["file"] for p in pages_cfg["pages"])

    for item in cfg["integrations"]:
        if item["id"] in ("existing-script-000", "existing-script-001", "existing-script-010"):
            without_old_dk = [x for x in item["include"] if not x.startswith("dating-killmulator/")]
            item["include"] = sorted(set(without_old_dk).union(ad_pages))

    dk_rule = {
        "id": "dk-hub-js",
        "enabled": True,
        "authorization": "2026-12-17 Dating Killmulator GAME_HUB: mobile navigation toggle and F4 character table search/filter/sort script.",
        "include": all_dk_pages,
        "exclude": [],
        "checks": [
            {
                "attrs": {
                    "src": f"/assets/dating-killmulator/dk-hub.js?v={js_v}"
                },
                "count": 1,
                "location": "body",
                "tag": "script"
            }
        ]
    }
    existing_idx = next((i for i, x in enumerate(cfg["integrations"]) if x["id"] == "dk-hub-js"), None)
    if existing_idx is not None:
        cfg["integrations"][existing_idx] = dk_rule
    else:
        cfg["integrations"].append(dk_rule)

    out = json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"
    write_preserving_eol(cfg_path, out, newline)


def sync_sitemap(pages_cfg, updated_date):
    sm_path = ROOT / "sitemap.xml"
    newline = detect_newline(sm_path)
    raw_lf = sm_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    site_url = pages_cfg["site_url"]
    to_add = []
    for p in pages_cfg["pages"]:
        loc = f"{site_url}{p['url']}"
        pat = re.compile(rf"(<loc>{re.escape(loc)}</loc>\s*<lastmod>)([^<]+)(</lastmod>)")
        if pat.search(raw_lf):
            raw_lf = pat.sub(rf"\g<1>{updated_date}\g<3>", raw_lf, count=1)
        else:
            prio = "0.9" if p["slug"] == "" else ("0.5" if p.get("plain") else "0.8")
            to_add.append(
                f"  <url>\n"
                f"    <loc>{loc}</loc>\n"
                f"    <lastmod>{updated_date}</lastmod>\n"
                f"    <changefreq>monthly</changefreq>\n"
                f"    <priority>{prio}</priority>\n"
                f"  </url>"
            )
    if to_add:
        if "</urlset>" not in raw_lf:
            raise RuntimeError("sitemap.xml missing </urlset>")
        raw_lf = raw_lf.replace("</urlset>", "\n".join(to_add) + "\n</urlset>", 1)
    write_preserving_eol(sm_path, raw_lf, newline)


def sync_privacy():
    p_path = ROOT / "privacy" / "index.html"
    newline = detect_newline(p_path)
    raw_lf = p_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    section = (
        '<section id="dating-killmulator"><h2>Dating Killmulator Section</h2>'
        '<p>Content pages under /dating-killmulator/ inherit the site Google Analytics (G-F98FBQ2ZGS) '
        'and Google AdSense (pub-8830315294299920) loaders plus a local script (dk-hub.js) for mobile '
        'navigation and character table filtering. The /dating-killmulator/about/ and /dating-killmulator/contact/ '
        'pages carry no ad or analytics scripts. External links to Coolom Games on itch.io and datingkillmulator.com '
        'are governed by those sites\' privacy policies.</p></section>'
    )
    pat = re.compile(r'<section id="dating-killmulator">.*?</section>', re.S)
    if pat.search(raw_lf):
        updated = pat.sub(section, raw_lf, count=1)
    elif "</main>" in raw_lf:
        updated = raw_lf.replace("</main>", section + "</main>", 1)
    else:
        raise RuntimeError("privacy/index.html missing </main>")
    write_preserving_eol(p_path, updated, newline)


def sync_home_more_games(counts):
    upsert_more_game(ROOT, {
        "slug": "dating-killmulator",
        "href": "/dating-killmulator/",
        "icon": "/assets/dating-killmulator/icons/dk-logo-icon.webp",
        "title": "Dating Killmulator Guide",
        "desc": f"All {counts['char_count']} characters, {counts['main_count']} main routes, {counts['endings_count']} major branches, Ch. 1–14 walkthrough & cloud saves.",
    })


def sync_worker_isolation():
    w_path = ROOT / "_worker.js"
    newline = detect_newline(w_path)
    raw_lf = w_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    if not re.search(r"scripts\|config\|data\|", raw_lf):
        raw_lf = raw_lf.replace("scripts|config|_private|outputs|PAGE_REPORTS", "scripts|config|data|_private|outputs|PAGE_REPORTS")
    if not re.search(r"scripts\|config\|data\|", raw_lf):
        raise RuntimeError("_worker.js failed to enforce /data/ isolation rule")
    write_preserving_eol(w_path, raw_lf, newline)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of-updated", action="store_true", help="Anchor rendered dates to data.updated for zero-drift CI builds")
    args = parser.parse_args()

    verify_ga4_hash()
    pages_cfg = json.loads(PAGES_JSON.read_bytes().decode("utf-8"))
    data = json.loads(DATA_JSON.read_bytes().decode("utf-8"))

    updated_date = data["updated"] if args.as_of_updated else pages_cfg["updated"]
    chars = data["characters"]
    counts = {
        "char_count": len(chars),
        "main_count": sum(1 for c in chars if c["category"] == "main"),
        "side_count": sum(1 for c in chars if c["category"] == "side"),
        "ant_count": sum(1 for c in chars if c["category"] == "antagonist"),
        "endings_count": len(data["endings"]),
    }

    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "dk-hub.js")

    outputs = [
        build_hub(pages_cfg, data, counts, theme_v, hub_v, js_v, updated_date),
        build_characters(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_routes(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_endings(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_walkthrough(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_how_to_save(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_platforms(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_about(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_contact(pages_cfg, data, counts, theme_v, js_v, updated_date),
    ]

    for rel_file, content in outputs:
        out_path = ROOT / rel_file
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))
        print(f"WROTE {rel_file} ({len(content)} chars)")

    sync_integrations(pages_cfg, js_v)
    sync_sitemap(pages_cfg, updated_date)
    sync_privacy()
    sync_home_more_games(counts)
    sync_worker_isolation()
    print(f"Synced integrations, sitemap, privacy, home More Games, and _worker.js (v={theme_v}/{hub_v}/{js_v})")


if __name__ == "__main__":
    main()
