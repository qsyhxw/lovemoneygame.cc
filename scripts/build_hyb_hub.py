#!/usr/bin/env python3
"""Deterministic generator for lovemoneygame.cc/helping-your-boyfriend/ GAME_HUB."""
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "helping-your-boyfriend-pages.json"
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
GAME = DATA["game"]

GA4_INLINE = """
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
    gtag('config', 'G-F98FBQ2ZGS');
  """


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def render_head(page: dict, extra_css: list[str], schema_graph: list[dict]) -> str:
    canonical = GAME["site_origin"] + page["url"]
    og_img = GAME["site_origin"] + page["og_image"]
    ads_block = ""
    if page.get("ads"):
        ads_block = """  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-8830315294299920"
      crossorigin="anonymous"></script>

"""
    ads_block += """  <!-- Google tag (gtag.js) -->
  <script async src="https://www.googletagmanager.com/gtag/js?id=G-F98FBQ2ZGS"></script>
  <script>""" + GA4_INLINE + "</script>\n"

    css_links = ['  <link rel="stylesheet" href="/assets/helping-your-boyfriend/theme.css" />']
    for href in extra_css:
        css_links.append(f'  <link rel="stylesheet" href="{href}" />')
    css_html = "\n".join(css_links)

    ld_json = json.dumps({"@context": "https://schema.org", "@graph": schema_graph}, ensure_ascii=False, indent=2)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <title>{esc(page['title'])}</title>
  <meta name="description" content="{esc(page['description'])}" />
  <meta name="robots" content="index,follow" />
  <link rel="canonical" href="{esc(canonical)}" />
{ads_block}  <link rel="icon" type="image/png" href="/favicon-96x96.png" sizes="96x96" />
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="shortcut icon" href="/favicon.ico" />
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
  <meta property="og:type" content="{'website' if page['id'] == 'hub' else 'article'}" />
  <meta property="og:title" content="{esc(page['title'])}" />
  <meta property="og:description" content="{esc(page['description'])}" />
  <meta property="og:url" content="{esc(canonical)}" />
  <meta property="og:image" content="{esc(og_img)}" />
  <meta property="og:site_name" content="{esc(GAME['site_name'])}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{esc(page['title'])}" />
  <meta name="twitter:description" content="{esc(page['description'])}" />
  <meta name="twitter:image" content="{esc(og_img)}" />
  <meta name="theme-color" content="#110c14" />
{css_html}
  <script type="application/ld+json">
{ld_json}
  </script>
</head>"""


def render_header(current_url: str) -> str:
    links = []
    for item in DATA["nav"]:
        cur = ' aria-current="page"' if item["url"] == current_url else ""
        links.append(f'          <a href="{item["url"]}"{cur}>{esc(item["label"])}</a>')
    nav_html = "\n".join(links)
    return f"""  <header class="hyb-header">
    <div class="hyb-container hyb-nav-wrap">
      <div class="hyb-nav-bar">
        <a href="/helping-your-boyfriend/" class="hyb-brand">
          <span class="hyb-brand-dot" aria-hidden="true"></span>
          <span>Helping Your Boyfriend</span>
        </a>
        <button type="button" class="hyb-menu-btn" data-hyb-menu-btn aria-expanded="false" aria-controls="hyb-nav-links">Menu</button>
      </div>
      <nav id="hyb-nav-links" class="hyb-nav-links" data-hyb-nav-links aria-label="Helping Your Boyfriend hub navigation">
{nav_html}
      </nav>
    </div>
  </header>"""


def render_footer() -> str:
    return f"""  <footer class="hyb-footer">
    <div class="hyb-container">
      <nav class="hyb-footer-nav" aria-label="Hub footer navigation">
        <a href="/helping-your-boyfriend/">Hub Home</a>
        <a href="/helping-your-boyfriend/all-endings/">All Endings</a>
        <a href="/helping-your-boyfriend/phone-number-and-address/">Phone &amp; Address</a>
        <a href="/helping-your-boyfriend/characters/">Characters</a>
        <a href="/helping-your-boyfriend/download-and-controls/">Download &amp; Controls</a>
        <a href="/helping-your-boyfriend/about/">About This Hub</a>
        <a href="/helping-your-boyfriend/contact/">Contact</a>
        <a href="/privacy/">Privacy</a>
        <a href="/">LoveMoney Game Home</a>
      </nav>
      <p>Unofficial fan guide for <strong>Helping Your Boyfriend</strong> (by Zieelane &amp; Mousefishdog), hosted on {esc(GAME['site_name'])}. Game assets belong to their respective creators.</p>
    </div>
  </footer>
  <script src="/assets/helping-your-boyfriend/hub.js" defer></script>
