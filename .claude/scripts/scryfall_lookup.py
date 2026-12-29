#!/usr/bin/env python3
"""Scryfall API batch lookup utility.

Usage:
    python3 .claude/scripts/scryfall_lookup.py named "Card Name 1" "Card Name 2" ...
    python3 .claude/scripts/scryfall_lookup.py search "scryfall query string" [--limit N] [--max-price N]
    python3 .claude/scripts/scryfall_lookup.py set_card SET collector_number
    python3 .claude/scripts/scryfall_lookup.py cheapest "Card 1" "Card 2" ...
    python3 .claude/scripts/scryfall_lookup.py printings "Card Name"

    Pipe syntax (for queries with special chars):
    echo "query" | python3 .claude/scripts/scryfall_lookup.py search [--limit N] [--max-price N]

Options:
    --limit N       Max results to return (default: 30 for search)
    --max-price N   Exclude cards with USD price above N

Outputs JSON to stdout. Rate limits and caching: see api_client.py.
"""

import json
import re
import sys
from urllib.parse import quote, quote_plus

from api_client import cache_get, cache_put, get_json

API_BASE = "https://api.scryfall.com"
COLLECTION_SIZE = 75  # most names Scryfall accepts per /cards/collection request
PRICE_BATCH = 18  # cards per price search; keeps the query under Scryfall's length limit


def fetch(url):
    status, data = get_json(url)
    if data is None:
        return {"object": "error", "details": f"Request failed (HTTP {status})"}
    return data


def encode_name(name):
    return quote_plus(name)


def extract_card(c):
    if c.get("object") == "error":
        return {"error": c.get("details", "Not found")}
    return {
        "name": c.get("name", ""),
        "mana_cost": c.get("mana_cost", ""),
        "cmc": c.get("cmc", 0),
        "type_line": c.get("type_line", ""),
        "oracle_text": c.get("oracle_text", ""),
        "color_identity": c.get("color_identity", []),
        "legalities": c.get("legalities", {}),
        "set": c.get("set", ""),
        "collector_number": c.get("collector_number", ""),
        "prices": c.get("prices", {}),
        "keywords": c.get("keywords", []),
        "power": c.get("power"),
        "toughness": c.get("toughness"),
    }


def fetch_named(name):
    """Exact name match first; fall back to fuzzy only if exact fails.

    Fuzzy alone can resolve a real card name to a different card (e.g. "Wheel of
    Fortune" -> "Naktamun Lorespinner // Wheel of Fortune").
    """
    # /cards/named?exact also matches DFC face names and can prefer the DFC, so
    # use an exact-name search and pick the card whose full name matches.
    clean = name.replace('"', '').strip()
    query = quote(f'!"{clean}"')
    sdata = fetch(f"{API_BASE}/cards/search?q={query}")
    candidates = sdata.get("data", []) if sdata.get("object") != "error" else []
    if candidates:
        for c in candidates:
            if c.get("name", "").lower() == clean.lower():
                return c
        for c in candidates:  # front-face name given for a DFC / split card
            if c.get("name", "").lower().startswith(clean.lower() + " //"):
                return c
        return candidates[0]
    return fetch(f"{API_BASE}/cards/named?fuzzy={encode_name(name)}")


def lookup_cards(names):
    """Raw Scryfall cards for names, in order; error objects for names not found.

    Uses /cards/collection (75 names per request), then single lookups for the rest.
    """
    wanted = {n: n.replace('"', "").strip().lower() for n in names}
    found = {}
    for n, k in wanted.items():
        card = cache_get(f"card:{k}")
        if card:
            found[n] = card
    missing = [n for n in wanted if n not in found]
    for i in range(0, len(missing), COLLECTION_SIZE):
        chunk = missing[i:i + COLLECTION_SIZE]
        # The endpoint matches multi-face cards by front-face name only
        body = {"identifiers": [{"name": wanted[n].split(" // ")[0]} for n in chunk]}
        _, data = get_json(f"{API_BASE}/cards/collection", body)
        by_name, by_front = {}, {}
        for c in (data or {}).get("data", []):
            full = c.get("name", "").lower()
            by_name[full] = c
            by_front[full.split(" // ")[0]] = c
        for n in chunk:
            # Only accept the card asked for, never one that merely shares a back-face name
            card = by_name.get(wanted[n]) or by_front.get(wanted[n])
            if card:
                found[n] = card
                cache_put(f"card:{wanted[n]}", card)
    for n in wanted:
        if n not in found:
            found[n] = fetch_named(n)
    return [found[n] for n in names]


