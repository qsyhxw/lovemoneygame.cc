"""Deterministic zero-dependency static generator for the Ragdoll Prison Sandbox GAME_HUB on lovemoneygame.cc."""
import argparse
import copy
import datetime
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
PAGES_JSON = ROOT / "data" / "ragdoll-prison-sandbox-pages.json"
DATA_JSON = ROOT / "data" / "ragdoll-prison-sandbox-data.json"
ASSETS_DIR = ROOT / "assets" / "ragdoll-prison-sandbox"

ADSENSE_SRC = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-8830315294299920"
GA4_SRC = "https://www.googletagmanager.com/gtag/js?id=G-F98FBQ2ZGS"
GA4_INLINE = """window.dataLayer = window.dataLayer || [];
    function gtag() { dataLayer.push(arguments); }
    gtag('js', new Date());
    gtag('config', 'G-F98FBQ2ZGS');"""
EXPECTED_GA4_SHA = "8229b0fdcaae360d0901806b926c9e14b524af14643ffa185848ee36984b24cd"
CONTACT_EMAIL = "contact@megabonk.org"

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
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", raw[16:24])
        return w, h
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


def parse_utc_instant(ts: str) -> datetime.datetime:
    s = str(ts).strip()
    if len(s) == 10 and re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return datetime.datetime.fromisoformat(s + "T00:00:00+00:00")
    s_norm = s.replace(" ", "T")
    if s_norm.endswith("Z") or s_norm.endswith("z"):
        s_norm = s_norm[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(s_norm)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def filter_codes_as_of(codes_cfg: dict, as_of_iso: str):
    """Dual-clock UTC code filter: validates added lower bound, expires_at upper bound, and historical expired retention."""
    as_of_dt = parse_utc_instant(as_of_iso)
    as_of_day = as_of_dt.date()
    system_live = bool(codes_cfg.get("system_live", False))

    active_out = []
    expired_out = []

    if system_live:
        for c in codes_cfg.get("active", []):
            added_raw = c.get("added")
            if added_raw:
                if len(str(added_raw).strip()) == 10:
                    if datetime.date.fromisoformat(str(added_raw).strip()) > as_of_day:
                        continue
                else:
                    if parse_utc_instant(added_raw) > as_of_dt:
                        continue
            exp_raw = c.get("expires_at")
            if exp_raw:
                if parse_utc_instant(exp_raw) <= as_of_dt:
                    expired_out.append(c)
                    continue
            item = dict(c)
            rev_raw = c.get("review_by")
            if rev_raw:
                rev_day = parse_utc_instant(rev_raw).date()
                item["needs_review"] = as_of_day > rev_day
            else:
                item["needs_review"] = False
            active_out.append(item)

    for c in codes_cfg.get("expired", []):
        added_raw = c.get("added")
        if added_raw and parse_utc_instant(added_raw).date() > as_of_day:
            continue
        exp_on = c.get("expired_on")
        if exp_on and parse_utc_instant(exp_on).date() > as_of_day:
            continue
        expired_out.append(c)

    return system_live, active_out, expired_out


def compute_counts(data: dict, as_of_iso: str) -> dict:
    badges = data["badges"]
    rarest = min(badges, key=lambda b: float(b["rarity_pct"])) if badges else {"name": "None", "rarity_pct": 0.0}
    system_live, active_codes, expired_codes = filter_codes_as_of(data["codes"], as_of_iso)
    meta = data["meta"]
    total_votes = int(meta["upvotes"]) + int(meta["downvotes"])
    like_ratio = round((int(meta["upvotes"]) / total_votes) * 100, 1) if total_votes else 0.0
    return {
        "badge_count": len(badges),
        "rarest_badge_name": rarest["name"],
        "rarest_badge_pct": f"{float(rarest['rarity_pct']):.1f}",
        "active_code_count": len(active_codes),
        "expired_code_count": len(expired_codes),
        "wrong_code_count": len(data["codes"].get("wrong_game_codes", [])),
        "codes_system_live": system_live,
        "role_count": len(data["roles"]),
        "item_count": len(data["sandbox_items"]),
        "similar_count": len(data["similar_games"]),
        "trend_days": len(data["daily_trend"]),
        "track_count": len(data["soundtrack"]),
        "game_passes_count": int(meta["game_passes_count"]),
        "max_players": int(meta["max_players"]),
        "last_updated_date": meta["last_updated_date"],
        "like_ratio": f"{like_ratio:.1f}",
        "active_codes_list": active_codes,
        "expired_codes_list": expired_codes,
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
    include_ads: bool,
    schemas: list,
) -> str:
    css_links = [f'  <link rel="stylesheet" href="/assets/ragdoll-prison-sandbox/theme.css?v={theme_v}">']
    if is_hub:
        css_links.append(f'  <link rel="stylesheet" href="/assets/ragdoll-prison-sandbox/hub.css?v={hub_v}">')

    scripts = []
    if include_ads:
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
            f'        {render_img("/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp", "", cls="brand-mark", fixed_size=(38, 38))}',
            '        <span class="brand-text">',
            '          <span class="brand-title">Ragdoll Prison Sandbox</span>',
            '          <span class="brand-sub">Roblox Guide &amp; Database</span>',
            "        </span>",
            "      </a>",
            '      <button type="button" class="nav-toggle" aria-expanded="false" aria-controls="rps-nav">Menu</button>',
            '      <nav id="rps-nav" class="site-nav" aria-label="Ragdoll Prison Sandbox navigation">',
            *nav_items,
            "      </nav>",
            "    </div>",
            "  </header>",
        ]
    )


def build_footer(pages_cfg: dict, counts: dict) -> str:
    fcfg = pages_cfg["footer"]
    guides = [p for p in pages_cfg["pages"] if p.get("footer") and p["section"] in ("Guides", "Support")]
    db_col = [p for p in pages_cfg["pages"] if p.get("footer") and p["section"] == "Database"]
    updates = pages_cfg.get("latest_updates", [])[:3]

    col_guides = "\n".join(f'          <a href="{esc(p["url"])}">{esc(p["nav_label"])}</a>' for p in guides)
    col_db = "\n".join(f'          <a href="{esc(p["url"])}">{esc(p["nav_label"])}</a>' for p in db_col)
    col_updates = "\n".join(
        f'          <a href="{esc(u["url"])}">{esc(fmt(u["title"], counts))}</a>' for u in updates
    )
    col_official = "\n".join(
        f'          <a href="{esc(o["url"])}" target="_blank" rel="noopener noreferrer">{esc(o["label"])}</a>'
        for o in fcfg["official"]
    )
    info_links = "\n".join(
        f'          <a href="{esc(i["url"])}">{esc(i["label"])}</a>' for i in fcfg["info"]
    )
    return "\n".join(
        [
            '  <footer class="site-footer" data-reg="ragdoll-prison-sandbox">',
            '    <div class="footer-inner">',
            '      <div class="footer-grid">',
            '        <div class="footer-brand">',
            "          <strong>Ragdoll Prison Sandbox Guide</strong>",
            f'          <p>{esc(fmt(fcfg["tagline"], counts))}</p>',
            f'          <span class="footer-version">{esc(fmt(fcfg["version"], counts))}</span>',
            "        </div>",
            '        <div class="footer-col">',
            "          <h2>Guides &amp; Database</h2>",
            col_db,
            col_guides,
            "        </div>",
            '        <div class="footer-col">',
            "          <h2>Latest Updates</h2>",
            col_updates,
            "        </div>",
            '        <div class="footer-col">',
            "          <h2>Official Links</h2>",
            col_official,
            "        </div>",
            "      </div>",
            '      <div class="footer-bottom">',
            f'        <span>{esc(fcfg["disclaimer"])}</span>',
            '        <div class="footer-info">',
            info_links,
            "        </div>",
            "      </div>",
            "    </div>",
            "  </footer>",
        ]
    )


def build_breadcrumbs(pages_cfg: dict, page_label: str, current_url: str):
    bc_html = (
        '    <nav class="breadcrumbs" aria-label="Breadcrumb">\n'
        f'      <a href="{esc(pages_cfg["hub_url"])}">Ragdoll Prison Sandbox</a>\n'
        '      <span aria-hidden="true">/</span>\n'
        f'      <span aria-current="page">{esc(page_label)}</span>\n'
        "    </nav>"
    )
    bc_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "name": "Ragdoll Prison Sandbox",
                "item": pages_cfg["site_url"] + pages_cfg["hub_url"],
            },
            {
                "@type": "ListItem",
                "position": 2,
                "name": page_label,
                "item": pages_cfg["site_url"] + current_url,
            },
        ],
    }
    return bc_html, bc_schema


def build_related(pages_cfg: dict, current_slug: str, counts: dict) -> str:
    by_slug = {p["slug"]: p for p in pages_cfg["pages"]}
    cur = by_slug[current_slug]
    cards = []
    for rel_slug in cur.get("related", []):
        p = by_slug[rel_slug]
        title = fmt(p.get("card_title", p["title"]), counts)
        desc = fmt(p.get("card_desc", ""), counts)
        cards.append(
            f'        <a class="related-card" href="{esc(p["url"])}">\n'
            f'          {render_img(p["thumb"], "", lazy=True, fixed_size=(48, 48))}\n'
            "          <div>\n"
            f"            <strong>{esc(title)}</strong>\n"
            f"            <span>{esc(desc)}</span>\n"
            "          </div>\n"
            "        </a>"
        )
    hub_page = by_slug[""]
    cards.append(
        f'        <a class="related-card" href="{esc(hub_page["url"])}">\n'
        f'          {render_img("/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp", "", lazy=True, fixed_size=(48, 48))}\n'
        "          <div>\n"
        "            <strong>Ragdoll Prison Sandbox Hub</strong>\n"
        "            <span>Return to the main overview, live stats, role switcher, and quick tools.</span>\n"
        "          </div>\n"
        "        </a>"
    )
    return (
        '    <section class="content-section" aria-labelledby="related-heading">\n'
        '      <h2 id="related-heading">Related Ragdoll Prison Sandbox Guides</h2>\n'
        '      <div class="related-grid">\n'
        + "\n".join(cards)
        + "\n      </div>\n    </section>"
    )


def build_faq(faqs: list):
    items_html = []
    schema_entities = []
    for q, a, more_html in faqs:
        more_block = f'\n          <div class="faq-more">{more_html}</div>' if more_html else ""
        items_html.append(
            '        <div class="faq-item">\n'
            f"          <h3>{esc(q)}</h3>\n"
            f"          <p>{esc(a)}</p>{more_block}\n"
            "        </div>"
        )
        schema_entities.append(
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
        )
    section_html = (
        '    <section id="faq" class="content-section" aria-labelledby="faq-heading">\n'
        '      <h2 id="faq-heading">Frequently Asked Questions</h2>\n'
        '      <div class="faq-list">\n'
        + "\n".join(items_html)
        + "\n      </div>\n    </section>"
    )
    faq_schema = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": schema_entities,
    }
    return section_html, faq_schema