</body>
</html>
"""


def render_breadcrumb(items: list[tuple[str, str]]) -> tuple[str, dict]:
    lis = []
    ld_items = []
    for idx, (label, url) in enumerate(items, start=1):
        full_url = GAME["site_origin"] + url
        ld_items.append({"@type": "ListItem", "position": idx, "name": label, "item": full_url})
        if idx < len(items):
            lis.append(f'<li><a href="{url}">{esc(label)}</a></li>')
        else:
            lis.append(f'<li aria-current="page">{esc(label)}</li>')
    html_str = f'      <nav aria-label="Breadcrumb"><ol class="hyb-breadcrumb">{"".join(lis)}</ol></nav>'
    ld = {"@type": "BreadcrumbList", "itemListElement": ld_items}
    return html_str, ld


def render_faq(faqs: list[tuple[str, str]], section_id: str = "faq") -> tuple[str, dict]:
    blocks = []
    ld_entities = []
    for q, a in faqs:
        blocks.append(f"""        <details>
          <summary>{esc(q)}</summary>
          <p>{esc(a)}</p>
        </details>""")
        ld_entities.append({
            "@type": "Question",
            "name": q,
            "acceptedAnswer": {"@type": "Answer", "text": a}
        })
    html_str = f"""      <section id="{section_id}" class="hyb-faq">
        <h2>Frequently Asked Questions</h2>
{chr(10).join(blocks)}
      </section>"""
    ld = {"@type": "FAQPage", "mainEntity": ld_entities}
    return html_str, ld


def render_related(items: list[tuple[str, str, str]]) -> str:
    cards = []
    for title, desc, url in items:
        cards.append(f"""        <a class="hyb-related-card" href="{url}">
          <strong>{esc(title)}</strong>
          <span>{esc(desc)}</span>
        </a>""")
    return f"""      <section aria-label="Related guides">
        <h2>Next Guides in This Hub</h2>
        <div class="hyb-related-grid">
{chr(10).join(cards)}
        </div>
      </section>"""


def build_hub(page: dict) -> str:
    faqs = [
        ("How many endings are in Helping Your Boyfriend?", "There are 4 official endings in Helping Your Boyfriend v1.0.2: My Boyfriend Is the Best, Nobody's Home, The Empty Cage, and Moving Forward. Failing a timed minigame triggers a Game Over rather than a fifth ending."),
        ("What is the phone number in Helping Your Boyfriend?", "Enter 015767438 on the locked-room desk phone, keeping all nine digits including the leading zero, to reach Oliver Freeman."),
        ("What is the correct address to give Oliver?", "Choose 742 Silverwood Creek Lane, Silverwood Springs, CA 95401. Check the house number (742), Creek Lane, and ZIP 95401 carefully so you do not pick the two near-identical decoy lines."),
        ("Can you play Helping Your Boyfriend in a browser or on iOS?", "No. As of v1.0.2, Zieelane and Mousefishdog only publish free downloads for Windows, macOS, and Android APK on itch.io. There is no official browser build, iOS release, or Steam page."),
        ("How do you unlock Ending 4 (Moving Forward)?", "Keep Adrian's affection at -3 or lower so you can loot the key after the Day 3 confrontation, unlock the hidden room, dial 015767438 with the Silverwood address, and raise Ian's affection to 40 or higher."),
        ("How long does one playthrough take?", "A single run takes about 30 minutes according to the official itch.io listing, and using manual save slots via the top-left bell icon lets you unlock all 4 endings much faster.")
    ]
    faq_html, faq_ld = render_faq(faqs)

    endings_rows = []
    for e in DATA["endings"]:
        endings_rows.append(f"""            <tr>
              <td><strong>Ending {e['number']}</strong></td>
              <td>{esc(e['name'])}</td>
              <td>{esc(e['adrian'])}</td>
              <td>{esc(e['ian'])}</td>
              <td><a href="/helping-your-boyfriend/all-endings/#{e['id']}">Steps</a></td>
            </tr>""")

    task_cards = [
        ("All 4 Endings Walkthrough", "Interactive route finder, affection thresholds (Adrian <= -3, Ian >= 40), and save checkpoints for every ending.", "/helping-your-boyfriend/all-endings/", "/assets/helping-your-boyfriend/gameplay/night1-pill-choice.webp", "Night 1 pill choice screen in Helping Your Boyfriend showing Doesn't take it and Take the pill"),
        ("Phone Number, Address & Key", "Copy 015767438 and 742 Silverwood Creek Lane, compare the two decoy addresses, and fix missing key prompts.", "/helping-your-boyfriend/phone-number-and-address/", "/assets/helping-your-boyfriend/gameplay/arm-phone-clue.webp", "Morning bedroom scene showing the handwritten phone number clue on the protagonist's arm"),
        ("Characters & Voice Cast", "Filter Dr. Adrian Winchester, Ian Winchester, Oliver Freeman, and MC by route role and official voice actor.", "/helping-your-boyfriend/characters/", "/assets/helping-your-boyfriend/gameplay/adrian-hospital-intro.webp", "Intro CG of Dr. Adrian Winchester at Valleybrook Hospital"),
        ("Download, Platforms & Controls", "Official free itch.io downloads for Windows, macOS, and Android v1.0.2 plus keyboard/QTE controls.", "/helping-your-boyfriend/download-and-controls/", "/assets/helping-your-boyfriend/gameplay/doll-disassembly-minigame.webp", "Doll disassembly minigame workspace with scissors, scalpel, and hand tools"),
        ("Ending 4 Best Route Prep", "Hit Ian > 14 by Night 2 and 40+ by Day 3 while keeping Adrian's affection low enough to loot the key.", "/helping-your-boyfriend/all-endings/#ending-4", "/assets/helping-your-boyfriend/gameplay/dialogue-affection-choices.webp", "Bedroom dialogue choices with Adrian and the top-left bell menu button"),
        ("Clue & Investigation Checklist", "Track the Night 1 pill, Day 2 package inspection, and living room clues so you never miss the rescue call.", "/helping-your-boyfriend/phone-number-and-address/#steps", "/assets/helping-your-boyfriend/gameplay/living-room-investigation.webp", "Living room investigation scene showing the newspaper clue on the table")
    ]
    cards_html = []
    for title, desc, url, img, alt in task_cards:
        cards_html.append(f"""        <a class="hyb-task-card" href="{url}">
          <img class="hyb-task-thumb" src="{img}" alt="{esc(alt)}" width="960" height="540" loading="lazy" />
          <div class="hyb-task-body">
            <strong>{esc(title)}</strong>
            <p>{esc(desc)}</p>
          </div>
        </a>""")

    vg_ld = {
        "@type": "VideoGame",
        "name": GAME["name"],
        "url": GAME["site_origin"] + page["url"],
        "author": {"@type": "Organization", "name": GAME["developers"]},
        "genre": ["Visual Novel", "Psychological Horror", "Survival"],
        "gamePlatform": ["Windows", "macOS", "Android"],
        "operatingSystem": "Windows, macOS, Android",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}
    }

    head = render_head(page, ["/assets/helping-your-boyfriend/hub.css"], [vg_ld, faq_ld])
    body = f"""<body data-format="hub">
{render_header(page['url'])}
  <main class="hyb-main">
    <div class="hyb-container">
      <section class="hyb-hero">
        <div>
          <p class="hyb-meta-line">{esc(GAME['site_name'])} · Updated {esc(GAME['updated_display'])} · Patch v{esc(GAME['version'])}</p>
          <h1>{esc(page['h1'])}</h1>
          <div class="hyb-status-pills">
            <span class="hyb-badge hyb-badge-ok">Free · v{esc(GAME['version'])}</span>
            <span class="hyb-badge">Windows / macOS / Android</span>
            <span class="hyb-badge">{GAME['endings_count']} Endings · {GAME['minigames_count']} Minigames</span>
          </div>
          <p class="hyb-lead">Unlock all {GAME['endings_count']} endings, enter the exact rescue phone number (<strong>015767438</strong>) and Silverwood address, check every character's affection threshold, and download the official v{esc(GAME['version'])} build.</p>
          <div class="hyb-quick-grid">
            <a class="hyb-quick-link" href="/helping-your-boyfriend/all-endings/">All 4 Endings</a>
            <a class="hyb-quick-link" href="/helping-your-boyfriend/phone-number-and-address/">Phone &amp; Address</a>
            <a class="hyb-quick-link" href="/helping-your-boyfriend/characters/">Characters</a>
            <a class="hyb-quick-link" href="/helping-your-boyfriend/download-and-controls/">Download (v1.0.2)</a>
            <a class="hyb-quick-link" href="/helping-your-boyfriend/all-endings/#ending-4">Ending 4 Guide</a>
            <a class="hyb-quick-link" href="/helping-your-boyfriend/download-and-controls/#controls">Controls &amp; QTE</a>
          </div>
        </div>
        <div class="hyb-hero-media">
          <img src="/assets/helping-your-boyfriend/promo/hero-adrian.webp" alt="Dr. Adrian Winchester official key art for Helping Your Boyfriend" width="960" height="540" />
        </div>
      </section>

      <section aria-label="Quick endings overview">
        <h2>All {GAME['endings_count']} Endings at a Glance</h2>
        <div class="hyb-table-wrap">
          <table class="hyb-table">
            <thead>
              <tr>
                <th>Ending</th>
                <th>Title</th>
                <th>Adrian Affection</th>
                <th>Ian Affection</th>
                <th>Guide</th>
              </tr>
            </thead>
            <tbody>
{chr(10).join(endings_rows)}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-label="Core guides">
        <h2>Core Guides &amp; Tools</h2>
        <div class="hyb-task-grid">
{chr(10).join(cards_html)}
        </div>
      </section>

      <section aria-label="Latest hub updates">
        <h2>Latest Updates</h2>
        <ul class="hyb-update-list">
          <li><strong>{esc(GAME['updated_display'])}:</strong> Verified v{esc(GAME['version'])} downloads (Windows 212 MB, macOS 220 MB, Android APK 204 MB) and all 7 official languages on <a href="/helping-your-boyfriend/download-and-controls/">Download &amp; Controls</a>.</li>
          <li><strong>{esc(GAME['updated_display'])}:</strong> Added the interactive route finder and affection threshold breakdown on <a href="/helping-your-boyfriend/all-endings/">All Endings</a>.</li>
          <li><strong>{esc(GAME['updated_display'])}:</strong> Added one-click copy answers for phone <code>015767438</code> and the Silverwood package address on <a href="/helping-your-boyfriend/phone-number-and-address/">Phone &amp; Address</a>.</li>
        </ul>
      </section>

      <section aria-label="About Helping Your Boyfriend">
        <h2>About the Game</h2>
        <p class="hyb-lead"><strong>Helping Your Boyfriend</strong> is a free psychological horror visual novel created by Zieelane and Mousefishdog for the Spooktober 8th Annual Visual Novel Jam. Built in Unity (Naninovel), it pairs pastel dating-sim visuals with dark twists, {GAME['minigames_count']} interactive minigames, and {GAME['endings_count']} distinct endings across roughly 30 minutes per run.</p>
        <p><a class="hyb-btn" href="{esc(GAME['official_url'])}" target="_blank" rel="noopener noreferrer">Download Free on Official itch.io Page</a></p>
      </section>