def lookup_named(names):
    return [extract_card(c) for c in lookup_cards(names)]


def known_price(prices):
    """Best-known USD price for a printing (nonfoil, then foil, then etched), or None."""
    for key in ("usd", "usd_foil", "usd_etched"):
        val = (prices or {}).get(key)
        if val:
            try:
                return float(val)
            except (TypeError, ValueError):
                continue
    return None


def search(query, limit=30, max_price=None):
    results = []
    if max_price is not None:
        # Filter server-side: Scryfall matches a card if ANY printing has a USD
        # price <= N, and excludes cards with no USD price at all (e.g. Reserved
        # List cards that only have tix prices). A client-side check on the
        # default printing alone lets unpriced cards through.
        # Display options (order:, dir:, unique:, prefer:, display:) are not
        # allowed inside parentheses, so pull them out before wrapping.
        display_re = re.compile(r'(?<!\S)-?(order|dir|unique|prefer|display):\S+', re.IGNORECASE)
        display_opts = [m.group(0) for m in display_re.finditer(query)]
        core = display_re.sub("", query).strip()
        query = " ".join([f"({core}) usd<={max_price:g}"] + display_opts)
    encoded = quote(query)
    url = f"{API_BASE}/cards/search?q={encoded}"
    while url:
        data = fetch(url)
        if data.get("object") == "error":
            details = data.get("details", "Search failed")
            # "No cards found" is a legitimate empty result; anything else is a
            # broken query and must be loud, not mistaken for zero results.
            if data.get("code") != "not_found":
                sys.stderr.write(f"SEARCH ERROR: {details}\nQuery was: {query}\n")
            return [{"error": details}]
        for card in data.get("data", []):
            entry = extract_card(card)
            if max_price is not None and known_price(card.get("prices")) is None:
                # Scryfall matched a printing <= N, but the printing it returned
                # shows no price. Flag it so callers price it with `cheapest`.
                entry["price_note"] = f"returned printing unpriced; a printing <= ${max_price:g} exists"
            results.append(entry)
            if limit and len(results) >= limit:
                return results
        if data.get("has_more") and data.get("next_page"):
            url = data["next_page"]
        else:
            url = None
    return results


def set_card(set_code, collector_number):
    url = f"{API_BASE}/cards/{set_code}/{collector_number}"
    data = fetch(url)
    return extract_card(data)


def cheapest_printings(cards):
    """{oracle_id: cheapest priced, playable printing} for raw Scryfall cards."""
    out = {}
    ids = list(dict.fromkeys(c["oracle_id"] for c in cards if c.get("oracle_id")))
    # Nonfoil first, then any finish. usd>0 alone also matches foil-only printings.
    for priced, nonfoil in (("usd>0 is:nonfoil", True), ("usd>0", False)):
        todo = [i for i in ids if i not in out]
        for n in range(0, len(todo), PRICE_BATCH):
            wanted = " or ".join(f"oracleid:{i}" for i in todo[n:n + PRICE_BATCH])
            # Memorabilia = gold-bordered, oversized and other cards that can't be played
            query = quote(f"({wanted}) {priced} game:paper -st:memorabilia prefer:usd-low")
            url = f"{API_BASE}/cards/search?q={query}&unique=cards"
            while url:
                data = fetch(url)
                if data.get("object") == "error":
                    if data.get("code") != "not_found":
                        sys.stderr.write(f"PRICE LOOKUP ERROR: {data.get('details')}\n")
                    break
                for c in data.get("data", []):
                    if c["prices"].get("usd") or not nonfoil:
                        out[c["oracle_id"]] = c
                url = data.get("next_page") if data.get("has_more") else None
    return out


def cheapest(names):
    """Cheapest printing with a USD price for each card."""
    results = []
    cards = lookup_cards(names)
    lowest = cheapest_printings(cards)
    for i, (name, data) in enumerate(zip(names, cards)):
        if data.get("object") == "error":
            results.append({"name": name, "error": data.get("details", "Not found")})
            sys.stderr.write(f"[{i+1}/{len(names)}] {name}: ERROR\n")
            continue
        card = lowest.get(data.get("oracle_id"), data)
        price = known_price(card.get("prices"))
        entry = {
            "name": card.get("name", ""),
            "set": card.get("set", ""),
            "collector_number": card.get("collector_number", ""),
            "price": price,
        }
        if price is None:
            entry["price_unknown"] = True
            sys.stderr.write(f"[{i+1}/{len(names)}] {entry['name']}: PRICE UNKNOWN (no USD price on any printing)\n")
        else:
            sys.stderr.write(f"[{i+1}/{len(names)}] {entry['name']}: {entry['set']} #{entry['collector_number']} ${price:.2f}\n")
        results.append(entry)
    total = sum(r["price"] for r in results if r.get("price") is not None)
    unknown = [r["name"] for r in results if r.get("price_unknown")]
    sys.stderr.write(f"\nTotal: ${total:.2f}\n")
    if unknown:
        sys.stderr.write(f"WARNING: {len(unknown)} card(s) have no USD price and are NOT in the total: {', '.join(unknown)}\n")
    return results


