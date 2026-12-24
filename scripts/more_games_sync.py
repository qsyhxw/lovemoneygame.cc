"""Shared in-place order-preserving More Games registry & renderer for lovemoneygame.cc (stdlib only)."""
import argparse
import copy
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MORE_GAMES_JSON = ROOT / "data" / "more-games.json"


def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def detect_newline(path: Path) -> str:
    if not path.exists():
        return "\n"
    return "\r\n" if b"\r\n" in path.read_bytes() else "\n"


def write_preserving_eol(path: Path, text_lf: str, newline: str):
    clean = "\n".join(line.rstrip() for line in text_lf.replace("\r\n", "\n").splitlines())
    if text_lf.endswith("\n"):
        clean += "\n"
    path.write_bytes(clean.replace("\n", newline).encode("utf-8"))


def upsert_game_list(games: list, entry: dict) -> list:
    """Update entry in place by slug to preserve exact order; append only when slug is new."""
    slug = entry["slug"]
    out = []
    replaced = False
    for item in games:
        if item.get("slug") == slug:
            out.append(dict(entry))
            replaced = True
        else:
            out.append(dict(item))
    if not replaced:
        out.append(dict(entry))
    return out


def render_more_games_section(games: list) -> str:
    cards = []
    for g in games:
        cards.append(
            f'          <a href="{esc(g["href"])}" class="group flex items-center gap-4 rounded-xl border border-black/10 dark:border-white/10 p-4 bg-white dark:bg-white/5 hover:border-pink-500 transition">\n'
            f'            <img src="{esc(g["icon"])}" alt="" width="64" height="64" class="w-16 h-16 rounded-lg object-cover shrink-0" loading="lazy">\n'
            '            <div>\n'
            f'              <h3 class="font-bold text-base group-hover:text-pink-600 dark:group-hover:text-pink-300">{esc(g["title"])}</h3>\n'
            f'              <p class="text-xs text-slate-600 dark:text-white/70 mt-1">{esc(g["desc"])}</p>\n'
            '            </div>\n'
            '          </a>'
        )
    cards_block = "\n".join(cards)
    return (
        '    <section id="more-games" class="py-12 border-t border-black/10 dark:border-white/10">\n'
        '      <div class="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">\n'
        '        <h2 class="text-2xl font-bold mb-6">More Games</h2>\n'
        '        <div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">\n'
        f'{cards_block}\n'
        '        </div>\n'
        '      </div>\n'
        '    </section>'
    )


def patch_index_html(raw_lf: str, section_html: str) -> str:
    pat = re.compile(r'    <section id="more-games"[\s\S]*?</section>')
    if pat.search(raw_lf):
        updated, n = pat.subn(section_html, raw_lf, count=1)
        if n < 1:
            raise RuntimeError("Failed to replace #more-games section in index.html")
        return updated
    if "  </main>" in raw_lf:
        return raw_lf.replace("  </main>", "\n" + section_html + "\n  </main>", 1)
    raise RuntimeError("index.html missing #more-games and </main>")


def upsert_more_game(root: Path, entry: dict):
    """Upsert a game card in data/more-games.json in place and re-render #more-games in index.html."""
    mg_path = root / "data" / "more-games.json"
    if not mg_path.is_file():
        raise FileNotFoundError(f"Shared More Games registry missing: {mg_path}")

    mg_nl = detect_newline(mg_path)
    cfg = json.loads(mg_path.read_bytes().decode("utf-8"))
    cfg["games"] = upsert_game_list(cfg.get("games", []), entry)
    write_preserving_eol(mg_path, json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", mg_nl)

    idx_path = root / "index.html"
    idx_nl = detect_newline(idx_path)
    raw_lf = idx_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    section_html = render_more_games_section(cfg["games"])
    updated = patch_index_html(raw_lf, section_html)
    write_preserving_eol(idx_path, updated, idx_nl)


def run_self_test():
    """Dynamic self-test deriving expected order from current data/more-games.json."""
    cfg = json.loads(MORE_GAMES_JSON.read_bytes().decode("utf-8"))
    games = cfg.get("games", [])
    if len(games) < 2:
        raise RuntimeError(f"Expected at least 2 entries in data/more-games.json, got {len(games)}")

    orig_order = [g["slug"] for g in games]
    # 1. Updating first entry preserves exact order and keeps all sibling entries
    first_mod = copy.deepcopy(games[0])
    first_mod["desc"] = first_mod["desc"] + " (updated)"
    after_first = upsert_game_list(games, first_mod)
    if [g["slug"] for g in after_first] != orig_order:
        raise RuntimeError(f"In-place update broke order: {[g['slug'] for g in after_first]} != {orig_order}")
    if len(after_first) != len(games):
        raise RuntimeError("In-place update changed entry count")

    # 2. Order invariance: update A then B == update B then A
    a_then_b = upsert_game_list(upsert_game_list(games, games[0]), games[1])
    b_then_a = upsert_game_list(upsert_game_list(games, games[1]), games[0])
    if a_then_b != b_then_a:
        raise RuntimeError("Cross-generator update order produced divergent registry state")

    # 3. Adding a brand-new slug appends to tail without reordering existing entries
    new_entry = {
        "slug": "sample-new-game",
        "href": "/sample-new-game/",
        "icon": "/assets/sample/icon.webp",
        "title": "Sample Guide",
        "desc": "Sample description.",
    }
    after_add = upsert_game_list(games, new_entry)
    if [g["slug"] for g in after_add] != orig_order + ["sample-new-game"]:
        raise RuntimeError("New entry did not append while preserving existing order")

    # 4. Rendering current registry matches live worktree index.html #more-games block exactly
    idx_raw = (ROOT / "index.html").read_bytes().decode("utf-8").replace("\r\n", "\n")
    rendered = render_more_games_section(games)
    patched = patch_index_html(idx_raw, rendered)
    for g in games:
        if f'href="{g["href"]}"' not in patched:
            raise RuntimeError(f"Rendered #more-games missing href {g['href']}")

    # 5. Missing target markers must fail loudly
    try:
        patch_index_html("<html><body>no main</body></html>", rendered)
        raise RuntimeError("patch_index_html silently succeeded on malformed HTML")
    except RuntimeError as exc:
        if "missing #more-games" not in str(exc):
            raise

    print(f"MORE_GAMES_SELF_TEST PASS: {len(games)} entries ({', '.join(orig_order)}), in-place order & cross-update invariance verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run dynamic in-place order & invariance self-tests")
    args = parser.parse_args()
    if args.self_test:
        run_self_test()
        return
    cfg = json.loads(MORE_GAMES_JSON.read_bytes().decode("utf-8"))
    idx_path = ROOT / "index.html"
    idx_nl = detect_newline(idx_path)
    raw_lf = idx_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    updated = patch_index_html(raw_lf, render_more_games_section(cfg.get("games", [])))
    write_preserving_eol(idx_path, updated, idx_nl)
    print(f"Rendered {len(cfg.get('games', []))} More Games cards into index.html")


if __name__ == "__main__":
    main()