{faq_html}
    </div>
  </main>
{render_footer()}"""
    return head + "\n" + body


def build_endings(page: dict) -> str:
    bc_html, bc_ld = render_breadcrumb([
        ("Helping Your Boyfriend", "/helping-your-boyfriend/"),
        ("All Endings", page["url"])
    ])
    faqs = [
        ("Is there an Ending 5 in Helping Your Boyfriend?", "No. Helping Your Boyfriend officially has 4 endings and 5 minigames. Failing a timed minigame or QTE shows a Game Over screen where you reload your last save rather than unlocking a fifth ending."),
        ("Why can't I search Adrian's body for the key on Day 3?", "You must keep Adrian's affection at -3 or lower before the Day 3 confrontation. Reloading right before the fight will not change earlier warm answers; load a Day 1 or Day 2 save and pick colder replies."),
        ("Which ending is the best or true ending?", "Ending 4 (Moving Forward) is the most hopeful outcome. It requires the full rescue call to Oliver plus Ian's affection at 40 or higher."),
        ("Where should I place manual save slots?", "Click the top-left bell icon to save at three checkpoints: before Night 1's pill offer, before Day 2's bedroom exploration, and before Day 3's scalpel decision.")
    ]
    faq_html, faq_ld = render_faq(faqs)

    rows = []
    cards = []
    for e in DATA["endings"]:
        rows.append(f"""            <tr>
              <td><strong>Ending {e['number']}</strong></td>
              <td>{esc(e['name'])}</td>
              <td>{esc(e['adrian'])}</td>
              <td>{esc(e['ian'])}</td>
              <td>{esc(e['key_choices'])}</td>
            </tr>""")
        cards.append(f"""          <article id="{e['id']}" class="hyb-card" data-ending-card="{e['id']}">
            <span class="hyb-badge">Ending {e['number']} · {esc(e['short_tag'])}</span>
            <h3>Ending {e['number']}: {esc(e['name'])}</h3>
            <p><strong>Affection:</strong> Adrian {esc(e['adrian'])} · Ian {esc(e['ian'])}.</p>
            <p><strong>How to unlock:</strong> {esc(e['key_choices'])}</p>
            <p><strong>Outcome:</strong> {esc(e['outcome'])}</p>
          </article>""")

    head = render_head(page, [], [bc_ld, faq_ld])
    body = f"""<body data-format="location">
{render_header(page['url'])}
  <main class="hyb-main">
    <div class="hyb-container">
{bc_html}
      <h1>{esc(page['h1'])}</h1>
      <p class="hyb-meta-line">{esc(GAME['site_name'])} · Updated {esc(GAME['updated_display'])} · Patch v{esc(GAME['version'])}</p>

      <p class="hyb-lead"><strong>Quick Route Answer:</strong> Three decisions split all {GAME['endings_count']} endings—taking Ian's pill on Night 1, using the scalpel on Day 3, and calling Oliver with <code>015767438</code> plus the Silverwood address. Keep <strong>Adrian &lt;= -3</strong> to loot the key and push <strong>Ian &gt;= 40</strong> for Ending 4.</p>

      <figure class="hyb-figure hyb-figure-hero">
        <img src="/assets/helping-your-boyfriend/gameplay/night1-pill-choice.webp" alt="Night 1 decision screen offering Doesn't take it on the left and Take the pill on the right" width="960" height="565" />
        <figcaption>Night 1 fork: choosing Take the pill opens the investigation routes (Endings 2–4); refusing locks you onto Ending 1.</figcaption>
      </figure>

      <section id="route-finder" class="hyb-answer-box">
        <h2 style="margin-top:0;border-bottom:none;padding-bottom:0;">Interactive Ending Route Finder</h2>
        <form data-ending-finder aria-label="Interactive ending route finder">
          <div class="hyb-controls-row">
            <label>Night 1 Pill:
              <select class="hyb-select" name="pill">
                <option value="take">Take Ian's pill</option>
                <option value="refuse">Refuse Ian's pill</option>
              </select>
            </label>
            <label>Day 3 Scalpel:
              <select class="hyb-select" name="scalpel">
                <option value="use">Use the scalpel</option>
                <option value="dont">Don't use it</option>
              </select>
            </label>
            <label>Locked-Room Call:
              <select class="hyb-select" name="call">
                <option value="yes">Call Oliver &amp; give correct address (Adrian &lt;= -3)</option>
                <option value="no">Skip call or give wrong address</option>
              </select>
            </label>
            <label>Ian Affection:
              <select class="hyb-select" name="ian">
                <option value="high">High (&gt;= 40)</option>
                <option value="low">Low (&lt; 40)</option>
              </select>
            </label>
          </div>
          <p aria-live="polite" data-ending-result style="margin:6px 0 0;color:var(--hyb-ok);font-weight:700;"></p>
        </form>
      </section>

      <nav class="hyb-toc" aria-label="Page sections">
        <a href="#summary-table">4 Endings Table</a>
        <a href="#thresholds">Affection Thresholds</a>
        <a href="#walkthrough">Step-by-Step Routes</a>
        <a href="#checkpoints">Save Checkpoints</a>
        <a href="#faq">FAQ</a>
      </nav>

      <section id="summary-table">
        <h2>All {GAME['endings_count']} Endings Summary Table</h2>
        <div class="hyb-table-wrap">
          <table class="hyb-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Ending Name</th>
                <th>Adrian</th>
                <th>Ian</th>
                <th>Required Path</th>
              </tr>
            </thead>
            <tbody>
{chr(10).join(rows)}
            </tbody>
          </table>
        </div>
      </section>

      <section id="thresholds">
        <h2>Hidden Affection Thresholds That Unlock Routes</h2>
        <ol class="hyb-steps">
          <li><strong>Ian &gt; 14 by the end of Night 2:</strong> Unlocks Ian's free-time scene so you can build enough points toward Ending 4.</li>
          <li><strong>Adrian &lt;= -3 before Day 3 Investigation:</strong> Unlocks the body-search interaction after the confrontation so you can pick up the locked-room key. If Adrian's affection stays above -3, the body-search prompt does not appear, leading toward Ending 2 (or Ending 1 if you leave the scalpel unused).</li>
          <li><strong>Ian &gt;= 40 at the end of the rescue call:</strong> Upgrades Ending 3 (The Empty Cage) into Ending 4 (Moving Forward).</li>
        </ol>
        <figure class="hyb-figure">
          <img src="/assets/helping-your-boyfriend/gameplay/dialogue-affection-choices.webp" alt="Bedroom dialogue choices with Dr. Adrian Winchester showing neutral, affectionate, and negative replies" width="960" height="555" loading="lazy" />
          <figcaption>Cold or skeptical replies lower Adrian's affection toward the -3 key threshold; use the top-left bell icon to save before major choices.</figcaption>
        </figure>
      </section>

      <section id="walkthrough">
        <h2>Step-by-Step Walkthrough for Each Ending</h2>
        <div class="hyb-grid-2">
{chr(10).join(cards)}
        </div>
        <p style="margin-top:16px;">Need the exact phone dial digits and package label for Endings 3 and 4? Use the <a href="/helping-your-boyfriend/phone-number-and-address/">Phone Number, Address &amp; Key Guide</a> to copy <code>015767438</code> and compare all three address options.</p>
      </section>

      <section id="checkpoints">
        <h2>Best Save Checkpoints &amp; Common Mistakes</h2>
        <ol class="hyb-steps">
          <li><strong>Slot 1 — Before Night 1 Pill:</strong> Lets you run Ending 1 quickly without replaying the intro customization.</li>
          <li><strong>Slot 2 — Day 2 Morning &amp; Exploration:</strong> Ensures you record the arm phone clue and inspect the package in Adrian's room before evening medicine.</li>
          <li><strong>Slot 3 — Before Day 3 Scalpel Choice:</strong> Separates Ending 1 ("Don't"), Ending 2 (leave directly), and Endings 3–4 (key + locked room call) if your affection stats already qualify.</li>
          <li><strong>Do not mix up Game Overs with endings:</strong> Running out of time during QTE struggles restarts from your last save. Switch to Easy mode in the bell menu for extra time on timed prompts.</li>
        </ol>
        <figure class="hyb-figure">
          <img src="/assets/helping-your-boyfriend/gameplay/adrian-yandere-closeup.webp" alt="Close-up scene of Dr. Adrian Winchester smiling intently during the bedroom conversation" width="960" height="570" loading="lazy" />
          <figcaption>Staying compliant keeps Adrian's affection high for Ending 1, while resisting him across Days 1–3 opens the key search.</figcaption>
        </figure>
      </section>