def printings(name):
    encoded = encode_name(name)
    url = f"{API_BASE}/cards/named?exact={encoded}"
    data = fetch(url)
    if data.get("object") == "error":
        url = f"{API_BASE}/cards/named?fuzzy={encoded}"
        data = fetch(url)
    if data.get("object") == "error":
        return [{"error": data.get("details", "Not found")}]
    prints_uri = data.get("prints_search_uri")
    if not prints_uri:
        return [extract_card(data)]
    results = []
    while prints_uri:
        pdata = fetch(prints_uri)
        if pdata.get("object") == "error":
            break
        for card in pdata.get("data", []):
            results.append({
                "name": card.get("name", ""),
                "set": card.get("set", ""),
                "set_name": card.get("set_name", ""),
                "collector_number": card.get("collector_number", ""),
                "prices": card.get("prices", {}),
                "frame": card.get("frame", ""),
                "full_art": card.get("full_art", False),
                "border_color": card.get("border_color", ""),
                "finishes": card.get("finishes", []),
            })
        if pdata.get("has_more") and pdata.get("next_page"):
            prints_uri = pdata["next_page"]
        else:
            prints_uri = None
    return results


def read_stdin_args():
    """Read arguments from stdin, one per line."""
    if sys.stdin.isatty():
        return []
    # Decode as UTF-8 everywhere; Windows would otherwise use a legacy code page
    lines = sys.stdin.buffer.read().decode("utf-8").splitlines()
    return [line.strip() for line in lines if line.strip()]


def parse_flags(args):
    """Extract --limit and --max-price flags from args, return (remaining_args, limit, max_price)."""
    remaining = []
    limit = 30
    max_price = None
    i = 0
    while i < len(args):
        if args[i] == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1])
            i += 2
        elif args[i] == "--max-price" and i + 1 < len(args):
            max_price = float(args[i + 1])
            i += 2
        elif args[i] == "--no-limit":
            limit = None
            i += 1
        else:
            remaining.append(args[i])
            i += 1
    return remaining, limit, max_price


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: scryfall_lookup.py <command> [args...]"}))
        sys.exit(1)

    command = sys.argv[1]

    if command == "named":
        names = sys.argv[2:] if len(sys.argv) > 2 else read_stdin_args()
        if not names:
            print(json.dumps({"error": "Provide at least one card name"}))
            sys.exit(1)
        results = lookup_named(names)
        print(json.dumps(results, indent=2))

    elif command == "search":
        raw_args = sys.argv[2:] if len(sys.argv) > 2 else []
        query_parts, limit, max_price = parse_flags(raw_args)
        query = " ".join(query_parts)
        if not query:
            stdin_args = read_stdin_args()
            query = " ".join(stdin_args) if stdin_args else ""
        if not query:
            print(json.dumps({"error": "Provide a search query"}))
            sys.exit(1)
        results = search(query, limit=limit, max_price=max_price)
        print(json.dumps(results, indent=2))

    elif command == "set_card":
        if len(sys.argv) < 4:
            print(json.dumps({"error": "Provide set code and collector number"}))
            sys.exit(1)
        result = set_card(sys.argv[2], sys.argv[3])
        print(json.dumps(result, indent=2))

    elif command == "cheapest":
        names = sys.argv[2:] if len(sys.argv) > 2 else read_stdin_args()
        if not names:
            print(json.dumps({"error": "Provide at least one card name"}))
            sys.exit(1)
        results = cheapest(names)
        print(json.dumps(results, indent=2))

    elif command == "printings":
        if len(sys.argv) > 2:
            name = " ".join(sys.argv[2:])
        else:
            stdin_args = read_stdin_args()
            name = " ".join(stdin_args) if stdin_args else ""
        if not name:
            print(json.dumps({"error": "Provide a card name"}))
            sys.exit(1)
        results = printings(name)
        print(json.dumps(results, indent=2))

    else:
        print(json.dumps({"error": f"Unknown command: {command}"}))
        sys.exit(1)


if __name__ == "__main__":
    main()
