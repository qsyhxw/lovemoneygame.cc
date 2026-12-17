"""Deterministic static generator for the Dating Killmulator GAME_HUB on lovemoneygame.cc."""
import argparse
import hashlib
import html
import json
import re
from pathlib import Path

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


def esc(s):
    return html.escape(str(s), quote=True)


def short_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:8]


def json_ld_script(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    safe = raw.replace("<", "\\u003c")
    return f'<script type="application/ld+json">{safe}</script>'


def verify_ga4_hash():
    actual = hashlib.sha256(GA4_INLINE.strip().encode("utf-8")).hexdigest()
    if actual != EXPECTED_GA4_SHA:
        raise RuntimeError(f"GA4 inline script SHA mismatch: {actual} != {EXPECTED_GA4_SHA}")


def render_head(title, desc, canonical, og_img, theme_v, hub_v=None, include_ads=True, schemas=None):
    ads_block = ""
    if include_ads:
        ads_block = f"""  <script async src="{ADSENSE_SRC}" crossorigin="anonymous"></script>
  <script async src="{GA4_SRC}"></script>
  <script>
    {GA4_INLINE}
  </script>"""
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
    return f"""  <a class="dk-skip-link" href="#main-content">Skip to content</a>
  <header class="dk-header">
    <div class="dk-header-inner">
      <a class="dk-brand" href="/dating-killmulator/">
        <img class="dk-brand-icon" src="/assets/dating-killmulator/icons/dk-logo-icon.webp" alt="" width="34" height="34">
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
        plain_a = html.unescape(re.sub(r"<[^>]+>", "", f["a"])).strip()
        entities.append({
            "@type": "Question",
            "name": f["q"],
            "acceptedAnswer": {"@type": "Answer", "text": plain_a}
        })
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": entities}


def render_faq_section(faqs, heading="Frequently Asked Questions"):
    items = []
    for f in faqs:
        items.append(f"""      <details>
        <summary>{esc(f["q"])}</summary>
        <p>{f["a"]}</p>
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
        cards.append(f"""        <a class="dk-related-card" href="{esc(target['url'])}">
          <img class="dk-char-avatar" src="{esc(target['thumb'])}" alt="" width="48" height="48" loading="lazy">
          <span>{esc(target['title'])}</span>
        </a>""")
    if current_page["slug"] != "":
        cards.append("""        <a class="dk-related-card" href="/dating-killmulator/">
          <img class="dk-char-avatar" src="/assets/dating-killmulator/icons/dk-logo-icon.webp" alt="" width="48" height="48" loading="lazy">
          <span>Dating Killmulator Hub</span>
        </a>""")
    return f"""    <section class="dk-related" aria-labelledby="related-heading">
      <h2 id="related-heading">Next Guides</h2>
      <div class="dk-related-grid">
{chr(10).join(cards)}
      </div>
    </section>"""


def render_footer(pages_cfg, js_v):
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
      <span>Updated {esc(pages_cfg["updated"])} · Hosted on lovemoneygame.cc</span>
      <nav class="dk-footer-info" aria-label="Zone information">
        {info_links}
      </nav>
    </div>
  </footer>
  <script defer src="/assets/dating-killmulator/dk-hub.js?v={js_v}"></script>
</body>
</html>"""


def build_hub(pages_cfg, data, theme_v, hub_v, js_v):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "")
    chars = data["characters"]
    main_chars = [c for c in chars if c["category"] == "main"]
    endings_count = len(data["endings"])
    char_count = len(chars)
    main_count = len(main_chars)

    task_pages = sorted([p for p in pages_cfg["pages"] if p.get("card", 0) > 0], key=lambda x: x["card"])
    task_cards = []
    for tp in task_pages:
        task_cards.append(f"""      <a class="dk-task-card" href="{esc(tp['url'])}">
        <img class="dk-task-icon" src="{esc(tp['thumb'])}" alt="" width="52" height="52">
        <span>
          <span class="dk-task-title">{esc(tp['title'])}</span>
          <span class="dk-task-desc">{esc(tp['card_desc'])}</span>
        </span>
      </a>""")

    main_rows = []
    for c in main_chars:
        main_rows.append(f"""          <tr>
            <td><div class="dk-char-cell"><img class="dk-char-avatar" src="{esc(c['icon'])}" alt="" width="48" height="48" loading="lazy"><a href="{esc(c['route_anchor'])}">{esc(c['name'])}</a></div></td>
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

    title = "Dating Killmulator Guide & Wiki: Routes, Endings & Cast"
    desc = f"Unofficial Dating Killmulator guide covering all {char_count} characters, {main_count} main routes, {endings_count} ending paths, Ch. 1–14 walkthrough, PlayFab cloud saves, and Part 2."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [faq_schema(pages_cfg["hub_faq"])]

    body = f"""{render_head(title, desc, canonical, page['thumb'], theme_v, hub_v=hub_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-hub" data-format="hub">
{render_header(pages_cfg, "")}
  <main id="main-content" class="dk-main">
    <section class="dk-hero">
      <div>
        <h1>Dating Killmulator Guide &amp; Wiki</h1>
        <p class="dk-hero-status">HTML5 · PC · Android · Free (+ Optional DLC) · {esc(data['version'])} · Updated {esc(data['updated'])} · Unofficial</p>
        <p class="dk-hero-lead">Complete fan reference for Coolom Games' dark romantic-comedy visual novel: {char_count} profiled characters, {main_count} main romance routes, Chapter 1–14 checkpoints, Caleb's Season 2 flag, and official PlayFab save recovery.</p>
        <a class="dk-btn" href="{esc(data['official']['itch_part1'])}" rel="noopener noreferrer" target="_blank">Play Free on Official itch.io</a>
      </div>
      <figure class="dk-hero-media">
        <img src="/assets/dating-killmulator/promo/dk-hero.webp" alt="Dating Killmulator key art showing Cain Montgomery in front of polaroid clues labeled Liar, Italian, and Murder" width="1080" height="607">
      </figure>
    </section>

    <div class="dk-task-grid" aria-label="Core Dating Killmulator guides">
{chr(10).join(task_cards)}
    </div>

    <section aria-labelledby="main-routes-preview">
      <h2 id="main-routes-preview">Main Romance Routes Snapshot ({main_count} Official Season 2 Mains)</h2>
      <p>Your PlayFab account carries four flags from Part 1 (Chapters 1–14) into Part 2 (Chapter 15+): custom character name, character bar color, whether you killed Caleb in Chapter 5, and which of the {main_count} Main leads below you locked in.</p>
      <div class="dk-table-wrap">
        <table class="dk-table">
          <thead>
            <tr>
              <th>Main Lead</th>
              <th>Role / Occupation</th>
              <th>MBTI</th>
              <th>Route Focus</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(main_rows)}
          </tbody>
        </table>
      </div>
      <p>Need the full cast beyond the three mains? Open the <a href="/dating-killmulator/characters/">searchable {char_count}-character database</a> or jump straight to the <a href="/dating-killmulator/endings/">all endings &amp; Caleb branch guide</a>.</p>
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
      <p>The December 2026 Huge Optimization Update refreshed the browser, desktop, and Android builds ahead of the final major update planned for early 2027. Check <a href="/dating-killmulator/platforms/">Where to Play &amp; Part 2</a> for download sizes and <a href="/dating-killmulator/how-to-save/">How to Save</a> to protect your PlayFab progress.</p>
    </section>

{render_faq_section(pages_cfg["hub_faq"])}
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_characters(pages_cfg, data, theme_v, js_v):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "characters")
    chars = data["characters"]
    total = len(chars)
    main_cnt = sum(1 for c in chars if c["category"] == "main")
    side_cnt = sum(1 for c in chars if c["category"] == "side")
    ant_cnt = sum(1 for c in chars if c["category"] == "antagonist")

    debut_map = {"Chapter 1": 1, "Early Chapters": 2, "Chapter 3": 3, "Mid Chapters": 6, "Chapter 8": 8}
    rows_html = []
    for idx, c in enumerate(chars, start=1):
        rows_html.append(f"""          <tr id="char-{esc(c['id'])}" data-char-id="{esc(c['id'])}" data-name="{esc(c['name'])}" data-category="{esc(c['category'])}" data-status="{esc(c['status'])}" data-debut-order="{debut_map.get(c['debut'], 99)}" data-default-order="{idx}">
            <td>
              <div class="dk-char-cell">
                <img class="dk-char-avatar" src="{esc(c['icon'])}" alt="" width="48" height="48">
                <a href="{esc(c['route_anchor'])}">{esc(c['name'])}</a>
              </div>
            </td>
            <td>{esc(c['role'])}</td>
            <td>{esc(c['age'])}</td>
            <td>{esc(c['height'])}</td>
            <td>{esc(c['occupation'])}</td>
            <td>{esc(c['debut'])}</td>
            <td>{esc(c['status'])}</td>
          </tr>""")

    cards_html = []
    for c in chars:
        cards_html.append(f"""        <article class="dk-card">
          <div class="dk-card-head">
            <img class="dk-char-avatar" src="{esc(c['icon'])}" alt="" width="48" height="48" loading="lazy">
            <div>
              <h3>{esc(c['name'])}</h3>
              <span class="dk-badge">{esc(c['role'])}</span>
            </div>
          </div>
          <p>{esc(c['summary'])}</p>
          <p><strong>Debut:</strong> {esc(c['debut'])} · <strong>Status:</strong> {esc(c['status'])} · <a href="#char-{esc(c['id'])}">Jump to table row</a></p>
        </article>""")

    faqs = [
        {
            "q": "How many romanceable main characters are in Dating Killmulator?",
            "a": f"There are {main_cnt} official Main love interests whose routes carry into Part 2: Cain Montgomery, Abel Conti, and Florian Seth. See our <a href=\"/dating-killmulator/routes/\">Routes &amp; Choices guide</a> for affection targets."
        },
        {
            "q": "Who is Florian Seth's past identity?",
            "a": "Community-documented lore notes Florian Seth's earlier name as Dainis Seth, with hints connecting his background to World War II and subtle ties to Ned Morti."
        },
        {
            "q": "Why are Caleb and José listed as Deceased?",
            "a": "Both characters die during Season 1: Caleb is shot into a coma in Chapter 5 (and is either finished off by your choice or dies later), while José dies from poisoning in late Season 1."
        }
    ]

    title = f"Dating Killmulator Characters: All {total} Profiles, Names & Roles"
    desc = f"Searchable database of all {total} Dating Killmulator characters ({main_cnt} main routes, {side_cnt} supporting, {ant_cnt} antagonists) with portraits, ages, heights, and debuts."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/quiz-main.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="database">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator Characters: All {total} Profiles &amp; Names</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])} · {esc(data['version'])}</span><span class="dk-badge">{total} Characters</span></p>

    <div class="dk-answer-box">
      <p><strong>Dating Killmulator</strong> features {total} core profiled characters across Part 1 and Part 2: <strong>{main_cnt} Main Love Interests</strong> (Cain Montgomery, Abel Conti, Florian Seth), <strong>{side_cnt} Supporting Cast</strong> (Emily, Harper Badda, Maya, Ned Morti), and <strong>{ant_cnt} Antagonists</strong> (Caleb and José Gutiérrez). Use the search and category filters below to compare stats, debuts, and route links.</p>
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
            <th>Height</th>
            <th>Occupation</th>
            <th>Debut</th>
            <th>Status</th>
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
      <img src="/assets/dating-killmulator/store-ui/quiz-main.webp" alt="Official Dating Killmulator lineup showing the three main love interests Abel Conti, Cain Montgomery, and Florian Seth" width="640" height="360" loading="lazy">
      <figcaption>The three official Season 1 and Season 2 Main leads: Abel Conti (left), Cain Montgomery (center), and Florian Seth (right).</figcaption>
    </figure>

    <h2 id="character-profiles">Character Profiles &amp; Story Roles</h2>
    <p>Detailed profiles below summarize each character's personality, relationships, and key route links (profile traits reflect community-documented wiki data as of {esc(data['updated'])}).</p>
    <div class="dk-card-grid">
{chr(10).join(cards_html)}
    </div>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_routes(pages_cfg, data, theme_v, js_v):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "routes")
    faqs = [
        {
            "q": "What Love Meter percentage do I need to avoid locked dialogue choices?",
            "a": "Keep your chosen lead's affection around 75%+ before Chapters 9–10. Falling below roughly 74% with Cain locks out his key backstory option in late Season 1."
        },
        {
            "q": "Can I switch routes mid-game without restarting from Chapter 1?",
            "a": "Because Dating Killmulator uses automatic PlayFab cloud saves rather than manual save slots, splitting points across multiple boys risks failing late affinity gates. Commit to one Main per run, or set Skip speed to maximum in Settings when replaying."
        },
        {
            "q": "Does choosing platonic vs. flirty options lock my route?",
            "a": "Flirty replies build higher Love Meter momentum faster, while hostile or dismissive answers drop standing. Staying consistent with one character's personality is the safest way to unlock their Season 1 finale."
        }
    ]
    title = "Dating Killmulator Routes & Choices: Cain, Abel & Florian"
    desc = "Best dialogue choices and Love Meter strategy for Cain, Abel, and Florian in Dating Killmulator, including affinity gates and locked-choice tips."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/frames/dk-gameplay-romance.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="location">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator Routes &amp; Choices Guide (Cain, Abel &amp; Florian)</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])} · {esc(data['version'])}</span><span class="dk-badge">3 Main Routes</span></p>

    <div class="dk-answer-box">
      <p><strong>Quick Strategy:</strong> Pick one primary love interest early—<strong>Cain Montgomery</strong>, <strong>Abel Conti</strong>, or <strong>Florian Seth</strong>—and keep their Love Meter above ~75% before Chapter 9. Spreading points evenly across all three locks you out of high-affinity backstory choices and late-season CGs.</p>
    </div>

    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/store-ui/quiz-main.webp" alt="Dating Killmulator three main romance leads Abel, Cain, and Florian standing side by side" width="640" height="360">
      <figcaption>Only Cain, Abel, and Florian are tracked as official Main choices when carrying your account into Part 2.</figcaption>
    </figure>

    <nav class="dk-toc" aria-label="On this page">
      <a href="#route-comparison">Route Comparison</a>
      <a href="#cain">Cain Route</a>
      <a href="#abel">Abel Route</a>
      <a href="#florian">Florian Route</a>
      <a href="#affinity-rules">Affinity &amp; Replay Tips</a>
      <a href="#faq">FAQ</a>
    </nav>

    <h2 id="route-comparison">Main Route Strategy Comparison</h2>
    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Main Lead</th>
            <th>Core Personality</th>
            <th>Choices That Gain Affinity</th>
            <th>Choices to Avoid</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><div class="dk-char-cell"><img class="dk-char-avatar" src="/assets/dating-killmulator/icons/char-cain.webp" alt="" width="48" height="48"><a href="#cain">Cain Montgomery</a></div></td>
            <td>Calm, protective, jealous millionaire killer</td>
            <td>Check on his injuries, match his directness, show loyalty in danger</td>
            <td>Treating him with disgust or brushing off his backstory cues</td>
          </tr>
          <tr>
            <td><div class="dk-char-cell"><img class="dk-char-avatar" src="/assets/dating-killmulator/icons/char-abel.webp" alt="" width="48" height="48"><a href="#abel">Abel Conti</a></div></td>
            <td>Impulsive, playful, hot-headed student</td>
            <td>Be bold and unapologetic, match his dark humor, back him against rivals</td>
            <td>Acting overly clingy/obsessed or lecturing him with moral clichés</td>
          </tr>
          <tr>
            <td><div class="dk-char-cell"><img class="dk-char-avatar" src="/assets/dating-killmulator/icons/char-florian.webp" alt="" width="48" height="48"><a href="#florian">Florian Seth</a></div></td>
            <td>Composed, cryptic, obsessive tactician</td>
            <td>Engage his calm framing, gently probe his facade, stay attentive to his hints</td>
            <td>Dismissing him aggressively or blindly ignoring suspicious cues</td>
          </tr>
        </tbody>
      </table>
    </div>

    <h2 id="cain">Cain Montgomery Route &amp; Choices</h2>
    <div class="dk-prose">
      <p>Cain's route centers on mutual loyalty and emotional trust beneath his millionaire facade. During chaotic scenes (accidents, police standoffs, and injury moments), always choose options that check in on Cain first and acknowledge his intensity rather than recoiling.</p>
      <ol>
        <li><strong>Early chapters (Ch. 1–4):</strong> Take direct, supportive replies when Cain intervenes against José or Caleb.</li>
        <li><strong>Chapter 5 standoff:</strong> Stay aligned with Cain during the Caleb encounter; remember the turn-based fight is scripted to lose.</li>
        <li><strong>Chapter 9 ('Red Flags') gate:</strong> Maintain high Cain affection (~75%+) so the locked dialogue choice during his backstory opens instead of leaving him heartbroken.</li>
        <li><strong>Chapter 13–14 finale:</strong> Lock in Cain as your Main so your PlayFab account imports <code>Main = Cain</code> into Part 2.</li>
      </ol>
    </div>
    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/frames/dk-gameplay-romance.webp" alt="Close-up dialogue scene with Cain Montgomery inside a tiled hallway in Dating Killmulator" width="960" height="540" loading="lazy">
      <figcaption>Cain's close-up dialogue moments reward directness and loyalty toward his Love Meter.</figcaption>
    </figure>

    <h2 id="abel">Abel Conti Route &amp; Choices</h2>
    <div class="dk-prose">
      <p>Abel dislikes both over-planning and clingy behavior—he responds best to a protagonist who matches his chaotic energy head-on. Lean into the dark comedy rather than trying to reform him.</p>
      <ol>
        <li><strong>Match his boldness:</strong> Pick confident, playful comebacks when Abel jokes or pushes boundaries.</li>
        <li><strong>Handle rivals decisively:</strong> Abel strongly resents José and Emily for mistreating the protagonist; backing him boosts standing.</li>
        <li><strong>Watch Chapter 12 ('Words of Love'):</strong> Abel clashes sharply with Ned over his burn sleeve—avoid siding against Abel during this confrontation.</li>
      </ol>
    </div>

    <h2 id="florian">Florian Seth Route &amp; Choices</h2>
    <div class="dk-prose">
      <p>Florian presents himself as the calm, modest voice of reason while secretly viewing Cain and Abel as pawns. To stay on Florian's route, engage his analytical tone while signaling that you notice his hidden edge.</p>
      <ol>
        <li><strong>Read between the lines:</strong> When Florian comments on his past or family, choose curious, perceptive replies instead of brusque accusations.</li>
        <li><strong>Event choices (theater &amp; group activities):</strong> Lean into Florian's framing during group outings to keep his Love Meter climbing ahead of the Season 1 finale.</li>
        <li><strong>Do not confuse his calm tone for neutrality:</strong> Florian is fiercely protective in his own route; dismissing him drops his affinity quickly.</li>
      </ol>
    </div>
    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/frames/dk-gameplay-dialogue.webp" alt="Florian Seth standing with crossed arms in front of a burning building with purple dialogue box in Dating Killmulator" width="960" height="540" loading="lazy">
      <figcaption>Florian's composed dialogue scenes conceal major plot clues about his motives and past.</figcaption>
    </figure>

    <h2 id="affinity-rules">Affinity Checkpoints &amp; Fast Replay Tips</h2>
    <div class="dk-prose">
      <ul>
        <li><strong>Protect your progress first:</strong> Link your Custom User ID to an email account via <a href="/dating-killmulator/how-to-save/">How to Save</a> before starting a new route run.</li>
        <li><strong>Speed up second runs:</strong> Open the in-game Settings menu and set the <strong>Skip speed</strong> slider to maximum to blitz through already-read scenes.</li>
        <li><strong>Check Caleb's impact:</strong> Your Chapter 5 decision on Caleb is tracked independently of your Main choice—see <a href="/dating-killmulator/endings/#caleb-choice">What to Do With Caleb</a>.</li>
      </ul>
    </div>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_endings(pages_cfg, data, theme_v, js_v):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "endings")
    endings = data["endings"]
    rows = []
    for e in endings:
        rows.append(f"""          <tr>
            <td><strong>{esc(e['name'])}</strong></td>
            <td><span class="dk-badge">{esc(e['type'])}</span></td>
            <td>{esc(e['chapter'])}</td>
            <td>{esc(e['requirement'])}</td>
            <td>{esc(e['carryover'])}</td>
          </tr>""")

    faqs = [
        {
            "q": "Does killing or sparing Caleb change the Season 1 ending?",
            "a": "Caleb dies by the end of Season 1 regardless (either finished off in Chapter 5 or dying later in hospital), but whether you personally choose to kill him is stored as an official Yes/No flag ('Did you kill Caleb?') carried into Part 2."
        },
        {
            "q": "Why was my dialogue option locked in Chapter 9?",
            "a": "Chapter 9 ('Red Flags') includes an affection-gated reply during Cain's backstory reveal. If your Cain Love Meter is too low, the choice stays locked and Cain reacts with heartbreak."
        },
        {
            "q": "Is there a secret José ending?",
            "a": "Community guides document a secret José proposal branch unlocked by keeping high José-aligned choices before his late-season poisoning, though official Season 2 account creation only tracks Cain, Abel, and Florian as Main leads."
        }
    ]

    title = "Dating Killmulator All Endings, Ch. 9 Twist & Caleb Choice"
    desc = f"All {len(endings)} Dating Killmulator ending branches explained: Cain, Abel, and Florian finales, Chapter 9 'Red Flags' twist, and what to do with Caleb."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/quiz-caleb.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="location">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator All Endings, Chapter 9 Explained &amp; Caleb Choice</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])} · {esc(data['version'])}</span><span class="dk-badge">{len(endings)} Key Branches</span></p>

    <div class="dk-answer-box">
      <p><strong>Ending Summary:</strong> Season 1 (Chapters 1–14) concludes with three main romance finales—<strong>Cain, Abel, or Florian</strong>—plus two critical branching checkpoints: the <strong>Chapter 5 Caleb kill/spare decision</strong> (officially carried into Part 2) and the <strong>Chapter 9 ('Red Flags') arson twist</strong>.</p>
    </div>

    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/store-ui/quiz-caleb.webp" alt="Official Dating Killmulator art of bruised investigator Caleb seated in a chair" width="640" height="360">
      <figcaption>Caleb's fate in Chapter 5 is one of the four official flags stored on your PlayFab account for Part 2.</figcaption>
    </figure>

    <nav class="dk-toc" aria-label="On this page">
      <a href="#endings-table">All Endings Table</a>
      <a href="#caleb-choice">What to Do With Caleb</a>
      <a href="#chapter-9-ending">Chapter 9 Ending Explained</a>
      <a href="#season-1-finale">Season 1 Finale (Ch. 14)</a>
      <a href="#secret-branches">Secret Branches</a>
      <a href="#faq">FAQ</a>
    </nav>

    <h2 id="endings-table">All {len(endings)} Endings &amp; Major Branches</h2>
    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Ending / Branch</th>
            <th>Category</th>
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
      <p>After Caleb corners you in Chapter 4 and enters a brutal turn-based encounter, two things trip up most players:</p>
      <ol>
        <li><strong>Do not restart the Caleb fight:</strong> The battle where Caleb barely takes damage is <strong>scripted to be lost</strong>. Playing through the loss advances the story normally.</li>
        <li><strong>Kill vs. Spare in Chapter 5 ('A Gunshot'):</strong> Once Caleb is shot and comatose, you choose whether to finish him off or leave him alive. Either way, Caleb eventually passes away before Season 1 ends, so you will not soft-lock your run—choose <strong>Kill</strong> if you are leaning into a ruthless Cain/Abel dynamic, or <strong>Spare</strong> if you want a less bloodstained Season 2 carry-over flag.</li>
      </ol>
    </div>
    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/frames/dk-gameplay-cast.webp" alt="Turn-based pixel battle between Cain and Caleb showing Knife Attack, Trauma Dump, Breakdance, and Bombastic Side Eye commands" width="960" height="540" loading="lazy">
      <figcaption>The pixel turn-based showdown between Cain and Caleb is a scripted story encounter—losing it progresses the chapter.</figcaption>
    </figure>

    <h2 id="chapter-9-ending">Chapter 9 ('Red Flags') Ending Explained</h2>
    <div class="dk-prose">
      <p>Set on the final day of university before summer break, Chapter 9 delivers Season 1's biggest lore reveal:</p>
      <ol>
        <li><strong>The locked Cain dialogue:</strong> During Cain's personal confession, an extra dialogue response unlocks only if your Cain Love Meter is high enough (~75%+). Missing the threshold leaves Cain visibly heartbroken.</li>
        <li><strong>The mother's message twist:</strong> The chapter closes with a message from the protagonist's mother revealing that <strong>Cain's parents hired the protagonist's father to set Abel's house on fire</strong>—the exact arson that scarred Abel and killed his family, tying the protagonist's bloodline directly to both leads' trauma.</li>
      </ol>
    </div>

    <h2 id="season-1-finale">Season 1 Finale (Chapters 13–14) &amp; Part 2 Carry-Over</h2>
    <div class="dk-prose">
      <p>Chapters 13–14 resolve Emily's betrayal (she admits ignoring an assault on the protagonist to protect her record), close out Caleb's wake, and lock your primary romance with <strong>Cain, Abel, or Florian</strong>. When you open <a href="/dating-killmulator/platforms/#part-1-vs-part-2">Dating Killmulator Part 2 (Chapter 15, 'Judgement Day')</a>, your PlayFab account imports four exact values: character name, character bar color, <code>Did you kill Caleb?</code>, and your Main lead.</p>
    </div>

    <h2 id="secret-branches">Secret &amp; Side Branches</h2>
    <div class="dk-prose">
      <p>Beyond the three Main finales, community guides document a hidden <strong>José proposal branch</strong> if you consistently favor José before his late-season poisoning. If you want to explore side outcomes without losing your main Part 2 setup, bind your PlayFab email first via our <a href="/dating-killmulator/how-to-save/">How to Save guide</a>.</p>
    </div>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_walkthrough(pages_cfg, data, theme_v, js_v):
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
            "q": "Why am I stuck before Chapter 11 or missing dialogue options?",
            "a": "Missing early affection points with your chosen Main causes late-chapter dialogue gates to lock. Focus all key responses on one lead (Cain, Abel, or Florian) and check our <a href=\"/dating-killmulator/routes/\">Routes &amp; Choices guide</a> for character priorities."
        },
        {
            "q": "Is the Chapter 4/5 fight against Caleb impossible to win?",
            "a": "Yes. Caleb takes heavily reduced damage because the battle is scripted for you to lose. Finish the encounter to trigger the Chapter 5 story branch."
        },
        {
            "q": "Where do I continue after Chapter 14?",
            "a": "Chapter 15 ('Judgement Day') starts in Dating Killmulator Part 2, hosted on a separate official itch.io page. Open <a href=\"/dating-killmulator/platforms/\">Where to Play &amp; Part 2</a> for the official link and carry-over setup."
        }
    ]

    title = "Dating Killmulator Walkthrough: Ch. 1–14, Ch. 3, 4 & 9"
    desc = "Dating Killmulator walkthrough covering Ch. 1 badges, Ch. 3 & 4 Caleb encounters, the Ch. 5 scripted fight, Ch. 9 twist, and Part 2 handoff."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/frames/dk-gameplay-choices.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="location">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator Walkthrough (Chapters 1–14 &amp; Key Stuck Points)</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])} · {esc(data['version'])}</span><span class="dk-badge">Part 1 Full Flow</span></p>

    <div class="dk-answer-box">
      <p><strong>Fast Walkthrough Route:</strong> Pick <strong>No makeup</strong> in Chapter 1 for extra lore and the bathroom badge, commit to one Main lead from Chapter 2 onward, play through the <strong>scripted loss</strong> against Caleb in Chapters 4–5, and keep your Main's Love Meter above ~75% before Chapter 9 ('Red Flags').</p>
    </div>

    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/frames/dk-gameplay-choices.webp" alt="Emily and José talking outside Montgomery University in Dating Killmulator" width="960" height="540">
      <figcaption>Early campus chapters introduce Emily, José, and your first relationship flags before Caleb's investigation escalates.</figcaption>
    </figure>

    <nav class="dk-toc" aria-label="On this page">
      <a href="#chapter-roadmap">Chapter Map</a>
      <a href="#chapter-1">Ch. 1 Badges</a>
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

    <h2 id="chapter-1">Chapter 1 ('Love at First Stab?'): Makeup Choice &amp; Early Badges</h2>
    <div class="dk-prose">
      <ol>
        <li><strong>Makeup prompt:</strong> Choose <strong>No makeup</strong> for maximum morning time—you can meet your cat Sugarball, select <strong>Investigate</strong> on the bathroom noise for the <em>Investigate the bathroom</em> badge, and watch the morning news about Charles's accident. Alternatively, picking <strong>Slow makeup</strong> unlocks the <em>Go all in on your makeup</em> badge.</li>
        <li><strong>Bus stop with Emily:</strong> Emily makes a passive-aggressive dig regardless of your makeup choice. Picking <strong>Insult</strong> lowers Emily's standing (<code>- Emily</code>) and shifts the conversation toward her crush on Abel.</li>
      </ol>
    </div>

    <h2 id="chapter-3-4">Chapter 3 ('A Match Made in Hell') &amp; Chapter 4 ('Singin' in the Rain')</h2>
    <div class="dk-prose">
      <ol>
        <li><strong>Chapter 3 police questioning:</strong> Investigator Caleb presses the protagonist about Cain and Abel. Refusing to comply escalates Caleb's hostility—this is expected if you are protecting Cain or Abel rather than cooperating with the police.</li>
        <li><strong>Chapter 4 armed confrontation:</strong> Caleb appears out of his CIA lanyard and pulls a gun, forcing Cain to drop his knife. Prioritize responses that stay loyal to your target Main lead rather than panicking against them.</li>
      </ol>
    </div>

    <h2 id="chapter-5">Chapter 5 ('A Gunshot'): Scripted Fight &amp; Caleb Choice</h2>
    <div class="dk-prose">
      <p>When the pixel turn-based fight against Caleb starts, every attack deals minimal damage. <strong>This is not a bug—you are scripted to lose.</strong> Finish the sequence to advance into the shooting aftermath, where you decide whether to finish Caleb off or spare him. That choice is saved for Part 2; see <a href="/dating-killmulator/endings/#caleb-choice">What to Do With Caleb</a> for details.</p>
    </div>
    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/frames/dk-gameplay-cast.webp" alt="Cain fighting Caleb in Dating Killmulator's pixel turn-based combat screen" width="960" height="540" loading="lazy">
      <figcaption>Play through the turn-based Caleb battle—losing it is intentional and unlocks the Chapter 5 decision.</figcaption>
    </figure>

    <h2 id="chapter-9">Chapter 9 ('Red Flags'): Avoiding the Locked Backstory Choice</h2>
    <div class="dk-prose">
      <p>Before university breaks for summer, Chapter 9 checks your Cain Love Meter during his backstory reveal. If your affinity is high (~75%+), you unlock the empathetic dialogue branch; otherwise the option remains locked. Immediately afterward, read your mother's message for the Season 1 arson twist connecting your father to Abel's house fire.</p>
    </div>

    <h2 id="chapter-14">Chapter 14 Finale &amp; Continuing into Part 2 (Ch. 15)</h2>
    <div class="dk-prose" id="part-2-bridge">
      <p>In Chapter 14, Emily's confession exposes her betrayal, Caleb's arc wraps up, and your final Season 1 route locks in. Before switching to Part 2 (Chapter 15, 'Judgement Day'), make sure your PlayFab account is bound to an email and password via <a href="/dating-killmulator/how-to-save/">How to Save &amp; Account Fix</a> so all four carry-over flags transfer cleanly.</p>
    </div>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_how_to_save(pages_cfg, data, theme_v, js_v):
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
            "a": "Per Coolom Games' official Support Portal, accounts without an email or Gem purchase cannot be recovered. However, you can immediately generate a new synced account by completing the 4-question Season 1 Quiz on the Support Portal."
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

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/userid-step1.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="fix">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Dating Killmulator How to Save: Cloud Account, User ID &amp; Recovery</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])} · {esc(data['version'])}</span><span class="dk-badge">Official PlayFab Flow</span></p>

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
      <img src="/assets/dating-killmulator/store-ui/userid-step1.webp" alt="Dating Killmulator main menu with a blue circle highlighting the Account button on the right sidebar" width="800" height="450">
      <figcaption>Step 1: On the main title screen, open the ACCOUNT icon above the yellow PLAY button.</figcaption>
    </figure>
    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/store-ui/userid-step2.webp" alt="Dating Killmulator Account screen highlighting the Click Here to Show Your ID button under the player profile card" width="800" height="450" loading="lazy">
      <figcaption>Step 2: Click the black bar beneath your profile picture to reveal your Custom User ID (keep it private—do not share it).</figcaption>
    </figure>

    <h2 id="lost-account-quiz">Lost Your Guest Save? Use the Official Season 1 Quiz</h2>
    <div class="dk-prose">
      <p>If you cleared cookies without linking an email and never bought Gems, Coolom Games' Support Portal lets you rebuild a Part 2-ready email account in under a minute. Choose <strong>I lost my account (no purchases) → I only had a User ID</strong> (or <strong>Create an account only for Season 2</strong>) and answer the four carry-over prompts:</p>
      <ol>
        <li><strong>Character name:</strong> Enter the name you used for the protagonist.</li>
        <li><strong>Character bar color:</strong> Cyan, Yellow, Pink, Red, or Purple.</li>
        <li><strong>Did you kill Caleb?</strong> Yes or No.</li>
        <li><strong>What Main did you choose?</strong> Cain, Abel, or Florian.</li>
      </ol>
      <p>If you previously purchased Gems, select <strong>I lost my account (I bought gems)</strong> on the <a href="{esc(data['official']['support'])}" rel="noopener noreferrer" target="_blank">Official Support Portal</a> and submit the purchase email instead.</p>
    </div>
    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/store-ui/official-support-portal.webp" alt="Official Dating Killmulator Account Support portal showing View Account, Lost Account, Convert User ID, and Season 2 Account options" width="960" height="652" loading="lazy">
      <figcaption>The official Support Portal handles User ID conversion, Gem-purchase recovery, and Season 2 quiz accounts.</figcaption>
    </figure>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_platforms(pages_cfg, data, theme_v, js_v):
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
            "q": "What languages does Dating Killmulator support?",
            "a": "Official itch.io listings confirm four languages: English, Spanish (Castilian), Portuguese (Brazil), and Catalan (Valencian)."
        }
    ]

    title = "Where to Play Dating Killmulator: Platforms, Part 2 & Mobile"
    desc = "Official Dating Killmulator platforms and download sizes: HTML5 browser, Windows, macOS, Linux, Android, Steam status, paid DLC, and Part 1 vs. Part 2."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    schemas = [breadcrumb_schema(pages_cfg["site_url"], page), faq_schema(faqs)]

    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/store-ui/itch-store-page.webp", theme_v, include_ads=True, schemas=schemas)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="platform">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main">
{render_breadcrumbs(page)}
    <h1>Where to Play Dating Killmulator: Platforms, Mobile &amp; Part 2</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])} · {esc(data['version'])}</span><span class="dk-badge">Free + Optional DLC</span></p>

    <div class="dk-answer-box">
      <p><strong>Best Way to Play:</strong> Play the full 8–9 hour game free in your web browser on <a href="{esc(data['official']['itch_part1'])}" rel="noopener noreferrer" target="_blank">Coolom Games' official itch.io page</a>—the developers recommend the HTML5 version because it receives patches immediately. Standalone downloads are also free for Windows, macOS, Linux, and Android.</p>
    </div>

    <div class="dk-table-wrap">
      <table class="dk-table">
        <thead>
          <tr>
            <th>Platform</th>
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
        <li><strong>December 2026 Huge Optimization Update:</strong> Released December 12, 2026 to improve browser and Android performance ahead of the final major update scheduled for early 2027.</li>
      </ul>
    </div>

    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/store-ui/itch-store-page.webp" alt="Official Coolom Games itch.io store page for Dating Killmulator showing browser play and platform listings" width="960" height="572" loading="lazy">
      <figcaption>Official Coolom Games itch.io listing for Dating Killmulator (4.8/5 across 2,210+ ratings).</figcaption>
    </figure>

    <h2 id="device-tips">Browser vs. Android &amp; Cross-Device Progress</h2>
    <div class="dk-prose">
      <p>The Android APK (226 MB) is labeled <em>Requires Modern Devices</em>; older phones may experience memory slowdowns, which the December 2026 optimization patch specifically targeted. If you switch between PC browser and Android—or move from Part 1 to Part 2—bind your Custom User ID to an email login first via our <a href="/dating-killmulator/how-to-save/">How to Save &amp; Account Fix guide</a>.</p>
    </div>
    <figure class="dk-figure">
      <img src="/assets/dating-killmulator/frames/dk-live-part2-start.webp" alt="Dating Killmulator Part 2 live web version pixel beach loading screen showing build version 1.0.3.43" width="960" height="540" loading="lazy">
      <figcaption>Dating Killmulator Part 2 web build running directly in a desktop browser.</figcaption>
    </figure>

{render_faq_section(faqs)}
{render_related(pages_cfg, page)}
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_about(pages_cfg, data, theme_v, js_v):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "about")
    title = "About This Dating Killmulator Guide | lovemoneygame.cc"
    desc = "Editorial scope, verification sources, and non-affiliation notice for the Dating Killmulator guide section on lovemoneygame.cc."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/promo/dk-hero.webp", theme_v, include_ads=False)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="other">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main dk-prose">
    <h1>About This Dating Killmulator Guide</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])} · {esc(data['version'])}</span></p>
    <p><img class="dk-char-avatar" src="/assets/dating-killmulator/icons/dk-logo-icon.webp" alt="Dating Killmulator guide emblem" width="64" height="64"></p>
    <p>This Dating Killmulator section on <strong>lovemoneygame.cc</strong> is an independent, unofficial fan guide created to organize character data, route requirements, chapter checkpoints, ending branches, and cloud-save steps in one place. We are not affiliated with, sponsored by, or endorsed by <strong>Coolom Games</strong>.</p>
    <h2>What This Section Covers</h2>
    <ul>
      <li><a href="/dating-killmulator/characters/">Characters Database</a>: All {len(data['characters'])} profiled main leads, supporting students, and antagonists.</li>
      <li><a href="/dating-killmulator/routes/">Routes &amp; Choices</a>: Love Meter priorities and locked-choice guidance for Cain, Abel, and Florian.</li>
      <li><a href="/dating-killmulator/endings/">All Endings</a>: Season 1 finales, the Chapter 9 twist, and the Chapter 5 Caleb carry-over flag.</li>
      <li><a href="/dating-killmulator/walkthrough/">Walkthrough</a>: Key chapter checkpoints from Chapter 1 through Chapter 14 and Part 2 handoff.</li>
      <li><a href="/dating-killmulator/how-to-save/">How to Save</a> &amp; <a href="/dating-killmulator/platforms/">Platforms</a>: Official PlayFab account binding, recovery quiz steps, and platform downloads.</li>
    </ul>
    <h2>How Facts Are Checked</h2>
    <p>Platform availability, file sizes, update dates, and PlayFab account recovery rules are verified directly from Coolom Games' official itch.io pages, devlogs, and official Support Portal ({esc(data['version'])}, checked {esc(data['updated'])}). Character trivia and route tips cross-check community wiki entries and live gameplay footage. Spot an error? Reach us via our <a href="/dating-killmulator/contact/">Contact page</a>.</p>
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def build_contact(pages_cfg, data, theme_v, js_v):
    page = next(p for p in pages_cfg["pages"] if p["slug"] == "contact")
    title = "Contact Dating Killmulator Guide | lovemoneygame.cc"
    desc = "Report outdated Dating Killmulator patch details, broken links, or character/route corrections to the lovemoneygame.cc editorial team."
    canonical = f"{pages_cfg['site_url']}{page['url']}"
    body = f"""{render_head(title, desc, canonical, "/assets/dating-killmulator/promo/dk-hero.webp", theme_v, include_ads=False)}
<body class="dating-killmulator-theme dating-killmulator-guide" data-format="other">
{render_header(pages_cfg, page["slug"])}
  <main id="main-content" class="dk-main dk-prose">
    <h1>Contact Dating Killmulator Guide</h1>
    <p class="dk-meta-line"><span>lovemoneygame.cc · Updated {esc(data['updated'])}</span></p>
    <p><img class="dk-char-avatar" src="/assets/dating-killmulator/icons/dk-logo-icon.webp" alt="Dating Killmulator contact badge" width="64" height="64"></p>
    <p>Send Dating Killmulator corrections, patch updates, or site feedback to <a href="mailto:qsyhxw@gmail.com?subject=%5Bdating-killmulator%5D%20Guide%20correction">qsyhxw@gmail.com</a>.</p>
    <h2>Helpful Details to Include</h2>
    <ul>
      <li>The exact page URL on lovemoneygame.cc/dating-killmulator/</li>
      <li>The game build or chapter (Part 1, Part 2, or platform build)</li>
      <li>A supporting official devlog link or screenshot when reporting changed mechanics or file sizes</li>
    </ul>
    <p>For game account recovery or Gem purchase issues, use the official <a href="{esc(data['official']['support'])}" rel="noopener noreferrer" target="_blank">Coolom Games Support Portal</a>—this fan guide cannot access PlayFab accounts.</p>
  </main>
{render_footer(pages_cfg, js_v)}"""
    return page["file"], body


def sync_integrations(pages_cfg, js_v):
    cfg_path = ROOT / "config" / "integrations.json"
    raw = cfg_path.read_text(encoding="utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    cfg = json.loads(raw)

    ad_pages = sorted(p["file"] for p in pages_cfg["pages"] if not p.get("no_ads"))
    all_dk_pages = sorted(p["file"] for p in pages_cfg["pages"])

    for item in cfg["integrations"]:
        if item["id"] in ("existing-script-000", "existing-script-001", "existing-script-010"):
            merged = sorted(set(item["include"]).union(ad_pages))
            item["include"] = merged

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
    if newline == "\r\n":
        out = out.replace("\n", "\r\n")
    cfg_path.write_bytes(out.encode("utf-8"))


def sync_sitemap(pages_cfg):
    sm_path = ROOT / "sitemap.xml"
    raw = sm_path.read_text(encoding="utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    site_url = pages_cfg["site_url"]
    to_add = []
    for p in pages_cfg["pages"]:
        loc = f"{site_url}{p['url']}"
        if f"<loc>{loc}</loc>" not in raw:
            prio = "0.9" if p["slug"] == "" else ("0.5" if p.get("plain") else "0.8")
            to_add.append(
                f"  <url>\n"
                f"    <loc>{loc}</loc>\n"
                f"    <lastmod>{p['updated']}</lastmod>\n"
                f"    <changefreq>monthly</changefreq>\n"
                f"    <priority>{prio}</priority>\n"
                f"  </url>"
            )
    if to_add:
        block = "\n".join(to_add) + "\n</urlset>"
        raw_lf = raw.replace("\r\n", "\n")
        if "</urlset>" not in raw_lf:
            raise RuntimeError("sitemap.xml missing </urlset>")
        updated = raw_lf.replace("</urlset>", block, 1)
        if newline == "\r\n":
            updated = updated.replace("\n", "\r\n")
        sm_path.write_bytes(updated.encode("utf-8"))


def sync_privacy():
    p_path = ROOT / "privacy" / "index.html"
    raw = p_path.read_text(encoding="utf-8")
    if 'id="dating-killmulator"' in raw:
        return
    section = (
        '<section id="dating-killmulator"><h2>Dating Killmulator Section</h2>'
        '<p>Content pages under /dating-killmulator/ inherit the site Google Analytics (G-F98FBQ2ZGS) '
        'and Google AdSense (pub-8830315294299920) loaders plus a local script (dk-hub.js) for mobile '
        'navigation and character table filtering. The /dating-killmulator/about/ and /dating-killmulator/contact/ '
        'pages carry no ad or analytics scripts. External links to Coolom Games on itch.io and datingkillmulator.com '
        'are governed by those sites\' privacy policies.</p></section>'
    )
    updated = raw.replace("</main>", section + "</main>", 1)
    p_path.write_bytes(updated.encode("utf-8"))


def sync_home_more_games():
    h_path = ROOT / "index.html"
    raw = h_path.read_text(encoding="utf-8")
    if "/dating-killmulator/" in raw:
        return
    newline = "\r\n" if "\r\n" in raw else "\n"
    raw_lf = raw.replace("\r\n", "\n")
    block = """
    <section id="more-games" class="py-12 border-t border-black/10 dark:border-white/10">
      <div class="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <h2 class="text-2xl font-bold mb-6">More Games</h2>
        <div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
          <a href="/dating-killmulator/" class="group flex items-center gap-4 rounded-xl border border-black/10 dark:border-white/10 p-4 bg-white dark:bg-white/5 hover:border-pink-500 transition">
            <img src="/assets/dating-killmulator/icons/dk-logo-icon.webp" alt="" width="64" height="64" class="w-16 h-16 rounded-lg object-cover shrink-0" loading="lazy">
            <div>
              <h3 class="font-bold text-base group-hover:text-pink-600 dark:group-hover:text-pink-300">Dating Killmulator Guide</h3>
              <p class="text-xs text-slate-600 dark:text-white/70 mt-1">All 9 characters, Cain/Abel/Florian routes, endings, Ch. 1–14 walkthrough &amp; cloud saves.</p>
            </div>
          </a>
        </div>
      </div>
    </section>
  </main>"""
    if "  </main>" not in raw_lf:
        raise RuntimeError("index.html missing </main>")
    updated = raw_lf.replace("  </main>", block, 1)
    if newline == "\r\n":
        updated = updated.replace("\n", "\r\n")
    h_path.write_bytes(updated.encode("utf-8"))


def sync_worker_isolation():
    w_path = ROOT / "_worker.js"
    raw = w_path.read_text(encoding="utf-8")
    if "data|" in raw or "|data" in raw:
        return
    updated = raw.replace("scripts|config|_private|outputs|PAGE_REPORTS", "scripts|config|data|_private|outputs|PAGE_REPORTS")
    w_path.write_bytes(updated.encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of-updated", action="store_true", help="Use data.updated for zero-drift CI builds")
    parser.parse_args()

    verify_ga4_hash()
    pages_cfg = json.loads(PAGES_JSON.read_text(encoding="utf-8"))
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))

    theme_v = short_hash(ASSETS_DIR / "theme.css")
    hub_v = short_hash(ASSETS_DIR / "hub.css")
    js_v = short_hash(ASSETS_DIR / "dk-hub.js")

    outputs = [
        build_hub(pages_cfg, data, theme_v, hub_v, js_v),
        build_characters(pages_cfg, data, theme_v, js_v),
        build_routes(pages_cfg, data, theme_v, js_v),
        build_endings(pages_cfg, data, theme_v, js_v),
        build_walkthrough(pages_cfg, data, theme_v, js_v),
        build_how_to_save(pages_cfg, data, theme_v, js_v),
        build_platforms(pages_cfg, data, theme_v, js_v),
        build_about(pages_cfg, data, theme_v, js_v),
        build_contact(pages_cfg, data, theme_v, js_v),
    ]

    for rel_file, content in outputs:
        out_path = ROOT / rel_file
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))
        print(f"WROTE {rel_file} ({len(content)} chars)")

    sync_integrations(pages_cfg, js_v)
    sync_sitemap(pages_cfg)
    sync_privacy()
    sync_home_more_games()
    sync_worker_isolation()
    print(f"Synced integrations, sitemap, privacy, home More Games, and _worker.js (v={theme_v}/{hub_v}/{js_v})")


if __name__ == "__main__":
    main()