{faq_html}
{render_related([
    ("Phone Number, Address & Key Guide", "Copy 015767438 and 742 Silverwood Creek Lane for Endings 3 and 4.", "/helping-your-boyfriend/phone-number-and-address/"),
    ("Characters & Voice Cast", "Check Adrian, Ian, and Oliver's route roles and official cast.", "/helping-your-boyfriend/characters/"),
    ("Download, Platforms & Controls", "Keyboard shortcuts, QTE keys, and Easy mode tips for v1.0.2.", "/helping-your-boyfriend/download-and-controls/"),
    ("Helping Your Boyfriend Hub Home", "Return to the full guide overview and update log.", "/helping-your-boyfriend/")
])}
    </div>
  </main>
{render_footer()}"""
    return head + "\n" + body


def build_puzzle(page: dict) -> str:
    bc_html, bc_ld = render_breadcrumb([
        ("Helping Your Boyfriend", "/helping-your-boyfriend/"),
        ("Phone Number & Address", page["url"])
    ])
    faqs = [
        ("What is the exact phone number in Helping Your Boyfriend?", "Dial 015767438 on the desk phone inside the locked room. Keep all nine digits including the leading zero."),
        ("Which address do I give Oliver Freeman?", "Select 742 Silverwood Creek Lane, Silverwood Springs, CA 95401. Verify 742, Creek Lane, and ZIP 95401 to avoid the two decoy options."),
        ("Where is the key to the locked room?", "After surviving the Day 3 confrontation with the scalpel, search Adrian's body during Investigation Time. You need Adrian's affection at -3 or lower for the body-search prompt to appear."),
        ("Are there cheat codes or redeem codes in Helping Your Boyfriend?", "No. Searches for 'game code' refer to the nine-digit phone number (015767438) and the Silverwood package address required for Endings 3 and 4.")
    ]
    faq_html, faq_ld = render_faq(faqs)

    head = render_head(page, [], [bc_ld, faq_ld])
    body = f"""<body data-format="location">
{render_header(page['url'])}
  <main class="hyb-main">
    <div class="hyb-container">
{bc_html}
      <h1>{esc(page['h1'])}</h1>
      <p class="hyb-meta-line">{esc(GAME['site_name'])} · Updated {esc(GAME['updated_display'])} · Patch v{esc(GAME['version'])}</p>

      <p class="hyb-lead"><strong>Direct Answers (Endings 3 &amp; 4):</strong> Dial <strong><code>015767438</code></strong> and give Oliver <strong><code>742 Silverwood Creek Lane, Silverwood Springs, CA 95401</code></strong> inside the locked room on Day 3.</p>

      <figure class="hyb-figure hyb-figure-hero">
        <img src="/assets/helping-your-boyfriend/gameplay/arm-phone-clue.webp" alt="Protagonist's arm on Day 2 morning showing the handwritten digits of the rescue phone number" width="960" height="527" />
        <figcaption>The handwritten clue appears on your arm on Day 2 morning. Enter 015767438 on the locked-room phone, including the leading zero.</figcaption>
      </figure>

      <section id="copy-answers" class="hyb-answer-box">
        <h2 style="margin-top:0;border-bottom:none;padding-bottom:0;">One-Click Copy Answers</h2>
        <div class="hyb-code-copy">
          <div>
            <div style="font-size:0.82rem;color:var(--hyb-muted);">In-Game Phone Number (9 digits, keep leading 0)</div>
            <div id="hyb-phone-val" class="hyb-code-value">015767438</div>
          </div>
          <button type="button" class="hyb-btn" data-copy-target="hyb-phone-val">Copy Number</button>
        </div>
        <div class="hyb-code-copy">
          <div>
            <div style="font-size:0.82rem;color:var(--hyb-muted);">Correct Package Address for Oliver</div>
            <div id="hyb-addr-val" class="hyb-code-value">742 Silverwood Creek Lane, Silverwood Springs, CA 95401</div>
          </div>
          <button type="button" class="hyb-btn" data-copy-target="hyb-addr-val">Copy Address</button>
        </div>
      </section>

      <nav class="hyb-toc" aria-label="Page sections">
        <a href="#address-check">Address Comparison</a>
        <a href="#steps">5-Step Rescue Sequence</a>
        <a href="#troubleshooting">Missing Key Fixes</a>
        <a href="#faq">FAQ</a>
      </nav>

      <section id="address-check">
        <h2>Address Choices: Correct Line vs. Decoys</h2>
        <p class="hyb-lead">When Oliver asks where you are, all three dialogue choices contain the word <em>Silverwood</em>. Match the house number (<strong>742</strong>), street type (<strong>Creek Lane</strong>), and ZIP (<strong>95401</strong>) rather than relying on choice position alone.</p>
        <div class="hyb-table-wrap">
          <table class="hyb-table">
            <thead>
              <tr>
                <th>Dialogue Option</th>
                <th>Status</th>
                <th>What to Check</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>721 Silverwood Ridge Road, Silverwood Springs, CA 98401</td>
                <td><span class="hyb-badge hyb-badge-warn">Wrong</span></td>
                <td>Wrong house number (721), Ridge Road, and ZIP (98401).</td>
              </tr>
              <tr>
                <td>771 Silverwood Creek Way, Silverwood Valley, CA 98431</td>
                <td><span class="hyb-badge hyb-badge-warn">Wrong</span></td>
                <td>Wrong house number (771), Creek Way, Valley, and ZIP (98431).</td>
              </tr>
              <tr>
                <td><strong>742 Silverwood Creek Lane, Silverwood Springs, CA 95401</strong></td>
                <td><span class="hyb-badge hyb-badge-ok">Correct</span></td>
                <td>Matches the Day 2 package label in Adrian's room (742 · Creek Lane · 95401).</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section id="steps">
        <h2>How to Get the Key and Reach the Phone (5 Steps)</h2>
        <ol class="hyb-steps">
          <li><strong>Take Ian's pill on Night 1:</strong> Refusing it locks you out of Day 2 exploration and the arm clue.</li>
          <li><strong>Inspect the package in Adrian's room on Day 2:</strong> Read the full label during exploration and save in a separate slot before evening.</li>
          <li><strong>Spit out Adrian's Day 2 medicine:</strong> Choose the option to pretend to swallow and spit it out so the investigation continues.</li>
          <li><strong>Use the scalpel on Day 3 and search Adrian's body:</strong> Survive the timed confrontation, then inspect Adrian's body during Investigation Time to loot the locked-room key (requires Adrian affection &lt;= -3).</li>
          <li><strong>Unlock the hidden room before exiting:</strong> Use the key on the locked door instead of walking out the living room exit, dial <code>015767438</code> with the phone arrows, confirm the tick, and give Oliver the exact Silverwood address.</li>
        </ol>
        <figure class="hyb-figure">
          <img src="/assets/helping-your-boyfriend/gameplay/living-room-investigation.webp" alt="Living room investigation scene with the newspaper open over the coffee table" width="960" height="539" loading="lazy" />
          <figcaption>Complete room inspections during exploration windows and keep a separate save before choosing which door to take on Day 3.</figcaption>
        </figure>
      </section>

      <section id="troubleshooting">
        <h2>Common Blockers &amp; How to Fix Them</h2>
        <div class="hyb-grid-2">
          <div class="hyb-card">
            <h3>Cannot search Adrian's body for the key</h3>
            <p>Adrian's affection is above -3. Load an earlier Day 1 or Day 2 save and choose colder, distrustful replies whenever speaking to Adrian.</p>
          </div>
          <div class="hyb-card">
            <h3>Dialed 015767438 but got Ending 2</h3>
            <p>You either left through the living room exit before finishing the call or picked one of the two decoy Silverwood addresses. Reload your phone save and verify <code>742 ... 95401</code>.</p>
          </div>
        </div>
      </section>

