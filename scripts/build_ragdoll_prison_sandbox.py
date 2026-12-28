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


def build_similar_games(data: dict, counts: dict) -> list:
    """Derive the target game row dynamically from data.meta and data.badges so mutations never drift."""
    meta = data["meta"]
    max_p = counts["max_players"]
    server_mode = (
        f"Solo only (Max Players: {max_p})" if max_p == 1 else f"Up to {max_p} players per server"
    )
    badge_names = ", ".join(b["name"] for b in data["badges"])
    target_row = {
        "title": data["game"],
        "creator": f'{meta["group_name"]} (Group {meta["group_id"]})',
        "server_mode": server_mode,
        "setting": "Prison yard sandbox with Warden/Inmate switching, T-Rex, shark, basketball, vehicles & Big Max",
        "badges_sample": badge_names if badge_names else "None listed",
        "is_target": True,
    }
    others = [dict(item, is_target=False) for item in data["other_similar_games"]]
    return [target_row] + others


def compute_counts(data: dict, as_of_iso: str) -> dict:
    badges = data["badges"]
    rarest = min(badges, key=lambda b: float(b["rarity_pct"])) if badges else {
        "name": "None",
        "slug": "",
        "rarity_pct": 0.0,
        "past_day": 0,
        "awarded_total": 0,
        "tier": "None",
        "visual_cue": "",
        "guide_note": "",
    }
    easiest = max(badges, key=lambda b: float(b["rarity_pct"])) if badges else rarest
    system_live, active_codes, expired_codes = filter_codes_as_of(data["codes"], as_of_iso)
    meta = data["meta"]
    total_votes = int(meta["upvotes"]) + int(meta["downvotes"])
    like_ratio = round((int(meta["upvotes"]) / total_votes) * 100, 1) if total_votes else 0.0
    max_p = int(meta["max_players"])
    gp_cnt = int(meta["game_passes_count"])
    return {
        "badge_count": len(badges),
        "rarest_badge": rarest,
        "rarest_badge_name": rarest["name"],
        "rarest_badge_slug": rarest.get("slug", ""),
        "rarest_badge_pct": f"{float(rarest['rarity_pct']):.1f}",
        "rarest_badge_tier": rarest.get("tier", "None"),
        "rarest_badge_total": int(rarest.get("awarded_total", 0)),
        "rarest_badge_past_day": int(rarest.get("past_day", 0)),
        "easiest_badge": easiest,
        "easiest_badge_name": easiest["name"],
        "easiest_badge_pct": f"{float(easiest['rarity_pct']):.1f}",
        "easiest_badge_past_day": int(easiest.get("past_day", 0)),
        "active_code_count": len(active_codes),
        "expired_code_count": len(expired_codes),
        "wrong_code_count": len(data["codes"].get("wrong_game_codes", [])),
        "codes_system_live": system_live,
        "role_count": len(data["roles"]),
        "item_count": len(data["sandbox_items"]),
        "similar_count": 1 + len(data["other_similar_games"]),
        "trend_days": len(data["daily_trend"]),
        "track_count": len(data["soundtrack"]),
        "game_passes_count": gp_cnt,
        "max_players": max_p,
        "is_solo": max_p == 1,
        "last_updated_date": meta["last_updated_date"],
        "snapshot_utc": data.get("snapshot_utc", data["updated"]),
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
        "            <span>Return to the main overview, official snapshot stats, role switcher, and quick tools.</span>\n"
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
    snap = counts["snapshot_utc"]
    title = "Ragdoll Prison Sandbox Guide & Wiki (Roblox)"
    desc = (
        f"Unofficial Ragdoll Prison Sandbox Roblox guide: all {counts['badge_count']} badges "
        f"({counts['rarest_badge_pct']}% {counts['rarest_badge_name']}), {counts['active_code_count']} active codes, "
        f"max-{counts['max_players']} server specs, and Warden vs Inmate modes."
    )
    canonical = pages_cfg["site_url"] + pages_cfg["hub_url"]
    similar_games = build_similar_games(data, counts)

    if counts["is_solo"]:
        mp_faq_ans = (
            f"No. As of {snap}, Ragdoll Prison Sandbox sets its Roblox server size limit to {counts['max_players']} player "
            "with private servers disabled, filling the facility with reactive NPC inmates and guards."
        )
        server_pill = f"Solo · Max {counts['max_players']} Player"
    else:
        mp_faq_ans = (
            f"Yes. As of {snap}, official Roblox server settings allow up to {counts['max_players']} players per server."
        )
        server_pill = f"Up to {counts['max_players']} Players"

    if counts["game_passes_count"] == 0:
        gp_faq_ans = (
            f"No. As of {snap}, the official Roblox store lists 0 paid Game Passes for Ragdoll Prison Sandbox."
        )
    else:
        gp_faq_ans = (
            f"Yes. As of {snap}, the official Roblox store lists {counts['game_passes_count']} paid Game Pass(es) for Ragdoll Prison Sandbox."
        )

    if not counts["codes_system_live"]:
        codes_faq_ans = (
            f"No official promo codes are listed as of {data['codes']['updated']} ({counts['active_code_count']} active). "
            "Igloos has not announced a code redemption menu yet, and codes like MILITARY or TANKS belong to Ragdoll Sandbox."
        )
    elif counts["active_code_count"] == 0:
        if counts["expired_code_count"] > 0:
            codes_faq_ans = (
                f"There are 0 active codes as of {data['codes']['updated']}. All previously announced codes have expired."
            )
        else:
            codes_faq_ans = (
                f"There are 0 active codes listed yet as of {data['codes']['updated']}. No active or expired codes have been posted so far."
            )
    else:
        codes_faq_ans = (
            f"There are {counts['active_code_count']} active code(s) listed by the developer as of {data['codes']['updated']}."
        )

    faqs = [
        (
            "Is Ragdoll Prison Sandbox multiplayer on Roblox?",
            mp_faq_ans,
            '<a href="/ragdoll-prison-sandbox/multiplayer-and-platforms/">See full server specs and comparison</a>',
        ),
        (
            "Are there any active Ragdoll Prison Sandbox codes right now?",
            codes_faq_ans,
            '<a href="/ragdoll-prison-sandbox/codes/">Check codes and Game Passes status</a>',
        ),
        (
            "How many badges are in Ragdoll Prison Sandbox and which is rarest?",
            f"The game has {counts['badge_count']} official Roblox badges created on December 16, 2026. {counts['rarest_badge_name']} has the lowest past-24h visitor win rate at {counts['rarest_badge_pct']}% ({snap} snapshot).",
            '<a href="/ragdoll-prison-sandbox/badges/">Open the interactive badge database</a>',
        ),
        (
            "Does Ragdoll Prison Sandbox have paid Game Passes?",
            gp_faq_ans,
            None,
        ),
        (
            "How is Ragdoll Prison Sandbox different from Ragdoll Prison?",
            "Ragdoll Prison Sandbox is a physics sandbox by Igloos featuring Warden duties, T-Rex and shark hazards, basketball, and Big Max. Ragdoll Prison is a separate experience set on Irongate Island and Bayport with multiplayer and heists.",
            '<a href="/ragdoll-prison-sandbox/multiplayer-and-platforms/#same-name-table">Compare all similarly named games</a>',
        ),
        (
            "Can you switch between Warden and Inmate anytime?",
            "Yes. The official experience description states that you can switch teams whenever you want inside the same session to alternate between running lockdowns and breaking out of cell bars.",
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
        '              <span>Confirm you are playing Igloos\'s experience instead of Irongate Island or Ragdoll Sandbox.</span>\n'
        "            </div>\n"
        "          </a>"
    )

    live_badge_slugs = {b["slug"] for b in data["badges"]}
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
        badge_btn = (
            f'\n            <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/badges/?badge={esc(role["badge_slug"])}">Related Badge</a>'
            if role.get("badge_slug") in live_badge_slugs
            else '\n            <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/badges/">All Badges</a>'
        )
        role_panels.append(
            f'      <div class="role-panel" role="tabpanel" data-role-panel="{esc(role["id"])}"{hidden_attr}>\n'
            '        <div class="prose">\n'
            f'          <h3>{esc(role["name"])} Mode</h3>\n'
            f'          <p>{esc(role["tagline"])}</p>\n'
            f'          <ul class="steps-list">\n{acts}\n          </ul>\n'
            '          <div class="btn-row">\n'
            f'            <a class="btn btn-secondary" href="/ragdoll-prison-sandbox/gameplay-and-roles/#{esc(role["id"])}">Full {esc(role["name"])} Guide</a>'
            f"{badge_btn}\n"
            "          </div>\n"
            "        </div>\n"
            '        <div class="role-panel-media">\n'
            f'          {render_img(role["image"], role["image_alt"], lazy=(idx > 0))}\n'
            "        </div>\n"
            "      </div>"
        )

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

    update_items = []
    for u in pages_cfg["latest_updates"]:
        update_items.append(
            "          <li>\n"
            f'            <span class="update-date">{esc(u["date"])}</span>\n'
            f'            <a href="{esc(u["url"])}">{esc(fmt(u["title"], counts))}</a>\n'
            f'            <p>{esc(fmt(u["note"], counts))}</p>\n'
            "          </li>"
        )

    same_rows = []
    for sg in similar_games:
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
            f'            <span class="hero-tag gold">{esc(server_pill)}</span>',
            f'            <span class="hero-tag sky">{counts["game_passes_count"]} Paid Game Passes</span>',
            "          </div>",
            "          <h1>Ragdoll Prison Sandbox Guide &amp; Wiki</h1>",
            f'          <p class="hub-lead">Official Roblox API snapshot stats ({esc(snap)}), all {counts["badge_count"]} badge daily win rates, code and store checks, and Warden vs Inmate sandbox guides for Igloos\'s Ragdoll Prison Sandbox.</p>',
            '          <div class="hub-status-strip">',
            f'            <span>Roblox · {esc(meta["price_label"])}</span>',
            f'            <span>Creator: {esc(meta["group_name"])}</span>',
            f'            <span>Updated {esc(updated_date)}</span>',
            f'            <span>RBLXSTAT Peak {meta["peak_players"]:,}</span>',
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
            '          <span>Switch teams anytime inside your session</span>',
            "        </div>",
            '        <div class="role-tabs" role="tablist" aria-label="Ragdoll Prison Sandbox modes">',
            *role_tabs,
            "        </div>",
            *role_panels,
            "      </section>",
            '      <section id="badges-snapshot" class="content-section">',
            '        <div class="section-heading-row">',
            f'          <h2>All {counts["badge_count"]} Official Badges Rarity Snapshot</h2>',
            f'          <span>Roblox API snapshot ({esc(snap)}) · Past-24h visitor win rate</span>',
            "        </div>",
            '        <div class="table-scroll">',
            '          <table class="rps-table">',
            "            <thead><tr><th>Badge</th><th>Rarity Tier</th><th>Daily Win Rate</th><th>Past 24h</th><th>Total Awarded</th></tr></thead>",
            "            <tbody>",
            *badge_preview_rows,
            "            </tbody>",
            "          </table>",
            "        </div>",
            '        <div class="btn-row">',
            f'          <a class="btn btn-secondary" href="/ragdoll-prison-sandbox/badges/?tier={esc(counts["rarest_badge_tier"])}">Inspect Rarest {esc(counts["rarest_badge_name"])} ({counts["rarest_badge_pct"]}%)</a>',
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
            f'          <p>Created by Roblox group <strong>{esc(meta["group_name"])}</strong> on {esc(meta["created_date"])} and updated on {esc(meta["last_updated_date"])}, Ragdoll Prison Sandbox is a free {esc(meta["subgenre"])} game built around reactive ragdoll NPCs. Official Roblox API counts show 1.42M+ visits, while public RBLXSTAT logs recorded a {meta["peak_players"]:,} concurrent peak on {esc(meta["peak_date"])} and a 7-day average of {meta["seven_day_avg"]:,} players.</p>',
            f'          <p>Current Roblox configuration sets <strong>max server size to {counts["max_players"]}</strong> and lists <strong>{counts["game_passes_count"]} paid Game Passes</strong>, covering Warden lockdowns, Inmate breakouts, T-Rex and shark enclosures, basketball, vehicles, and Big Max challenges.</p>',
            '          <div class="btn-row">',
            f'            <a class="btn btn-ghost" href="{esc(meta["group_url"])}" target="_blank" rel="noopener noreferrer">Igloos Roblox Group</a>',
            '            <a class="btn btn-ghost" href="/ragdoll-prison-sandbox/codes/">Check Codes &amp; Store</a>',
            "          </div>",
            "        </section>",
            "      </div>",
            '      <section id="same-name-check" class="content-section">',
            "        <h2>Same-Name Game Disambiguation</h2>",
            '        <p class="prose">Search results frequently mix Ragdoll Prison Sandbox with other similarly named Roblox experiences. Confirm which game ID you are playing before trusting external codes or escape routes.</p>',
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
    snap = counts["snapshot_utc"]
    rarest = counts["rarest_badge"]
    easiest = counts["easiest_badge"]
    title = f"Ragdoll Prison Sandbox Badges: All {counts['badge_count']} & Rarity"
    desc = (
        f"Filter all {counts['badge_count']} Ragdoll Prison Sandbox Roblox badges ({updated_date} API snapshot), "
        f"past-24h win rates, checklist, and {counts['rarest_badge_pct']}% {counts['rarest_badge_name']} notes."
    )
    url = "/ragdoll-prison-sandbox/badges/"
    canonical = pages_cfg["site_url"] + url

    bc_html, bc_schema = build_breadcrumbs(pages_cfg, f"All {counts['badge_count']} Badges", url)
    faqs = [
        (
            "How many badges exist in Ragdoll Prison Sandbox?",
            f"There are {counts['badge_count']} official Roblox badges listed in Ragdoll Prison Sandbox under Universe ID {meta['universe_id']} ({snap} snapshot).",
            None,
        ),
        (
            "Which badge has the lowest daily win rate in Ragdoll Prison Sandbox?",
            f"{rarest['name']} is the rarest tracked badge at a {counts['rarest_badge_pct']}% past-24h visitor win rate ({rarest['awarded_total']:,} total awards). Its official Roblox description is blank, so exact trigger thresholds are not published.",
            None,
        ),
        (
            "What does Daily Win Rate mean on Roblox badge pages?",
            "Roblox calculates badge winRatePercentage as the share of players who visited the experience during the past 24 hours and earned that badge, rather than an all-time percentage across every historical visitor.",
            None,
        ),
        (
            "Why do official Roblox badge pages show no description?",
            f"Igloos published all {counts['badge_count']} badges with empty description fields on Roblox. Each entry above keeps official API numbers separate from artwork-based visual clues so unconfirmed thresholds are never guessed.",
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
            f'              <span class="tier-tag {tier_class(b["tier"])}">{esc(b["tier"])} · {b["rarity_pct"]:.1f}% daily</span>\n'
            "            </div>\n"
            "          </div>\n"
            f'          <p><strong>Artwork clue (visual inference):</strong> {esc(b["visual_cue"])}</p>\n'
            f'          <p><strong>Status &amp; note:</strong> {esc(b["guide_note"])}</p>\n'
            f'          <p><strong>API snapshot ({esc(snap)}):</strong> {b["past_day"]:,} past 24h · {b["awarded_total"]:,} total · Added {esc(b["created"])}.</p>\n'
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
            f'        <span class="meta-pill">Rarest: {esc(rarest["name"])} ({counts["rarest_badge_pct"]}% daily)</span>',
            "      </p>",
            "    </div>",
            '    <div class="answer-box">',
            '      <span class="answer-kicker">Quick Database Summary</span>',
            f'      <p>All <strong>{counts["badge_count"]} official Roblox badges</strong> ({esc(snap)} API snapshot), from {counts["easiest_badge_pct"]}% <strong>{esc(easiest["name"])}</strong> to <strong>{counts["rarest_badge_pct"]}% {esc(rarest["name"])}</strong>. Percentages show Roblox past-24h visitor win rates; written badge descriptions are blank.</p>',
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
            '          <option value="rarity-asc">Rarest First (Daily Win Rate Low-High)</option>',
            '          <option value="rarity-desc">Easiest First (Daily Win Rate High-Low)</option>',
            '          <option value="daily-desc">Most Earned Past 24h</option>',
            '          <option value="total-desc">Most Earned All-Time</option>',
            "        </select>",
            "      </div>",
            "    </div>",
            '    <div class="filter-status-row">',
            f'      <span id="badges-count" aria-live="polite">Showing {counts["badge_count"]} of {counts["badge_count"]} official badges</span>',
            f'      <span>Data: Roblox Badges API · {esc(snap)}</span>',
            "    </div>",
            '    <div class="table-scroll">',
            '      <table id="badges-table" class="rps-table">',
            "        <thead><tr><th>Badge</th><th>Tier</th><th>Daily Win Rate</th><th>Past 24h</th><th>Total Awarded</th><th>Mode Cue</th><th>Checklist</th></tr></thead>",
            "        <tbody>",
            *rows_html,
            f'          <tr id="badges-empty-row" hidden><td colspan="7">No badges match the current filter. Click Reset Filters to view all {counts["badge_count"]} official badges.</td></tr>',
            "        </tbody>",
            "      </table>",
            "    </div>",
            '    <section id="badge-profiles" class="content-section">',
            f'      <h2>Artwork Clues &amp; API Notes for All {counts["badge_count"]} Badges</h2>',
            '      <p class="prose">Official Roblox badge listings for Ragdoll Prison Sandbox leave written trigger descriptions empty. Each card below separates verified API counts from visual-cue inferences drawn from the official artwork.</p>',
            '      <div class="card-grid">',
            *profile_cards,
            "      </div>",
            "    </section>",
            '    <section id="rare-focus" class="content-section prose">',
            f'      <h2>Rarest Badge Spotlight: {esc(rarest["name"])} ({counts["rarest_badge_pct"]}% Daily Win Rate)</h2>',
            f'      <p>In the {esc(snap)} Roblox API snapshot, <strong>{esc(easiest["name"])}</strong> recorded {easiest["past_day"]:,} past-24h awards ({counts["easiest_badge_pct"]}% daily win rate), whereas <strong>{esc(rarest["name"])}</strong> recorded only {rarest["past_day"]:,} past-24h awards ({rarest["awarded_total"]:,} total, {counts["rarest_badge_pct"]}% daily win rate). Visual cue from official badge artwork: {esc(rarest["visual_cue"])} {esc(rarest["guide_note"])}</p>',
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
        f"{counts['game_passes_count']} paid Game Passes check, and {counts['wrong_code_count']} wrong-game codes to skip."
    )
    url = "/ragdoll-prison-sandbox/codes/"
    canonical = pages_cfg["site_url"] + url
    bc_html, bc_schema = build_breadcrumbs(pages_cfg, "Codes & Game Passes", url)

    if counts["game_passes_count"] == 0:
        gp_clause = "the official Roblox store lists <strong>0 paid Game Passes</strong>—every listed sandbox feature is free to access."
        gp_faq_ans = "No. As of the latest Roblox Store API snapshot, Ragdoll Prison Sandbox lists 0 paid Game Passes."
        gp_fig_caption = "Featured Warden and Sandbox props are accessible with 0 paid Game Passes listed on Roblox."
        gp_store_body = (
            f'Both the Roblox Game Passes API and the experience Store tab show <strong>0 paid passes</strong> '
            f'for Universe ID {meta["universe_id"]}. Every base Warden, Inmate, and Sandbox activity listed on the '
            'experience page is accessible without buying Robux passes.'
        )
    else:
        gp_clause = f'the base game is free to launch while the official Roblox store lists <strong>{counts["game_passes_count"]} optional paid Game Pass(es)</strong>.'
        gp_faq_ans = f"The base game is free to launch on Roblox, and the official store lists {counts['game_passes_count']} optional paid Game Pass(es) for Ragdoll Prison Sandbox."
        gp_fig_caption = f"Official artwork for Ragdoll Prison Sandbox ({counts['game_passes_count']} optional paid Game Pass(es) currently listed on Roblox)."
        gp_store_body = (
            f'The base experience is free to join, and the Roblox Store currently lists <strong>{counts["game_passes_count"]} optional paid Game Pass(es)</strong> '
            f'under Universe ID {meta["universe_id"]}. Check pass descriptions on the official Roblox Store tab before purchasing.'
        )

    if not sys_live:
        answer_html = (
            f'<p><strong>{counts["active_code_count"]} active codes</strong> found as of {esc(code_updated)}. '
            f'No official promo codes or code redemption menu are announced on the Ragdoll Prison Sandbox Roblox page yet, and {gp_clause}</p>'
        )
        active_rows = (
            '          <tr>\n'
            '            <td><span class="code-chip">NONE LISTED</span></td>\n'
            '            <td>No official promo codes or redemption menu announced yet</td>\n'
            f'            <td>{esc(code_updated)}</td>\n'
            '            <td>Watch official Roblox listing</td>\n'
            "          </tr>"
        )
        redeem_section = (
            '    <section id="redeem-status" class="content-section prose">\n'
            "      <h2>Is There a Code Redemption Menu?</h2>\n"
            f'      <p>As of {esc(code_updated)}, no official promo codes or code redemption box are published in the Ragdoll Prison Sandbox description. Sites claiming a Settings or Store Codes tab copy generic steps from other ragdoll experiences.</p>\n'
            '      <ol class="steps-list">\n'
            f'        <li>Open the <a href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">official Ragdoll Prison Sandbox Roblox page</a> to check for update notes.</li>\n'
            f'        <li>Follow the <a href="{esc(meta["group_url"])}" target="_blank" rel="noopener noreferrer">Igloos Roblox community group</a> ({meta["group_members"]:,} members) for future announcements.</li>\n'
            "        <li>Skip third-party lists citing military tanks or Irongate Island cash—those belong to different Roblox games.</li>\n"
            "      </ol>\n"
            "    </section>"
        )
        faq_active_answer = (
            f"As of {code_updated}, no official promo codes are listed for Ragdoll Prison Sandbox ({counts['active_code_count']} active), and no code redemption menu has been announced."
        )
    elif len(active_list) == 0:
        zero_note = (
            "All previously listed rewards have expired"
            if len(expired_list) > 0
            else "No active or expired codes have been posted yet"
        )
        answer_html = (
            f'<p><strong>0 active codes</strong> are available right now ({esc(code_updated)}). '
            "The in-game redemption menu is active, and newly released rewards will appear below when Igloos posts the next drop.</p>"
        )
        active_rows = (
            '          <tr>\n'
            '            <td><span class="code-chip">NO ACTIVE CODES</span></td>\n'
            f'            <td>{esc(zero_note)}</td>\n'
            f'            <td>{esc(code_updated)}</td>\n'
            '            <td>Await next Igloos drop</td>\n'
            "          </tr>"
        )
        redeem_section = (
            '    <section id="redeem-status" class="content-section prose">\n'
            "      <h2>How to Redeem Future Codes</h2>\n"
            '      <ol class="steps-list">\n'
            f'        <li>Launch <a href="{esc(meta["official_url"])}" target="_blank" rel="noopener noreferrer">Ragdoll Prison Sandbox on Roblox</a>.</li>\n'
            "        <li>Open the in-game Codes menu once Igloos posts a new drop.</li>\n"
            "        <li>Enter the exact capitalization and confirm inside a fresh server.</li>\n"
            "      </ol>\n"
            "    </section>"
        )
        faq_active_answer = (
            f"There are 0 active codes right now as of {code_updated}. {zero_note}; watch the official Roblox listing or Igloos group for the next drop."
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
            "        <li>Open the in-game Codes menu and paste an active code from the table above.</li>\n"
            "        <li>Confirm redemption; if a brand-new code fails, rejoin to load an updated server build.</li>\n"
            "      </ol>\n"
            "    </section>"
        )
        faq_active_answer = (
            f"There are {len(active_list)} active code(s) listed by the developer as of {code_updated}. Enter them exactly as shown in the table at the top of this page."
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
            "Why do MILITARY and TANKS not work in Ragdoll Prison Sandbox?",
            "Those codes belong to a separate Roblox experience called Ragdoll Sandbox (Place 113398609378596), which features military weapons and tanks. They are not valid in Igloos's Ragdoll Prison Sandbox.",
            None,
        ),
        (
            "Does Ragdoll Prison Sandbox have paid Game Passes?",
            gp_faq_ans,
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
            '      <span class="answer-kicker">Code Status Snapshot</span>',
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
            f'      {render_img("/assets/ragdoll-prison-sandbox/promo/rps-sandbox-tools.webp", "Ragdoll Prison Sandbox official artwork featuring the Warden grab beam and sandbox props including frying pan, spring, boxing glove, green potion, basketball, and banana peel")}',
            f'      <figcaption>{esc(gp_fig_caption)}</figcaption>',
            "    </figure>",
            expired_section,
            '    <section id="wrong-game-codes" class="content-section">',
            f'      <h2>{counts["wrong_code_count"]} Misattributed Codes From Ragdoll Sandbox (Skip These)</h2>',
            '      <p class="prose">Because multiple Roblox games share the words Ragdoll, Prison, and Sandbox, external lists often copy codes from different Place IDs. Avoid wasting time on the unrelated entries below.</p>',
            '      <div class="table-scroll">',
            '        <table class="rps-table">',
            "          <thead><tr><th>Misattributed Code</th><th>Actual Game</th><th>Why It Does Not Apply Here</th></tr></thead>",
            "          <tbody>",
            *wrong_rows,
            "          </tbody>",
            "        </table>",
            "      </div>",
            '      <div class="callout">',
            '        <strong>Also do not mix up Ragdoll Prison (Place 92528719214375):</strong> Guides mentioning Irongate Island, Bayport City, bank heists, or multiplayer crews describe a separate Roblox game rather than Igloos\'s Ragdoll Prison Sandbox.',
            "      </div>",
            "    </section>",
            redeem_section,
            '    <section id="store-check" class="content-section prose">',
            f'      <h2>Roblox Store &amp; Game Passes ({counts["game_passes_count"]} Listed)</h2>',
            f"      <p>{gp_store_body}</p>",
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
    rarest = counts["rarest_badge"]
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
    for r in data["roles"]:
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

    # Dynamic badge roadmap cards sorted easiest -> rarest so mutation never leaves stale badges
    roadmap_cards = []
    for step_idx, b in enumerate(sorted(data["badges"], key=lambda x: -float(x["rarity_pct"])), start=1):
        roadmap_cards.append(
            '        <div class="info-card"><div class="info-card-head">'
            f'{render_img(b["icon"], "", lazy=True, fixed_size=(52, 52))}'
            f'<div><h3>{step_idx}. {esc(b["name"])} ({b["rarity_pct"]:.1f}% daily)</h3>'
            f'<span class="tier-tag {tier_class(b["tier"])}">{esc(b["tier"])} · {esc(b["related_mode"])}</span></div></div>'
            f'<p>{esc(b["guide_note"])}</p></div>'
        )

    tracks_html = "\n".join(
        f'        <li><strong>{esc(t["title"])}</strong> — {esc(t["artist"])}</li>' for t in data["soundtrack"]
    )
    session_label = (
        f"solo session (max {counts['max_players']} player)"
        if counts["is_solo"]
        else f"server (up to {counts['max_players']} players)"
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
            f'        <li><strong>Launch your {esc(session_label)} on Roblox:</strong> Reactive NPCs populate the prison yard immediately so you can test physics interactions without waiting for other players.</li>',
            "        <li><strong>Try the Warden routine first:</strong> Control the prison schedule, call a lockdown, cuff unruly NPC inmates to escort them back into cells, and cook meals.</li>",
            "        <li><strong>Switch teams to Inmate anytime:</strong> Punch through your cell bars to stage an escape, spark a prison riot, and see how nearby NPCs react to physical knockouts.</li>",
            "        <li><strong>Experiment with Sandbox physics toys:</strong> Use the grab beam to drag and fling ragdolls, set spring and banana peel traps, and test green-flask mutations.</li>",
            f'        <li><strong>Explore headline yard set-pieces:</strong> Feed ragdolls to the T-Rex or shark, drive vehicles, play yard basketball, and challenge Big Max while tracking all {counts["badge_count"]} official badges (rarest: {esc(rarest["name"])} at {counts["rarest_badge_pct"]}% daily win rate).</li>',
            "      </ol>",
            "    </div>",
            '    <nav class="toc-bar" aria-label="Page sections">',
            f'      <a href="#three-modes">{counts["role_count"]} Playable Modes</a>',
            '      <a href="#sandbox-items">Confirmed Tools &amp; Hazards</a>',
            '      <a href="#badge-roadmap">Badge Overview</a>',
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
            f'      <h2>All {counts["badge_count"]} Official Badges by Daily Win Rate</h2>',
            '      <p class="prose">Official badge descriptions on Roblox are currently blank, so cards below pair verified daily win rates with visual clues from the badge artwork rather than unconfirmed trigger rules.</p>',
            '      <div class="card-grid">',
            *roadmap_cards,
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
    snap = counts["snapshot_utc"]
    similar_games = build_similar_games(data, counts)
    title = f"Ragdoll Prison Sandbox Multiplayer (Max {counts['max_players']}) & Specs"
    desc = (
        f"Ragdoll Prison Sandbox Roblox server size (max {counts['max_players']}), private server rules, "
        f"platform specs, and comparison of {counts['similar_count']} similarly named prison ragdoll games."
    )
    url = "/ragdoll-prison-sandbox/multiplayer-and-platforms/"
    canonical = pages_cfg["site_url"] + url
    bc_html, bc_schema = build_breadcrumbs(pages_cfg, "Multiplayer & Platforms", url)

    if counts["is_solo"]:
        mp_answer = (
            f'<strong>Ragdoll Prison Sandbox is single-player only (as of {esc(snap)}).</strong> '
            f'Every server is capped at <strong>{counts["max_players"]} player</strong> with Private Servers disabled, '
            'filling your prison yard with reactive NPC inmates, traps, T-Rex and shark set-pieces.'
        )
        mp_pill = f"Solo Only · Max {counts['max_players']} Player"
        friends_faq = (
            f"Not in the same server. The Roblox API sets Max Players to {counts['max_players']} and disables Private Servers, so every player gets a dedicated solo sandbox populated by reactive NPCs."
        )
        server_note = "Solo sandbox only; friends cannot join the same prison instance."
    else:
        mp_answer = (
            f'<strong>Ragdoll Prison Sandbox supports up to {counts["max_players"]} players per server (as of {esc(snap)}).</strong>'
        )
        mp_pill = f"Max {counts['max_players']} Players"
        friends_faq = (
            f"Yes. Official Roblox settings currently allow up to {counts['max_players']} players in the same server."
        )
        server_note = f"Supports up to {counts['max_players']} players per server instance."

    faqs = [
        ("Can you play Ragdoll Prison Sandbox with friends?", friends_faq, None),
        (
            "Why did a video show multiplayer, Bayport City, and bank heists?",
            "Those videos cover a different Roblox experience called Ragdoll Prison (Place 92528719214375, set on Irongate Island and Bayport with Online Multiplayer Alpha), not Igloos's Ragdoll Prison Sandbox.",
            None,
        ),
        (
            "Does Ragdoll Prison Sandbox support Voice Chat or Camera?",
            "No. Official Roblox settings show both Voice Chat and Camera input are disabled, and avatar rendering uses MorphToR15.",
            None,
        ),
        (
            "What devices can run Ragdoll Prison Sandbox?",
            f"It launches through the standard Roblox client on supported desktop, mobile, and console platforms at no cost, with {counts['game_passes_count']} paid Game Passes currently listed.",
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
    for sg in similar_games:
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
            f'        <span class="meta-pill accent">{esc(mp_pill)}</span>',
            f'        <span class="meta-pill">Place {meta["root_place_id"]}</span>',
            "      </p>",
            "    </div>",
            '    <div class="answer-box">',
            '      <span class="answer-kicker">Direct Answer</span>',
            f"      <p>{mp_answer}</p>",
            "    </div>",
            '    <div class="table-scroll">',
            '      <table class="rps-table">',
            "        <thead><tr><th>Specification</th><th>Official Value</th><th>What It Means for Players</th></tr></thead>",
            "        <tbody>",
            f'          <tr><td><strong>Server Size</strong></td><td>{counts["max_players"]} Player(s)</td><td>{esc(server_note)}</td></tr>',
            '          <tr><td><strong>Private Servers</strong></td><td>Disabled</td><td>No VIP server rentals are currently enabled on this experience.</td></tr>',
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
            '      <p class="prose">Most player confusion over multiplayer lobbies, Bayport heists, or rejected promo codes comes from mixing up separate Roblox experiences with nearly identical titles.</p>',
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
            f'      <h2>Recent {counts["trend_days"]}-Day Player Growth (RBLXSTAT Public Logs)</h2>',
            f'      <p class="prose">Third-party RBLXSTAT logs (sampled {esc(snap)}) show Ragdoll Prison Sandbox climbing from under 100 average players on December 20 to a <strong>{meta["peak_players"]:,} concurrent peak</strong> on {esc(meta["peak_date"])} and ranking #{meta["sim_rank"]:,} of {meta["sim_total"]:,} active Simulation games (Top 7%).</p>',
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
    snap = counts["snapshot_utc"]
    title = "About This Ragdoll Prison Sandbox Guide"
    desc = (
        f"Editorial scope, Roblox API snapshot methodology ({updated_date}), and correction policy for the unofficial "
        f"Ragdoll Prison Sandbox guide ({counts['badge_count']} badges, {counts['role_count']} modes)."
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
            "      <h2>Data Snapshot &amp; Accuracy Standards</h2>",
            f'      <p>Metadata, server caps (max {counts["max_players"]} player), store pass counts ({counts["game_passes_count"]} Game Passes), and all {counts["badge_count"]} badge statistics come from public Roblox Games, Badges, and Game Passes API snapshots captured on {esc(snap)}, while multi-day concurrency history and Simulation rankings are clearly attributed to public RBLXSTAT logs.</p>',
            "      <p>When official Roblox badge descriptions or in-game keybinds are not publicly published, this guide keeps artwork-based clues labeled as visual inferences and avoids inventing unconfirmed trigger thresholds.</p>",
            "      <h2>Covered Sections</h2>",
            '      <ul class="steps-list">',
            f'        <li><a href="/ragdoll-prison-sandbox/badges/">All {counts["badge_count"]} Badges &amp; Rarity Database</a> — Snapshot daily win rates, 24-hour awards, and local browser checklist.</li>',
            f'        <li><a href="/ragdoll-prison-sandbox/codes/">Codes &amp; Store Status</a> — Official code availability ({counts["active_code_count"]} active), free store check, and wrong-game code alerts.</li>',
            f'        <li><a href="/ragdoll-prison-sandbox/gameplay-and-roles/">Gameplay &amp; Roles Guide</a> — All {counts["role_count"]} playable modes and {counts["item_count"]} confirmed sandbox features.</li>',
            f'        <li><a href="/ragdoll-prison-sandbox/multiplayer-and-platforms/">Multiplayer &amp; Platform Specs</a> — Server size specs and disambiguation against Ragdoll Prison.</li>',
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
            f"{counts['active_code_count']} active codes, max-{counts['max_players']} specs & Warden vs Inmate modes."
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
    """In-memory single-source-of-truth mutations, tri-state full-HTML/JSON-LD codes scan, and order assertions."""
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

    # 2. Mutation A: drop king-of-the-court & seeing-stars, tweak remaining badge values -> verify zero stale text/links
    mut_data = copy.deepcopy(data)
    mut_data["badges"] = [b for b in mut_data["badges"] if b["slug"] not in ("king-of-the-court", "seeing-stars")]
    mut_data["sandbox_items"].pop()
    mut_counts, mut_outputs = render_all(pages_cfg, mut_data, theme_v, hub_v, js_v, updated, updated + "T12:00:00Z")
    mut_by_file = dict(mut_outputs)

    if mut_counts["badge_count"] != counts["badge_count"] - 2:
        raise RuntimeError("Badge count did not decrement on mutation")
    if mut_counts["rarest_badge_name"] != "Back Behind Bars":
        raise RuntimeError(f"Expected new rarest Back Behind Bars, got {mut_counts['rarest_badge_name']}")

    badges_html = mut_by_file["ragdoll-prison-sandbox/badges/index.html"]
    for stale in ("King of the Court", "crowned basketball", "all five badges"):
        if stale.lower() in badges_html.lower():
            raise RuntimeError(f"Badges page leaked stale deleted-badge copy: {stale}")
    hub_mut = mut_by_file["ragdoll-prison-sandbox/index.html"]
    if "?badge=seeing-stars" in hub_mut:
        raise RuntimeError("Hub role panel leaked deleted ?badge=seeing-stars link")

    # 2b. Numeric value update mutation: change King of the Court rarity/total and verify old numbers vanish
    num_data = copy.deepcopy(data)
    for b in num_data["badges"]:
        if b["slug"] == "king-of-the-court":
            b["rarity_pct"] = 2.5
            b["awarded_total"] = 9999
    _, num_outputs = render_all(pages_cfg, num_data, theme_v, hub_v, js_v, updated, updated + "T12:00:00Z")
    num_badges_html = dict(num_outputs)["ragdoll-prison-sandbox/badges/index.html"]
    if "2.5%" not in num_badges_html or "9,999" not in num_badges_html or "1.9%" in num_badges_html or "8,645" in num_badges_html:
        raise RuntimeError("Badges numeric mutation leaked stale 1.9% or 8,645 values")

    gp_html = mut_by_file["ragdoll-prison-sandbox/gameplay-and-roles/index.html"]
    if "King of the Court" in gp_html or "1.9%" in gp_html:
        raise RuntimeError("Gameplay page leaked deleted King of the Court reference")
    if f"All {mut_counts['item_count']} Confirmed Sandbox Tools" not in gp_html:
        raise RuntimeError("Gameplay H2 failed dynamic sandbox item count mutation")

    # 3. Mutation B: max_players = 2 and game_passes_count = 1 -> verify tables & FAQs update cleanly
    mut_mp = copy.deepcopy(data)
    mut_mp["meta"]["max_players"] = 2
    mut_mp["meta"]["game_passes_count"] = 1
    _, mp_outputs = render_all(pages_cfg, mut_mp, theme_v, hub_v, js_v, updated, updated + "T12:00:00Z")
    mp_by_file = dict(mp_outputs)

    hub_mp = mp_by_file["ragdoll-prison-sandbox/index.html"]
    if "Solo only (Max Players: 1)" in hub_mp or "Up to 2 players per server" not in hub_mp:
        raise RuntimeError("Hub comparison table failed max_players=2 dynamic derivation")
    if "No. As of" in hub_mp:
        raise RuntimeError("Hub FAQ still answered No when max_players=2 and game_passes_count=1")

    mp_html = mp_by_file["ragdoll-prison-sandbox/multiplayer-and-platforms/index.html"]
    if "Solo only (Max Players: 1)" in mp_html or "Up to 2 players per server" not in mp_html:
        raise RuntimeError("Multiplayer comparison table failed max_players=2 dynamic derivation")

    codes_gp = mp_by_file["ragdoll-prison-sandbox/codes/index.html"]
    if "0 paid Game Passes" in codes_gp or "1 optional paid Game Pass(es)" not in codes_gp:
        raise RuntimeError("Codes page failed game_passes_count=1 dynamic derivation")

    # 4. Tri-state codes full-HTML + JSON-LD conflict scan (including empty-history live=True)
    c_off = copy.deepcopy(data)
    c_off["codes"]["system_live"] = False
    _, out_off = render_all(pages_cfg, c_off, theme_v, hub_v, js_v, updated, updated + "T12:00:00Z")
    html_off = dict(out_off)["ragdoll-prison-sandbox/codes/index.html"]
    if "NONE LISTED" not in html_off:
        raise RuntimeError("State A (system_live=False) missing NONE LISTED")

    c_empty_hist = copy.deepcopy(data)
    c_empty_hist["codes"]["system_live"] = True
    c_empty_hist["codes"]["active"] = []
    c_empty_hist["codes"]["expired"] = []
    _, out_eh = render_all(pages_cfg, c_empty_hist, theme_v, hub_v, js_v, updated, "2026-12-28T12:00:00Z")
    for rel_eh in ("ragdoll-prison-sandbox/index.html", "ragdoll-prison-sandbox/codes/index.html"):
        h_eh = dict(out_eh)[rel_eh]
        if "previously announced codes have expired" in h_eh.lower() or "previously listed rewards have expired" in h_eh.lower():
            raise RuntimeError(f"Empty-history system_live=True leaked expired-codes claim in {rel_eh}")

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
    for forbidden in ("no code redemption menu", "no code redemption box", "NONE LISTED", "has not announced a code redemption"):
        if forbidden.lower() in html_zero.lower():
            raise RuntimeError(f"State B leaked system_live=False copy: {forbidden}")

    c_on = copy.deepcopy(data)
    c_on["codes"]["system_live"] = True
    c_on["codes"]["active"] = [
        {"code": "WARDEN100", "reward": "100 Coins", "added": "2026-12-28 02:00:00+00:00", "expires_at": "2026-12-29T00:00:00+02:00"}
    ]
    cnt_on, out_on = render_all(pages_cfg, c_on, theme_v, hub_v, js_v, updated, "2026-12-28T12:00:00Z")
    html_on = dict(out_on)["ragdoll-prison-sandbox/codes/index.html"]
    if cnt_on["active_code_count"] != 1 or "WARDEN100" not in html_on or 'data-copy-code="WARDEN100"' not in html_on:
        raise RuntimeError("State C failed active code rendering")
    for forbidden in ("0 active codes", "no code redemption menu", "no code redemption box", "NONE LISTED", "has not announced a code redemption"):
        if forbidden.lower() in html_on.lower():
            raise RuntimeError(f"State C leaked conflicting copy: {forbidden}")

    # 5. In-place upsert order preservation test
    sample = ["a/1.html", "ragdoll-prison-sandbox/old.html", "b/2.html"]
    res = upsert_prefix_list(sample, "ragdoll-prison-sandbox/", ["ragdoll-prison-sandbox/n1.html", "ragdoll-prison-sandbox/n2.html"])
    if res != ["a/1.html", "ragdoll-prison-sandbox/n1.html", "ragdoll-prison-sandbox/n2.html", "b/2.html"]:
        raise RuntimeError(f"In-place upsert broke order: {res}")

    print("SELF-TEST PASSED (JSON-LD, badge/item/server/store mutations, full-HTML tri-state codes scan, in-place upsert)")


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