def tier_class(tier: str) -> str:
    return "tier-" + re.sub(r"[^a-z]", "", tier.lower())


def build_hub(pages_cfg: dict, data: dict, counts: dict, theme_v: str, hub_v: str, js_v: str, updated_date: str):
    meta = data["meta"]
    title = "Ragdoll Prison Sandbox Guide & Wiki (Roblox)"
    desc = (
        f"Unofficial Ragdoll Prison Sandbox Roblox guide: all {counts['badge_count']} badges "
        f"({counts['rarest_badge_pct']}% {counts['rarest_badge_name']}), {counts['active_code_count']} active codes, "
        f"solo max-{counts['max_players']} server specs, and Warden vs Inmate modes."
    )
    canonical = pages_cfg["site_url"] + pages_cfg["hub_url"]

    faqs = [
        (
            "Is Ragdoll Prison Sandbox multiplayer on Roblox?",
            f"No. Ragdoll Prison Sandbox is a solo experience with a server size limit of {counts['max_players']} player, no private servers, and reactive NPC inmates and guards filling the facility.",
            '<a href="/ragdoll-prison-sandbox/multiplayer-and-platforms/">See full server specs and comparison</a>',
        ),
        (
            "Are there any active Ragdoll Prison Sandbox codes right now?",
            (
                f"There are {counts['active_code_count']} active promo codes as of {data['codes']['updated']}. Igloos has not added a code redemption menu yet, and codes like SANDBOX or TANKS belong to a different Roblox game."
                if not counts["codes_system_live"]
                else f"There are {counts['active_code_count']} active codes listed as of {data['codes']['updated']}."
            ),
            '<a href="/ragdoll-prison-sandbox/codes/">Check codes and Game Passes status</a>',
        ),
        (
            "How many badges are in Ragdoll Prison Sandbox and which is rarest?",
            f"The game has {counts['badge_count']} official Roblox badges created on December 16, 2026. {counts['rarest_badge_name']} is the rarest at a {counts['rarest_badge_pct']}% win rate.",
            '<a href="/ragdoll-prison-sandbox/badges/">Open the interactive badge database</a>',
        ),
        (
            "Does Ragdoll Prison Sandbox have paid Game Passes?",
            f"No. The official Roblox store lists {counts['game_passes_count']} Game Passes as of {updated_date}, so every Warden, Inmate, and Sandbox feature is accessible for free.",
            None,
        ),
        (
            "How is Ragdoll Prison Sandbox different from Ragdoll Prison?",
            "Ragdoll Prison Sandbox is a solo physics sandbox by Igloos featuring Warden duties, T-Rex and shark hazards, basketball, and Big Max. Ragdoll Prison is a separate game set on Irongate Island and Bayport with multiplayer and heists.",
            '<a href="/ragdoll-prison-sandbox/multiplayer-and-platforms/#same-name-table">Compare all three similarly named games</a>',
        ),
        (
            "Can you switch between Warden and Inmate anytime?",
            "Yes. The official experience lets you switch teams whenever you want inside the same solo session to alternate between running lockdowns and breaking out of cell bars.",
            '<a href="/ragdoll-prison-sandbox/gameplay-and-roles/">Read the full role breakdown</a>',
        ),
    ]
    faq_html, faq_schema = build_faq(faqs)
    web_schema = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "url": canonical,
        "description": desc,
        "dateModified": updated_date,
    }

    head = build_head(
        title,
        desc,
        canonical,
        "/assets/ragdoll-prison-sandbox/promo/rps-warden-arrest.webp",
        theme_v,
        hub_v,
        True,
        True,
        [web_schema, faq_schema],
    )
    header = build_header(pages_cfg, pages_cfg["hub_url"])
    footer = build_footer(pages_cfg, counts)

    badge_dock_imgs = "\n".join(
        f'            {render_img(b["icon"], b["name"] + " badge icon", fixed_size=(38, 38))}'
        for b in data["badges"]
    )

    # 6 task entries BEFORE first <h2> inside [data-hub-entries]
    card_pages = sorted([p for p in pages_cfg["pages"] if p.get("card", 0) > 0], key=lambda x: x["card"])
    entry_cards = []
    for idx, p in enumerate(card_pages):
        f_cls = " featured" if idx < 2 else ""
        entry_cards.append(
            f'          <a class="entry-card{f_cls}" href="{esc(p["url"])}">\n'
            f'            {render_img(p["thumb"], "", fixed_size=(54, 54))}\n'
            '            <div class="entry-card-body">\n'
            f'              <strong>{esc(fmt(p["card_title"], counts))}</strong>\n'
            f'              <span>{esc(fmt(p["card_desc"], counts))}</span>\n'
            "            </div>\n"
            "          </a>"
        )
    # 2 on-page high-value data jump entries to complete the 6-card symmetric mobile 2x3 deck
    entry_cards.append(
        '          <a class="entry-card" href="/ragdoll-prison-sandbox/#modes-preview">\n'
        f'            {render_img("/assets/ragdoll-prison-sandbox/icons/badge-seeing-stars.webp", "", fixed_size=(54, 54))}\n'
        '            <div class="entry-card-body">\n'
        f'              <strong>Interactive {counts["role_count"]}-Mode Role Switcher</strong>\n'
        '              <span>Preview Warden duties, Inmate breakouts, and Sandbox tools without leaving the hub.</span>\n'
        "            </div>\n"
        "          </a>"
    )
    entry_cards.append(
        '          <a class="entry-card" href="/ragdoll-prison-sandbox/#same-name-check">\n'
        f'            {render_img("/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp", "", fixed_size=(54, 54))}\n'
        '            <div class="entry-card-body">\n'
        '              <strong>Same-Name Game Check (vs Ragdoll Prison)</strong>\n'
        '              <span>Confirm you are playing Igloos\'s solo sandbox instead of Irongate Island or Ragdoll Sandbox.</span>\n'
        "            </div>\n"
        "          </a>"
    )

    # Interactive role panels
    role_tabs = []
    role_panels = []
    for idx, role in enumerate(data["roles"]):
        sel = "true" if idx == 0 else "false"
        tabindex = "0" if idx == 0 else "-1"
        hidden_attr = "" if idx == 0 else " hidden"
        role_tabs.append(
            f'        <button type="button" class="role-tab" role="tab" aria-selected="{sel}" tabindex="{tabindex}" data-role-tab="{esc(role["id"])}">{esc(role["name"])}</button>'
        )
        acts = "\n".join(f"            <li>{esc(a)}</li>" for a in role["actions"])
        role_panels.append(
            f'      <div class="role-panel" role="tabpanel" data-role-panel="{esc(role["id"])}"{hidden_attr}>\n'
            '        <div class="prose">\n'
            f'          <h3>{esc(role["name"])} Mode</h3>\n'
            f'          <p>{esc(role["tagline"])}</p>\n'
            f'          <ul class="steps-list">\n{acts}\n          </ul>\n'
            '          <div class="btn-row">\n'
            f'            <a class="btn btn-secondary" href="/ragdoll-prison-sandbox/gameplay-and-roles/#{esc(role["id"])}">Full {esc(role["name"])} Guide</a>\n'
            f'            <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/badges/?badge={esc(role["badge_slug"])}">Related Badge</a>\n'
            "          </div>\n"
            "        </div>\n"
            '        <div class="role-panel-media">\n'
            f'          {render_img(role["image"], role["image_alt"], lazy=(idx > 0))}\n'
            "        </div>\n"
            "      </div>"
        )

    # Badges live data preview rows
    badge_preview_rows = []
    for b in sorted(data["badges"], key=lambda x: float(x["rarity_pct"])):
        badge_preview_rows.append(
            "          <tr>\n"
            '            <td><div class="cell-entity">'
            f'{render_img(b["icon"], "", cls="cell-icon", lazy=True, fixed_size=(48, 48))}'
            f'<a href="/ragdoll-prison-sandbox/badges/?badge={esc(b["slug"])}"><strong>{esc(b["name"])}</strong></a>'
            "</div></td>\n"
            f'            <td><span class="tier-tag {tier_class(b["tier"])}">{esc(b["tier"])}</span></td>\n'
            f'            <td><strong>{b["rarity_pct"]:.1f}%</strong></td>\n'
            f'            <td>{b["past_day"]:,}</td>\n'
            f'            <td>{b["awarded_total"]:,}</td>\n'
            "          </tr>"
        )

    # Latest updates list
    update_items = []
    for u in pages_cfg["latest_updates"]:
        update_items.append(
            "          <li>\n"
            f'            <span class="update-date">{esc(u["date"])}</span>\n'
            f'            <a href="{esc(u["url"])}">{esc(fmt(u["title"], counts))}</a>\n'
            f'            <p>{esc(fmt(u["note"], counts))}</p>\n'
            "          </li>"
        )

    # Same-name comparison mini table
    same_rows = []
    for sg in data["similar_games"]:
        tag = '<span class="tier-tag tier-challenging">This Guide</span>' if sg["is_target"] else '<span class="tier-tag tier-moderate">Different Game</span>'
        same_rows.append(
            "          <tr>\n"
            f'            <td><strong>{esc(sg["title"])}</strong><br>{tag}</td>\n'
            f'            <td>{esc(sg["creator"])}</td>\n'
            f'            <td>{esc(sg["server_mode"])}</td>\n'
            f'            <td>{esc(sg["setting"])}</td>\n'
            "          </tr>"
        )

    body = "\n".join(
        [
            head,
            '<body class="rps-theme rps-hub" data-format="hub">',
            header,
            '  <main id="main-content">',
            '    <section class="hub-hero">',
            '      <div class="hub-hero-inner">',
            '        <div class="hub-hero-copy">',
            '          <div class="hub-badge-row">',
            '            <span class="hero-tag orange">Unofficial Fan Guide</span>',
            f'            <span class="hero-tag gold">Solo · Max {counts["max_players"]} Player</span>',
            f'            <span class="hero-tag sky">{counts["game_passes_count"]} Paid Game Passes</span>',
            "          </div>",
            "          <h1>Ragdoll Prison Sandbox Guide &amp; Wiki</h1>",
            f'          <p class="hub-lead">Official Roblox stats, all {counts["badge_count"]} badge rarity rates, live code and store checks, and Warden vs Inmate sandbox guides for Igloos\'s Ragdoll Prison Sandbox.</p>',
            '          <div class="hub-status-strip">',
            f'            <span>Roblox · {esc(meta["price_label"])}</span>',
            f'            <span>Creator: {esc(meta["group_name"])}</span>',
            f'            <span>Updated {esc(updated_date)}</span>',
            f'            <span>Peak {meta["peak_players"]:,} Concurrent</span>',
            "          </div>",
            '          <div class="btn-row">',
            '            <a class="btn btn-primary" href="/ragdoll-prison-sandbox/badges/">All Badges Database</a>',
            f'            <a class="btn btn-ghost" href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">Play on Roblox</a>',
            "          </div>",
            "        </div>",
            '        <div class="hero-visual-panel">',
            '          <div class="hero-frame">',
            f'            {render_img("/assets/ragdoll-prison-sandbox/promo/rps-warden-arrest.webp", "Ragdoll Prison Sandbox official Roblox scene showing a Warden holding handcuffs facing a surrendering orange-jumpsuit inmate")}',
            "          </div>",
            '          <div class="hero-badge-dock">',
            f'            <span class="hero-badge-dock-label">{counts["badge_count"]} Official Roblox Badges</span>',
            '            <div class="hero-badge-icons">',
            badge_dock_imgs,
            "            </div>",
            "          </div>",
            "        </div>",
            "      </div>",
            "    </section>",
            '    <div class="hub-main-wrap">',
            '      <section class="entries-section" data-hub-entries aria-label="Core Ragdoll Prison Sandbox Guides">',
            '        <div class="entry-deck">',
            *entry_cards,
            "        </div>",
            "      </section>",
            '      <section id="modes-preview" class="content-section">',
            '        <div class="section-heading-row">',
            f'          <h2>Interactive {counts["role_count"]}-Mode Role &amp; Sandbox Preview</h2>',
            '          <span>Switch anytime inside your solo server</span>',
            "        </div>",
            '        <div class="role-tabs" role="tablist" aria-label="Ragdoll Prison Sandbox modes">',
            *role_tabs,
            "        </div>",
            *role_panels,
            "      </section>",
            '      <section id="badges-snapshot" class="content-section">',
            '        <div class="section-heading-row">',
            f'          <h2>All {counts["badge_count"]} Official Badges Rarity Snapshot</h2>',
            f'          <span>Sorted rarest first · Data snapshot {esc(updated_date)}</span>',
            "        </div>",
            '        <div class="table-scroll">',
            '          <table class="rps-table">',
            "            <thead><tr><th>Badge</th><th>Rarity Tier</th><th>Win Rate</th><th>Past 24h</th><th>Total Awarded</th></tr></thead>",
            "            <tbody>",
            *badge_preview_rows,
            "            </tbody>",
            "          </table>",
            "        </div>",
            '        <div class="btn-row">',
            f'          <a class="btn btn-secondary" href="/ragdoll-prison-sandbox/badges/?tier=Insane">Inspect Rarest {esc(counts["rarest_badge_name"])} ({counts["rarest_badge_pct"]}%)</a>',
            f'          <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/badges/">Filter All {counts["badge_count"]} Badges &amp; Track Progress</a>',
            "        </div>",
            "      </section>",
            '      <div class="hub-split">',
            '        <section class="hub-card">',
            "          <h2>Latest Guide Updates</h2>",
            '          <ul class="update-list">',
            *update_items,
            "          </ul>",
            "        </section>",
            '        <section class="hub-card prose">',
            "          <h2>About Ragdoll Prison Sandbox</h2>",
            f'          <p>Created by Roblox group <strong>{esc(meta["group_name"])}</strong> on {esc(meta["created_date"])} and updated on {esc(meta["last_updated_date"])}, Ragdoll Prison Sandbox is a free {esc(meta["subgenre"])} game built around reactive ragdoll NPCs. Over 1.42 million visits and {meta["peak_players"]:,} peak concurrent players arrived during its holiday surge, averaging {meta["seven_day_avg"]:,} players over 7 days.</p>',
            f'          <p>Every session runs with a <strong>max server size of {counts["max_players"]}</strong> and <strong>{counts["game_passes_count"]} paid Game Passes</strong>, letting you jump straight into Warden lockdowns, Inmate breakouts, T-Rex and shark enclosures, basketball, vehicles, and Big Max challenges.</p>',
            '          <div class="btn-row">',
            f'            <a class="btn btn-ghost" href="{esc(meta["group_url"])}" target="_blank" rel="noopener noreferrer">Igloos Roblox Group</a>',
            '            <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/codes/">Check Codes &amp; Store</a>',
            "          </div>",
            "        </section>",
            "      </div>",
            '      <section id="same-name-check" class="content-section">',
            "        <h2>Same-Name Game Disambiguation</h2>",
            '        <p class="prose">Search results frequently mix Ragdoll Prison Sandbox with two completely different Roblox experiences. Confirm which game you are playing before trusting external codes or escape routes.</p>',
            '        <div class="table-scroll">',
            '          <table class="rps-table">',
            "            <thead><tr><th>Game Title</th><th>Creator</th><th>Server Mode</th><th>Map &amp; Core Loop</th></tr></thead>",
            "            <tbody>",
            *same_rows,
            "            </tbody>",
            "          </table>",
            "        </div>",
            "      </section>",
            faq_html,
            "    </div>",
            "  </main>",
            footer,
            f'  <script defer src="/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("ragdoll-prison-sandbox/index.html", body + "\n")


def build_badges(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    meta = data["meta"]
    title = f"Ragdoll Prison Sandbox Badges: All {counts['badge_count']} & Rarity"
    desc = (
        f"Filter all {counts['badge_count']} official Ragdoll Prison Sandbox Roblox badges with live win rates, "
        f"daily awards, local checklist tracking, and {counts['rarest_badge_pct']}% {counts['rarest_badge_name']} notes."
    )
    url = "/ragdoll-prison-sandbox/badges/"
    canonical = pages_cfg["site_url"] + url

    bc_html, bc_schema = build_breadcrumbs(pages_cfg, f"All {counts['badge_count']} Badges", url)
    faqs = [
        (
            f"How many badges exist in Ragdoll Prison Sandbox?",
            f"There are {counts['badge_count']} official Roblox badges in Ragdoll Prison Sandbox, all published on December 16, 2026 under Universe ID {meta['universe_id']}.",
            None,
        ),
        (
            f"What is the hardest badge in Ragdoll Prison Sandbox?",
            f"{counts['rarest_badge_name']} is by far the rarest badge with a {counts['rarest_badge_pct']}% win rate ({next(b['awarded_total'] for b in data['badges'] if b['name'] == counts['rarest_badge_name']):,} total awards). Its crowned basketball icon connects directly to the yard basketball activity.",
            None,
        ),
        (
            "Why do official Roblox badge pages show no description?",
            "Igloos published all five badges with empty description fields on Roblox. Each badge entry above pairs the live official unlock statistics with the confirmed gameplay system matching its name and artwork.",
            None,
        ),
        (
            "Does the checklist save my badge progress?",
            "Yes. Clicking Mark Done stores your selected badges locally inside your browser using localStorage with no login or external data tracking.",
            None,
        ),
    ]
    faq_html, faq_schema = build_faq(faqs)
    head = build_head(
        title,
        desc,
        canonical,
        "/assets/ragdoll-prison-sandbox/icons/badge-king-of-court.webp",
        theme_v,
        "",
        False,
        True,
        [bc_schema, faq_schema],
    )
    header = build_header(pages_cfg, url)
    footer = build_footer(pages_cfg, counts)
    related_html = build_related(pages_cfg, "badges", counts)

    tiers = sorted({b["tier"] for b in data["badges"]})
    modes = sorted({b["related_mode"] for b in data["badges"]})
    tier_opts = "\n".join(f'              <option value="{esc(t)}">{esc(t)}</option>' for t in tiers)
    mode_opts = "\n".join(f'              <option value="{esc(m)}">{esc(m)}</option>' for m in modes)

    rows_html = []
    profile_cards = []
    for b in sorted(data["badges"], key=lambda x: float(x["rarity_pct"])):
        rows_html.append(
            f'            <tr id="badge-{esc(b["slug"])}" data-slug="{esc(b["slug"])}" data-tier="{esc(b["tier"])}" data-mode="{esc(b["related_mode"])}" data-rarity="{b["rarity_pct"]:.1f}" data-past-day="{b["past_day"]}" data-total="{b["awarded_total"]}">\n'
            '              <td><div class="cell-entity">'
            f'{render_img(b["icon"], "", cls="cell-icon", fixed_size=(48, 48))}'
            f'<div><a href="#profile-{esc(b["slug"])}"><strong>{esc(b["name"])}</strong></a><br><small>ID {b["id"]}</small></div>'
            "</div></td>\n"
            f'              <td><span class="tier-tag {tier_class(b["tier"])}">{esc(b["tier"])}</span></td>\n'
            f'              <td><strong>{b["rarity_pct"]:.1f}%</strong></td>\n'
            f'              <td>{b["past_day"]:,}</td>\n'
            f'              <td>{b["awarded_total"]:,}</td>\n'
            f'              <td>{esc(b["related_mode"])}</td>\n'
            f'              <td><button type="button" class="check-btn" data-badge-check aria-pressed="false">Mark Done</button></td>\n'
            "            </tr>"
        )
        profile_cards.append(
            f'        <article id="profile-{esc(b["slug"])}" class="info-card">\n'
            '          <div class="info-card-head">\n'
            f'            {render_img(b["icon"], b["name"] + " official Roblox badge artwork", lazy=True, fixed_size=(52, 52))}\n'
            "            <div>\n"
            f'              <h3>{esc(b["name"])}</h3>\n'
            f'              <span class="tier-tag {tier_class(b["tier"])}">{esc(b["tier"])} · {b["rarity_pct"]:.1f}%</span>\n'
            "            </div>\n"
            "          </div>\n"
            f'          <p><strong>Artwork cue:</strong> {esc(b["visual_cue"])}</p>\n'
            f'          <p><strong>Guide note:</strong> {esc(b["guide_note"])}</p>\n'
            f'          <p><strong>Stats:</strong> {b["past_day"]:,} past 24h · {b["awarded_total"]:,} total · Added {esc(b["created"])}.</p>\n'
            "        </article>"
        )

    body = "\n".join(
        [
            head,
            '<body class="rps-theme rps-guide" data-format="database">',
            header,
            '  <main id="main-content" class="page-wrap">',
            bc_html,
            '    <div class="page-header">',
            f'      <h1>Ragdoll Prison Sandbox Badges: All {counts["badge_count"]} &amp; Rarity List</h1>',
            '      <p class="meta-line">',
            f'        <span>Ragdoll Prison Sandbox Guide · Updated {esc(updated_date)}</span>',
            f'        <span class="meta-pill accent">{counts["badge_count"]} Official Badges</span>',
            f'        <span class="meta-pill">Rarest: {esc(counts["rarest_badge_name"])} ({counts["rarest_badge_pct"]}%)</span>',
            "      </p>",
            "    </div>",
            '    <div class="answer-box">',
            '      <span class="answer-kicker">Quick Database Summary</span>',
            f'      <p>Ragdoll Prison Sandbox includes <strong>{counts["badge_count"]} official Roblox badges</strong>, ranging from 100.0% <strong>Welcome!</strong> down to the <strong>{counts["rarest_badge_pct"]}% {esc(counts["rarest_badge_name"])}</strong> basketball challenge. Use the filters and local checklist below to track all {counts["badge_count"]} unlocks.</p>',
            "    </div>",
            '    <div class="progress-banner">',
            f'      <strong id="badge-progress-text">0 / {counts["badge_count"]} Badges Collected</strong>',
            '      <div class="progress-track" aria-hidden="true"><div id="badge-progress-fill" class="progress-fill"></div></div>',
            '      <button type="button" id="badges-reset" class="btn btn-ghost">Reset Filters</button>',
            "    </div>",
            '    <div class="filter-bar" role="region" aria-label="Badge filters">',
            '      <div class="filter-field">',
            '        <label for="badge-search">Search Badge or Mode</label>',
            '        <input id="badge-search" type="search" placeholder="e.g. King, Air Mail, Warden...">',
            "      </div>",
            '      <div class="filter-field">',
            '        <label for="badge-tier">Rarity Tier</label>',
            '        <select id="badge-tier">',
            '          <option value="all">All Tiers</option>',
            tier_opts,
            "        </select>",
            "      </div>",
            '      <div class="filter-field">',
            '        <label for="badge-mode">Related Mode</label>',
            '        <select id="badge-mode">',
            '          <option value="all">All Modes</option>',
            mode_opts,
            "        </select>",
            "      </div>",
            '      <div class="filter-field">',
            '        <label for="badge-sort">Sort By</label>',
            '        <select id="badge-sort">',
            '          <option value="rarity-asc">Rarest First (Win Rate Low-High)</option>',
            '          <option value="rarity-desc">Easiest First (Win Rate High-Low)</option>',
            '          <option value="daily-desc">Most Earned Past 24h</option>',
            '          <option value="total-desc">Most Earned All-Time</option>',
            "        </select>",
            "      </div>",
            "    </div>",
            '    <div class="filter-status-row">',
            f'      <span id="badges-count" aria-live="polite">Showing {counts["badge_count"]} of {counts["badge_count"]} official badges</span>',
            f'      <span>Data: Roblox Badges API (Universe {meta["universe_id"]})</span>',
            "    </div>",
            '    <div class="table-scroll">',
            '      <table id="badges-table" class="rps-table">',
            "        <thead><tr><th>Badge</th><th>Tier</th><th>Win Rate</th><th>Past 24h</th><th>Total Awarded</th><th>Mode</th><th>Checklist</th></tr></thead>",
            "        <tbody>",
            *rows_html,
            f'          <tr id="badges-empty-row" hidden><td colspan="7">No badges match the current filter. Click Reset Filters to view all {counts["badge_count"]} official badges.</td></tr>',
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <section id="badge-profiles" class="content-section">',
            f'      <h2>Detailed Notes for All {counts["badge_count"]} Badges</h2>',
            '      <p class="prose">Official Roblox badge listings for Ragdoll Prison Sandbox currently leave written descriptions empty. The breakdown below links each badge artwork and live win rate to the confirmed Warden, Inmate, and Sandbox loops so you know which activities to focus on first.</p>',
            '      <div class="card-grid">',
            *profile_cards,
            "      </div>",
            "    </section>",
            '    <section id="rare-focus" class="content-section prose">',
            f'      <h2>Why {esc(counts["rarest_badge_name"])} Is Only {counts["rarest_badge_pct"]}%</h2>',
            f'      <p>While over 221,000 players claim <strong>Welcome!</strong> in a single 24-hour window, fewer than 1,500 players unlock <strong>{esc(counts["rarest_badge_name"])}</strong> per day. Its crowned basketball icon aligns with the yard basketball activity highlighted in the game description, making it the primary late-session goal after trying basic ragdoll launches (Air Mail) and arrests (Back Behind Bars).</p>',
            '      <div class="btn-row">',
            f'        <a class="btn btn-primary" href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">Open Official Roblox Page</a>',
            '        <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/gameplay-and-roles/">Explore All Playable Modes</a>',
            "      </div>",
            "    </section>",
            faq_html,
            related_html,
            "  </main>",
            footer,
            f'  <script defer src="/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("ragdoll-prison-sandbox/badges/index.html", body + "\n")


def build_codes(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    meta = data["meta"]
    codes_cfg = data["codes"]
    code_updated = codes_cfg["updated"]
    sys_live = counts["codes_system_live"]
    active_list = counts["active_codes_list"]
    expired_list = counts["expired_codes_list"]

    title = f"Ragdoll Prison Sandbox Codes ({counts['active_code_count']} Active) & Store"
    desc = (
        f"Ragdoll Prison Sandbox Roblox codes status ({counts['active_code_count']} active as of {code_updated}), "
        f"{counts['game_passes_count']} paid Game Passes check, and {counts['wrong_code_count']} misattributed fake codes to skip."
    )
    url = "/ragdoll-prison-sandbox/codes/"
    canonical = pages_cfg["site_url"] + url
    bc_html, bc_schema = build_breadcrumbs(pages_cfg, "Codes & Game Passes", url)

    if not sys_live:
        answer_html = (
            f'<p><strong>{counts["active_code_count"]} active codes</strong> as of {esc(code_updated)}. '
            f'Igloos has not added a code redemption system to Ragdoll Prison Sandbox yet, and the official Roblox store has <strong>{counts["game_passes_count"]} paid Game Passes</strong>—every sandbox feature is already free.</p>'
        )
        active_rows = (
            '          <tr>\n'
            '            <td><span class="code-chip">NONE YET</span></td>\n'
            '            <td>No code redemption menu is live in Ragdoll Prison Sandbox</td>\n'
            f'            <td>{esc(code_updated)}</td>\n'
            '            <td>Check official Roblox description</td>\n'
            "          </tr>"
        )
        redeem_section = (
            '    <section id="redeem-status" class="content-section prose">\n'
            "      <h2>Is There a Code Redemption Menu?</h2>\n"
            f'      <p>No code input box is announced in the official Ragdoll Prison Sandbox experience as of {esc(code_updated)}. Websites listing a Settings or Store Codes tab are copying instructions from unrelated games like Ragdoll Sandbox or Ragdoll Prison.</p>\n'
            '      <ol class="steps-list">\n'
            f'        <li>Open the <a href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">official Ragdoll Prison Sandbox Roblox page</a> to check for update notes.</li>\n'
            f'        <li>Follow the <a href="{esc(meta["group_url"])}" target="_blank" rel="noopener noreferrer">Igloos Roblox community group</a> ({meta["group_members"]:,} members) for future update announcements.</li>\n'
            "        <li>Ignore third-party code lists that mention tanks, military guns, or Irongate Island cash—those belong to separate Roblox games.</li>\n"
            "      </ol>\n"
            "    </section>"
        )
        faq_active_answer = (
            f"There are {counts['active_code_count']} active codes as of {code_updated}. Ragdoll Prison Sandbox does not have an active code redemption system yet, and all sandbox features are free with {counts['game_passes_count']} Game Passes."
        )
    elif len(active_list) == 0:
        answer_html = (
            f'<p><strong>0 active codes</strong> are live right now ({esc(code_updated)}). '
            "The in-game code system is live, and new rewards will appear in the table below once Igloos releases a new drop.</p>"
        )
        active_rows = (
            '          <tr>\n'
            '            <td><span class="code-chip">NO ACTIVE CODES</span></td>\n'
            '            <td>All previously listed rewards have expired</td>\n'
            f'            <td>{esc(code_updated)}</td>\n'
            '            <td>Await next Igloos drop</td>\n'
            "          </tr>"
        )
        redeem_section = (
            '    <section id="redeem-status" class="content-section prose">\n'
            "      <h2>How to Redeem Future Codes</h2>\n"
            '      <ol class="steps-list">\n'
            f'        <li>Launch <a href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">Ragdoll Prison Sandbox on Roblox</a>.</li>\n'
            "        <li>Open the in-game Codes button once new drops are announced.</li>\n"
            "        <li>Enter the exact capitalization and redeem inside a fresh server.</li>\n"
            "      </ol>\n"
            "    </section>"
        )
        faq_active_answer = (
            f"There are 0 active codes right now as of {code_updated}. Check the official Roblox page or Igloos group for the next milestone drop."
        )
    else:
        answer_html = (
            f'<p><strong>{len(active_list)} active code(s)</strong> listed by the developer as of {esc(code_updated)}. '
            "Copy any code from the table below and enter it with exact capitalization.</p>"
        )
        a_rows = []
        for c in active_list:
            code_str = c["code"]
            reward_str = c.get("reward", "In-game reward")
            added_str = c.get("added", code_updated)
            a_rows.append(
                "          <tr>\n"
                f'            <td><span class="code-chip">{esc(code_str)}</span></td>\n'
                f'            <td>{esc(reward_str)}</td>\n'
                f'            <td>{esc(added_str)}</td>\n'
                f'            <td><button type="button" class="check-btn" data-copy-code="{esc(code_str)}">Copy</button></td>\n'
                "          </tr>"
            )
        active_rows = "\n".join(a_rows)
        redeem_section = (
            '    <section id="redeem-status" class="content-section prose">\n'
            "      <h2>How to Redeem Codes</h2>\n"
            '      <ol class="steps-list">\n'
            f'        <li>Open <a href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">Ragdoll Prison Sandbox on Roblox</a>.</li>\n'
            "        <li>Click the in-game Codes menu button and paste one active code from the table above.</li>\n"
            "        <li>Confirm redemption; if a freshly released code fails, rejoin to load an updated server build.</li>\n"
            "      </ol>\n"
            "    </section>"
        )
        faq_active_answer = (
            f"There are {len(active_list)} active codes listed by the developer as of {code_updated}. Enter them exactly as shown in the table at the top of this page."
        )

    wrong_rows = []
    for w in codes_cfg["wrong_game_codes"]:
        wrong_rows.append(
            "          <tr>\n"
            f'            <td><span class="code-chip">{esc(w["code"])}</span></td>\n'
            f'            <td><strong>{esc(w["actual_game"])}</strong></td>\n'
            f'            <td>{esc(w["why_invalid"])}</td>\n'
            "          </tr>"
        )

    expired_section = ""
    if expired_list:
        exp_rows = "\n".join(
            f'          <tr><td><span class="code-chip">{esc(c["code"])}</span></td><td>{esc(c.get("reward", "Former reward"))}</td><td>{esc(c.get("expired_on", code_updated))}</td></tr>'
            for c in expired_list
        )
        expired_section = (
            '    <section id="expired-codes" class="content-section">\n'
            f'      <h2>Expired Codes ({len(expired_list)})</h2>\n'
            '      <div class="table-scroll">\n'
            '        <table class="rps-table">\n'
            "          <thead><tr><th>Code</th><th>Former Reward</th><th>Expired</th></tr></thead>\n"
            f"          <tbody>\n{exp_rows}\n          </tbody>\n"
            "        </table>\n"
            "      </div>\n"
            "    </section>"
        )

    faqs = [
        ("Are there any working Ragdoll Prison Sandbox codes?", faq_active_answer, None),
        (
            "Why do SANDBOX, MILITARY, and TANKS not work?",
            "Those codes belong to a separate Roblox game called Ragdoll Sandbox (a military weapons and vehicle sandbox). They are invalid in Igloos's Ragdoll Prison Sandbox.",
            None,
        ),
        (
            "Do I need Robux or Game Passes to unlock T-Rex, Shark, or Warden?",
            f"No. The official Roblox store lists {counts['game_passes_count']} Game Passes for Ragdoll Prison Sandbox, so you can access Warden, Inmate, and Sandbox tools without spending Robux.",
            None,
        ),
        (
            "Does Ragdoll Prison Sandbox have an official Discord server?",
            "No Discord invite or external social links are listed on the official Roblox experience page. The official Roblox listing and Igloos community group are the primary update channels.",
            None,
        ),
    ]
    faq_html, faq_schema = build_faq(faqs)

    head = build_head(
        title,
        desc,
        canonical,
        "/assets/ragdoll-prison-sandbox/promo/rps-sandbox-tools.webp",
        theme_v,
        "",
        False,
        True,
        [bc_schema, faq_schema],
    )
    header = build_header(pages_cfg, url)
    footer = build_footer(pages_cfg, counts)
    related_html = build_related(pages_cfg, "codes", counts)

    body = "\n".join(
        [
            head,
            '<body class="rps-theme rps-guide" data-format="codes">',
            header,
            '  <main id="main-content" class="page-wrap">',
            bc_html,
            '    <div class="page-header">',
            "      <h1>Ragdoll Prison Sandbox Codes &amp; Store Status</h1>",
            '      <p class="meta-line">',
            f'        <span>Ragdoll Prison Sandbox Guide · Updated {esc(code_updated)}</span>',
            f'        <span class="meta-pill accent">{counts["active_code_count"]} Active Codes</span>',
            f'        <span class="meta-pill">{counts["game_passes_count"]} Paid Game Passes</span>',
            "      </p>",
            "    </div>",
            '    <div class="answer-box">',
            '      <span class="answer-kicker">Live Code Status</span>',
            f"      {answer_html}",
            "    </div>",
            '    <div class="table-scroll">',
            '      <table class="rps-table">',
            "        <thead><tr><th>Code</th><th>Reward / Status</th><th>Date</th><th>Action</th></tr></thead>",
            "        <tbody>",
            active_rows,
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <figure class="rps-figure">',
            f'      {render_img("/assets/ragdoll-prison-sandbox/promo/rps-sandbox-tools.webp", "Ragdoll Prison Sandbox official artwork featuring the Warden grab beam and free sandbox tools including frying pan, spring, boxing glove, green potion, basketball, and banana peel")}',
            f'      <figcaption>All featured Warden and Sandbox toys are playable with {counts["game_passes_count"]} paid Game Passes on Roblox.</figcaption>',
            "    </figure>",
            expired_section,
            '    <section id="wrong-game-codes" class="content-section">',
            f'      <h2>{counts["wrong_code_count"]} Misattributed Codes From Other Games (Skip These)</h2>',
            '      <p class="prose">Because multiple Roblox games share the words Ragdoll, Prison, and Sandbox, many automated code lists copy invalid strings onto Ragdoll Prison Sandbox pages. Avoid wasting time on the entries below.</p>',
            '      <div class="table-scroll">',
            '        <table class="rps-table">',
            "          <thead><tr><th>Misattributed Code</th><th>Actual Game</th><th>Why It Fails Here</th></tr></thead>",
            "          <tbody>",
            *wrong_rows,
            "          </tbody>",
            "        </table>",
            "      </div>",
            "    </section>",
            redeem_section,
            '    <section id="store-check" class="content-section prose">',
            f'      <h2>Roblox Store &amp; Game Passes ({counts["game_passes_count"]} Listed)</h2>',
            f'      <p>Both the Roblox Game Passes API and the experience Store tab show <strong>{counts["game_passes_count"]} paid passes</strong> for Universe ID {meta["universe_id"]}. Unlike paywalled prison simulators that lock overpowered weapons behind Robux passes, Ragdoll Prison Sandbox currently gives every player the full base sandbox on entry.</p>',
            "    </section>",
            faq_html,
            related_html,
            "  </main>",
            footer,
            f'  <script defer src="/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("ragdoll-prison-sandbox/codes/index.html", body + "\n")


def build_gameplay(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    meta = data["meta"]
    title = "Ragdoll Prison Sandbox Guide: Warden, Inmate & Sandbox"
    desc = (
        f"Guide to all {counts['role_count']} modes and {counts['item_count']} sandbox tools in Ragdoll Prison Sandbox "
        f"on Roblox, covering Warden lockdowns, Inmate riots, T-Rex, Shark, and Big Max."
    )
    url = "/ragdoll-prison-sandbox/gameplay-and-roles/"
    canonical = pages_cfg["site_url"] + url
    bc_html, bc_schema = build_breadcrumbs(pages_cfg, "Gameplay & Roles", url)

    faqs = [
        (
            "What can you do as the Warden in Ragdoll Prison Sandbox?",
            "As the Warden, you control the prison schedule, call lockdowns, handcuff NPC inmates, escort them back to their cells, and cook meals to manage the facility.",
            None,
        ),
        (
            "What can you do as an Inmate in Ragdoll Prison Sandbox?",
            "As an Inmate, you can punch through your cell bars to break out, start a prison riot, and trigger chaotic physics reactions across the NPC population.",
            None,
        ),
        (
            "What are the headline sandbox features in the game?",
            "You can grab, drag, and throw ragdolls, test traps and mutations, feed inmates to a T-Rex or shark, play yard basketball, drive vehicles, and challenge Big Max.",
            None,
        ),
        (
            "Do I have to restart my server to switch teams?",
            "No. You can switch between Warden and Inmate whenever you want during the same session.",
            None,
        ),
    ]
    faq_html, faq_schema = build_faq(faqs)

    head = build_head(
        title,
        desc,
        canonical,
        "/assets/ragdoll-prison-sandbox/promo/rps-sandbox-tools.webp",
        theme_v,
        "",
        False,
        True,
        [bc_schema, faq_schema],
    )
    header = build_header(pages_cfg, url)
    footer = build_footer(pages_cfg, counts)
    related_html = build_related(pages_cfg, "gameplay-and-roles", counts)

    role_sections = []
    for idx, r in enumerate(data["roles"]):
        acts = "\n".join(f"          <li>{esc(a)}</li>" for a in r["actions"])
        role_sections.append(
            f'      <article id="{esc(r["id"])}" class="info-card">\n'
            f'        <h3>{esc(r["name"])} Mode</h3>\n'
            f'        <p>{esc(r["tagline"])}</p>\n'
            f'        <ul class="steps-list">\n{acts}\n        </ul>\n'
            "      </article>"
        )

    item_rows = []
    for it in data["sandbox_items"]:
        item_rows.append(
            "          <tr>\n"
            f'            <td><strong>{esc(it["name"])}</strong></td>\n'
            f'            <td>{esc(it["category"])}</td>\n'
            f'            <td>{esc(it["use"])}</td>\n'
            "          </tr>"
        )

    tracks_html = "\n".join(
        f'        <li><strong>{esc(t["title"])}</strong> — {esc(t["artist"])}</li>' for t in data["soundtrack"]
    )

    body = "\n".join(
        [
            head,
            '<body class="rps-theme rps-guide" data-format="beginner">',
            header,
            '  <main id="main-content" class="page-wrap">',
            bc_html,
            '    <div class="page-header">',
            "      <h1>Ragdoll Prison Sandbox Gameplay, Roles &amp; Sandbox Guide</h1>",
            '      <p class="meta-line">',
            f'        <span>Ragdoll Prison Sandbox Guide · Updated {esc(updated_date)}</span>',
            f'        <span class="meta-pill accent">{counts["role_count"]} Playable Modes</span>',
            f'        <span class="meta-pill">{counts["item_count"]} Confirmed Tools &amp; Hazards</span>',
            "      </p>",
            "    </div>",
            '    <div class="answer-box">',
            '      <span class="answer-kicker">First 5 Steps for New Players</span>',
            '      <ol class="steps-list">',
            f'        <li><strong>Join your solo session on Roblox:</strong> Every server runs solo (max {counts["max_players"]} player) with reactive NPCs, automatically unlocking the 100% <strong>Welcome!</strong> badge.</li>',
            "        <li><strong>Test the Warden routine first:</strong> Call a lockdown, grab handcuffs to escort an unruly NPC back into a cell (aligned with Back Behind Bars), and try meal cooking.</li>",
            "        <li><strong>Switch teams to Inmate:</strong> Punch through your cell bars, spark a prison riot, and watch how nearby NPCs react to physics knockouts (Seeing Stars).</li>",
            "        <li><strong>Experiment with Sandbox physics toys:</strong> Use the grab beam to drag and fling ragdolls (Air Mail), place spring and banana peel traps, and test green-flask mutations.</li>",
            f'        <li><strong>Tackle the yard set-pieces:</strong> Feed ragdolls to the T-Rex or shark, drive vehicles, challenge Big Max, and practice yard basketball toward the {counts["rarest_badge_pct"]}% {esc(counts["rarest_badge_name"])} badge.</li>',
            "      </ol>",
            "    </div>",
            '    <nav class="toc-bar" aria-label="Page sections">',
            '      <a href="#three-modes">3 Playable Modes</a>',
            '      <a href="#sandbox-items">Confirmed Tools &amp; Hazards</a>',
            '      <a href="#badge-roadmap">Suggested Badge Order</a>',
            '      <a href="#soundtrack">Official Soundtrack</a>',
            '      <a href="#faq">FAQ</a>',
            "    </nav>",
            '    <section id="three-modes" class="content-section">',
            f'      <h2>All {counts["role_count"]} Playable Modes (Warden, Inmate &amp; Sandbox)</h2>',
            '      <p class="prose">Ragdoll Prison Sandbox lets you switch roles freely inside one facility without loading a new map. Every NPC responds dynamically to punches, cuffs, lockdowns, and thrown props.</p>',
            '      <figure class="rps-figure">',
            f'        {render_img("/assets/ragdoll-prison-sandbox/promo/rps-warden-arrest.webp", "First-person Warden gameplay holding handcuffs in front of an orange-jumpsuit inmate inside the prison yard")}',
            '        <figcaption>Warden mode focuses on schedules, lockdowns, handcuffs, and cell escorts.</figcaption>',
            "      </figure>",
            '      <div class="card-grid">',
            *role_sections,
            "      </div>",
            "    </section>",
            '    <section id="sandbox-items" class="content-section">',
            f'      <h2>All {counts["item_count"]} Confirmed Sandbox Tools, Traps &amp; Set-Pieces</h2>',
            '      <p class="prose">The table below consolidates every interactive tool, trap, and set-piece explicitly confirmed across the official Roblox listing and artwork.</p>',
            '      <figure class="rps-figure">',
            f'        {render_img("/assets/ragdoll-prison-sandbox/promo/rps-sandbox-tools.webp", "Official sandbox tools illustration showing the yellow grab beam, frying pan, coil spring, red boxing glove, green mutation flask, basketball, and banana peel")}',
            '        <figcaption>Confirmed sandbox props shown in official artwork: grab beam, frying pan, spring, boxing glove, mutation potion, basketball, and banana peel.</figcaption>',
            "      </figure>",
            '      <div class="table-scroll">',
            '        <table class="rps-table">',
            "          <thead><tr><th>Feature / Tool</th><th>Category</th><th>Confirmed Role in Gameplay</th></tr></thead>",
            "          <tbody>",
            *item_rows,
            "          </tbody>",
            "        </table>",
            "      </div>",
            "    </section>",
            '    <section id="badge-roadmap" class="content-section">',
            f'      <h2>Suggested Order for All {counts["badge_count"]} Badges</h2>',
            '      <p class="prose">Start with the highest win-rate badges while learning the facility layout, then save yard basketball for last.</p>',
            '      <div class="card-grid">',
            '        <div class="info-card"><div class="info-card-head">'
            f'{render_img("/assets/ragdoll-prison-sandbox/icons/badge-air-mail.webp", "", lazy=True, fixed_size=(52, 52))}'
            '<div><h3>1. Air Mail (64.6%)</h3><span class="tier-tag tier-easy">Sandbox Throws</span></div></div>'
            "<p>Grab and launch ragdoll NPCs across the yard using the physics grab tool.</p></div>",
            '        <div class="info-card"><div class="info-card-head">'
            f'{render_img("/assets/ragdoll-prison-sandbox/icons/badge-seeing-stars.webp", "", lazy=True, fixed_size=(52, 52))}'
            '<div><h3>2. Seeing Stars (31.1%)</h3><span class="tier-tag tier-moderate">Knockouts</span></div></div>'
            "<p>Use punches, boxing gloves, or trap impacts during inmate riots to daze NPCs.</p></div>",
            '        <div class="info-card"><div class="info-card-head">'
            f'{render_img("/assets/ragdoll-prison-sandbox/icons/badge-back-behind-bars.webp", "", lazy=True, fixed_size=(52, 52))}'
            '<div><h3>3. Back Behind Bars (30.0%)</h3><span class="tier-tag tier-challenging">Warden Loop</span></div></div>'
            "<p>Switch to Warden, cuff an inmate, and escort them back behind cell bars.</p></div>",
            '        <div class="info-card"><div class="info-card-head">'
            f'{render_img("/assets/ragdoll-prison-sandbox/icons/badge-king-of-court.webp", "", lazy=True, fixed_size=(52, 52))}'
            f'<div><h3>4. {esc(counts["rarest_badge_name"])} ({counts["rarest_badge_pct"]}%)</h3><span class="tier-tag tier-insane">Rarest Goal</span></div></div>'
            "<p>Head to the basketball court for the rarest challenge currently tracked on Roblox.</p></div>",
            "      </div>",
            '      <div class="btn-row">',
            '        <a class="btn btn-secondary" href="/ragdoll-prison-sandbox/badges/">Open Full Badge Tracker</a>',
            f'        <a class="btn btn-ghost" href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">Launch on Roblox</a>',
            "      </div>",
            "    </section>",
            '    <section id="soundtrack" class="content-section prose">',
            f'      <h2>Official In-Game Music Tracks ({counts["track_count"]} Listed)</h2>',
            "      <p>Roblox lists three featured Juice Music tracks currently played inside Ragdoll Prison Sandbox:</p>",
            '      <ul class="steps-list">',
            tracks_html,
            "      </ul>",
            "    </section>",
            faq_html,
            related_html,
            "  </main>",
            footer,
            f'  <script defer src="/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("ragdoll-prison-sandbox/gameplay-and-roles/index.html", body + "\n")


def build_multiplayer(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    meta = data["meta"]
    title = f"Ragdoll Prison Sandbox Multiplayer (Max {counts['max_players']}) & Specs"
    desc = (
        f"Verify why Ragdoll Prison Sandbox is solo-only (max {counts['max_players']} player, no private servers), "
        f"check Roblox specs, and compare all {counts['similar_count']} similarly named prison ragdoll games."
    )
    url = "/ragdoll-prison-sandbox/multiplayer-and-platforms/"
    canonical = pages_cfg["site_url"] + url
    bc_html, bc_schema = build_breadcrumbs(pages_cfg, "Multiplayer & Platforms", url)

    faqs = [
        (
            "Can you play Ragdoll Prison Sandbox with friends?",
            f"Not in the same server. The Roblox API sets Max Players to {counts['max_players']} and disables Private Servers, so every player gets a dedicated solo sandbox populated by reactive NPCs.",
            None,
        ),
        (
            "Why did a video show multiplayer, Bayport City, and bank heists?",
            "Those videos cover a different Roblox experience called Ragdoll Prison (set on Irongate Island and Bayport with Online Multiplayer Alpha), not Igloos's Ragdoll Prison Sandbox.",
            None,
        ),
        (
            "Does Ragdoll Prison Sandbox support Voice Chat or Camera?",
            "No. Official Roblox settings show both Voice Chat and Camera input are disabled, and avatar rendering uses MorphToR15.",
            None,
        ),
        (
            "What devices can run Ragdoll Prison Sandbox?",
            "It launches through the standard Roblox client on supported desktop, mobile, and console platforms at no cost, with no paid passes required.",
            None,
        ),
    ]
    faq_html, faq_schema = build_faq(faqs)

    head = build_head(
        title,
        desc,
        canonical,
        "/assets/ragdoll-prison-sandbox/promo/rps-warden-arrest.webp",
        theme_v,
        "",
        False,
        True,
        [bc_schema, faq_schema],
    )
    header = build_header(pages_cfg, url)
    footer = build_footer(pages_cfg, counts)
    related_html = build_related(pages_cfg, "multiplayer-and-platforms", counts)

    same_rows = []
    for sg in data["similar_games"]:
        tag = '<span class="tier-tag tier-challenging">Target Game</span>' if sg["is_target"] else '<span class="tier-tag tier-moderate">Separate Game</span>'
        same_rows.append(
            "          <tr>\n"
            f'            <td><strong>{esc(sg["title"])}</strong><br>{tag}</td>\n'
            f'            <td>{esc(sg["creator"])}</td>\n'
            f'            <td>{esc(sg["server_mode"])}</td>\n'
            f'            <td>{esc(sg["setting"])}</td>\n'
            f'            <td>{esc(sg["badges_sample"])}</td>\n'
            "          </tr>"
        )

    trend_rows = []
    for row in data["daily_trend"]:
        trend_rows.append(
            "          <tr>\n"
            f'            <td>{esc(row["date"])}</td>\n'
            f'            <td>{row["avg_players"]:,}</td>\n'
            f'            <td><strong>{row["peak_players"]:,}</strong></td>\n'
            f'            <td>{esc(row["visits_gained"])}</td>\n'
            f'            <td>{esc(row["favorites_gained"])}</td>\n'
            "          </tr>"
        )

    body = "\n".join(
        [
            head,
            '<body class="rps-theme rps-guide" data-format="platform">',
            header,
            '  <main id="main-content" class="page-wrap">',
            bc_html,
            '    <div class="page-header">',
            f'      <h1>Ragdoll Prison Sandbox Multiplayer (Max {counts["max_players"]}) &amp; Platform Specs</h1>',
            '      <p class="meta-line">',
            f'        <span>Ragdoll Prison Sandbox Guide · Updated {esc(updated_date)}</span>',
            f'        <span class="meta-pill accent">Solo Only · Max {counts["max_players"]} Player</span>',
            f'        <span class="meta-pill">Place {meta["root_place_id"]}</span>',
            "      </p>",
            "    </div>",
            '    <div class="answer-box">',
            '      <span class="answer-kicker">Direct Answer</span>',
            f'      <p><strong>Ragdoll Prison Sandbox is single-player only.</strong> Every server is capped at <strong>{counts["max_players"]} player</strong> with Private Servers disabled so the physics engine can run reactive NPC inmates, traps, T-Rex and shark set-pieces without multi-player lag.</p>',
            "    </div>",
            '    <div class="table-scroll">',
            '      <table class="rps-table">',
            "        <thead><tr><th>Specification</th><th>Official Value</th><th>What It Means for Players</th></tr></thead>",
            "        <tbody>",
            f'          <tr><td><strong>Server Size</strong></td><td>{counts["max_players"]} Player</td><td>Solo sandbox only; friends cannot join the same prison instance.</td></tr>',
            '          <tr><td><strong>Private Servers</strong></td><td>Disabled</td><td>No VIP server rentals because every session is already private to you.</td></tr>',
            '          <tr><td><strong>Voice Chat &amp; Camera</strong></td><td>Not Supported</td><td>No mic or facial-tracking features are enabled on this experience.</td></tr>',
            f'          <tr><td><strong>Platform &amp; Cost</strong></td><td>{esc(meta["price_label"])}</td><td>Accessible via standard Roblox clients; {counts["game_passes_count"]} paid Game Passes listed.</td></tr>',
            f'          <tr><td><strong>Avatar &amp; Maturity</strong></td><td>{esc(meta["avatar_type"])} · {esc(meta["maturity"])}</td><td>Mild cartoon violence and non-realistic blood rating for ages 9+.</td></tr>',
            f'          <tr><td><strong>Official IDs</strong></td><td>Place {meta["root_place_id"]} / Univ {meta["universe_id"]}</td><td>Use these IDs to confirm you are launching Igloos\'s experience.</td></tr>',
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <figure class="rps-figure">',
            f'      {render_img("/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp", "Ragdoll Prison Sandbox official Roblox square icon showing a smiling Warden holding an orange-jumpsuit inmate upside down", fixed_size=(256, 256))}',
            f'      <figcaption>Verify this official Igloos icon (Group {meta["group_id"]}) before joining on Roblox.</figcaption>',
            "    </figure>",
            '    <section id="same-name-table" class="content-section">',
            f'      <h2>Ragdoll Prison Sandbox vs Other Ragdoll Games ({counts["similar_count"]} Compared)</h2>',
            '      <p class="prose">Most player confusion over multiplayer lobbies, Bayport heists, or rejected promo codes comes from mixing up three separate Roblox experiences with nearly identical titles.</p>',
            '      <div class="table-scroll">',
            '        <table class="rps-table">',
            "          <thead><tr><th>Experience</th><th>Creator</th><th>Server Mode</th><th>Setting &amp; Gameplay</th><th>Badges Sample</th></tr></thead>",
            "          <tbody>",
            *same_rows,
            "          </tbody>",
            "        </table>",
            "      </div>",
            '      <div class="btn-row">',
            f'        <a class="btn btn-primary" href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">Open Official Roblox Listing</a>',
            '        <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/codes/">Check Misattributed Codes</a>',
            "      </div>",
            "    </section>",
            '    <section id="growth-stats" class="content-section">',
            f'      <h2>Recent {counts["trend_days"]}-Day Player Growth Snapshot</h2>',
            f'      <p class="prose">Public RBLXSTAT tracking shows Ragdoll Prison Sandbox climbing from under 100 average players on December 20 to a <strong>{meta["peak_players"]:,} concurrent peak</strong> on {esc(meta["peak_date"])} and ranking #{meta["sim_rank"]:,} of {meta["sim_total"]:,} active Simulation games (Top 7%).</p>',
            '      <div class="table-scroll">',
            '        <table class="rps-table">',
            "          <thead><tr><th>UTC Date</th><th>Avg Concurrent</th><th>Peak Concurrent</th><th>Visits Gained</th><th>Favorites Gained</th></tr></thead>",
            "          <tbody>",
            *trend_rows,
            "          </tbody>",
            "        </table>",
            "      </div>",
            "    </section>",
            faq_html,
            related_html,
            "  </main>",
            footer,
            f'  <script defer src="/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("ragdoll-prison-sandbox/multiplayer-and-platforms/index.html", body + "\n")


def build_about(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    meta = data["meta"]
    title = "About This Ragdoll Prison Sandbox Guide"
    desc = (
        f"Editorial scope, official Roblox API data methodology, and correction policy for the unofficial "
        f"Ragdoll Prison Sandbox guide covering all {counts['badge_count']} badges and {counts['role_count']} modes."
    )
    url = "/ragdoll-prison-sandbox/about/"
    canonical = pages_cfg["site_url"] + url

    head = build_head(
        title,
        desc,
        canonical,
        "/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp",
        theme_v,
        "",
        False,
        False,
        [],
    )
    header = build_header(pages_cfg, url)
    footer = build_footer(pages_cfg, counts)

    body = "\n".join(
        [
            head,
            '<body class="rps-theme rps-guide" data-format="other">',
            header,
            '  <main id="main-content" class="page-wrap">',
            '    <div class="page-header">',
            '      <div class="trust-head-row">',
            f'        {render_img("/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp", "Ragdoll Prison Sandbox unofficial guide emblem", fixed_size=(52, 52))}',
            "        <div>",
            "          <h1>About This Ragdoll Prison Sandbox Guide</h1>",
            '          <p class="meta-line">',
            f'            <span>Unofficial Fan Section on lovemoneygame.cc · Updated {esc(updated_date)}</span>',
            "          </p>",
            "        </div>",
            "      </div>",
            "    </div>",
            '    <section class="content-section prose">',
            "      <h2>Editorial Scope &amp; Non-Affiliation</h2>",
            f'      <p>This section is an independent, unofficial fan guide for <strong>Ragdoll Prison Sandbox</strong> on Roblox (Root Place ID {meta["root_place_id"]}, Universe ID {meta["universe_id"]}). It is not affiliated with, sponsored by, or endorsed by {esc(meta["group_name"])} or Roblox Corporation.</p>',
            "      <h2>Data Collection &amp; Accuracy Standards</h2>",
            f'      <p>All metadata, server caps (max {counts["max_players"]} player), store pass counts ({counts["game_passes_count"]} Game Passes), and all {counts["badge_count"]} badge unlock statistics are pulled directly from public Roblox Games, Badges, and Game Passes APIs alongside public RBLXSTAT concurrency logs. Official game details were last reviewed on {esc(updated_date)} against the {esc(meta["last_updated_date"])} Roblox build.</p>',
            "      <p>When official Roblox badge descriptions or in-game keybinds are not publicly published, this guide avoids guessing unconfirmed numbers and states the verified scope clearly.</p>",
            "      <h2>Covered Sections</h2>",
            '      <ul class="steps-list">',
            f'        <li><a href="/ragdoll-prison-sandbox/badges/">All {counts["badge_count"]} Badges &amp; Rarity Database</a> — Live win rates, 24-hour awards, and local browser checklist.</li>',
            f'        <li><a href="/ragdoll-prison-sandbox/codes/">Codes &amp; Store Status</a> — Official code availability ({counts["active_code_count"]} active), free store verification, and wrong-game code alerts.</li>',
            f'        <li><a href="/ragdoll-prison-sandbox/gameplay-and-roles/">Gameplay &amp; Roles Guide</a> — All {counts["role_count"]} playable modes and {counts["item_count"]} confirmed sandbox features.</li>',
            f'        <li><a href="/ragdoll-prison-sandbox/multiplayer-and-platforms/">Multiplayer &amp; Platform Specs</a> — Solo server rules and disambiguation against Ragdoll Prison.</li>',
            "      </ul>",
            "      <h2>Corrections &amp; Updates</h2>",
            f'      <p>If Igloos releases new codes, badges, Game Passes, or multiplayer servers, send update tips via our <a href="/ragdoll-prison-sandbox/contact/">Contact page</a> or email <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>',
            "    </section>",
            "  </main>",
            footer,
            f'  <script defer src="/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("ragdoll-prison-sandbox/about/index.html", body + "\n")


def build_contact(pages_cfg: dict, data: dict, counts: dict, theme_v: str, js_v: str, updated_date: str):
    title = "Contact — Ragdoll Prison Sandbox Guide"
    desc = "Report new Ragdoll Prison Sandbox codes, badge updates, or factual corrections to the guide editors."
    url = "/ragdoll-prison-sandbox/contact/"
    canonical = pages_cfg["site_url"] + url

    head = build_head(
        title,
        desc,
        canonical,
        "/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp",
        theme_v,
        "",
        False,
        False,
        [],
    )
    header = build_header(pages_cfg, url)
    footer = build_footer(pages_cfg, counts)

    body = "\n".join(
        [
            head,
            '<body class="rps-theme rps-guide" data-format="other">',
            header,
            '  <main id="main-content" class="page-wrap">',
            '    <div class="page-header">',
            '      <div class="trust-head-row">',
            f'        {render_img("/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp", "Ragdoll Prison Sandbox unofficial guide emblem", fixed_size=(52, 52))}',
            "        <div>",
            "          <h1>Contact the Ragdoll Prison Sandbox Guide Team</h1>",
            '          <p class="meta-line">',
            f'            <span>Unofficial Fan Guide · Updated {esc(updated_date)}</span>',
            "          </p>",
            "        </div>",
            "      </div>",
            "    </div>",
            '    <section class="content-section prose">',
            "      <h2>Direct Editorial Email</h2>",
            f'      <p>Send corrections, newly released Roblox codes, updated badge descriptions, or multiplayer patch changes to <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>',
            "      <h2>What to Include in Your Message</h2>",
            '      <ul class="steps-list">',
            "        <li>The exact page URL under <code>/ragdoll-prison-sandbox/</code> that needs an update.</li>",
            "        <li>What changed in-game (new badge name, newly launched code, added Game Pass, or server cap change).</li>",
            "        <li>Any public Roblox link or update date so editors can verify and refresh the guide quickly.</li>",
            "      </ul>",
            "      <h2>Privacy Note</h2>",
            '      <p>Do not send Roblox passwords, personal billing details, or account recovery info. See our <a href="/privacy/#ragdoll-prison-sandbox">Privacy Policy</a> for how email messages are handled.</p>',
            "    </section>",
            "  </main>",
            footer,
            f'  <script defer src="/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"></script>',
            "</body>",
            "</html>",
        ]
    )
    return ("ragdoll-prison-sandbox/contact/index.html", body + "\n")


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
        if item["id"] == "existing-script-000":
            item["include"] = upsert_prefix_list(item["include"], "ragdoll-prison-sandbox/", content_files)
        elif item["id"] == "existing-script-010":
            item["include"] = upsert_prefix_list(item["include"], "ragdoll-prison-sandbox/", all_files)

    rps_js_rule = {
        "id": "rps-hub-js",
        "kind": "functional",
        "enabled": True,
        "authorization": "2026-12-28 Ragdoll Prison Sandbox GAME_HUB launch: local mobile navigation, role switcher, badge filter/checklist, and copy fallback script.",
        "include": all_files,
        "exclude": [],
        "checks": [
            {
                "attrs": {"src": f"/assets/ragdoll-prison-sandbox/rps-hub.js?v={js_v}"},
                "boolean_attrs": ["defer"],
                "count": 1,
                "location": "body",
                "tag": "script",
            }
        ],
    }

    replaced = False
    for idx, item in enumerate(cfg["integrations"]):
        if item["id"] == "rps-hub-js":
            cfg["integrations"][idx] = rps_js_rule
            replaced = True
            break
    if not replaced:
        cfg["integrations"].append(rps_js_rule)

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
            f"    <changefreq>weekly</changefreq>\n"
            f"    <priority>{prio}</priority>\n"
            f"  </url>"
        )
    rps_block = "\n".join(blocks)

    existing_pat = re.compile(
        r"  <url>\s*<loc>https://lovemoneygame\.cc/ragdoll-prison-sandbox/[^<]*</loc>[\s\S]*?</url>\n?"
    )
    first_match = existing_pat.search(raw_lf)
    if first_match:
        start_pos = first_match.start()
        cleaned = existing_pat.sub("", raw_lf)
        insert_pos = min(start_pos, cleaned.index("</urlset>"))
        updated = cleaned[:insert_pos] + rps_block + "\n" + cleaned[insert_pos:]
    else:
        if "</urlset>" not in raw_lf:
            raise RuntimeError("sitemap.xml missing </urlset>")
        updated = raw_lf.replace("</urlset>", rps_block + "\n</urlset>", 1)
    write_preserving_eol(sm_path, updated, newline)


def sync_privacy():
    p_path = ROOT / "privacy" / "index.html"
    newline = detect_newline(p_path)
    raw_lf = p_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    section = (
        '<section id="ragdoll-prison-sandbox"><h2>Ragdoll Prison Sandbox Section</h2>'
        "<p>Content pages under /ragdoll-prison-sandbox/ inherit the site Google Analytics (G-F98FBQ2ZGS) "
        "and Google AdSense (pub-8830315294299920) loaders plus a local script (rps-hub.js) for mobile "
        "navigation, role switching, badge filtering, and optional browser-only checklist storage (localStorage). "
        "The /ragdoll-prison-sandbox/about/ and /ragdoll-prison-sandbox/contact/ pages carry no ad scripts. "
        "External links to Roblox and the Igloos community are governed by Roblox's privacy policy.</p></section>"
    )
    pat = re.compile(r'<section id="ragdoll-prison-sandbox">[\s\S]*?</section>')
    if pat.search(raw_lf):
        updated, n = pat.subn(section, raw_lf, count=1)
        if n < 1:
            raise RuntimeError("Failed to replace #ragdoll-prison-sandbox section in privacy/index.html")
    elif "</main>" in raw_lf:
        updated = raw_lf.replace("</main>", section + "</main>", 1)
    else:
        raise RuntimeError("privacy/index.html missing </main>")
    write_preserving_eol(p_path, updated, newline)


def sync_home_more_games(counts: dict):
    entry = {
        "slug": "ragdoll-prison-sandbox",
        "href": "/ragdoll-prison-sandbox/",
        "icon": "/assets/ragdoll-prison-sandbox/icons/rps-logo-icon.webp",
        "title": "Ragdoll Prison Sandbox Guide",
        "desc": (
            f"All {counts['badge_count']} Roblox badges ({counts['rarest_badge_pct']}% {counts['rarest_badge_name']}), "
            f"{counts['active_code_count']} active codes, solo max-{counts['max_players']} specs & Warden vs Inmate modes."
        ),
    }
    upsert_more_game(ROOT, entry)


def verify_worker_isolation():
    w_path = ROOT / "_worker.js"
    raw_lf = w_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    if not re.search(r"scripts\|config\|data\|_private", raw_lf):
        raise RuntimeError("_worker.js missing isolation for scripts|config|data|_private")


def render_all(pages_cfg: dict, data: dict, theme_v: str, hub_v: str, js_v: str, updated_date: str, as_of_iso: str):
    counts = compute_counts(data, as_of_iso)
    outputs = [
        build_hub(pages_cfg, data, counts, theme_v, hub_v, js_v, updated_date),
        build_badges(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_codes(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_gameplay(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_multiplayer(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_about(pages_cfg, data, counts, theme_v, js_v, updated_date),
        build_contact(pages_cfg, data, counts, theme_v, js_v, updated_date),
    ]
    return counts, outputs


def run_self_test():
    """In-memory single-source-of-truth mutation, tri-state codes conflict scan, and order-preserving assertions."""
    pages_cfg = json.loads(PAGES_JSON.read_bytes().decode("utf-8"))
    data = json.loads(DATA_JSON.read_bytes().decode("utf-8"))
    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "rps-hub.js")
    updated = data["updated"]

    # 1. Baseline JSON-LD validity & unescaped '<' check
    counts, outputs = render_all(pages_cfg, data, theme_v, hub_v, js_v, updated, updated + "T12:00:00Z")
    for rel, content in outputs:
        for raw_ld in re.findall(r'<script type="application/ld\+json">(.*?)</script>', content, re.S):
            if "<" in raw_ld:
                raise RuntimeError(f"Unescaped '<' in JSON-LD of {rel}")
            json.loads(raw_ld)

    # 2. In-memory deletion mutation test (drop 1 badge and 1 sandbox item)
    mut_data = copy.deepcopy(data)
    mut_data["badges"] = [b for b in mut_data["badges"] if b["slug"] != "king-of-the-court"]
    mut_data["sandbox_items"].pop()
    mut_counts, mut_outputs = render_all(pages_cfg, mut_data, theme_v, hub_v, js_v, updated, updated + "T12:00:00Z")
    mut_by_file = dict(mut_outputs)

    if mut_counts["badge_count"] != counts["badge_count"] - 1:
        raise RuntimeError("Badge count did not decrement on mutation")
    if mut_counts["item_count"] != counts["item_count"] - 1:
        raise RuntimeError("Sandbox item count did not decrement on mutation")

    badges_html = mut_by_file["ragdoll-prison-sandbox/badges/index.html"]
    m_desc = re.search(r'<meta name="description" content="([^"]+)"', badges_html)
    if not m_desc or f"all {mut_counts['badge_count']} official Ragdoll Prison Sandbox" not in m_desc.group(1):
        raise RuntimeError("Badges meta description failed dynamic count mutation")
    m_ans = re.search(r'<div class="answer-box">([\s\S]*?)</div>', badges_html)
    if not m_ans or f"<strong>{mut_counts['badge_count']} official Roblox badges</strong>" not in m_ans.group(1):
        raise RuntimeError("Badges answer-box failed dynamic count mutation")
    if f"Showing {mut_counts['badge_count']} of {mut_counts['badge_count']} official badges" not in badges_html:
        raise RuntimeError("Badges live count failed dynamic count mutation")
    if f"0 / {mut_counts['badge_count']} Badges Collected" not in badges_html:
        raise RuntimeError("Badges checklist progress failed dynamic count mutation")

    gp_html = mut_by_file["ragdoll-prison-sandbox/gameplay-and-roles/index.html"]
    if f"All {mut_counts['item_count']} Confirmed Sandbox Tools" not in gp_html:
        raise RuntimeError("Gameplay H2 failed dynamic sandbox item count mutation")

    hub_html = mut_by_file["ragdoll-prison-sandbox/index.html"]
    if f"All {mut_counts['badge_count']} Official Badges Rarity Snapshot" not in hub_html:
        raise RuntimeError("Hub badge snapshot H2 failed dynamic count mutation")

    # 3. Tri-state codes conflict & historical replay test (00 Generator Contract #8)
    # State A: system_live = False
    c_off = copy.deepcopy(data)
    c_off["codes"]["system_live"] = False
    _, out_off = render_all(pages_cfg, c_off, theme_v, hub_v, js_v, updated, updated + "T12:00:00Z")
    html_off = dict(out_off)["ragdoll-prison-sandbox/codes/index.html"]
    if "has not added a code redemption system" not in html_off:
        raise RuntimeError("State A (system_live=False) missing expected no-system message")

    # State B: system_live = True, 0 active, 1 historical expired
    c_zero = copy.deepcopy(data)
    c_zero["codes"]["system_live"] = True
    c_zero["codes"]["active"] = [
        {"code": "PASTCODE", "reward": "500 Cash", "added": "2026-12-20", "expires_at": "2026-12-25T00:00:00Z"},
        {"code": "FUTURECODE", "reward": "999 Cash", "added": "2026-12-30T10:00:00Z", "expires_at": None},
    ]
    c_zero["codes"]["expired"] = [
        {"code": "OLDDROP", "reward": "100 Cash", "added": "2026-12-18", "expired_on": "2026-12-21"}
    ]
    cnt_zero, out_zero = render_all(pages_cfg, c_zero, theme_v, hub_v, js_v, updated, "2026-12-28T12:00:00Z")
    html_zero = dict(out_zero)["ragdoll-prison-sandbox/codes/index.html"]
    if cnt_zero["active_code_count"] != 0 or cnt_zero["expired_code_count"] != 2:
        raise RuntimeError(f"State B counts unexpected: active={cnt_zero['active_code_count']}, exp={cnt_zero['expired_code_count']}")
    if "FUTURECODE" in html_zero or "OLDDROP" not in html_zero or "PASTCODE" not in html_zero:
        raise RuntimeError("State B failed historical expired retention or leaked future code")
    if "has not added a code redemption system" in html_zero:
        raise RuntimeError("State B leaked system_live=False copy")

    # State C: system_live = True, 1 active code (cross-timezone instant check)
    c_on = copy.deepcopy(data)
    c_on["codes"]["system_live"] = True
    c_on["codes"]["active"] = [
        {"code": "WARDEN100", "reward": "100 Coins", "added": "2026-12-28 02:00:00+00:00", "expires_at": "2026-12-29T00:00:00+02:00"}
    ]
    cnt_on, out_on = render_all(pages_cfg, c_on, theme_v, hub_v, js_v, updated, "2026-12-28T12:00:00Z")
    html_on = dict(out_on)["ragdoll-prison-sandbox/codes/index.html"]
    if cnt_on["active_code_count"] != 1 or "WARDEN100" not in html_on or 'data-copy-code="WARDEN100"' not in html_on:
        raise RuntimeError("State C failed active code rendering")
    for forbidden in ("0 active codes", "has not added a code redemption system", "NONE YET"):
        if forbidden in html_on:
            raise RuntimeError(f"State C leaked conflicting copy: {forbidden}")

    # 4. In-place upsert order preservation test
    sample = ["a/1.html", "ragdoll-prison-sandbox/old.html", "b/2.html"]
    res = upsert_prefix_list(sample, "ragdoll-prison-sandbox/", ["ragdoll-prison-sandbox/n1.html", "ragdoll-prison-sandbox/n2.html"])
    if res != ["a/1.html", "ragdoll-prison-sandbox/n1.html", "ragdoll-prison-sandbox/n2.html", "b/2.html"]:
        raise RuntimeError(f"In-place upsert broke order: {res}")

    print("SELF-TEST PASSED (JSON-LD, dynamic mutations, tri-state codes conflict scan, in-place upsert)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of-updated", action="store_true", help="Anchor dates to data.updated for deterministic CI")
    parser.add_argument("--as-of", default="", help="Explicit UTC ISO timestamp for replay testing")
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
    as_of_iso = args.as_of if args.as_of else (updated_date + "T12:00:00Z")

    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "rps-hub.js")

    counts, outputs = render_all(pages_cfg, data, theme_v, hub_v, js_v, updated_date, as_of_iso)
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