{faq_html}
{render_related([
    ("All 4 Endings Guide", "Use the interactive route finder to switch between Ending 3 and Ending 4.", "/helping-your-boyfriend/all-endings/"),
    ("Characters & Voice Cast", "See how Adrian, Ian, and Oliver affect every escape branch.", "/helping-your-boyfriend/characters/"),
    ("Download, Platforms & Controls", "Check QTE keys and Easy mode settings if the Day 3 fight blocks you.", "/helping-your-boyfriend/download-and-controls/"),
    ("Helping Your Boyfriend Hub Home", "Back to the Helping Your Boyfriend Guide & Wiki.", "/helping-your-boyfriend/")
])}
    </div>
  </main>
{render_footer()}"""
    return head + "\n" + body


def build_characters(page: dict) -> str:
    bc_html, bc_ld = render_breadcrumb([
        ("Helping Your Boyfriend", "/helping-your-boyfriend/"),
        ("Characters", page["url"])
    ])
    faqs = [
        ("Who voices Adrian, Ian, and Oliver in Helping Your Boyfriend?", "According to the official itch.io credits, Vertin Vii voices Dr. Adrian Winchester, BigG voices Ian Winchester, and Omong voices Oliver Freeman."),
        ("Who is the stranger that gives you the pill on Night 1?", "The night intruder is Ian Winchester, Adrian's brother. He reveals his identity on Night 2, provides the miniature scalpel, and unlocks Ending 4 when his affection reaches at least 40 alongside the completed rescue call to Oliver (key, phone 015767438, and Silverwood address)."),
        ("Can you customize the protagonist in Helping Your Boyfriend?", "Yes. At the start of a new game you customize your name, pronouns (he/she/they), and body type.")
    ]
    faq_html, faq_ld = render_faq(faqs)

    rows = []
    for c in DATA["characters"]:
        rows.append(f"""            <tr data-order="{c['order']}" data-role="{esc(c['role_key'])}">
              <td>
                <div style="display:flex;align-items:center;gap:10px;">
                  <img class="hyb-avatar" src="{c['avatar']}" alt="" width="56" height="56" />
                  <strong>{esc(c['name'])}</strong>
                </div>
              </td>
              <td>{esc(c['role_label'])}</td>
              <td>{esc(c['voice'])}</td>
              <td>{esc(c['affection_rule'])}</td>
              <td>{esc(c['summary'])}</td>
            </tr>""")

    head = render_head(page, [], [bc_ld, faq_ld])
    body = f"""<body data-format="database">
{render_header(page['url'])}
  <main class="hyb-main">
    <div class="hyb-container">
{bc_html}
      <h1>{esc(page['h1'])}</h1>
      <p class="hyb-meta-line">{esc(GAME['site_name'])} · Updated {esc(GAME['updated_display'])} · Patch v{esc(GAME['version'])}</p>

      <div class="hyb-answer-box">
        <p class="hyb-lead">Helping Your Boyfriend centers on {len(DATA['characters'])} main characters—Dr. Adrian Winchester, Ian Winchester, Oliver Freeman, and the customizable Protagonist. Filter the roster below by name, voice actor, or story role.</p>
        <div class="hyb-controls-row">
          <input type="search" class="hyb-input" data-char-search placeholder="Search character, voice actor, or role..." aria-label="Search characters" />
          <select class="hyb-select" data-char-role aria-label="Filter by role">
            <option value="all">All Roles ({len(DATA['characters'])})</option>
            <option value="antagonist">Antagonist</option>
            <option value="ally">Rescue / Ally</option>
            <option value="player">Playable MC</option>
          </select>
          <select class="hyb-select" data-char-sort aria-label="Sort characters">
            <option value="order">Sort: Story Order</option>
            <option value="name">Sort: Name (A–Z)</option>
            <option value="voice">Sort: Voice Actor (A–Z)</option>
          </select>
          <span data-char-count aria-live="polite" style="font-size:0.9rem;color:var(--hyb-muted);">Showing {len(DATA['characters'])} of {len(DATA['characters'])} characters</span>
        </div>
      </div>

      <div class="hyb-table-wrap">
        <table class="hyb-table" data-char-table>
          <thead>
            <tr>
              <th>Character</th>
              <th>Role</th>
              <th>Voice Actor</th>
              <th>Route / Affection Rule</th>
              <th>Profile</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(rows)}
            <tr data-empty-row class="hyb-hidden">
              <td colspan="5" style="text-align:center;color:var(--hyb-muted);padding:18px;">No matching characters found. Clear the search box or switch the role filter back to All Roles.</td>
            </tr>
          </tbody>
        </table>
      </div>

      <section id="profiles">
        <h2>Character Breakdown &amp; Route Impact</h2>
        <div class="hyb-grid-2">
          <figure class="hyb-figure" style="margin:0;">
            <img src="/assets/helping-your-boyfriend/gameplay/adrian-hospital-intro.webp" alt="Dr. Adrian Winchester smiling in the opening hospital scene" width="960" height="534" loading="lazy" />
            <figcaption>Dr. Adrian Winchester (CV: Vertin Vii): Head of Diagnostic Pathology at Valleybrook Hospital.</figcaption>
          </figure>
          <figure class="hyb-figure" style="margin:0;">
            <img src="/assets/helping-your-boyfriend/gameplay/body-type-customization.webp" alt="Character customization screen asking players to choose their body type" width="960" height="538" loading="lazy" />
            <figcaption>Protagonist customization: pick your name, pronouns, and body type at the start of each run.</figcaption>
          </figure>
        </div>
        <ol class="hyb-steps" style="margin-top:18px;">
          <li><strong>Managing Adrian:</strong> Affectionate answers keep you on Ending 1 or block the Day 3 key search. Pick skeptical responses if you are aiming for Endings 3 or 4.</li>
          <li><strong>Managing Ian:</strong> Supportive replies ("I'm your friend") help you reach 15 or more by the end of Night 2 and at least 40 by Day 3; pair that with Oliver's completed rescue call to unlock Ending 4 (Moving Forward).</li>
          <li><strong>Reaching Oliver:</strong> Oliver has no affection meter; you only need the locked-room key, the nine-digit number <code>015767438</code>, and the verified Silverwood address.</li>
        </ol>
      </section>

