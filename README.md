# Thoughtseize

*Look at the entire card pool. Take the best ones.*

A Commander (EDH) deck builder and optimizer for Magic: The Gathering, built on [Claude Code](https://claude.ai/code) agents.

## Quick Start

Requires Claude Code, Python 3.8+ (as `python3`) and `curl`, on Linux, macOS or Windows. The scripts use only the Python standard library, so there is nothing to `pip install`.

```bash
git clone https://github.com/resumex/thoughtseize.git
cd thoughtseize
claude
```

Then, inside Claude Code:

```
/build-deck Atraxa, Praetors' Voice theme:superfriends budget:300 bracket:3
/update-deck mydeck.md budget:50 cuts:10
```

| Option | Meaning |
|---|---|
| `theme:` | Deck theme. Defaults to the commander's most popular on EDHRec (build only) |
| `budget:` | USD limit, or no limit |
| `bracket:` | Target Commander Bracket, 1-5 |
| `cuts:` | Maximum swaps (update only) |
| `owned:"A;B"` | Cards you already have, counted as free |
| `bling:yes` | Prefer full-art and borderless printings |

## How It Works

- **`/build-deck`**: validate commander → game plan → research → build → critique and revise → audit → price → summary
- **`/update-deck`**: audit the list, then swap in priority order: broken cards, missing roles, off-plan cards, mana base, raw power

Both follow the rules in [`CLAUDE.md`](CLAUDE.md), starting from the EDHRec average deck for the theme. Finished decks go in `decks/` with a role breakdown, bracket estimate, Moxfield import and TCGPlayer shopping list.

## Check a Deck's Bracket

```bash
python3 .claude/scripts/bracket_check.py check --deck decks/mydeck.md --target 3
```

Finds Game Changers and known two-card combos, and flags extra turns and mass land denial for review.

## Data

Card data comes from Scryfall, EDHRec and Commander Spellbook. Requests are rate-limited and cached for 24 hours in `~/.cache/mtg-deck-scripts`.
