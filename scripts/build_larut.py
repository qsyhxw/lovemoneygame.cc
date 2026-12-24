"""Deterministic zero-dependency static generator for the Larut GAME_HUB on lovemoneygame.cc."""
import argparse
import copy
import hashlib
import html
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from more_games_sync import upsert_more_game

ROOT = Path(__file__).resolve().parent.parent
PAGES_JSON = ROOT / "data" / "larut-pages.json"
DATA_JSON = ROOT / "data" / "larut-data.json"
ASSETS_DIR = ROOT / "assets" / "larut"

ADSENSE_SRC = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-8830315294299920"
GA4_SRC = "https://www.googletagmanager.com/gtag/js?id=G-F98FBQ2ZGS"
GA4_INLINE = """window.dataLayer = window.dataLayer || [];
    function gtag() { dataLayer.push(arguments); }
    gtag('js', new Date());
    gtag('config', 'G-F98FBQ2ZGS');"""
EXPECTED_GA4_SHA = "8229b0fdcaae360d0901806b926c9e14b524af14643ffa185848ee36984b24cd"

_DIM_CACHE = {}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def short_hash(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Asset file not found: {path}")
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()[:8]


def read_image_size(path: Path):
    """Standard-library parser for WebP (VP8/VP8L/VP8X), PNG, and JPEG dimensions."""
    raw = path.read_bytes()
    if len(raw) < 24:
        raise ValueError(f"Image file too small: {path}")
    # PNG
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", raw[16:24])
        return w, h
    # WebP
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        chunk = raw[12:16]
        if chunk == b"VP8X" and len(raw) >= 30:
            w = 1 + int.from_bytes(raw[24:27], "little")
            h = 1 + int.from_bytes(raw[27:30], "little")
            return w, h
        if chunk == b"VP8L" and len(raw) >= 25:
            bits = int.from_bytes(raw[21:25], "little")
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return w, h
        if chunk == b"VP8 " and len(raw) >= 30:
            w = struct.unpack("<H", raw[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", raw[28:30])[0] & 0x3FFF
            return w, h
    # JPEG
    if raw[:2] == b"\xff\xd8":
        i = 2
        while i < len(raw) - 9:
            if raw[i] != 0xFF:
                i += 1
                continue
            marker = raw[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", raw[i + 5:i + 9])
                return w, h
            seg_len = struct.unpack(">H", raw[i + 2:i + 4])[0]
            i += 2 + seg_len
    raise ValueError(f"Unsupported or unreadable image format: {path}")


def img_dims(web_path: str):
    if web_path in _DIM_CACHE:
        return _DIM_CACHE[web_path]
    p = ROOT / web_path.lstrip("/")
    if not p.is_file():
        raise FileNotFoundError(f"Referenced image not found on disk: {p}")
    dims = read_image_size(p)
    _DIM_CACHE[web_path] = dims
    return dims


def render_img(web_path: str, alt: str, cls: str = "", lazy: bool = False, fixed_size=None) -> str:
    w, h = fixed_size if fixed_size else img_dims(web_path)
    cls_attr = f' class="{esc(cls)}"' if cls else ""
    lazy_attr = ' loading="lazy"' if lazy else ""
    return f'<img{cls_attr} src="{esc(web_path)}" alt="{esc(alt)}" width="{w}" height="{h}"{lazy_attr}>'


def json_ld_script(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    safe = raw.replace("<", "\\u003c")
    return f'<script type="application/ld+json">{safe}</script>'


def verify_ga4_hash():
    actual = hashlib.sha256(GA4_INLINE.strip().encode("utf-8")).hexdigest()
    if actual != EXPECTED_GA4_SHA:
        raise RuntimeError(f"GA4 inline script SHA mismatch: {actual} != {EXPECTED_GA4_SHA}")


def compute_counts(data: dict) -> dict:
    endings = data["endings"]
    choices = data["choices"]
    scenes = data["scenes"]
    cgs = data["cgs"]
    chars = data["characters"]
    pkgs = data["packages"]
    threshold = int(data["meta"]["remorse_threshold"])
    scoring = [c for c in choices if c["affects_remorse"]]
    remorse_count = len(scoring)
    guaranteed_cgs = sum(1 for g in cgs if g["unlock_type"] == "Guaranteed")
    ending_cgs_list = [g for g in cgs if g["unlock_type"] == "Ending-Exclusive"]
    ending_cgs = len(ending_cgs_list)
    last_scoring = scoring[-1] if scoring else None
    last_scoring_num = last_scoring["num"] if last_scoring else len(choices)
    last_scoring_scene = last_scoring["scene_label"] if last_scoring else "nbconfront"
    last_scoring_plus = next((o["text"] for o in last_scoring["options"] if o["delta"] > 0), "") if last_scoring else ""
    last_scoring_zero = next((o["text"] for o in last_scoring["options"] if o["delta"] == 0), "") if last_scoring else ""
    ending_cg_names = ", ".join(g["file_id"] for g in ending_cgs_list) if ending_cgs_list else "None"
    return {
        "ending_count": len(endings),
        "choice_menu_count": len(choices),
        "remorse_count": remorse_count,
        "non_scoring_count": len(choices) - remorse_count,
        "remorse_threshold": threshold,
        "no_remorse_max": threshold - 1,
        "last_scoring_num": last_scoring_num,
        "last_scoring_scene": last_scoring_scene,
        "last_scoring_plus": last_scoring_plus,
        "last_scoring_zero": last_scoring_zero,
        "ending_cg_names": ending_cg_names,
        "scene_count": len(scenes),
        "cg_count": len(cgs),
        "guaranteed_cg_count": guaranteed_cgs,
        "ending_cg_count": ending_cgs,
        "char_count": len(chars),
        "pkg_count": len(pkgs),
    }


def fmt(text: str, counts: dict) -> str:
    return text.format(**counts)


def build_head(
    title: str,
    description: str,
    canonical_url: str,
    og_image: str,
    theme_v: str,
    hub_v: str,
    is_hub: bool,
    include_analytics: bool,
    schemas: list,
) -> str:
    css_links = [f'  <link rel="stylesheet" href="/assets/larut/theme.css?v={theme_v}">']
    if is_hub:
        css_links.append(f'  <link rel="stylesheet" href="/assets/larut/hub.css?v={hub_v}">')

    scripts = []
    if include_analytics:
        scripts.append(f'  <script async src="{ADSENSE_SRC}" crossorigin="anonymous"></script>')
        scripts.append(f'  <script async src="{GA4_SRC}"></script>')
        scripts.append(f"  <script>\n    {GA4_INLINE}\n  </script>")

    schema_tags = [f"  {json_ld_script(s)}" for s in schemas]
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '  <meta charset="utf-8">',
            '  <meta name="viewport" content="width=device-width, initial-scale=1">',
            f"  <title>{esc(title)}</title>",
            f'  <meta name="description" content="{esc(description)}">',
            f'  <link rel="canonical" href="{esc(canonical_url)}">',
            '  <meta property="og:type" content="website">',
            f'  <meta property="og:title" content="{esc(title)}">',
            f'  <meta property="og:description" content="{esc(description)}">',
            f'  <meta property="og:url" content="{esc(canonical_url)}">',
            f'  <meta property="og:image" content="https://lovemoneygame.cc{esc(og_image)}">',
            '  <meta name="twitter:card" content="summary_large_image">',
            '  <link rel="icon" href="/favicon.ico" sizes="any">',
            '  <link rel="icon" type="image/svg+xml" href="/favicon.svg">',
            '  <link rel="apple-touch-icon" href="/apple-touch-icon.png">',
            *css_links,
            *scripts,
            *schema_tags,
            "</head>",
        ]
    )


def build_header(pages_cfg: dict, current_url: str) -> str:
    nav_items = []
    for p in pages_cfg["pages"]:
        if p.get("nav"):
            cur = ' aria-current="page"' if p["url"] == current_url else ""
            nav_items.append(f'        <a href="{esc(p["url"])}"{cur}>{esc(p["nav_label"])}</a>')
    return "\n".join(
        [
            '  <a class="skip-link" href="#main-content">Skip to main content</a>',
            '  <header class="site-header">',
            '    <div class="header-inner">',
            f'      <a class="site-brand" href="{esc(pages_cfg["hub_url"])}">',
            f'        {render_img("/assets/larut/icons/nav-download.webp", "", cls="brand-mark", fixed_size=(34, 34))}',
            '        <span class="brand-text">',
            '          <span class="brand-title">Larut</span>',
            '          <span class="brand-sub">Visual Novel Guide</span>',
            "        </span>",
            "      </a>",
            '      <button type="button" class="nav-toggle" aria-expanded="false" aria-controls="larut-nav">Menu</button>',
            '      <nav id="larut-nav" class="site-nav" aria-label="Larut guide navigation">',
            *nav_items,
            "      </nav>",
            "    </div>",
            "  </header>",
        ]
    )


def build_footer(pages_cfg: dict, counts: dict) -> str:
    fcfg = pages_cfg["footer"]
    guides = [p for p in pages_cfg["pages"] if p.get("footer") and p["section"] in ("Guides", "Lore")]
    db_sup = [p for p in pages_cfg["pages"] if p.get("footer") and p["section"] in ("Database", "Support")]

    col1 = "\n".join(f'          <a href="{esc(p["url"])}">{esc(p["nav_label"])}</a>' for p in guides)
    col2 = "\n".join(f'          <a href="{esc(p["url"])}">{esc(p["nav_label"])}</a>' for p in db_sup)
    col3 = "\n".join(
        f'          <a href="{esc(o["url"])}" target="_blank" rel="noopener noreferrer">{esc(o["label"])}</a>'
        for o in fcfg["official"]
    )
    info_links = "\n".join(
        f'          <a href="{esc(i["url"])}">{esc(i["label"])}</a>' for i in fcfg["info"]
    )
    return "\n".join(
        [
            '  <footer class="site-footer" data-reg="larut">',
            '    <div class="footer-inner">',
            '      <div class="footer-grid">',
            '        <div class="footer-brand">',
            "          <strong>Larut Guide &amp; Wiki</strong>",
            f'          <p>{esc(fcfg["tagline"])}</p>',
            f'          <span class="footer-version">{esc(fcfg["version"])}</span>',
            "        </div>",
            '        <div class="footer-col">',
            "          <h2>Guides &amp; Lore</h2>",
            col1,
            "        </div>",
            '        <div class="footer-col">',
            "          <h2>Database &amp; Support</h2>",
            col2,
            "        </div>",
            '        <div class="footer-col">',
            "          <h2>Official Links</h2>",
            col3,
            "        </div>",
            "      </div>",
            '      <div class="footer-info">',
            f'        <span>{esc(fcfg["disclaimer"])}</span>',
            '        <div class="footer-info-links">',
            info_links,
            "        </div>",
            "      </div>",
            "    </div>",
            "  </footer>",
        ]
    )


def build_breadcrumbs(page_title: str, page_url: str, site_url: str):
    html_str = (
        '<nav class="breadcrumbs" aria-label="Breadcrumb">'
        '<a href="/larut/">Larut Guide</a>'
        '<span class="sep" aria-hidden="true">/</span>'
        f'<span aria-current="page">{esc(page_title)}</span>'
        "</nav>"
    )
    schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Larut Guide", "item": f"{site_url}/larut/"},
            {"@type": "ListItem", "position": 2, "name": page_title, "item": f"{site_url}{page_url}"},
        ],
    }
    return html_str, schema


def build_faq_block(faqs: list, counts: dict):
    items_html = []
    schema_entities = []
    for item in faqs:
        q = fmt(item["q"], counts)
        a = fmt(item["a"], counts)
        items_html.append(
            f'      <article class="faq-item">\n        <h3>{esc(q)}</h3>\n        <p>{esc(a)}</p>\n      </article>'
        )
        schema_entities.append(
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
        )
    section_html = "\n".join(
        [
            '    <section id="faq" class="faq-section">',
            "      <h2>Frequently Asked Questions</h2>",
            '      <div class="faq-list">',
            *items_html,
            "      </div>",
            "    </section>",
        ]
    )
    schema = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": schema_entities}
    return section_html, schema


def build_related(pages_cfg: dict, counts: dict, current_slug: str) -> str:
    by_slug = {p["slug"]: p for p in pages_cfg["pages"]}
    cur = by_slug[current_slug]
    cards = []
    for rel_slug in cur.get("related", []):
        p = by_slug[rel_slug]
        desc = fmt(p.get("card_desc", ""), counts)
        cards.append(
            f'        <a class="related-card" href="{esc(p["url"])}">'
            f'<strong>{esc(fmt(p.get("card_title", p["title"]), counts))}</strong>'
            f'<span>{esc(desc)}</span></a>'
        )
    cards.append(
        '        <a class="related-card" href="/larut/">'
        "<strong>Larut Guide Hub</strong>"
        "<span>Return to the full South Sea visual novel index, status summary, and quick remorse checker.</span></a>"
    )
    return "\n".join(
        [
            '    <section class="related-section" aria-label="Related Larut guides">',
            "      <h2>Related Larut Guides</h2>",
            '      <div class="related-grid">',
            *cards,
            "      </div>",
            "    </section>",
        ]
    )


def build_remorse_calculator_html(data: dict, counts: dict, heading: str, compact: bool = False) -> str:
    end_hero_alt = f"Shattered mirror reflection artwork unlocked in the Larut Remorse Ending when remorse is {counts['remorse_threshold']} or higher"
    scoring = [c for c in data["choices"] if c["affects_remorse"]]
    threshold = counts["remorse_threshold"]
    max_score = counts["remorse_count"]
    dual_target = counts["no_remorse_max"]
    checks = []
    for idx, c in enumerate(scoring, 1):
        opt = next(o for o in c["options"] if o["delta"] > 0)
        checked = " checked" if idx <= threshold else ""
        checks.append(
            f'        <label class="calc-check">'
            f'<input type="checkbox" data-remorse-point="{c["num"]}"{checked}>'
            f'<span><strong>#{c["num"]} {esc(opt["text"])}</strong>'
            f'<small>{esc(c["scene_label"])} — {esc(c["act"])}</small></span></label>'
        )
    return "\n".join(
        [
            f'      <div class="calc-box" data-remorse-calc data-remorse-threshold="{threshold}" data-remorse-max="{max_score}">',
            '        <div class="calc-head">',
            f"          <h3>{esc(heading)}</h3>",
            '          <div class="calc-actions">',
            f'            <button type="button" class="btn btn-secondary" data-remorse-dual>Dual-Ending Setup ({dual_target}/{max_score})</button>',
            f'            <button type="button" class="btn btn-secondary" data-remorse-reset>Reset (0/{max_score})</button>',
            "          </div>",
            "        </div>",
            '        <div class="calc-grid">',
            *checks,
            "        </div>",
            '        <div class="calc-result" aria-live="polite">',
            f'          <span class="calc-score" data-remorse-score>Remorse: {min(threshold, max_score)} / {max_score}</span>',
            '          <span class="calc-outcome" data-remorse-outcome>Locks Remorse Ending (CG end2, amb_sea.ogg) — Kandita inherits the throne haunted by guilt.</span>',
            "        </div>",
            "      </div>",
        ]
    )


def build_hub(pages_cfg: dict, data: dict, counts: dict, theme_v: str, hub_v: str, js_v: str, updated_date: str):
    meta = data["meta"]
    title = f"Larut Guide & Wiki: {counts['ending_count']} Endings, Choices, {counts['cg_count']} CGs & APK"
    desc = (
        f"Complete Larut visual novel guide (v1.1): exact remorse >= {counts['remorse_threshold']} ending calculator, "
        f"all {counts['choice_menu_count']} choices, {counts['cg_count']} CGs, {counts['char_count']} characters, and Android APK."
    )
    url = "/larut/"
    canonical = f"{pages_cfg['site_url']}{url}"
    faq_html, faq_schema = build_faq_block(data["faqs"]["hub"], counts)
    web_schema = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "description": desc,
        "url": canonical,
    }

    # Signature cast chips (5 major South Sea / protagonist characters)
    cast_chips = []
    for ch in data["characters"][:5]:
        cast_chips.append(
            f'          <a class="cast-chip" href="/larut/characters/?entity={esc(ch["slug"])}">'
            f'{render_img(ch["icon"], "", fixed_size=(30, 30))}'
            f'<span>{esc(ch["name"].split(" / ")[0])}</span></a>'
        )

    # 6 task entry cards (2 headline + 4 feature)
    card_pages = sorted([p for p in pages_cfg["pages"] if p.get("card", 0) > 0], key=lambda x: x["card"])
    entry_cards = []
    for p in card_pages:
        lead_cls = " entry-lead" if p["card"] <= 2 else ""
        sz = (72, 72) if p["card"] <= 2 else (60, 60)
        entry_cards.append(
            f'        <a class="entry-card{lead_cls}" href="{esc(p["url"])}">'
            f'{render_img(p["thumb"], "", fixed_size=sz)}'
            f'<div class="entry-body">'
            f'<span class="entry-tag">{esc(p["section"])}</span>'
            f'<h3>{esc(fmt(p["card_title"], counts))}</h3>'
            f'<p>{esc(fmt(p["card_desc"], counts))}</p>'
            f"</div></a>"
        )

    # Latest updates (shared single source of truth from pages_cfg)
    updates_li = []
    for u in pages_cfg["latest_updates"]:
        updates_li.append(
            f'          <li><time datetime="{esc(u["date"])}">{esc(u["date"])}</time>'
            f'<a href="{esc(u["url"])}">{esc(fmt(u["title"], counts))}</a>'
            f'<p>{esc(fmt(u["note"], counts))}</p></li>'
        )

    # Grouped directory covering all 6 content pages
    groups = [
        ("Endings & Story Walkthrough", [p for p in card_pages if p["slug"] in ("endings", "choices")]),
        ("CG & Cast Databases", [p for p in card_pages if p["slug"] in ("cgs", "characters")]),
        ("Folklore & v1.1 Downloads", [p for p in card_pages if p["slug"] in ("folklore", "download")]),
    ]
    group_html = []
    for gname, gpages in groups:
        lis = "\n".join(
            f'            <li><a href="{esc(p["url"])}">{esc(fmt(p["card_title"], counts))}</a> — {esc(fmt(p["card_desc"], counts))}</li>'
            for p in gpages
        )
        group_html.append(
            f'        <div class="group-box"><h3>{esc(gname)}</h3><ul>\n{lis}\n          </ul></div>'
        )

    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/promo/larut-hero.webp", theme_v, hub_v, True, True, [web_schema, faq_schema]),
            '<body class="larut-theme larut-hub" data-format="hub">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="hub-main">',
            '    <section class="larut-stage">',
            '      <div class="stage-inner">',
            '        <div class="stage-copy">',
            '          <span class="stage-kicker">Unofficial Fan Guide · Indonesian Folklore Visual Novel</span>',
            "          <h1>Larut Guide &amp; Wiki</h1>",
            '          <div class="stage-status">',
            f'            <span>{esc(meta["platforms"])}</span>',
            "            <span>·</span>",
            "            <span>Free on itch.io</span>",
            "            <span>·</span>",
            f'            <span>{esc(meta["version"])}</span>',
            "            <span>·</span>",
            f'            <span>Updated {esc(updated_date)}</span>',
            "          </div>",
            f'          <p class="stage-lead">Unlock both endings with the exact hidden <strong>remorse &gt;= {counts["remorse_threshold"]}</strong> cutoff, track all {counts["choice_menu_count"]} decision menus across {counts["scene_count"]} scenes, collect all {counts["cg_count"]} wayang CGs, and install the official v1.1 Android APK or desktop builds.</p>',
            '          <div class="stage-cta">',
            '            <a class="btn btn-primary" href="/larut/endings/">Endings &amp; Dual-Save Guide</a>',
            f'            <a class="btn btn-secondary" href="/larut/choices/">All {counts["choice_menu_count"]} Choices Walkthrough</a>',
            "          </div>",
            '          <div class="cast-strip" aria-label="Quick character profiles">',
            *cast_chips,
            "          </div>",
            "        </div>",
            '        <div class="stage-visual">',
            '          <div class="stage-artwork">',
            f'            {render_img("/assets/larut/promo/larut-hero.webp", "Wayang-inspired key art from Larut depicting Kandita meeting Kanjeng Ratu Kidul on the South Sea shore")}',
            "          </div>",
            '          <div class="stage-factbar">',
            f'            <div class="fact-tile"><strong>{counts["ending_count"]} Endings</strong><span>remorse &gt;= {counts["remorse_threshold"]} cutoff</span></div>',
            f'            <div class="fact-tile"><strong>{counts["cg_count"]} CGs</strong><span>{counts["guaranteed_cg_count"]} story + {counts["ending_cg_count"]} finale</span></div>',
            f'            <div class="fact-tile"><strong>{counts["char_count"]} Cast</strong><span>18k+ words · 2–3 hrs</span></div>',
            "          </div>",
            "        </div>",
            "      </div>",
            "    </section>",
            '    <section class="hub-band" aria-label="Core Larut guides">',
            '      <div class="hub-entries" data-hub-entries>',
            *entry_cards,
            "      </div>",
            "    </section>",
            '    <section class="hub-band-alt">',
            '      <div class="hub-band">',
            f'        <h2>Live Remorse Ending Checker ({counts["remorse_count"]} Scoring Prompts)</h2>',
            f'        <p class="section-sub">Toggle the {counts["remorse_count"]} eavesdropping and confrontation prompts from Acts II–III to preview which finale unlocks. Use Dual-Ending Setup to leave Menu #{counts["last_scoring_num"]} as your single-save branch point.</p>',
            '        <div class="preview-split">',
            build_remorse_calculator_html(data, counts, f"Remorse Counter Simulator (0–{counts['remorse_count']})", compact=True),
            '          <div>',
            '            <h3 style="margin-top:0;color:var(--gold);">Latest Guide Updates</h3>',
            '            <ul class="updates-list">',
            *updates_li,
            "            </ul>",
            "          </div>",
            "        </div>",
            "      </div>",
            "    </section>",
            '    <section class="hub-band">',
            "      <h2>Browse All Larut Guides by Topic</h2>",
            '      <div class="group-grid">',
            *group_html,
            "      </div>",
            "    </section>",
            '    <section class="hub-band-alt">',
            '      <div class="hub-band">',
            "        <h2>About Larut (Senja Games)</h2>",
            '        <div class="overview-grid">',
            '          <div class="overview-box">',
            '            <p><strong>Larut</strong> ("A Nyi Roro Kidul Retelling") is a psychological horror visual novel created by Indonesian indie studio <strong>Senja Games</strong> in Ren\'Py for the Monstrous Desires 2024 Visual Novel Jam and Yuri Game Jam 2024. It follows exiled human princess Kandita after Kanjeng Ratu Kidul rescues her on the Southern Sea coast and grants her a place at court.</p>',
            '            <p>This guide covers the 2024–2026 <strong>v1.1</strong> release (not the unrelated Indonesian songs sharing the word "larut"). Every ending condition, dialogue count, CG trigger, and save folder path (<code class="code-path">Larut-1719989986</code>) comes directly from the released v1.1 game build.</p>',
            "          </div>",
            '          <div class="overview-box official-links">',
            '            <h3 style="margin:0;color:var(--gold);">Official Release Links</h3>',
            f'            <a class="btn btn-primary" href="{esc(meta["itch_url"])}" target="_blank" rel="noopener noreferrer">Download Larut on itch.io</a>',
            f'            <a class="btn btn-secondary" href="{esc(meta["trailer_url"])}" target="_blank" rel="noopener noreferrer">Watch Official Trailer</a>',
            "          </div>",
            "        </div>",
            "      </div>",
            "    </section>",
            '    <div class="hub-band">',
            faq_html,
            "    </div>",
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/index.html", body + "\n")


