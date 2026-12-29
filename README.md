# Thoughtseize

*Look at the entire card pool. Take the best ones.*

An agentic Commander (EDH) deck builder and optimizer for Magic: The Gathering, built on [Claude Code](https://claude.ai/code) agent pipelines.

## Quick Start

```bash
git clone https://github.com/resumex/thoughtseize.git
cd thoughtseize
claude
```

Then inside Claude Code:

```bash
# Build a new deck from scratch
/build-deck Karumonix, the Rat King theme:tribal budget:150

# Update an existing deck
/update-deck mydeckfile.md budget:50 cuts:10

# Target a Commander Bracket (1-5, or a name such as clash)
/build-deck Atraxa, Praetors' Voice theme:superfriends budget:300 bracket:3
/update-deck mydeckfile.md budget:50 bracket:2

# Prefer full-art/borderless printings
/build-deck Tymna the Weaver theme:lifegain budget:500 bling:yes
```

## How It Works

Both pipelines apply the **Deck Construction Framework** in `CLAUDE.md`: an EDHRec average-deck baseline for the theme (the user's theme, or the commander's most popular one) that sets the card-type mix, curve, synergy density and consensus core and flags high-synergy "traps" most players skip, a written Game Plan (win routes, engine, board profile, commander dependence), a per-deck slot budget, ramp/draw calibrated to the curve and plan, interaction counted by sub-bucket with a board-wipe symmetry rule, protection scaled to commander dependence, and coherence rules against "good stuff" padding.

`/build-deck` phases:

1. **Validate** — confirms the commander is legal via Scryfall
2. **Game Plan** — a strategist pulls the EDHRec average deck for the theme, then writes the baseline targets, plan, slot budget, interaction profile, engine requirements, and targeted search briefs
3. **Research** — 4 agents in parallel: EDHRec + synergy, mechanic payoffs + win cons, ramp + card advantage, interaction + protection + mana base
4. **Build** — assembles the 100 in plan order (engine → ramp → draw → interaction → protection → lands → more plan), validating every card against Scryfall
5. **Coherence critic** — a fresh-eyes read with no research context flags off-plan cards
6. **Revision** — only if the critic asks for it: replaces the flagged cards, then goes back to the critic (up to 2 passes)
7. **Framework audit** — recounts every role bucket from oracle text, enforces wipe symmetry, conditions, nonbos, and the mana base
8. **Price & Compile** — prices the deck, makes same-role budget swaps, and writes the final file
9. **Summary** — reports the deck to the user

`/update-deck` runs a Game Plan + framework audit on the existing list first, then spends swaps in priority order (broken cards → framework deficits → off-plan cards → mana base → raw power) with anti-drift rules so updates don't erode the deck's structure.

### Commander Brackets

`bracket:<1-5>` holds the deck to that bracket's limits on Game Changers, permanent fast mana, two-card combos, extra turns and mass land denial, using Wizards' December 14, 2026 rules (framework §9 in `CLAUDE.md`). The Game Changers list is read live from Scryfall, and two-card combos are looked up on EDHRec and Commander Spellbook. Without a target, no limits apply and the summary estimates where the deck lands. Check any list directly:

```bash
python3 .claude/scripts/bracket_check.py check --deck decks/mydeck.md --target 3
```

## Output

Each deck produces a markdown file in `decks/` containing:
- **Role Breakdown** — counts per role bucket vs the deck's targets
- **Baseline Comparison** — type mix, curve, synergy density and overlap vs the EDHRec average deck
- **Bracket** — target vs estimate, Game Changers, combos and extra turns
- **Moxfield Import** — 100-card list with `#Tag` categories, copy-paste ready
- **TCGPlayer Shopping List** — cards with set codes and collector numbers
- **Theme metadata** — machine-readable block so `/update-deck` knows which cards are theme-critical

## Requirements

- [Claude Code](https://claude.ai/code) CLI
- `curl` and `python3` in PATH
- Internet access (Scryfall + EDHRec APIs)