{faq_html}
{render_related([
    ("All 4 Endings Guide", "See exact Adrian and Ian affection cutoffs for every ending.", "/helping-your-boyfriend/all-endings/"),
    ("Phone Number, Address & Key Guide", "Call Oliver Freeman with the verified number and package address.", "/helping-your-boyfriend/phone-number-and-address/"),
    ("Download, Platforms & Controls", "Download v1.0.2 free on Windows, macOS, or Android.", "/helping-your-boyfriend/download-and-controls/"),
    ("Helping Your Boyfriend Hub Home", "Back to the Helping Your Boyfriend Guide & Wiki.", "/helping-your-boyfriend/")
])}
    </div>
  </main>
{render_footer()}"""
    return head + "\n" + body


def build_download(page: dict) -> str:
    bc_html, bc_ld = render_breadcrumb([
        ("Helping Your Boyfriend", "/helping-your-boyfriend/"),
        ("Download & Controls", page["url"])
    ])
    faqs = [
        ("Is Helping Your Boyfriend free to download?", "Yes. The full v1.0.2 build is free on Zieelane's official itch.io page for Windows (212 MB), macOS (220 MB), and Android APK (204 MB)."),
        ("Is Helping Your Boyfriend on Steam, iOS, or web browser?", "No. As of December 2026 (v1.0.2), there is no Steam store page, no iOS release, and no official browser WebGL version on itch.io."),
        ("How do you save or change difficulty in Helping Your Boyfriend?", "Click the bell icon in the top-left corner of the screen to open the in-game menu for Save, Load, Settings, and difficulty options."),
        ("What languages does Helping Your Boyfriend support?", "Version 1.0.2 supports 7 languages: English, Thai, Portuguese (Brazil), Spanish (Latin America), French, Russian, and Arabic.")
    ]
    faq_html, faq_ld = render_faq(faqs)

    plat_rows = []
    for p in DATA["platforms"]:
        cls = "hyb-badge-ok" if p["available"].startswith("Yes") else "hyb-badge-warn"
        plat_rows.append(f"""            <tr>
              <td><strong>{esc(p['platform'])}</strong></td>
              <td><span class="hyb-badge {cls}">{esc(p['available'])}</span></td>
              <td>{esc(p['file'])}</td>
              <td>{esc(p['source'])}</td>
            </tr>""")

    head = render_head(page, [], [bc_ld, faq_ld])
    body = f"""<body data-format="platform">
{render_header(page['url'])}
  <main class="hyb-main">
    <div class="hyb-container">
{bc_html}
      <h1>{esc(page['h1'])}</h1>
      <p class="hyb-meta-line">{esc(GAME['site_name'])} · Updated {esc(GAME['updated_display'])} · Patch v{esc(GAME['version'])}</p>

      <div class="hyb-answer-box">
        <p class="hyb-lead"><strong>Platform Verdict (v{esc(GAME['version'])}):</strong> Download Helping Your Boyfriend free from Zieelane's official itch.io page on <strong>Windows, macOS, or Android (APK)</strong>. There is no official browser version, iOS app, or Steam release.</p>
        <div class="hyb-table-wrap">
          <table class="hyb-table">
            <thead>
              <tr>
                <th>Platform</th>
                <th>Availability</th>
                <th>Package / Status</th>
                <th>Official Listing</th>
              </tr>
            </thead>
            <tbody>
{chr(10).join(plat_rows)}
            </tbody>
          </table>
        </div>
        <p style="margin:12px 0 0;"><a class="hyb-btn" href="{esc(GAME['official_url'])}" target="_blank" rel="noopener noreferrer">Open Official itch.io Download Page</a></p>
      </div>

      <nav class="hyb-toc" aria-label="Page sections">
        <a href="#install">How to Install</a>
        <a href="#controls">Keyboard &amp; QTE Controls</a>
        <a href="#minigames">Minigame Survival Tips</a>
        <a href="#languages">Supported Languages</a>
        <a href="#faq">FAQ</a>
      </nav>

      <section id="install">
        <h2>How to Download &amp; Install Safely</h2>
        <ol class="hyb-steps">
          <li><strong>Windows (212 MB):</strong> Download <code>Helping-Your-Boyfriend-PC-1.0.2.zip</code> from the official itch.io page, extract the entire folder before launching, and run the game executable.</li>
          <li><strong>macOS (220 MB):</strong> Download <code>Helping-Your-Boyfriend-MAC-1.0.2.zip</code>, unzip it, and move the app bundle to Applications (use Right-Click → Open on first launch if macOS prompts for an indie developer build).</li>
          <li><strong>Android (204 MB):</strong> Download <code>Helping-Your-Boyfriend-Android-1.0.2.apk</code> directly from itch.io and allow installation from your browser/file manager on Android.</li>
        </ol>
      </section>

      <section id="controls">
        <h2>Official Controls &amp; Shortcuts</h2>
        <div class="hyb-table-wrap">
          <table class="hyb-table">
            <thead>
              <tr>
                <th>Input</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              <tr><td><strong>Left Click / Enter</strong></td><td>Advance dialogue and confirm choices</td></tr>
              <tr><td><strong>Mouse (Click &amp; Drag)</strong></td><td>Point-and-click exploration and drag parts during doll minigames</td></tr>
              <tr><td><strong>Arrow Keys + Spacebar</strong></td><td>Quick-time events (QTE) during tense struggle scenes</td></tr>
              <tr><td><strong>Top-Left Bell Icon</strong></td><td>Open in-game menu (Save, Load, Settings, Difficulty)</td></tr>
              <tr><td><strong>Space</strong></td><td>Hide or show the dialogue box</td></tr>
              <tr><td><strong>L / A</strong></td><td>Open dialogue history log (<code>L</code>) or toggle auto-play (<code>A</code>)</td></tr>
              <tr><td><strong>Ctrl (hold) / Tab</strong></td><td>Fast-forward through previously read text on replay runs</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <section id="minigames">
        <h2>Surviving the {GAME['minigames_count']} Minigames &amp; QTEs</h2>
        <figure class="hyb-figure">
          <img src="/assets/helping-your-boyfriend/gameplay/doll-disassembly-minigame.webp" alt="Doll disassembly minigame showing Eyes, Ears, Arms, Legs, Cotton, and mystery slots with scissors, scalpel, and hand tools" width="960" height="526" loading="lazy" />
          <figcaption>Doll disassembly minigame: select the scissors or scalpel to detach parts, then use the hand tool to scoop each piece into its matching slot.</figcaption>
        </figure>
        <ol class="hyb-steps">
          <li><strong>Switch tools deliberately in the doll task:</strong> Cut stitches first, then switch to the hand tool to drag each detached part (Eyes, Ears, Arms, Legs, Cotton) into its slot.</li>
          <li><strong>Turn off Auto/Skip before Day 3:</strong> Turning off Auto or Skip helps prevent skipping straight into a QTE prompt unexpectedly. Keep both hands near Arrow Keys + Spacebar when the confrontation begins.</li>
          <li><strong>Use Easy mode if stuck on timed prompts:</strong> Easy mode gives you more time during timed minigames and QTE struggles on Day 3.</li>
        </ol>
      </section>

      <section id="languages">
        <h2>Supported Languages &amp; Content Warnings</h2>
        <p class="hyb-lead">Version {esc(GAME['version'])} includes 7 languages: <strong>{', '.join(GAME['languages'])}</strong>. Content warnings listed by the developer include jumpscares, loud noises, flashing and disturbing images, cartoon gore, violence, drug use, and obsessive/toxic relationships.</p>
      </section>

