#!/usr/bin/env python3
"""Find best printing for each card based on budget/bling preferences.

Usage:
    python3 .claude/scripts/best_printing.py "Card 1" "Card 2" ...

Selection logic:
1. Filter to non-foil printings (must have 'nonfoil' in finishes)
2. Among those with a USD price, find cheapest
3. If a full_art or borderless printing is within $2 of cheapest, prefer it
4. Output JSON with selected printing for each card

Rate limits and caching: see api_client.py.
"""

import json
import sys

from api_client import get_json
from scryfall_lookup import lookup_cards


def fetch(url):
    status, data = get_json(url)
    if data is None:
        return {"object": "error", "details": f"Request failed (HTTP {status})"}
    return data


def get_printings(data):
    """All printings of a card, given its Scryfall object from lookup_cards."""
    if data.get("object") == "error":
        return None, data.get("details", "Not found")
    prints_uri = data.get("prints_search_uri")
    if not prints_uri:
        return [data], None
    results = []
    while prints_uri:
        pdata = fetch(prints_uri)
        if pdata.get("object") == "error":
            break
        for card in pdata.get("data", []):
            results.append(card)
        if pdata.get("has_more") and pdata.get("next_page"):
            prints_uri = pdata["next_page"]
        else:
            prints_uri = None
    return results, None


def select_best(printings):
    """Select best printing: cheapest non-foil, prefer full-art/borderless within $2."""
    # Filter to non-foil printings with a USD price
    candidates = []
    for p in printings:
        finishes = p.get("finishes", [])
        # Must be available in nonfoil
        if "nonfoil" not in finishes:
            continue
        price_str = p.get("prices", {}).get("usd")
        if not price_str:
            continue
        try:
            price = float(price_str)
        except (ValueError, TypeError):
            continue
        candidates.append({
            "name": p.get("name", ""),
            "set": p.get("set", ""),
            "set_name": p.get("set_name", ""),
            "collector_number": p.get("collector_number", ""),
            "price": price,
            "full_art": p.get("full_art", False),
            "border_color": p.get("border_color", ""),
            "frame_effects": p.get("frame_effects", []),
            "promo_types": p.get("promo_types", []),
        })

    if not candidates:
        # Fallback: try etched or any finish
        for p in printings:
            price_str = p.get("prices", {}).get("usd") or p.get("prices", {}).get("usd_etched")
            if not price_str:
                continue
            try:
                price = float(price_str)
            except (ValueError, TypeError):
                continue
            candidates.append({
                "name": p.get("name", ""),
                "set": p.get("set", ""),
                "set_name": p.get("set_name", ""),
                "collector_number": p.get("collector_number", ""),
                "price": price,
                "full_art": p.get("full_art", False),
                "border_color": p.get("border_color", ""),
                "frame_effects": p.get("frame_effects", []),
                "promo_types": p.get("promo_types", []),
            })

    if not candidates:
        return None

    # Sort by price
    candidates.sort(key=lambda x: x["price"])
    cheapest = candidates[0]

    # Look for bling within $2 of cheapest
    bling_threshold = cheapest["price"] + 2.0
    bling_candidates = []
    for c in candidates:
        if c["price"] > bling_threshold:
            break
        is_bling = (
            c["full_art"]
            or c["border_color"] == "borderless"
            or "extendedart" in c.get("frame_effects", [])
            or "showcase" in c.get("frame_effects", [])
        )
        if is_bling:
            bling_candidates.append(c)

    if bling_candidates:
        # Pick cheapest bling option
        return bling_candidates[0]
    return cheapest


def main():
    cards = sys.argv[1:]
    if not cards:
        print(json.dumps({"error": "Provide card names as arguments"}))
        sys.exit(1)

    results = []
    for i, (name, data) in enumerate(zip(cards, lookup_cards(cards))):
        printings, error = get_printings(data)
        if error or not printings:
            results.append({"name": name, "error": error or "No printings found"})
            sys.stderr.write(f"[{i+1}/{len(cards)}] {name}: ERROR - {error}\n")
            continue

        best = select_best(printings)
        if best:
            results.append(best)
            sys.stderr.write(f"[{i+1}/{len(cards)}] {name}: {best['set']} #{best['collector_number']} ${best['price']:.2f}\n")
        else:
            results.append({"name": name, "error": "No valid printing found"})
            sys.stderr.write(f"[{i+1}/{len(cards)}] {name}: NO VALID PRINTING\n")

    # Summary
    total = sum(r.get("price", 0) for r in results if "price" in r)
    sys.stderr.write(f"\nTotal: ${total:.2f}\n")

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
