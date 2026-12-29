#!/usr/bin/env python3
"""EDHRec JSON API lookup utility.

Usage:
    python3 .claude/scripts/edhrec_lookup.py commander "Commander Name"
    python3 .claude/scripts/edhrec_lookup.py commander "Commander Name" theme
    python3 .claude/scripts/edhrec_lookup.py average "Commander Name" [theme] [--budget] [--overall] [--oracle]
    python3 .claude/scripts/edhrec_lookup.py themes "Commander Name"
    python3 .claude/scripts/edhrec_lookup.py compare "Commander Name" [theme] --deck tmp/decklist.txt [--budget]
    python3 .claude/scripts/edhrec_lookup.py card "Card Name"
    python3 .claude/scripts/edhrec_lookup.py top

Outputs JSON to stdout.
"""

import json
import time
import re
import subprocess
import sys

API_BASE = "https://json.edhrec.com"


def fetch(url):
    result = subprocess.run(
        ["curl", "-s", url],
        capture_output=True, text=True, timeout=30
    )
    if result.returncode != 0:
        return {"error": f"curl failed: {result.stderr}"}
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"error": "Invalid JSON response", "raw": result.stdout[:200]}
    return data


def slugify(name):
    slug = name.lower()
    slug = re.sub(r"[',.]", "", slug)
    slug = re.sub(r"\s+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    return slug.strip("-")


def commander(name, theme=None):
    slug = slugify(name)
    if theme:
        url = f"{API_BASE}/pages/commanders/{slug}/{theme}.json"
    else:
        url = f"{API_BASE}/pages/commanders/{slug}.json"
    data = fetch(url)
    if "error" in data:
        return data
    result = {
        "commander": name,
        "slug": slug,
        "theme": theme,
    }
    json_dict = data.get("container", {}).get("json_dict", {})
    result["num_decks"] = json_dict.get("card", {}).get("num_decks", 0)
    # EDHRec nests cardlists under container.json_dict; older responses had them top-level
    cardlists = json_dict.get("cardlists") or data.get("cardlists", [])
    for cl in cardlists:
        tag = cl.get("tag", "")
        cards = []
        for card in cl.get("cardviews", [])[:30]:
            num_decks = card.get("num_decks", 0)
            potential = card.get("potential_decks", 0)
            cards.append({
                "name": card.get("name", ""),
                "synergy": round(card.get("synergy", 0), 3),
                "inclusion": round(num_decks / potential, 3) if potential else 0,
                "num_decks": num_decks,
            })
        if cards:
            result[tag] = cards
    return result


def tag_list(data):
    """Theme tags for a commander, most popular first."""
    tags = data.get("tag_counts") or data.get("panels", {}).get("taglinks") or []
    tags = [{"slug": t.get("slug"), "name": t.get("value"), "decks": t.get("count", 0)} for t in tags]
    return sorted(tags, key=lambda t: t["decks"], reverse=True)


def match_theme(theme, tags):
    """Map a user theme ("superfriends", "+1/+1 counters") to an EDHRec tag slug, or None."""
    want = slugify(theme.replace("+", "plus-").replace("/", "-"))
    for t in tags:
        if want in (t["slug"], slugify(t["name"] or "")):
            return t["slug"]
    loose = [t["slug"] for t in tags if want in t["slug"] or t["slug"] in want]
    return loose[0] if loose else None


def scryfall_collection(names):
    """Batch card lookup via Scryfall /cards/collection (75 per request)."""
    out = {}
    # /cards/collection matches multi-face cards only by front-face name
    names = list(dict.fromkeys(n.split(" // ")[0] for n in names))
    for i in range(0, len(names), 75):
        body = json.dumps({"identifiers": [{"name": n} for n in names[i:i + 75]]})
        result = subprocess.run(
            ["curl", "-s", "-X", "POST", "-H", "Content-Type: application/json",
             "--data-binary", "@-", "https://api.scryfall.com/cards/collection"],
            input=body, capture_output=True, text=True, timeout=60
        )
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            continue
        for c in data.get("data", []):
            faces = c.get("card_faces") or []
            oracle = c.get("oracle_text") or " // ".join(f.get("oracle_text", "") for f in faces)
            entry = {"mv": c.get("cmc", 0), "type": c.get("type_line", ""), "oracle": oracle}
            out[c.get("name", "")] = entry
            # Let front-face names ("Fire") resolve too
            out.setdefault(c.get("name", "").split(" // ")[0], entry)
        time.sleep(0.2)
    return out


def synergy_tier(syn):
    if syn is None:
        return "unknown"
    if syn >= 0.25:
        return "high"
    if syn >= 0.10:
        return "medium"
    return "staple"


def card_stats(slug, theme_slug=None):
    """Per-card inclusion/synergy from the commander (theme) page, all lists untruncated.

    EDHRec lists only ~50 cards per type; cards missing here have no stats.
    """
    cmd = fetch(f"{API_BASE}/pages/commanders/{slug}" + (f"/{theme_slug}" if theme_slug else "") + ".json")
    stats = {}
    jd = cmd.get("container", {}).get("json_dict", {}) if "error" not in cmd else {}
    for cl in jd.get("cardlists") or []:
        for cv in cl.get("cardviews", []):
            pot = cv.get("potential_decks", 0)
            stats[cv.get("name", "")] = {
                "inclusion": round(cv.get("num_decks", 0) / pot, 3) if pot else None,
                "synergy": round(cv.get("synergy", 0), 3),
            }
    return stats


def average(name, theme=None, overall=False, budget=False, oracle=False):
    """EDHRec average deck for a commander + theme, annotated with per-card stats.

    No theme: uses the commander's most popular theme (unless overall=True).
    """
    slug = slugify(name)
    base = fetch(f"{API_BASE}/pages/average-decks/{slug}.json")
    if "error" in base:
        return {"error": f"No EDHRec average deck for '{name}' (slug {slug})", "detail": base}
    tags = tag_list(base)
    available = [{"slug": t["slug"], "decks": t["decks"]} for t in tags[:20]]

    theme_slug, theme_source = None, "overall"
    if theme:
        theme_slug = match_theme(theme, tags)
        if not theme_slug:
            return {"error": f"Theme '{theme}' not found for {name}. Pick the closest slug and retry.",
                    "available_themes": available}
        theme_source = "user"
    elif not overall and tags:
        theme_slug, theme_source = tags[0]["slug"], "most_popular"

    path = slug + (f"/{theme_slug}" if theme_slug else "") + ("/budget" if budget else "")
    data = base if path == slug else fetch(f"{API_BASE}/pages/average-decks/{path}.json")
    if "error" in data:
        return {"error": f"No average deck at {path}", "available_themes": available}

    stats = card_stats(slug, theme_slug)

    deck_cards = data.get("deck", {}).get("cards", {})
    names = [n for group in deck_cards.values() for n, _ in group]
    scry = scryfall_collection(names)

    cards, tiers = {}, {"high": 0, "medium": 0, "staple": 0, "unknown": 0}
    for ctype, group in deck_cards.items():
        rows = []
        for n, qty in group:
            s = stats.get(n, {})
            sc = scry.get(n, {})
            row = {"name": n, "qty": qty, "mv": sc.get("mv"), "type": sc.get("type"),
                   "inclusion": s.get("inclusion"), "synergy": s.get("synergy"),
                   "tier": synergy_tier(s.get("synergy"))}
            if oracle:
                row["oracle"] = sc.get("oracle")
            if ctype != "Land":
                tiers[row["tier"]] += 1
            rows.append(row)
        cards[ctype] = rows

    curve = data.get("panels", {}).get("mana_curve", {})
    total = sum(curve.values())
    avg_mv = round(sum(int(k) * v for k, v in curve.items()) / total, 2) if total else None

    # High-synergy cards players see but leave out of the average deck: scrutinize before adding
    in_deck = set(names)
    skipped = sorted(
        ({"name": n, **s} for n, s in stats.items()
         if n not in in_deck and s.get("synergy") is not None and s["synergy"] >= 0.10),
        key=lambda r: r["synergy"], reverse=True)[:25]

    return {
        "commander": name,
        "theme": theme_slug,
        "theme_source": theme_source,
        "budget_variant": budget,
        "header": data.get("header"),
        "sample_decks": data.get("container", {}).get("json_dict", {}).get("card", {}).get("num_decks"),
        "available_themes": available,
        "type_counts": {k: data.get(k) for k in
                        ("creature", "instant", "sorcery", "artifact", "enchantment",
                         "planeswalker", "battle", "land", "basic", "nonbasic")},
        "mana_curve": curve,
        "avg_mv_nonland": avg_mv,
        "synergy_tiers_nonland": tiers,
        "cards": cards,
        "high_synergy_not_in_average": skipped,
    }


TYPE_ORDER = [("Creature", "creature"), ("Planeswalker", "planeswalker"), ("Battle", "battle"),
              ("Land", "land"), ("Instant", "instant"), ("Sorcery", "sorcery"),
              ("Artifact", "artifact"), ("Enchantment", "enchantment")]


def primary_type(type_line):
    front = (type_line or "").split(" // ")[0]
    for word, key in TYPE_ORDER:
        if word in front:
            return key
    return "other"


def parse_decklist(path, include_commander=False):
    """Card names from a decklist file: `1 Card Name #Tag`, `1 Card Name (SET) 123`.

    Skips the #Commander line unless include_commander is set.
    """
    cards = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            m = re.match(r"^(\d+)x?\s+(.+)$", line)
            if not m or ("#Commander" in line and not include_commander):
                continue
            n = re.sub(r"\s+#.*$", "", m.group(2))           # tags
            n = re.sub(r"\s+[\(\[][A-Za-z0-9]+[\)\]].*$", "", n)  # (SET) 123 / [SET] 123
            n = re.sub(r"\s+\*[FE]\*$", "", n).strip()
            n = re.sub(r"\s+/\s+", " // ", n)                 # "A / B" -> "A // B"
            # Same card can appear in several blocks (import + shopping list): count it once
            cards.setdefault(n, int(m.group(1)))
    return list(cards.items())


def compare(name, deck_path, theme=None, overall=False, budget=False):
    """Compare a decklist against the EDHRec average deck for the same commander/theme."""
    base = average(name, theme, overall=overall, budget=budget)
    if "error" in base:
        return base
    try:
        deck = parse_decklist(deck_path)
    except OSError as e:
        return {"error": f"Can't read {deck_path}: {e}"}
    if not deck:
        return {"error": f"No card lines parsed from {deck_path}"}
    scry = scryfall_collection([n for n, _ in deck])

    stats = card_stats(slugify(name), base["theme"])

    types = {k: 0 for _, k in TYPE_ORDER}
    types["other"] = 0
    tiers = {"high": 0, "medium": 0, "staple": 0, "unknown": 0}
    curve_sum, curve_n, not_found = 0, 0, []
    for n, qty in deck:
        sc = scry.get(n)
        if not sc:
            not_found.append(n)
            continue
        t = primary_type(sc["type"])
        types[t] += qty
        if t != "land":
            curve_sum += sc["mv"] * qty
            curve_n += qty
            tiers[synergy_tier(stats.get(n, {}).get("synergy"))] += 1
    types["basic"] = sum(q for n, q in deck if "Basic" in (scry.get(n) or {}).get("type", ""))

    base_names = {r["name"]: r for rows in base["cards"].values() for r in rows}
    base_nonland = {n for n, r in base_names.items() if primary_type(r.get("type")) != "land"}
    deck_names = {n for n, _ in deck}
    deck_nonland = {n for n in deck_names if n in scry and primary_type(scry[n]["type"]) != "land"}
    overlap = deck_nonland & base_nonland
    core_missing = sorted(
        (r for n, r in base_names.items() if n not in deck_names and (r.get("inclusion") or 0) >= 0.5
         and primary_type(r.get("type")) != "land"),
        key=lambda r: -(r.get("inclusion") or 0))
    traps = [r for r in base["high_synergy_not_in_average"] if r["name"] in deck_names]

    bt = base["type_counts"]
    return {
        "commander": name, "theme": base["theme"], "theme_source": base["theme_source"],
        "baseline_header": base["header"], "baseline_sample_decks": base["sample_decks"],
        "type_counts": {k: {"deck": types.get(k, 0), "baseline": bt.get(k), "diff": types.get(k, 0) - (bt.get(k) or 0)}
                        for k in ("creature", "instant", "sorcery", "artifact", "enchantment",
                                  "planeswalker", "battle", "land", "basic")},
        "avg_mv_nonland": {"deck": round(curve_sum / curve_n, 2) if curve_n else None,
                           "baseline": base["avg_mv_nonland"]},
        "synergy_tiers_nonland": {"deck": tiers, "baseline": base["synergy_tiers_nonland"]},
        "nonland_overlap": {"shared": len(overlap), "deck_nonland": len(deck_nonland),
                            "pct": round(len(overlap) / len(deck_nonland), 2) if deck_nonland else None},
        "consensus_core_missing": [{"name": r["name"], "inclusion": r["inclusion"], "synergy": r["synergy"]}
                                   for r in core_missing],
        "synergy_traps_included": traps,
        "deck_cards_not_in_baseline": sorted(deck_nonland - base_nonland),
        "not_found_on_scryfall": not_found,
    }


def card(name):
    slug = slugify(name)
    url = f"{API_BASE}/pages/cards/{slug}.json"
    return fetch(url)


def top():
    url = f"{API_BASE}/pages/commanders/week.json"
    data = fetch(url)
    if "error" in data:
        return data
    cardlists = data.get("container", {}).get("json_dict", {}).get("cardlists") or [{}]
    commanders = []
    for entry in cardlists[0].get("cardviews", [])[:20]:
        commanders.append({
            "name": entry.get("name", ""),
            "num_decks": entry.get("num_decks", 0),
        })
    return {"trending": commanders}


def read_stdin_args():
    """Read arguments from stdin, one per line."""
    import select
    if select.select([sys.stdin], [], [], 0.0)[0]:
        return [line.strip() for line in sys.stdin if line.strip()]
    return []


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: edhrec_lookup.py <command> [args...]"}))
        sys.exit(1)

    command = sys.argv[1]

    if command == "commander":
        if len(sys.argv) >= 3:
            name = sys.argv[2]
            theme = sys.argv[3] if len(sys.argv) > 3 else None
        else:
            stdin_args = read_stdin_args()
            if not stdin_args:
                print(json.dumps({"error": "Provide a commander name"}))
                sys.exit(1)
            name = stdin_args[0]
            theme = stdin_args[1] if len(stdin_args) > 1 else None
        result = commander(name, theme)
        print(json.dumps(result, indent=2))

    elif command == "compare":
        # compare "Commander" [theme] --deck path [--budget] [--overall]
        argv = sys.argv[2:]
        deck_path = None
        if "--deck" in argv:
            i = argv.index("--deck")
            deck_path = argv[i + 1] if i + 1 < len(argv) else None
            argv = argv[:i] + argv[i + 2:]
        flags = {a for a in argv if a.startswith("--")}
        args = [a for a in argv if not a.startswith("--")]
        if not args or not deck_path:
            print(json.dumps({"error": "Usage: compare \"Commander\" [theme] --deck path"}))
            sys.exit(1)
        result = compare(args[0], deck_path, args[1] if len(args) > 1 else None,
                         overall="--overall" in flags, budget="--budget" in flags)
        print(json.dumps(result, indent=2))

    elif command in ("average", "themes"):
        flags = {a for a in sys.argv[2:] if a.startswith("--")}
        args = [a for a in sys.argv[2:] if not a.startswith("--")] or read_stdin_args()
        if not args:
            print(json.dumps({"error": "Provide a commander name"}))
            sys.exit(1)
        if command == "themes":
            data = fetch(f"{API_BASE}/pages/average-decks/{slugify(args[0])}.json")
            result = data if "error" in data else {"commander": args[0], "themes": tag_list(data)}
        else:
            result = average(args[0], args[1] if len(args) > 1 else None,
                             overall="--overall" in flags, budget="--budget" in flags,
                             oracle="--oracle" in flags)
        print(json.dumps(result, indent=2))

    elif command == "card":
        if len(sys.argv) >= 3:
            name = " ".join(sys.argv[2:])
        else:
            stdin_args = read_stdin_args()
            name = " ".join(stdin_args) if stdin_args else ""
        if not name:
            print(json.dumps({"error": "Provide a card name"}))
            sys.exit(1)
        result = card(name)
        print(json.dumps(result, indent=2))

    elif command == "top":
        result = top()
        print(json.dumps(result, indent=2))

    else:
        print(json.dumps({"error": f"Unknown command: {command}"}))
        sys.exit(1)


if __name__ == "__main__":
    main()