{faq_html}
{render_related([
    ("All 4 Endings Guide", "Step-by-step walkthrough for every ending and save checkpoint.", "/helping-your-boyfriend/all-endings/"),
    ("Phone Number, Address & Key Guide", "Exact rescue phone number 015767438 and Silverwood address.", "/helping-your-boyfriend/phone-number-and-address/"),
    ("Characters & Voice Cast", "Full profiles for Adrian, Ian, Oliver, and MC.", "/helping-your-boyfriend/characters/"),
    ("Helping Your Boyfriend Hub Home", "Return to the Helping Your Boyfriend Guide & Wiki.", "/helping-your-boyfriend/")
])}
    </div>
  </main>
{render_footer()}"""
    return head + "\n" + body


def build_about(page: dict) -> str:
    bc_html, bc_ld = render_breadcrumb([
        ("Helping Your Boyfriend", "/helping-your-boyfriend/"),
        ("About", page["url"])
    ])
    head = render_head(page, [], [bc_ld])
    body = f"""<body data-format="other">
{render_header(page['url'])}
  <main class="hyb-main">
    <div class="hyb-container">
{bc_html}
      <h1>{esc(page['h1'])}</h1>
      <p class="hyb-meta-line">{esc(GAME['site_name'])} · Updated {esc(GAME['updated_display'])}</p>
      <div class="hyb-card">
        <p>This section is an unofficial fan guide hub for <strong>Helping Your Boyfriend</strong> (created by Zieelane and Mousefishdog), maintained on <strong>{esc(GAME['site_name'])}</strong>. We are not affiliated with or endorsed by the game's creators.</p>
        <p>Every guide in this hub is checked against the official itch.io release listing (currently v{esc(GAME['version'])}) and cross-checked route walkthroughs so players can quickly look up all 4 endings, the locked-room phone puzzle, character voice cast, and verified download platforms.</p>
        <p>Spotted an error or a new patch change? Reach out on our <a href="/helping-your-boyfriend/contact/">Contact page</a> or review our site-wide <a href="/privacy/">Privacy Policy</a>.</p>
      </div>
    </div>
  </main>
{render_footer()}"""
    return head + "\n" + body


def build_contact(page: dict) -> str:
    bc_html, bc_ld = render_breadcrumb([
        ("Helping Your Boyfriend", "/helping-your-boyfriend/"),
        ("Contact", page["url"])
    ])
    head = render_head(page, [], [bc_ld])
    body = f"""<body data-format="other">
{render_header(page['url'])}
  <main class="hyb-main">
    <div class="hyb-container">
{bc_html}
      <h1>{esc(page['h1'])}</h1>
      <p class="hyb-meta-line">{esc(GAME['site_name'])} · Updated {esc(GAME['updated_display'])}</p>
      <div class="hyb-card">
        <p>Send factual corrections, new patch notes, or broken-link reports for the Helping Your Boyfriend guide hub to <a href="mailto:{esc(GAME['contact_email'])}?subject=%5Blovemoneygame.cc%5D%20Helping%20Your%20Boyfriend%20Guide%20Feedback">{esc(GAME['contact_email'])}</a>.</p>
        <p>Please include the exact page URL and the game version you are playing so we can verify and update the guide promptly.</p>
      </div>
    </div>
  </main>
{render_footer()}"""
    return head + "\n" + body


BUILDERS = {
    "hub": build_hub,
    "endings": build_endings,
    "puzzle": build_puzzle,
    "characters": build_characters,
    "download": build_download,
    "about": build_about,
    "contact": build_contact,
}


def main():
    for page in DATA["pages"]:
        out_path = ROOT / page["path"]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        html_out = BUILDERS[page["id"]](page)
        out_path.write_text(html_out, encoding="utf-8", newline="\n")
        print(f"WROTE {page['path']} ({len(html_out)} bytes)")


if __name__ == "__main__":
    main()