def build_endings(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/endings/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = f"Larut All {counts['ending_count']} Endings Guide: Remorse Threshold & Dual Save"
    desc = (
        f"Unlock both Larut endings (v1.1): exact remorse >= {counts['remorse_threshold']} rule, "
        f"all {counts['remorse_count']} scoring choices, single-save Menu #{counts['last_scoring_num']} dual-ending method, and hidden shattered title screen."
    )
    bc_html, bc_schema = build_breadcrumbs("Endings Guide", url, pages_cfg["site_url"])
    faq_html, faq_schema = build_faq_block(data["faqs"]["endings"], counts)
    end_hero_alt = f"Shattered mirror reflection artwork unlocked in the Larut Remorse Ending when remorse is {counts['remorse_threshold']} or higher"
    scoring = [c for c in data["choices"] if c["affects_remorse"]]
    alt_tail = scoring[counts["no_remorse_max"]:] if counts["no_remorse_max"] < len(scoring) else scoring[-1:]
    alt_save_menu = alt_tail[0] if alt_tail else scoring[-1]
    alt_zero_list = ", ".join(
        f'<strong>"{esc(next(o["text"] for o in m["options"] if o["delta"] == 0))}"</strong> at Menu #{m["num"]}'
        for m in alt_tail
    )

    ending_cards = []
    for e in data["endings"]:
        ending_cards.append(
            f'        <article class="ending-card" id="{esc(e["slug"])}">'
            f'{render_img(e["cg_img"], f"Ending artwork for {e["name"]} ({e["cg_label"]})", lazy=True)}'
            f'<div class="ending-card-body">'
            f'<h3>{esc(e["name"])}</h3>'
            f'<span class="badge badge-gold">{esc(e["condition"])}</span>'
            f'<p><strong>Script Label:</strong> <code class="code-path">{esc(e["script_label"])}</code> · <strong>Audio:</strong> {esc(e["bgm"])}</p>'
            f'<p>{esc(e["outcome"])}</p>'
            f'<p><strong>Recommended for:</strong> {esc(e["best_for"])}</p>'
            f"</div></article>"
        )

    scoring_rows = []
    for c in data["choices"]:
        if not c["affects_remorse"]:
            continue
        scoring_rows.append(
            f"          <tr>"
            f'<td><strong>Menu #{c["num"]}</strong></td>'
            f'<td><code class="code-path">{esc(c["scene_label"])}</code> ({esc(c["act"])})</td>'
            f'<td><span class="badge badge-remorse">{esc(c["remorse_option"])}</span></td>'
            f'<td><span class="badge badge-neutral">{esc(c["neutral_option"])}</span></td>'
            f'<td>{esc(c["truth_unlocked"])}</td>'
            f"</tr>"
        )

    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/frames/cg-end2.webp", theme_v, "", False, True, [bc_schema, faq_schema]),
            '<body class="larut-theme larut-guide" data-format="location">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            bc_html,
            f"    <h1>Larut All {counts['ending_count']} Endings &amp; Remorse Threshold Guide</h1>",
            f'    <p class="byline"><span>Larut Guide · Updated {esc(updated_date)} · {esc(data["meta"]["version"])}</span><span class="pill">Threshold: remorse &gt;= {counts["remorse_threshold"]}</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Direct Answer</span>',
            f'      <p>Larut has <strong>{counts["ending_count"]} endings</strong> controlled by a single hidden integer variable (<code class="code-path">remorse</code>, max {counts["remorse_count"]}). Choose at least <strong>{counts["remorse_threshold"]} Listen / Ask options</strong> across Acts II–III to unlock the <strong>Remorse Ending</strong> (<code class="code-path">CG end2</code>); choose <strong>0 to {counts["no_remorse_max"]}</strong> to lock the <strong>No Remorse Ending</strong> (<code class="code-path">CG end1</code>). Save right before Menu #{counts["last_scoring_num"]} with <code class="code-path">remorse = {counts["no_remorse_max"]}</code> to branch into both endings from one save.</p>',
            "    </div>",
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/cg-end2.webp", end_hero_alt)}',
            "    </figure>",
            '    <h2 id="ending-comparison">Remorse Ending vs. No Remorse Ending</h2>',
            '    <nav class="toc-bar" aria-label="On this page">',
            '      <a href="#ending-comparison">Both Endings Compared</a>',
            f'      <a href="#remorse-points">All {counts["remorse_count"]} Remorse Choices</a>',
            '      <a href="#remorse-simulator">Ending Calculator</a>',
            '      <a href="#dual-ending-save">Single-Save Dual-Ending Route</a>',
            '      <a href="#hidden-title-screen">Hidden Shattered Title Screen</a>',
            '      <a href="#faq">FAQ</a>',
            "    </nav>",
            '    <p>Both routes share the same three palace killings and Kanjeng Ratu Kidul\'s eventual abdication. The split decides how Nyi Roro Kidul processes what she did once she inherits the South Sea throne.</p>',
            '    <div class="ending-grid">',
            *ending_cards,
            "    </div>",
            f'    <h2 id="remorse-points">All {counts["remorse_count"]} Choices That Increase Remorse</h2>',
            f'    <p>The prologue argument with Father (Menu #1) and the palace tour questions with Nyi Blorong (Menu #2) never change <code class="code-path">remorse</code>. Only the {counts["remorse_count"]} eavesdropping and confrontation prompts below count toward the threshold (see the full <a href="/larut/choices/">all {counts["choice_menu_count"]} choices walkthrough</a> for scene-by-scene context).</p>',
            '    <div class="table-wrap">',
            '      <table class="data-table">',
            "        <thead><tr><th>Menu</th><th>Scene &amp; Act</th><th>+1 Remorse Option</th><th>+0 Option</th><th>Truth Revealed</th></tr></thead>",
            "        <tbody>",
            *scoring_rows,
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <h2 id="remorse-simulator">Interactive Remorse Ending Calculator</h2>',
            build_remorse_calculator_html(data, counts, f"Test Your {counts['remorse_count']} Choices Against the remorse >= {counts['remorse_threshold']} Cutoff"),
            '    <h2 id="dual-ending-save">Single-Save Dual-Ending Route (No Full Replay)</h2>',
            '    <p>Follow these five steps to unlock both endings and both exclusive finale CGs in a single 2–3 hour playthrough:</p>',
            '    <ol class="step-list">',
            f'      <li>Across the earlier scoring prompts before <strong>Menu #{counts["last_scoring_num"]}</strong>, pick exactly <strong>{counts["no_remorse_max"]}</strong> +1 remorse options so your hidden score enters the final branch at <strong>{counts["no_remorse_max"]}</strong>.</li>',
            f'      <li>For every other scoring prompt before Menu #{counts["last_scoring_num"]}, choose the +0 option so your counter stays at exactly <strong>{counts["no_remorse_max"]}</strong>.</li>',
            f'      <li>When <strong>Menu #{counts["last_scoring_num"]}</strong> appears in <code class="code-path">{esc(counts["last_scoring_scene"])}</code>, create a manual Ren\'Py save before clicking either choice.</li>',
            f'      <li>Pick <strong>"{esc(counts["last_scoring_plus"])}"</strong> first to raise <code class="code-path">remorse</code> to <strong>{counts["remorse_threshold"]}</strong> and finish the <strong>Remorse Ending</strong> (<code class="code-path">CG end2</code>).</li>',
            f'      <li>Reload your Menu #{counts["last_scoring_num"]} save and pick <strong>"{esc(counts["last_scoring_zero"])}"</strong> to stay at <strong>{counts["no_remorse_max"]}</strong> and view the <strong>No Remorse Ending</strong> (<code class="code-path">CG end1</code>).</li>',
            "    </ol>",
            f'    <div class="callout"><strong>Full-Lore Alternate Route:</strong> If you want every hidden dialogue line on your first run, save right before <strong>Menu #{alt_save_menu["num"]}</strong> (<code class="code-path">{esc(alt_save_menu["scene_label"])}</code>, at score {counts["no_remorse_max"]}), then pick all remaining +1 options to finish with {counts["remorse_count"]}/{counts["remorse_count"]} (Remorse Ending). Afterward, reload that pre-Menu #{alt_save_menu["num"]} save, hold <code class="code-path">Ctrl</code> to skip read lines, and explicitly pick every remaining +0 option—{alt_zero_list}—so your score stays at {counts["no_remorse_max"]}/{counts["remorse_count"]} for the No Remorse Ending.</div>',
            '    <h2 id="hidden-title-screen">Hidden Main Menu Shift (persistent.end)</h2>',
            '    <p>Larut includes a permanent title screen transformation tied to <code class="code-path">persistent.end</code>. During the Pati Marjara death sequence inside <code class="code-path">pmconfront</code> (script line 1629), the script flips <code class="code-path">persistent.end = True</code>, replacing the intact sunset sea window (<code class="code-path">gui/main_menu.png</code>) with shattered night glass (<code class="code-path">gui/main_menu2.png</code>).</p>',
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/main-menu-shift.webp", "Side-by-side comparison of Larut main menu intact sunset sea window before pmconfront versus shattered night glass after persistent.end triggers", lazy=True)}',
            '      <figcaption>Before and after persistent.end flips to True during Act II (pmconfront). To restore the original sunset window, clear the persistent file documented in the <a href="/larut/download/#save-paths">Larut save folder guide</a>.</figcaption>',
            "    </figure>",
            faq_html,
            build_related(pages_cfg, counts, "endings"),
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/endings/index.html", body + "\n")


def build_choices(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/choices/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = f"Larut Walkthrough & All {counts['choice_menu_count']} Choices Guide (v1.1)"
    desc = (
        f"Full Larut walkthrough across all {counts['scene_count']} scenes and {counts['choice_menu_count']} choice menus: "
        f"every Listen vs. Leave consequence, hidden lore lines, and exact remorse points."
    )
    bc_html, bc_schema = build_breadcrumbs("Choices & Walkthrough", url, pages_cfg["site_url"])
    faq_html, faq_schema = build_faq_block(data["faqs"]["choices"], counts)

    menu_rows = []
    for c in data["choices"]:
        opt_summary = "<br>".join(
            f'<strong>{esc(o["text"])}</strong> ({("+1 remorse" if o["delta"] else "+0")}): {esc(o["effect"])}'
            for o in c["options"]
        )
        badge = (
            '<span class="badge badge-remorse">Counts (+1)</span>'
            if c["affects_remorse"]
            else '<span class="badge badge-neutral">Flavor Only</span>'
        )
        menu_rows.append(
            f'          <tr id="{esc(c["id"])}">'
            f'<td><strong>#{c["num"]}</strong><br>{badge}</td>'
            f'<td><code class="code-path">{esc(c["scene_label"])}</code><br>{esc(c["act"])}</td>'
            f"<td>{opt_summary}</td>"
            f'<td>{esc(c["truth_unlocked"])}</td>'
            f"</tr>"
        )

    scene_rows = []
    for s in data["scenes"]:
        scene_rows.append(
            f"          <tr>"
            f'<td>{s["order"]}</td>'
            f'<td><code class="code-path">{esc(s["label"])}</code></td>'
            f'<td>{esc(s["act"])}</td>'
            f'<td>{esc(s["summary"])}</td>'
            f'<td>{esc(s["cg"])}</td>'
            f'<td>{esc(s["choice"])}</td>'
            f"</tr>"
        )

    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/frames/scene-dialogue-kr.webp", theme_v, "", False, True, [bc_schema, faq_schema]),
            '<body class="larut-theme larut-guide" data-format="location">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            bc_html,
            f"    <h1>Larut Walkthrough &amp; All {counts['choice_menu_count']} Choices Guide</h1>",
            f'    <p class="byline"><span>Larut Guide · Updated {esc(updated_date)} · {esc(data["meta"]["version"])}</span><span class="pill">{counts["scene_count"]} Scenes · {counts["choice_menu_count"]} Menus</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Direct Answer</span>',
            f'      <p>Larut contains <strong>{counts["choice_menu_count"]} decision menus</strong> across <strong>{counts["scene_count"]} linear scenes</strong>. Menus #1 and #2 add zero ending points (ask all three palace tour questions in Menu #2 before exiting). Menus #3 through #7 each grant <strong>+1 remorse</strong> if you choose to eavesdrop or ask for the truth—and unlock critical dialogue explaining why Pati Marjara, Jaka Aruwali, and Nyi Blorong acted as they did.</p>',
            "    </div>",
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/scene-dialogue-kr.webp", "Official itch.io store screenshot of Larut showing Kanjeng Ratu Kidul inside the South Sea palace hall with wayang border UI")}',
            "    </figure>",
            f'    <h2 id="all-choices">Complete Table of All {counts["choice_menu_count"]} Decision Menus</h2>',
            '    <nav class="toc-bar" aria-label="On this page">',
            f'      <a href="#all-choices">All {counts["choice_menu_count"]} Choice Menus</a>',
            '      <a href="#listen-truths">What Listen Prompts Reveal</a>',
            f'      <a href="#scene-order">Full {counts["scene_count"]}-Scene Walkthrough</a>',
            '      <a href="#save-slots">Recommended Save Slots</a>',
            '      <a href="#faq">FAQ</a>',
            "    </nav>",
            '    <div class="table-wrap">',
            '      <table class="data-table">',
            "        <thead><tr><th>Menu</th><th>Scene &amp; Act</th><th>Exact Choices &amp; Outcomes</th><th>Why It Matters</th></tr></thead>",
            "        <tbody>",
            *menu_rows,
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <h2 id="listen-truths">Hidden Lore Unlocked by the Listen / Ask Path</h2>',
            '    <p>Choosing "Leave it be?" keeps the story locked inside Kandita\'s paranoid point of view, where every rival appears hostile. Choosing the Listen / Ask options exposes the underlying tragedy:</p>',
            '    <ul class="step-list">',
            '      <li><strong>Menu #3 (pmconvo):</strong> Pati Marjara is not plotting a coup—he is confronting Kanjeng Ratu Kidul about mismanaged crises and rebel momentum.</li>',
            '      <li><strong>Menu #5 (nbcomb):</strong> Kanjeng Ratu Kidul explicitly tells Jaka Aruwali she is not annoyed by his courtship and weighs a territorial marriage pact to stabilize her weakening realm.</li>',
            '      <li><strong>Menu #7 (nbconfront):</strong> Nyi Blorong reveals that killing Pati Marjara emboldened local rebels, stalled diplomacy, forced the unfavorable marriage talks, and pulled her away from the palace to clean up Kandita\'s fallout.</li>',
            "    </ul>",
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/cg-nb.webp", "Nyi Blorong seated calmly by the bedroom windowsill during the Act III nbcomb scene before Menu 5", lazy=True)}',
            '      <figcaption>Nyi Blorong sitting by the windowsill in nbcomb before gifting Kandita a wooden comb—immediately preceding Menu #5, where players decide whether to listen to Jaka Aruwali\'s marriage negotiation.</figcaption>',
            "    </figure>",
            f'    <h2 id="scene-order">Full {counts["scene_count"]}-Scene Script Order</h2>',
            '    <p>Use this scene index to track how far you are through the 2–3 hour narrative and spot every upcoming <a href="/larut/cgs/">CG unlock</a> and choice prompt.</p>',
            '    <div class="table-wrap">',
            '      <table class="data-table">',
            "        <thead><tr><th>#</th><th>Scene Label</th><th>Act</th><th>Story Beat</th><th>CG</th><th>Choice</th></tr></thead>",
            "        <tbody>",
            *scene_rows,
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <h2 id="save-slots">Best Manual Save Points</h2>',
            '    <ol class="step-list">',
            '      <li><strong>Slot 1 — Start of <code class="code-path">nbmeet</code> (Menu #2):</strong> Revisit Nyi Blorong\'s three palace lore explanations anytime.</li>',
            '      <li><strong>Slot 2 — Inside <code class="code-path">nbcomb</code> (Menu #5):</strong> Rewatch CG #5 (<code class="code-path">cg nb</code>) and toggle the Jaka Aruwali treaty eavesdrop.</li>',
            f'      <li><strong>Slot 3 — Before Menu #{counts["last_scoring_num"]} (<code class="code-path">{esc(counts["last_scoring_scene"])}</code>):</strong> With <code class="code-path">remorse = {counts["no_remorse_max"]}</code>, this single slot unlocks both endings cleanly (see the <a href="/larut/endings/#dual-ending-save">dual-ending save guide</a>).</li>',
            "    </ol>",
            faq_html,
            build_related(pages_cfg, counts, "choices"),
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/choices/index.html", body + "\n")


def build_cgs(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/cgs/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = f"Larut All {counts['cg_count']} CGs Guide & Unlock Table (v1.1)"
    desc = (
        f"Filterable list of all {counts['cg_count']} wayang CGs in Larut: {counts['guaranteed_cg_count']} story-guaranteed scenes, "
        f"{counts['ending_cg_count']} ending-exclusive mirrors, exact script triggers, and manual save tips."
    )
    bc_html, bc_schema = build_breadcrumbs(f"All {counts['cg_count']} CGs Guide", url, pages_cfg["site_url"])
    faq_html, faq_schema = build_faq_block(data["faqs"]["cgs"], counts)

    rows = []
    cards = []
    for g in data["cgs"]:
        badge_cls = "badge-exclusive" if g["unlock_type"] == "Ending-Exclusive" else "badge-remorse"
        rows.append(
            f'          <tr data-slug="{esc(g["slug"])}" data-name="{esc(g["name"])}" data-cat="{esc(g["unlock_type"])}" data-order="{g["num"]}">'
            f'<td><div class="cell-entity">{render_img(g["img"], "", fixed_size=(72, 40), lazy=True)}<a href="#profile-{esc(g["slug"])}">#{g["num"]} {esc(g["name"])}</a></div></td>'
            f'<td><code class="code-path">{esc(g["file_id"])}</code></td>'
            f'<td><code class="code-path">{esc(g["scene_label"])}</code> ({esc(g["act"])})</td>'
            f'<td><span class="badge {badge_cls}">{esc(g["unlock_type"])}</span></td>'
            f'<td>{esc(g["remorse_req"])}</td>'
            f'<td>{esc(g["save_tip"])}</td>'
            f"</tr>"
        )
        cards.append(
            f'        <article class="cg-card" id="profile-{esc(g["slug"])}">'
            f'{render_img(g["img"], g["alt"], lazy=True)}'
            f'<h3>#{g["num"]} {esc(g["name"])}</h3>'
            f'<div class="cg-meta">'
            f'<span class="badge {badge_cls}">{esc(g["unlock_type"])}</span>'
            f'<span class="badge badge-gold">{esc(g["scene_label"])}</span>'
            f'<span class="badge badge-neutral">{esc(g["remorse_req"])}</span>'
            f"</div>"
            f'<p>{esc(g["summary"])}</p>'
            f'<p><strong>Unlock Tip:</strong> {esc(g["save_tip"])}</p>'
            f"</article>"
        )

    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/frames/cg-meet.webp", theme_v, "", False, True, [bc_schema, faq_schema]),
            '<body class="larut-theme larut-guide" data-format="database">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            bc_html,
            f"    <h1>Larut All {counts['cg_count']} CGs &amp; Unlock Database</h1>",
            f'    <p class="byline"><span>Larut Guide · Updated {esc(updated_date)} · {esc(data["meta"]["version"])}</span><span class="pill">{counts["guaranteed_cg_count"]} Guaranteed · {counts["ending_cg_count"]} Ending-Exclusive</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Direct Answer</span>',
            f'      <p>Larut features <strong>{counts["cg_count"]} wayang-inspired CGs</strong>: <strong>{counts["guaranteed_cg_count"]} unlock automatically</strong> during any full playthrough and <strong>{counts["ending_cg_count"]} are ending-exclusive</strong> (<code class="code-path">CG end1</code> for <code class="code-path">remorse &lt;= {counts["no_remorse_max"]}</code> and <code class="code-path">CG end2</code> for <code class="code-path">remorse &gt;= {counts["remorse_threshold"]}</code>). Version 1.1 has no built-in CG Gallery menu, so keep manual Ren\'Py saves if you want to rewatch artwork.</p>',
            "    </div>",
            '    <div data-filter-root>',
            '      <div class="filter-bar">',
            '        <div class="filter-field">',
            '          <label for="cg-search">Search CGs or Scene Label</label>',
            '          <input id="cg-search" type="search" placeholder="e.g. mirror, nbcomb, end2..." data-filter-search>',
            "        </div>",
            '        <div class="filter-field">',
            '          <label for="cg-cat">Unlock Type</label>',
            '          <select id="cg-cat" data-filter-cat>',
            f'            <option value="all">All ({counts["cg_count"]})</option>',
            f'            <option value="Guaranteed">Guaranteed ({counts["guaranteed_cg_count"]})</option>',
            f'            <option value="Ending-Exclusive">Ending-Exclusive ({counts["ending_cg_count"]})</option>',
            "          </select>",
            "        </div>",
            '        <div class="filter-field">',
            '          <label for="cg-sort">Sort Order</label>',
            '          <select id="cg-sort" data-filter-sort>',
            f'            <option value="order">Story Order (1–{counts["cg_count"]})</option>',
            '            <option value="name-asc">Name (A–Z)</option>',
            "          </select>",
            "        </div>",
            '        <button type="button" class="btn btn-secondary" data-filter-reset>Reset</button>',
            "      </div>",
            '      <div class="filter-meta">',
            f'        <span data-filter-count aria-live="polite">Showing {counts["cg_count"]} of {counts["cg_count"]} entries</span>',
            '        <span>Data: Larut v1.1 script.rpy &amp; screens.rpy</span>',
            "      </div>",
            '      <div class="table-wrap">',
            '        <table class="data-table">',
            "          <thead><tr><th>CG</th><th>Internal ID</th><th>Scene &amp; Act</th><th>Type</th><th>Requirement</th><th>Unlock / Save Note</th></tr></thead>",
            '          <tbody data-filter-body>',
            *rows,
            f'            <tr class="empty-row" hidden><td colspan="6">No CGs match your current filter. Click Reset to view all {counts["cg_count"]} scenes.</td></tr>',
            "          </tbody>",
            "        </table>",
            "      </div>",
            "    </div>",
            f'    <h2 id="cg-gallery-cards">All {counts["cg_count"]} CG Cards &amp; Visual Notes</h2>',
            f'    <p>Each card below previews the in-game artwork and links directly from the summary table above. For the ending-exclusive finale mirrors ({esc(counts["ending_cg_names"])}), use the <a href="/larut/endings/#dual-ending-save">Menu #{counts["last_scoring_num"]} dual-ending save method</a>.</p>',
            '    <div class="cg-grid">',
            *cards,
            "    </div>",
            faq_html,
            build_related(pages_cfg, counts, "cgs"),
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/cgs/index.html", body + "\n")


def build_characters(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/characters/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = f"Larut Characters Database: All {counts['char_count']} Cast Profiles & Lines"
    desc = (
        f"Filterable database of all {counts['char_count']} Larut characters: Kandita, Nyi Blorong, "
        f"Kanjeng Ratu Kidul, Pati Marjara & Jaka Aruwali with portraits and line counts."
    )
    bc_html, bc_schema = build_breadcrumbs("Characters Database", url, pages_cfg["site_url"])
    faq_html, faq_schema = build_faq_block(data["faqs"]["characters"], counts)

    factions = sorted({c["faction"] for c in data["characters"]})
    faction_opts = "\n".join(
        f'            <option value="{esc(f)}">{esc(f)} ({sum(1 for c in data["characters"] if c["faction"] == f)})</option>'
        for f in factions
    )

    rows = []
    cards = []
    for idx, ch in enumerate(data["characters"], 1):
        rows.append(
            f'          <tr data-slug="{esc(ch["slug"])}" data-name="{esc(ch["name"])}" data-cat="{esc(ch["faction"])}" data-lines="{ch["dialogue_lines"]}" data-order="{idx}">'
            f'<td><div class="cell-entity">{render_img(ch["icon"], "", fixed_size=(48, 48))}<a href="#profile-{esc(ch["slug"])}">{esc(ch["name"])}</a></div></td>'
            f'<td>{esc(ch["role"])}</td>'
            f'<td><span class="badge badge-gold">{esc(ch["faction"])}</span></td>'
            f'<td><strong>{ch["dialogue_lines"]}</strong></td>'
            f'<td><span class="color-swatch"><span class="color-dot" style="background:{esc(ch["name_color"])};"></span>{esc(ch["name_color"])}</span></td>'
            f'<td>{esc(ch["fate"])}</td>'
            f"</tr>"
        )
        cards.append(
            f'        <article class="profile-card" id="profile-{esc(ch["slug"])}">'
            f'<div class="profile-card-head">'
            f'{render_img(ch["icon"], f"Official in-game portrait of {ch["name"]} in Larut", fixed_size=(72, 72), lazy=True)}'
            f'<div><h3>{esc(ch["name"])}</h3><span class="role">{esc(ch["role"])} · {ch["dialogue_lines"]} spoken lines</span></div>'
            f"</div>"
            f'<p>{esc(ch["summary"])}</p>'
            f'<p><strong>Fate:</strong> {esc(ch["fate"])}</p>'
            f'<p><strong>Folklore Inspiration:</strong> {esc(ch["folklore_note"])}</p>'
            f"</article>"
        )

    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/frames/cg-nb.webp", theme_v, "", False, True, [bc_schema, faq_schema]),
            '<body class="larut-theme larut-guide" data-format="database">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            bc_html,
            f"    <h1>Larut Characters &amp; Cast Database (All {counts['char_count']} Named Roles)</h1>",
            f'    <p class="byline"><span>Larut Guide · Updated {esc(updated_date)} · {esc(data["meta"]["version"])}</span><span class="pill">{counts["char_count"]} Characters · Verified Script Line Counts</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Direct Answer</span>',
            f'      <p>Larut has <strong>{counts["char_count"]} named speaking characters</strong> defined in <code class="code-path">script.rpy</code>. <strong>Nyi Blorong</strong> holds the most spoken dialogue ({data["characters"][1]["dialogue_lines"]} lines), followed by protagonist <strong>Kandita / Nyi Roro Kidul</strong> ({data["characters"][0]["dialogue_lines"]} spoken lines plus full first-person narration) and <strong>Kanjeng Ratu Kidul</strong> ({data["characters"][2]["dialogue_lines"]} lines).</p>',
            "    </div>",
            '    <div data-filter-root>',
            '      <div class="filter-bar">',
            '        <div class="filter-field">',
            '          <label for="char-search">Search Character, Role, or Fate</label>',
            '          <input id="char-search" type="search" placeholder="e.g. Nyi Blorong, Pati Marjara..." data-filter-search>',
            "        </div>",
            '        <div class="filter-field">',
            '          <label for="char-cat">Faction</label>',
            '          <select id="char-cat" data-filter-cat>',
            f'            <option value="all">All Factions ({counts["char_count"]})</option>',
            faction_opts,
            "          </select>",
            "        </div>",
            '        <div class="filter-field">',
            '          <label for="char-sort">Sort By</label>',
            '          <select id="char-sort" data-filter-sort>',
            '            <option value="order">Default Roster</option>',
            '            <option value="lines-desc">Dialogue Lines (High to Low)</option>',
            '            <option value="name-asc">Name (A–Z)</option>',
            "          </select>",
            "        </div>",
            '        <button type="button" class="btn btn-secondary" data-filter-reset>Reset</button>',
            "      </div>",
            '      <div class="filter-meta">',
            f'        <span data-filter-count aria-live="polite">Showing {counts["char_count"]} of {counts["char_count"]} entries</span>',
            '        <span>Data: Larut v1.1 script.rpy character definitions</span>',
            "      </div>",
            '      <div class="table-wrap">',
            '        <table class="data-table">',
            "          <thead><tr><th>Character</th><th>Role</th><th>Faction</th><th>Lines</th><th>Name Color</th><th>Story Fate</th></tr></thead>",
            '          <tbody data-filter-body>',
            *rows,
            f'            <tr class="empty-row" hidden><td colspan="6">No characters match your search. Click Reset to view all {counts["char_count"]} cast members.</td></tr>',
            "          </tbody>",
            "        </table>",
            "      </div>",
            "    </div>",
            f'    <h2 id="character-profiles">All {counts["char_count"]} Character Profiles &amp; Folklore Roots</h2>',
            '    <p>Select any cast member in the table above to jump straight to their lore profile below, or read the full <a href="/larut/folklore/">Nyi Roro Kidul folklore comparison</a>.</p>',
            '    <div class="profile-grid">',
            *cards,
            "    </div>",
            faq_html,
            build_related(pages_cfg, counts, "characters"),
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/characters/index.html", body + "\n")


def build_folklore(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/folklore/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = "Larut Story Explained & Nyi Roro Kidul Folklore Guide"
    desc = (
        "Larut story explained and Nyi Roro Kidul folklore guide: why Kanjeng Ratu Kidul and Kandita are two generations "
        "and what truly collapsed the South Sea court."
    )
    bc_html, bc_schema = build_breadcrumbs("Story & Folklore", url, pages_cfg["site_url"])
    faq_html, faq_schema = build_faq_block(data["faqs"]["folklore"], counts)

    comp_rows = []
    for item in data["folklore_comparisons"]:
        comp_rows.append(
            f"          <tr>"
            f'<td><strong>{esc(item["aspect"])}</strong></td>'
            f'<td>{esc(item["folklore"])}</td>'
            f'<td>{esc(item["larut"])}</td>'
            f"</tr>"
        )

    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/frames/scene-dialogue-beach.webp", theme_v, "", False, True, [bc_schema, faq_schema]),
            '<body class="larut-theme larut-guide" data-format="other">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            bc_html,
            "    <h1>Larut Story Explained &amp; Nyi Roro Kidul Folklore</h1>",
            f'    <p class="byline"><span>Larut Guide · Updated {esc(updated_date)} · {esc(data["meta"]["version"])}</span><span class="pill">Full Spoilers · Myth vs. Retelling</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Direct Answer</span>',
            '      <p><strong>Larut</strong> reimagines Indonesia\'s Southern Sea legend as a two-generation psychological tragedy. Instead of making Kandita the original ocean goddess, the game casts <strong>Kanjeng Ratu Kidul</strong> as the reigning Queen who rescues exiled human princess <strong>Kandita</strong>, renames her <strong>Nyi Roro Kidul</strong>, and ultimately abdicates after Kandita\'s paranoid devotion destroys her three closest allies—leaving Kandita alone on the throne.</p>',
            "    </div>",
            '    <h2 id="story-timeline">5-Step Story Timeline: How the Court Fell</h2>',
            '    <nav class="toc-bar" aria-label="On this page">',
            '      <a href="#story-timeline">5-Step Story Timeline</a>',
            '      <a href="#myth-vs-game">Folklore vs. Larut Table</a>',
            '      <a href="#why-court-fell">Why the Kingdom Really Collapsed</a>',
            '      <a href="#title-meaning">Symbolism of "Larut" &amp; Mirrors</a>',
            '      <a href="#faq">FAQ</a>',
            "    </nav>",
            '    <ol class="step-list">',
            '      <li><strong>Human Exile (<code class="code-path">start</code>):</strong> Kandita\'s stepmother uses a shaman\'s curse and a staged confrontation to convince the King to banish his scarred daughter to the South Sea coast.</li>',
            '      <li><strong>Rescue &amp; Renaming (<code class="code-path">beachmeet</code> → <code class="code-path">healscar</code>):</strong> Kanjeng Ratu Kidul heals Kandita\'s face, offers her unconditional safety as a lady-in-waiting, and bestows the name Nyi Roro Kidul.</li>',
            '      <li><strong>First Fatal Misreading (<code class="code-path">pmconfront</code>):</strong> Overhearing veteran minister Pati Marjara argue bluntly with the Queen, Kandita mistakes administrative candor for treason and kills him—unknowingly removing the leader holding back regional rebels.</li>',
            '      <li><strong>Collapse of Diplomacy (<code class="code-path">jaconfront</code>):</strong> With the realm weakened, rival lord Jaka Aruwali negotiates a territorial marriage lifeline with the Queen. Blinded by possessiveness, Kandita slays him as well.</li>',
            '      <li><strong>Final Betrayal &amp; Abdication (<code class="code-path">nbconfront</code> → Finale):</strong> Because Nyi Blorong keeps leaving the palace to contain the fallout Kandita caused, Kandita assumes abandonment and murders her only true friend. Unable to look at Kandita the same way, Kanjeng Ratu Kidul abdicates, passing the throne to Nyi Roro Kidul.</li>',
            "    </ol>",
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/scene-dialogue-beach.webp", "In-game beach encounter showing Kanjeng Ratu Kidul comforting Kandita with dialogue text box")}',
            '      <figcaption>The shoreline rescue in beachmeet sets up Kandita\'s lifelong debt to Kanjeng Ratu Kidul.</figcaption>',
            "    </figure>",
            '    <h2 id="myth-vs-game">Indonesian Folklore vs. Larut Adaptation</h2>',
            '    <div class="table-wrap">',
            '      <table class="data-table">',
            "        <thead><tr><th>Element</th><th>Traditional Javanese / Sundanese Folklore</th><th>How Larut Reimagines It</th></tr></thead>",
            "        <tbody>",
            *comp_rows,
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/scene-palace-hall.webp", "Wayang-patterned wooden interior of the South Sea Palace main hall in Larut", lazy=True)}',
            '      <figcaption>The South Sea Palace blends carved Javanese pendopo architecture with dark wayang silhouettes.</figcaption>',
            "    </figure>",
            '    <h2 id="why-court-fell">Why the South Sea Court Really Collapsed</h2>',
            '    <p>Players who skip the five <a href="/larut/choices/">Listen / Ask choices</a> only see monsters threatening a gentle queen. Listening reveals a grim cause-and-effect chain: Pati Marjara was the palace\'s administrative pillar keeping rebels suppressed and resources balanced; Jaka Aruwali\'s courtship was a pragmatic pact negotiated because Pati Marjara\'s sudden death left the court exposed; and Nyi Blorong hid Kandita\'s guilt out of empathy while desperately putting out fires across the kingdom.</p>',
            '    <h2 id="title-meaning">Symbolism of the Title "Larut" and Broken Mirrors</h2>',
            '    <p>In Indonesian, <em>larut</em> means both dissolving into water and sinking deep into the night. Visually, the game tracks Kandita\'s dissolution through three mirror CGs—the intact mirror of <code class="code-path">cg mirror1</code>, the cold cracked glass of <code class="code-path">CG end1</code> (No Remorse), and the violently shattered reflection of <code class="code-path">CG end2</code> (Remorse). Compare all three in the <a href="/larut/cgs/">all 9 CGs guide</a> or inspect every <a href="/larut/characters/">character profile</a>.</p>',
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/cg-meet.webp", "Full wayang illustration of Kandita meeting Kanjeng Ratu Kidul under a crimson moonlit arch", lazy=True)}',
            '      <figcaption>Wayang silhouette styling contrasts Kandita\'s shadow-like vulnerability against Kanjeng Ratu Kidul\'s radiant emerald presence.</figcaption>',
            "    </figure>",
            faq_html,
            build_related(pages_cfg, counts, "folklore"),
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/folklore/index.html", body + "\n")


def build_download(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/download/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = f"Larut Download, Android APK & Save File Fixes ({data['meta']['version']})"
    desc = (
        "Download Larut v1.1 for PC, Mac, Linux, or the 145 MB Android APK on itch.io, "
        "plus Larut-1719989986 save paths, web lag fixes, and title reset steps."
    )
    bc_html, bc_schema = build_breadcrumbs("Download & Fixes", url, pages_cfg["site_url"])
    faq_html, faq_schema = build_faq_block(data["faqs"]["download"], counts)

    pkg_rows = []
    for p in data["packages"]:
        pkg_rows.append(
            f"          <tr>"
            f'<td><code class="code-path">{esc(p["filename"])}</code></td>'
            f'<td><strong>{esc(p["platform"])}</strong></td>'
            f'<td>{p["size_mb"]} MB</td>'
            f'<td>{esc(p["price"])}</td>'
            f'<td>{esc(p["notes"])}</td>'
            f"</tr>"
        )

    fix_rows = []
    for t in data["troubleshooting"]:
        fix_rows.append(
            f"          <tr>"
            f'<td><strong>{esc(t["symptom"])}</strong></td>'
            f'<td>{esc(t["cause"])}</td>'
            f'<td>{esc(t["fix"])}</td>'
            f"</tr>"
        )

    meta = data["meta"]
    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/store-ui/itch-downloads.webp", theme_v, "", False, True, [bc_schema, faq_schema]),
            '<body class="larut-theme larut-guide" data-format="platform">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            bc_html,
            f"    <h1>Larut Download, Android APK &amp; Save File Fixes ({esc(meta['version'])})</h1>",
            f'    <p class="byline"><span>Larut Guide · Updated {esc(updated_date)} · {esc(meta["version"])}</span><span class="pill">{counts["pkg_count"]} Official itch.io Files · Free</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Direct Answer</span>',
            f'      <p>Download <strong>Larut {esc(meta["version"])}</strong> free from <a href="{esc(meta["itch_url"])}" target="_blank" rel="noopener noreferrer">Senja Games on itch.io</a> (no Steam store page is listed as of {esc(updated_date)}). Skip the unoptimized HTML5 web player if possible—grab the <strong>128 MB Windows</strong>, <strong>135 MB macOS</strong>, <strong>121 MB Linux</strong>, or <strong>145 MB Android APK</strong> build for full audio and touch-scaled UI. Save files live in <code class="code-path">{esc(meta["save_directory"])}</code>.</p>',
            "    </div>",
            '    <div class="table-wrap">',
            '      <table class="data-table">',
            "        <thead><tr><th>Official Package</th><th>Platform</th><th>Size</th><th>Price</th><th>Recommended Use</th></tr></thead>",
            "        <tbody>",
            *pkg_rows,
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/store-ui/itch-downloads.webp", "Official itch.io download list for Larut v1.1 showing Linux, macOS, PC, Windows, Android APK, Presskit, and Artbook packages")}',
            '      <figcaption>Verified v1.1 file list on senjagames.itch.io/larut, including the 145 MB Android APK and optional $3+ Artbook and BG Set.</figcaption>',
            "    </figure>",
            '    <nav class="toc-bar" aria-label="On this page">',
            '      <a href="#android-apk">Android APK Install</a>',
            '      <a href="#save-paths">Save Paths &amp; Title Reset</a>',
            '      <a href="#troubleshooting">Common Issues &amp; Fixes</a>',
            '      <a href="#artbook-info">Artbook &amp; Presskit</a>',
            '      <a href="#faq">FAQ</a>',
            "    </nav>",
            '    <h2 id="android-apk">How to Install the Official Larut Android APK</h2>',
            '    <p>Introduced in the <a href="' + esc(meta["devlog_v11_url"]) + '" target="_blank" rel="noopener noreferrer">v1.1 release notes</a>, the Android APK ships with enlarged textboxes, bigger buttons, and larger dialogue fonts designed specifically for touchscreens.</p>',
            '    <ol class="step-list">',
            '      <li>Open <code class="code-path">senjagames.itch.io/larut</code> on your Android device and download <code class="code-path">senjagamestudio.larut-1.1-1730658133-release.apk</code> (145 MB).</li>',
            '      <li>Tap the downloaded file in your browser or file manager. When Android prompts a security warning, enable <strong>Install unknown apps</strong> for that browser.</li>',
            '      <li>Complete the installation, launch <strong>Larut</strong>, and turn <strong>Install unknown apps</strong> back off in Android Settings.</li>',
            "    </ol>",
            '    <h2 id="save-paths">Exact Ren\'Py Save Paths &amp; How to Reset the Main Menu</h2>',
            '    <p>Larut uses <code class="code-path">config.save_directory = "Larut-1719989986"</code> in <code class="code-path">options.rpy</code>. Back up your saves or delete the <code class="code-path">persistent</code> file inside these folders to reset the shattered Act II title screen back to the intact sunset sea window:</p>',
            '    <ul class="step-list">',
            '      <li><strong>Windows:</strong> <code class="code-path">%APPDATA%\\RenPy\\Larut-1719989986</code></li>',
            '      <li><strong>macOS:</strong> <code class="code-path">~/Library/RenPy/Larut-1719989986</code></li>',
            '      <li><strong>Linux:</strong> <code class="code-path">~/.renpy/Larut-1719989986</code></li>',
            "    </ul>",
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/main-menu-shift.webp", "Comparison showing how deleting the persistent file in Larut-1719989986 restores the intact sunset title window", lazy=True)}',
            '      <figcaption>Removing the persistent file resets persistent.end to False so the main menu returns to the intact sunset window.</figcaption>',
            "    </figure>",
            '    <h2 id="troubleshooting">Common Issues &amp; Verified Fixes</h2>',
            '    <div class="table-wrap">',
            '      <table class="data-table">',
            "        <thead><tr><th>Symptom</th><th>Cause</th><th>Verified Fix</th></tr></thead>",
            "        <tbody>",
            *fix_rows,
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <h2 id="artbook-info">Optional $3+ Artbook, BG Set &amp; Free Presskit</h2>',
            '    <p>Donating <strong>$3 USD or more</strong> on itch.io unlocks <code class="code-path">Larut Artbook and BG Set.zip</code> (66 MB), containing a 20+ page developer artbook with concept sketches, character notes, and 1080p desktop wallpapers. Creators covering the game can also grab the free 102 MB <code class="code-path">LarutPresskit.zip</code> directly from the download section.</p>',
            '    <figure class="guide-figure">',
            f'      {render_img("/assets/larut/frames/scene-palace-beach.webp", "16:9 South Sea coastline background from Larut v1.1 featuring stylized Javanese waves and foliage", lazy=True)}',
            '      <figcaption>Daytime South Sea beach artwork from Larut v1.1, representing the visual style expanded in the optional 1080p Background Set.</figcaption>',
            "    </figure>",
            faq_html,
            build_related(pages_cfg, counts, "download"),
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/download/index.html", body + "\n")


def build_about(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/about/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = "About This Larut Guide | LoveMoney Game"
    desc = "Editorial scope, verification method, and unofficial fan guide disclosure for the Larut section on lovemoneygame.cc."
    meta = data["meta"]
    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/promo/larut-hero.webp", theme_v, "", False, False, []),
            '<body class="larut-theme larut-guide" data-format="other">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            "    <h1>About This Larut Guide</h1>",
            f'    <p class="byline"><span>Larut Section on lovemoneygame.cc · Updated {esc(updated_date)} · Verified against {esc(meta["version"])}</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Unofficial Fan Resource</span>',
            '      <p>This Larut section is an independent, unofficial fan guide hosted on <strong>lovemoneygame.cc</strong>. It is not affiliated with, sponsored by, or endorsed by <strong>Senja Games</strong>. All game artwork, character designs, and narrative concepts belong to their respective creators.</p>',
            "    </div>",
            "    <h2>How We Verify Larut Data</h2>",
            f'    <p>Every ending threshold (<code class="code-path">remorse &gt;= {counts["remorse_threshold"]}</code>), choice consequence across all {counts["choice_menu_count"]} menus, CG trigger across all {counts["cg_count"]} scenes, spoken dialogue count for all {counts["char_count"]} named characters, and Ren\'Py save path (<code class="code-path">{esc(meta["save_directory"])}</code>) is verified directly against the official released <strong>{esc(meta["version"])}</strong> game files and official itch.io release notes.</p>',
            "    <h2>What This Section Covers</h2>",
            '    <ul class="step-list">',
            f'      <li><a href="/larut/endings/">Endings &amp; Remorse Guide</a> — Exact thresholds, interactive calculator, single-save dual-ending route, and hidden title screen shift.</li>',
            f'      <li><a href="/larut/choices/">Choices &amp; Walkthrough</a> — All {counts["scene_count"]} script scenes and {counts["choice_menu_count"]} decision menus with Listen vs. Leave consequences.</li>',
            f'      <li><a href="/larut/cgs/">All {counts["cg_count"]} CGs Guide</a> — Filterable table of guaranteed and ending-exclusive artwork with save tips.</li>',
            f'      <li><a href="/larut/characters/">Characters Database</a> — All {counts["char_count"]} named roles, script dialogue counts, official colors, and folklore roots.</li>',
            '      <li><a href="/larut/folklore/">Story &amp; Folklore</a> — Breakdown of how Larut adapts Nyi Roro Kidul and Kanjeng Ratu Kidul mythology.</li>',
            f'      <li><a href="/larut/download/">Download &amp; Fixes</a> — All {counts["pkg_count"]} official v1.1 itch.io downloads, Android APK install steps, and save folder troubleshooting.</li>',
            "    </ul>",
            "    <h2>Corrections &amp; Updates</h2>",
            f'    <p>If Senja Games releases a new build, adds a CG Gallery, or launches on a new storefront, let us know via the <a href="/larut/contact/">Larut Contact page</a> so we can re-verify affected tables and dates.</p>',
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/about/index.html", body + "\n")


def build_contact(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    url = "/larut/contact/"
    canonical = f"{pages_cfg['site_url']}{url}"
    title = "Contact the Larut Guide Team | LoveMoney Game"
    desc = "Report outdated Larut v1.1 build details, broken links, or corrections for the unofficial Larut guide on lovemoneygame.cc."
    email = data["meta"]["contact_email"]
    body = "\n".join(
        [
            build_head(title, desc, canonical, "/assets/larut/promo/larut-hero.webp", theme_v, "", False, False, []),
            '<body class="larut-theme larut-guide" data-format="other">',
            build_header(pages_cfg, url),
            '  <main id="main-content" class="guide-main">',
            "    <h1>Contact the Larut Guide Team</h1>",
            f'    <p class="byline"><span>Larut Section on lovemoneygame.cc · Updated {esc(updated_date)}</span></p>',
            '    <div class="answer-box">',
            '      <span class="answer-label">Editorial Contact</span>',
            f'      <p>Email corrections, patch alerts, or broken-link reports to <a href="mailto:{esc(email)}">{esc(email)}</a>. Please include the page URL and the game version you are playing.</p>',
            "    </div>",
            "    <h2>Helpful Reports to Send</h2>",
            '    <ul class="step-list">',
            "      <li>New Larut version updates, Steam release announcements, or language additions on itch.io.</li>",
            "      <li>Corrections to choice wording, CG unlock notes, Android APK installation details, or save directory paths.</li>",
            "      <li>Attribution or asset takedown requests from rights holders.</li>",
            "    </ul>",
            "    <h2>Developer Support Boundary</h2>",
            '    <p>This site is an unofficial fan guide and cannot assist with itch.io purchase receipts or Artbook download keys. For official $3+ Artbook payment support, contact Senja Games directly using the email listed on their official itch.io devlog.</p>',
            "  </main>",
            build_footer(pages_cfg, counts),
            f'  <script defer src="/assets/larut/larut-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("larut/contact/index.html", body + "\n")


def detect_newline(path: Path) -> bytes:
    raw = path.read_bytes()
    return b"\r\n" if b"\r\n" in raw else b"\n"


def write_preserving_eol(path: Path, text_lf: str, newline: bytes):
    clean = "\n".join(line.rstrip() for line in text_lf.replace("\r\n", "\n").split("\n"))
    if not clean.endswith("\n"):
        clean += "\n"
    data = clean.encode("utf-8")
    if newline == b"\r\n":
        data = data.replace(b"\n", b"\r\n")
    path.write_bytes(data)


def upsert_prefix_list(existing: list, prefix: str, new_items: list) -> list:
    """In-place order-preserving upsert for a game's entries inside a shared list."""
    indices = [i for i, item in enumerate(existing) if item.startswith(prefix)]
    filtered = [item for item in existing if not item.startswith(prefix)]
    if indices:
        insert_at = indices[0]
        return filtered[:insert_at] + list(new_items) + filtered[insert_at:]
    return filtered + list(new_items)


def sync_integrations(pages_cfg: dict, js_v: str):
    cfg_path = ROOT / "config" / "integrations.json"
    newline = detect_newline(cfg_path)
    cfg = json.loads(cfg_path.read_bytes().decode("utf-8"))

    content_files = sorted(p["file"] for p in pages_cfg["pages"] if not p.get("plain"))
    all_files = sorted(p["file"] for p in pages_cfg["pages"])

    for item in cfg["integrations"]:
        if item["id"] in ("existing-script-000", "existing-script-001", "existing-script-010"):
            item["include"] = upsert_prefix_list(item["include"], "larut/", content_files)

    larut_js_rule = {
        "id": "larut-hub-js",
        "enabled": True,
        "authorization": "2026-12-24 Larut GAME_HUB launch: local mobile navigation, remorse ending calculator, and database filter script.",
        "include": all_files,
        "exclude": [],
        "checks": [
            {
                "attrs": {"src": f"/assets/larut/larut-hub.js?v={js_v}"},
                "boolean_attrs": ["defer"],
                "count": 1,
                "location": "body",
                "tag": "script",
            }
        ],
    }

    replaced = False
    for idx, item in enumerate(cfg["integrations"]):
        if item["id"] == "larut-hub-js":
            cfg["integrations"][idx] = larut_js_rule
            replaced = True
            break
    if not replaced:
        cfg["integrations"].append(larut_js_rule)

    out_text = json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"
    write_preserving_eol(cfg_path, out_text, newline)


def sync_sitemap(pages_cfg: dict, updated_date: str):
    sm_path = ROOT / "sitemap.xml"
    newline = detect_newline(sm_path)
    raw_lf = sm_path.read_bytes().decode("utf-8").replace("\r\n", "\n")

    blocks = []
    for p in pages_cfg["pages"]:
        loc = f"{pages_cfg['site_url']}{p['url']}"
        prio = "0.9" if p["slug"] == "" else ("0.5" if p.get("plain") else "0.8")
        blocks.append(
            f"  <url>\n"
            f"    <loc>{loc}</loc>\n"
            f"    <lastmod>{updated_date}</lastmod>\n"
            f"    <changefreq>monthly</changefreq>\n"
            f"    <priority>{prio}</priority>\n"
            f"  </url>"
        )
    larut_block = "\n".join(blocks)

    existing_pat = re.compile(r"  <url>\s*<loc>https://lovemoneygame\.cc/larut/[^<]*</loc>[\s\S]*?</url>\n?")
    first_match = existing_pat.search(raw_lf)
    if first_match:
        start_pos = first_match.start()
        cleaned = existing_pat.sub("", raw_lf)
        # Re-insert at original start index safely
        insert_pos = min(start_pos, cleaned.index("</urlset>"))
        updated = cleaned[:insert_pos] + larut_block + "\n" + cleaned[insert_pos:]
    else:
        if "</urlset>" not in raw_lf:
            raise RuntimeError("sitemap.xml missing </urlset>")
        updated = raw_lf.replace("</urlset>", larut_block + "\n</urlset>", 1)
    write_preserving_eol(sm_path, updated, newline)


def sync_privacy():
    p_path = ROOT / "privacy" / "index.html"
    newline = detect_newline(p_path)
    raw_lf = p_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    section = (
        '<section id="larut"><h2>Larut Section</h2>'
        "<p>Content pages under /larut/ inherit the site Google Analytics (G-F98FBQ2ZGS) and "
        "Google AdSense (pub-8830315294299920) loaders plus a local script (larut-hub.js) for "
        "mobile navigation, the remorse ending calculator, and database filtering. The "
        "/larut/about/ and /larut/contact/ pages carry no ad or analytics scripts. External links "
        "to Senja Games on itch.io and the official trailer on YouTube are governed by those "
        "sites' privacy policies.</p></section>"
    )
    pat = re.compile(r'<section id="larut">[\s\S]*?</section>')
    if pat.search(raw_lf):
        updated = pat.sub(section, raw_lf, count=1)
    elif "</main>" in raw_lf:
        updated = raw_lf.replace("</main>", section + "</main>", 1)
    else:
        raise RuntimeError("privacy/index.html missing </main>")
    write_preserving_eol(p_path, updated, newline)


def sync_home_more_games(counts: dict):
    """Upsert the Larut entry in data/more-games.json in place and re-render #more-games in index.html."""
    entry = {
        "slug": "larut",
        "href": "/larut/",
        "icon": "/assets/larut/icons/nav-download.webp",
        "title": "Larut Guide & Wiki",
        "desc": (
            f"All {counts['ending_count']} endings (remorse >= {counts['remorse_threshold']}), "
            f"{counts['choice_menu_count']} choices, {counts['cg_count']} CGs, "
            f"{counts['char_count']} characters & Android APK."
        ),
    }
    upsert_more_game(ROOT, entry)


def verify_worker_isolation():
    w_path = ROOT / "_worker.js"
    raw_lf = w_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    if not re.search(r"scripts\|config\|data\|_private", raw_lf):
        raise RuntimeError("_worker.js missing isolation for scripts|config|data|_private")


def render_all(pages_cfg: dict, data: dict, theme_v: str, hub_v: str, js_v: str, updated_date: str):
    counts = compute_counts(data)
    outputs = [
        build_hub(pages_cfg, data, counts, theme_v, hub_v, js_v, updated_date),
        build_endings(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_choices(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_cgs(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_characters(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_folklore(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_download(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_about(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_contact(pages_cfg, data, counts, theme_v, js_v, updated_date),
    ]
    return counts, outputs


def run_self_test():
    """In-memory single-source-of-truth mutation & section-scoped assertion tests."""
    pages_cfg = json.loads(PAGES_JSON.read_bytes().decode("utf-8"))
    data = json.loads(DATA_JSON.read_bytes().decode("utf-8"))
    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "larut-hub.js")
    updated = data["updated"]

    # 1. Baseline JSON-LD parsing & section-scoped count checks
    counts, outputs = render_all(pages_cfg, data, theme_v, hub_v, js_v, updated)
    by_file = dict(outputs)
    for rel, content in outputs:
        for raw_ld in re.findall(r'<script type="application/ld\+json">(.*?)</script>', content, re.S):
            if "<" in raw_ld:
                raise RuntimeError(f"Unescaped '<' in JSON-LD of {rel}")
            json.loads(raw_ld)

    # 2. In-memory mutation test: change threshold to 4 and drop 1 character, 1 CG, and 1 scoring choice
    mut_data = copy.deepcopy(data)
    mut_data["meta"]["remorse_threshold"] = 4
    mut_data["characters"].pop()
    mut_data["cgs"].pop()
    mut_data["choices"].pop()
    mut_counts, mut_outputs = render_all(pages_cfg, mut_data, theme_v, hub_v, js_v, updated)
    mut_by_file = dict(mut_outputs)

    if mut_counts["char_count"] != counts["char_count"] - 1:
        raise RuntimeError("Character count did not decrement on mutation")
    if mut_counts["cg_count"] != counts["cg_count"] - 1:
        raise RuntimeError("CG count did not decrement on mutation")
    if mut_counts["choice_menu_count"] != counts["choice_menu_count"] - 1:
        raise RuntimeError("Choice count did not decrement on mutation")
    if mut_counts["remorse_threshold"] != 4:
        raise RuntimeError("Remorse threshold mutation failed")

    char_html = mut_by_file["larut/characters/index.html"]
    m_desc = re.search(r'<meta name="description" content="([^"]+)"', char_html)
    if not m_desc or f"all {mut_counts['char_count']} Larut characters" not in m_desc.group(1):
        raise RuntimeError("Characters meta description failed dynamic count mutation")
    m_ans = re.search(r'<div class="answer-box">([\s\S]*?)</div>', char_html)
    if not m_ans or f"<strong>{mut_counts['char_count']} named speaking characters</strong>" not in m_ans.group(1):
        raise RuntimeError("Characters answer-box failed dynamic count mutation")
    if f"Showing {mut_counts['char_count']} of {mut_counts['char_count']} entries" not in char_html:
        raise RuntimeError("Characters table count failed dynamic count mutation")
    if f"view all {mut_counts['char_count']} cast members" not in char_html:
        raise RuntimeError("Characters empty row failed dynamic count mutation")

    cg_html = mut_by_file["larut/cgs/index.html"]
    m_cg_desc = re.search(r'<meta name="description" content="([^"]+)"', cg_html)
    if not m_cg_desc or f"all {mut_counts['cg_count']} wayang CGs" not in m_cg_desc.group(1):
        raise RuntimeError("CG meta description failed dynamic count mutation")
    if f"All {mut_counts['cg_count']} CGs Guide" not in cg_html:
        raise RuntimeError("CG breadcrumb failed dynamic count mutation")
    if f"view all {mut_counts['cg_count']} scenes" not in cg_html:
        raise RuntimeError("CG empty row failed dynamic count mutation")

    end_html = mut_by_file["larut/endings/index.html"]
    if 'data-remorse-threshold="4"' not in end_html or "remorse &gt;= 4 Cutoff" not in end_html:
        raise RuntimeError("Endings calculator threshold failed dynamic mutation")
    if "when remorse is 4 or higher" not in end_html:
        raise RuntimeError("Endings hero figure alt failed dynamic threshold mutation")
    if f"Menu #{mut_counts['last_scoring_num']}" not in end_html or "Menu #7" in end_html:
        raise RuntimeError("Endings dual-ending steps still referenced deleted Menu #7")
    if f"all {mut_counts['choice_menu_count']} choices walkthrough" not in end_html:
        raise RuntimeError("Endings choices link failed dynamic count mutation")
    if f"finish with {mut_counts['remorse_count']}/{mut_counts['remorse_count']}" not in end_html:
        raise RuntimeError("Endings alternate route failed dynamic max score mutation")
    m_alt = re.search(r'<div class="callout">([\s\S]*?)</div>', end_html)
    if not m_alt:
        raise RuntimeError("Endings alternate route callout missing")
    alt_menus = re.findall(r"at Menu #(\d+)", m_alt.group(1))
    if len(alt_menus) != len(set(alt_menus)) or not alt_menus:
        raise RuntimeError(f"Endings alternate route has duplicate/empty menus: {alt_menus}")

    m_cg_faq = re.search(r'<section id="faq"[\s\S]*?</section>', cg_html)
    if not m_cg_faq or "remorse 4 or higher" not in m_cg_faq.group(0) or "CG end2" in m_cg_faq.group(0):
        raise RuntimeError("CG FAQ failed dynamic threshold or deleted CG end2 mutation")

    hub_html = mut_by_file["larut/index.html"]
    if f"All {mut_counts['char_count']} Characters Database" not in hub_html:
        raise RuntimeError("Hub task card failed dynamic character count mutation")
    if f"All {mut_counts['cg_count']} CGs &amp; Unlock Table" not in hub_html:
        raise RuntimeError("Hub task card failed dynamic CG count mutation")
    if f"All {mut_counts['choice_menu_count']} Choices Walkthrough" not in hub_html:
        raise RuntimeError("Hub CTA failed dynamic choice count mutation")
    if "remorse &gt;= 4 cutoff" not in hub_html:
        raise RuntimeError("Hub latest_updates / factbar failed dynamic threshold mutation")
    m_hub_faq = re.search(r'<section id="faq"[\s\S]*?</section>', hub_html)
    if not m_hub_faq or f"4 or higher out of {mut_counts['remorse_count']}" not in m_hub_faq.group(0):
        raise RuntimeError("Hub FAQ failed dynamic threshold/max mutation")

    about_html = mut_by_file["larut/about/index.html"]
    if "1-minute" in about_html or f"All {mut_counts['cg_count']} CGs Guide" not in about_html:
        raise RuntimeError("About page failed dynamic count or wording check")

    # 3. In-place list upsert order preservation test
    sample = ["a/1.html", "larut/old.html", "b/2.html"]
    res = upsert_prefix_list(sample, "larut/", ["larut/new1.html", "larut/new2.html"])
    if res != ["a/1.html", "larut/new1.html", "larut/new2.html", "b/2.html"]:
        raise RuntimeError(f"In-place upsert failed order preservation: {res}")

    print("SELF-TEST PASSED (JSON-LD, mutation propagation, section-scoped counts, in-place upsert)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of-updated", action="store_true", help="Anchor dates to data.updated for deterministic CI")
    parser.add_argument("--self-test", action="store_true", help="Run in-memory mutation & schema tests without writing files")
    args = parser.parse_args()

    verify_ga4_hash()
    verify_worker_isolation()
    if args.self_test:
        run_self_test()
        return

    pages_cfg = json.loads(PAGES_JSON.read_bytes().decode("utf-8"))
    data = json.loads(DATA_JSON.read_bytes().decode("utf-8"))
    updated_date = data["updated"] if args.as_of_updated else pages_cfg["updated"]

    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "larut-hub.js")

    counts, outputs = render_all(pages_cfg, data, theme_v, hub_v, js_v, updated_date)
    for rel_file, content in outputs:
        out_path = ROOT / rel_file
        out_path.parent.mkdir(parents=True, exist_ok=True)
        clean = "\n".join(line.rstrip() for line in content.replace("\r\n", "\n").split("\n"))
        if not clean.endswith("\n"):
            clean += "\n"
        out_path.write_bytes(clean.encode("utf-8"))
        print(f"WROTE {rel_file} ({len(clean)} chars)")

    sync_integrations(pages_cfg, js_v)
    sync_sitemap(pages_cfg, updated_date)
    sync_privacy()
    sync_home_more_games(counts)
    print(f"Synced integrations, sitemap, privacy, and #more-games (v={theme_v}/{hub_v}/{js_v})")


if __name__ == "__main__":
    main()
