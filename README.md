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

# Prefer full-art/borderless printings
/build-deck Tymna the Weaver theme:lifegain budget:500 bling:yes
```

## How It Works

Both pipelines apply the **Deck Construction Framework** in `CLAUDE.md`: an EDHRec average-deck baseline for the theme (the user's theme, or the commander's most popular one) that sets the card-type mix, curve, synergy density and consensus core and flags high-synergy "traps" most players skip, a written Game Plan (win routes, engine, board profile, commander dependence), a per-deck slot budget, ramp/draw calibrated to the curve and plan, interaction counted by sub-bucket with a board-wipe symmetry rule, protection scaled to commander dependence, and coherence rules against "good stuff" padding.

`/build-deck` phases:

0. **Validate** — confirms the commander is legal via Scryfall
0.5. **Game Plan** — a strategist pulls the EDHRec average deck for the theme, then writes the baseline targets, plan, slot budget, interaction profile, engine requirements, and targeted search briefs
1. **Research** — 4 agents in parallel: EDHRec + synergy, mechanic payoffs + win cons, ramp + card advantage, interaction + protection + mana base
2. **Build** — assembles the 100 in plan order (engine → ramp → draw → interaction → protection → lands → more plan), validating every card against Scryfall
2.5. **Coherence critic** — a fresh-eyes read with no research context flags off-plan cards; up to 2 revision passes
3. **Framework audit** — recounts every role bucket from oracle text, enforces wipe symmetry, conditions, nonbos, and the mana base
4. **Price & Compile** — prices the deck, makes same-role budget swaps, and writes the final file
5. **Summary** — reports the deck to the user

`/update-deck` runs a Game Plan + framework audit on the existing list first, then spends swaps in priority order (broken cards → framework deficits → off-plan cards → mana base → raw power) with anti-drift rules so updates don't erode the deck's structure.

## Output

Each deck produces a markdown file in `decks/` containing:
- **Role Breakdown** — counts per role bucket vs the deck's targets
- **Baseline Comparison** — type mix, curve, synergy density and overlap vs the EDHRec average deck
- **Moxfield Import** — 100-card list with `#Tag` categories, copy-paste ready
- **TCGPlayer Shopping List** — cards with set codes and collector numbers
- **Theme metadata** — machine-readable block so `/update-deck` knows which cards are theme-critical

## Requirements

- [Claude Code](https://claude.ai/code) CLI
- `curl` and `python3` in PATH
- Internet access (Scryfall + EDHRec APIs)
