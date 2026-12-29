#!/usr/bin/env python3
"""Commander Bracket checker (rules: CLAUDE.md framework section 9).

Usage:
    python3 .claude/scripts/bracket_check.py check --deck tmp/decklist.txt [--target N]
    python3 .claude/scripts/bracket_check.py list

check: Game Changers, two-card combos, extra-turn cards and mass land denial in a decklist,
       the lowest bracket they allow, and violations of the target bracket.
list:  the current Game Changers with their categories.

Game Changers come live from Scryfall (is:game-changer). Scryfall doesn't publish their
categories, so those are stored below. Extra turns and mass land denial come from
community oracle tags: read each card before treating it as a violation.

Two-card combos come from EDHRec's combo pages (Commander Spellbook data). EDHRec caps the
pages of possible commanders at 100 combos, so those cards are also looked up on Commander
Spellbook. Only card names are sent. Combos in neither database are not found.

Outputs JSON to stdout.
"""

import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from edhrec_lookup import parse_decklist
from scryfall_lookup import search

EDHREC = "https://json.edhrec.com/pages/combos"
SPELLBOOK = "https://backend.commanderspellbook.com/variants/"
WORKERS = 4  # parallel requests; keep low to be polite

CATEGORIES_AS_OF = "2026-12-14"
CATEGORIES = {
    "Disruption": [
        "Aura Shards", "Braids, Cabal Minion", "Cyclonic Rift", "Drannith Magistrate", "Farewell",
        "Fierce Guardianship", "Force of Will", "Glacial Chasm", "Grand Arbiter Augustin IV",
        "Humility", "Narset, Parter of Veils", "Notion Thief", "Opposition Agent",
        "Orcish Bowmasters", "Teferi's Protection", "Tergrid, God of Fright",
        "The Tabernacle at Pendrell Vale"],
    "Tutors": [
        "Crop Rotation", "Demonic Consultation", "Demonic Tutor", "Enlightened Tutor", "Entomb",
        "Gamble", "Gifts Ungiven", "Imperial Seal", "Intuition", "Mystical Tutor", "Natural Order",
        "Survival of the Fittest", "Tainted Pact", "Vampiric Tutor", "Worldly Tutor"],
    "Resource Advantage": [
        "Bolas's Citadel", "Field of the Dead", "Griselbrand", "Jeska's Will", "Mana Drain",
        "Necropotence", "Rhystic Study", "Seedborn Muse", "Smothering Tithe", "Sylvan Primordial",
        "The One Ring"],
    "Permanent Fast Mana": [
        "Ancient Tomb", "Chrome Mox", "Gaea's Cradle", "Gemstone Caverns", "Grim Monolith",
        "Lion's Eye Diamond", "Mana Vault", "Mishra's Workshop", "Mox Amber", "Mox Diamond",
        "Mox Opal", "Serra's Sanctum"],
    "Combo Pieces": ["Ad Nauseam", "Displacer Kitten", "Thassa's Oracle", "Underworld Breach"],
}
FAST = "Permanent Fast Mana"

# bracket: (name, max Game Changers, max permanent fast mana); None = no limit
BRACKETS = {
    1: ("Exhibition", 0, 0),
    2: ("Battlecruiser", 0, 0),
    3: ("Clash", 3, 0),
    4: ("High-Power", 6, 3),
    5: ("Unlimited", None, None),
}


def key(name):
    return name.split(" // ")[0].strip().lower()


CATEGORY_OF = {key(n): cat for cat, names in CATEGORIES.items() for n in names}


def card_set(query):
    """{key: name} for a Scryfall query. Exits on failure: an empty set would read as 'clean'."""
    cards = search(query, limit=None)
    if not cards or "error" in cards[0]:
        detail = cards[0]["error"] if cards else "no results"
        print(json.dumps({"error": f"Scryfall query '{query}' failed: {detail}"}))
        sys.exit(1)
    return {key(c["name"]): c["name"] for c in cards}


def get_json(url):
    """(status, data). Retries once; status 0 means the request or its JSON failed."""
    status = 0
    for attempt in range(2):
        if attempt:
            time.sleep(3)
        r = subprocess.run(["curl", "-s", "-m", "30", "-w", "\n%{http_code}", url],
                           capture_output=True, text=True)
        body, _, code = r.stdout.rpartition("\n")
        status = int(code or 0)
        if status in (403, 404):
            return status, None
        if status == 200:
            try:
                return status, json.loads(body)
            except json.JSONDecodeError:
                status = 0
    return status, None


def combo_slug(name):
    """EDHRec combo page slug: front face, ASCII, no punctuation."""
    ascii_name = unicodedata.normalize("NFKD", key(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[\s-]+", "-", re.sub(r"[^a-z0-9\s-]", "", ascii_name)).strip("-")


def combo_id_parts(combo_id):
    """Split a combo ID into card numbers and unnamed-piece numbers ("628-2034--5" -> 2, 1)."""
    parts = re.findall(r"(?:^|-)(-?\d+)", combo_id)
    return [p for p in parts if not p.startswith("-")], [p for p in parts if p.startswith("-")]


def edhrec_two_card(cardlists, deck):
    """Combos naming exactly two cards, both in the deck: {combo id: entry}."""
    found = {}
    for cl in cardlists:
        combo = cl.get("combo") or {}
        # Commander pages append " (1234 decks)" to the header
        names = re.sub(r" \(\d+ decks\)$", "", cl.get("header", "")).split(" + ")
        cards, pieces = combo_id_parts(combo.get("comboId", ""))
        if len(names) == 2 and len(cards) == 2 and all(key(n) in deck for n in names):
            found[combo["comboId"]] = {
                "cards": names, "id": combo["comboId"], "results": combo.get("results", []),
                "decks": combo.get("count"), "needs_unnamed_piece": bool(pieces)}
    return found


def find_combos(deck):
    """Two-card combos inside the deck. deck: {key: name}."""
    found, no_page, failed, capped = {}, [], [], []

    def first_page(k):
        return k, get_json(f"{EDHREC}/{combo_slug(k)}.json")

    def later_page(job):
        k, n = job
        return k, get_json(f"{EDHREC}/{combo_slug(k)}-{n}.json")

    def spellbook(k):
        query = quote(f'card:"{deck[k].split(" // ")[0]}" cards=2 legal:commander')
        return k, get_json(f"{SPELLBOOK}?limit=100&q={query}")

    with ThreadPoolExecutor(WORKERS) as pool:
        jobs = []
        for k, (status, data) in pool.map(first_page, sorted(deck)):
            if status in (403, 404):
                no_page.append(k)
                continue
            jd = ((data or {}).get("container") or {}).get("json_dict") or {}
            if "cardlists" not in jd:
                failed.append(k)
                continue
            lists = jd["cardlists"] or []
            found.update(edhrec_two_card(lists, deck))
            pages = jd.get("total_pages") or 0
            if pages:
                # Page 0 has no number; the rest are -1 .. -(total_pages - 1)
                jobs += [(k, n) for n in range(1, pages)]
            elif len(lists) >= 100 or any(cl.get("header", "").endswith(" decks)") for cl in lists):
                capped.append(k)
        for k, (status, data) in pool.map(later_page, jobs):
            if status != 200 or "cardlists" not in data:
                failed.append(k)
                continue
            found.update(edhrec_two_card(data["cardlists"], deck))
        for k, (status, data) in pool.map(spellbook, capped):
            if status != 200 or "results" not in data or data.get("next"):
                failed.append(k)
                continue
            for v in data["results"]:
                names = [u["card"]["name"] for u in v["uses"]]
                if v["id"] not in found and len(names) == 2 and all(key(n) in deck for n in names):
                    found[v["id"]] = {
                        "cards": names, "id": v["id"], "decks": v.get("popularity"),
                        "results": [p["feature"]["name"] for p in v.get("produces", [])],
                        "needs_unnamed_piece": bool(v.get("requires"))}

        # EDHRec doesn't say what the unnamed piece is; Commander Spellbook does
        partial = [c for c in found.values() if c["needs_unnamed_piece"]]
        for c, (status, data) in zip(partial, pool.map(lambda c: get_json(f"{SPELLBOOK}{c['id']}/"), partial)):
            c["needs"] = [r["template"]["name"] for r in data.get("requires", [])] if status == 200 else ["unknown"]

    combos = sorted(found.values(), key=lambda c: -(c["decks"] or 0))
    full = [c for c in combos if not c["needs_unnamed_piece"]]
    partial = [c for c in combos if c["needs_unnamed_piece"]]
    for c in combos:
        del c["needs_unnamed_piece"]
    return full, partial, sorted(no_page), sorted(set(failed))


def fits(bracket, gc, fast):
    _, max_gc, max_fast = BRACKETS[bracket]
    return (max_gc is None or gc <= max_gc) and (max_fast is None or fast <= max_fast)


def check(path, target=None):
    try:
        deck = {key(n): n for n, _ in parse_decklist(path, include_commander=True)}
    except OSError as e:
        return {"error": f"Can't read {path}: {e}"}
    if not deck:
        return {"error": f"No card lines parsed from {path}"}

    def in_deck(query):
        cards = card_set(query)
        return sorted(cards[k] for k in deck.keys() & cards.keys())

    gcs = [{"name": n, "category": CATEGORY_OF.get(key(n), "UNCATEGORIZED")}
           for n in in_deck("is:game-changer")]
    turns = in_deck("otag:extra-turn")
    mld = in_deck("otag:mass-land-denial")
    fast = [g["name"] for g in gcs if g["category"] == FAST]

    combos, partial, no_page, failed = find_combos(deck)

    by_gc = next(b for b in BRACKETS if fits(b, len(gcs), len(fast)))
    if_confirmed = max(by_gc, 5 if mld else 4 if combos or partial or len(turns) > 1 else 1)

    result = {
        "cards_parsed": len(deck),
        "game_changers": {"count": len(gcs), "permanent_fast_mana": len(fast), "cards": gcs},
        "two_card_combos": combos,
        "review_two_cards_plus_piece": partial,
        "review_extra_turns": turns,
        "review_mass_land_denial": mld,
        "min_bracket_by_game_changers": by_gc,
        "min_bracket_with_combos": max(by_gc, 4 if combos else 1),
        "min_bracket_if_reviews_confirmed": if_confirmed,
        "no_combo_page": no_page,
        "not_checked": "Combos missing from EDHRec and Commander Spellbook, speed and intent: judge these yourself.",
    }
    if failed:
        result["combo_check_incomplete"] = failed
    unknown = [g["name"] for g in gcs if g["category"] == "UNCATEGORIZED"]
    if unknown:
        result["warning"] = (f"Game Changers newer than the stored categories ({CATEGORIES_AS_OF}): "
                             f"{', '.join(unknown)}. Check whether they are {FAST}.")
    if target:
        name, max_gc, max_fast = BRACKETS[target]
        violations, review = [], []
        if max_gc is not None and len(gcs) > max_gc:
            violations.append(f"{len(gcs)} Game Changers, max {max_gc}")
        if max_fast is not None and len(fast) > max_fast:
            violations.append(f"{len(fast)} {FAST} Game Changers, max {max_fast}: {', '.join(fast)}")
        if target <= 3:
            violations += [f"Two-card combo: {' + '.join(c['cards'])}" for c in combos]
            review += [f"Two-card combo if the deck has the piece ({', '.join(c['needs'])}): {' + '.join(c['cards'])}"
                       for c in partial]
            if failed:
                review.append(f"Combo lookup failed, re-run: {', '.join(failed)}")
        if target <= 3 and len(turns) > 1:
            review.append(f"More than one extra-turn card: {', '.join(turns)}")
        if target <= 4 and mld:
            review.append(f"Possible mass land denial: {', '.join(mld)}")
        result["target"] = {"bracket": target, "name": name, "violations": violations, "review": review}
    return result


def list_all():
    live = card_set("is:game-changer")
    out = {cat: [] for cat in CATEGORIES}
    for k, name in sorted(live.items()):
        out.setdefault(CATEGORY_OF.get(k, "UNCATEGORIZED"), []).append(name)
    return {"total": len(live), "categories_as_of": CATEGORIES_AS_OF, "game_changers": out,
            "no_longer_game_changers": sorted(set(CATEGORY_OF) - live.keys())}


def main():
    p = argparse.ArgumentParser(description="Commander Bracket checker")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--deck", required=True)
    c.add_argument("--target", type=int, choices=sorted(BRACKETS))
    sub.add_parser("list")
    args = p.parse_args()
    result = list_all() if args.command == "list" else check(args.deck, args.target)
    print(json.dumps(result, indent=2))
    if "error" in result:
        sys.exit(1)


if __name__ == "__main__":
    main()
