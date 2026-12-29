# Update Deck

Analyze an existing decklist against the Deck Construction Framework and produce an optimized version with recommended swaps.

## Usage

```
/update-deck <decklist source> [budget:<amount>] [cuts:<number>] [bracket:<1-5>] [bling:yes]
```

Examples:
- `/update-deck paste budget:100 cuts:15`
- `/update-deck karumonix-rats.md budget:50 cuts:10`
- `/update-deck karumonix-rats.md budget:50 bracket:2`
- `/update-deck https://www.moxfield.com/decks/xxxxx budget:200`
- `/update-deck rankle-pranks.md budget:75 bling:yes`

## Arguments

Parse from `$ARGUMENTS`:
- **Source** (required): One of:
  - `paste` — Prompt the user to paste their decklist
  - A filename in the project directory (e.g., `karumonix-rats.md`)
  - A Moxfield URL (fetch and parse)
- **Budget** (optional but ask if missing): Budget for upgrades/replacements in USD. Keyword: `budget:<value>`
- **Cuts** (optional, default 10-15): Maximum number of swaps to suggest. Keyword: `cuts:<value>`
- **Bracket** (optional): Target Commander Bracket, 1-5 or a name (Exhibition, Battlecruiser, Clash, High-Power, Unlimited). Keyword: `bracket:<value>`. See framework §9. Anything else: ask before starting. If omitted, use `bracket` from the deck's Theme block. If that is missing or `none`, there is no target, but swaps must not raise the deck's current estimated bracket.
- **Bling** (optional, default: no): Whether to look up premium printings. Keyword: `bling:yes`
- **Owned** (optional): Cards the user already owns, separated by `;`. Keyword: `owned:"Cyclonic Rift;Smothering Tithe"`. Owned additions cost 0 USD against the budget and are left off the shopping list. If the user mentions owning a card mid-run, add it to this list.

## Missing Information Protocol

All prompting MUST happen BEFORE the pipeline starts. Once Phase 1 begins, the pipeline runs silently to completion with no user interaction.

If source is not provided or `$ARGUMENTS` is empty, use AskUserQuestion to gather:
1. Decklist source (paste, file, or URL)
2. Budget for changes
3. Number of swaps desired (offer: 5-8 minor tweaks, 10-15 meaningful upgrade, 20+ major overhaul)
4. Any specific concerns or focus areas (mana base, win conditions, interaction, etc.)
5. Target bracket (optional — offer: keep current, 2 Battlecruiser, 3 Clash, 4 High-Power)

If only the budget is missing, ask for it before starting the pipeline.

## The Framework

Every phase applies the **Deck Construction Framework** in `CLAUDE.md`. Agents MUST read `CLAUDE.md` with the Read tool first. An update is judged by whether the post-swap deck executes its Game Plan better and meets the framework — not by whether the added cards are individually stronger.

The **EDHRec average deck** for the deck's theme (framework §0) is the reference for proportions: card-type mix, curve, synergy density, role mix and consensus core. High EDHRec synergy is NOT a reason to add a card. High-synergy cards that most players for the theme leave out are presumed win-more, too narrow or nonbos.

**Swap priority order** (the Swap Builder spends the swap count in this order):
1. **Broken things**: cards that put the deck over its target bracket (framework §9), nonbos, cards whose condition the deck can't meet, wipes that violate the symmetry rule for the board profile, illegal/off-identity cards
2. **Framework deficits**: any Role Breakdown bucket below its Slot Budget (interaction sub-buckets, protection, ramp at MV ≤ 2, draw engines, graveyard hate, win-route backup), land count / color sources / tapland or colorless-land excess, and baseline deviations outside the §0 tolerances (type mix, curve, synergy density) with no Game Plan reason
3. **Off-plan goodstuff, synergy traps and win-more cards → on-plan cards** in the same role (framework §0, §7). Unjustified synergy traps and win-more cards beyond the baseline's count are cut first, preferably for missing consensus-core cards.
4. **Mana base tier upgrades** within budget
5. **Raw power upgrades** — only with leftover swaps, and only within the same role and similar MV

**Anti-drift rules**: Updates must not (a) drop any bucket below target, (b) raise avg MV above the framework range, (c) lower the land count below the Slot Budget, (d) add tutors beyond the cap, (e) replace Plan cards with generic staples, or (f) push the deck past its target bracket or, with no target, above its current estimated bracket. Every cut is replaced with a card of the same primary role unless the cut fixes an over-target bucket and the add fixes an under-target bucket.

**Changing brackets**: Moving down, cut violations first, choosing which Game Changers to keep by how much they serve the plan; protected cards count as Broken if the bracket bars them. If `cuts` is too small to reach the target, make the swaps that matter most, list the rest under `## Deferred`, and say plainly that the deck is not at the target yet. Moving up, the extra room is a maximum, not a quota: fix deficits first, then add on-plan speed and power.

## Orchestration Pipeline

Execute this pipeline. All phases run silently — no user interaction after start.

**TOKEN EFFICIENCY RULES**:
- Agents write intermediate results to `tmp/` files. Downstream agents read from those files via the Read tool.
- Do NOT paste full agent output into downstream prompts. Pass only: commander name/identity, theme, budget, bracket, swap count, and which files to read.
- Use model overrides on each agent to avoid inheriting the expensive parent model. See per-phase notes for which model to use.

**BASH COMMAND RULES** (include verbatim in EVERY agent prompt):
1. NEVER use `python3 -c` — it triggers security prompts. ALL work must use the helper scripts.
2. Use pipe syntax for queries with special chars: `echo "query" | python3 .claude/scripts/scryfall_lookup.py search`
3. All bash commands MUST be single-line. No newlines inside quoted arguments.
4. NEVER chain commands with `&&` or `;` — compound commands trigger permission prompts. Run each command as a separate Bash call.
5. Use `--limit N` to cap search results. Use `--max-price N` to filter by price.
6. The scripts handle ALL filtering — never write custom Python to parse results.
7. Prefer Scryfall oracle tags (`otag:removal`, `otag:board-wipe`, `otag:sweeper-one-sided`, `otag:ramp`, `otag:card-advantage`, etc. — list in CLAUDE.md) plus `order:edhrec` for role searches; this beats alphabetical `o:` text matching.

Examples:
```bash
python3 .claude/scripts/scryfall_lookup.py named "Sol Ring"
echo "id<=ub o:draw f:commander" | python3 .claude/scripts/scryfall_lookup.py search --limit 15 --max-price 10
echo "id<=wg otag:sweeper-one-sided f:commander order:edhrec" | python3 .claude/scripts/scryfall_lookup.py search --limit 20 --max-price 10
echo "Karumonix, the Rat King" | python3 .claude/scripts/edhrec_lookup.py commander
python3 .claude/scripts/edhrec_lookup.py average "Karumonix, the Rat King" rats --oracle
python3 .claude/scripts/edhrec_lookup.py compare "Karumonix, the Rat King" rats --deck tmp/current_decklist.txt
python3 .claude/scripts/scryfall_lookup.py cheapest "Sol Ring" "Arcane Signet"
```

**BRACKET RULES** (include in EVERY agent prompt, with the target bracket or "none given"):
- Target given: every card added in any phase must keep the deck within its limits (`CLAUDE.md` framework §9). Add `-is:game-changer` to searches when the bracket allows no Game Changers or the limit is already used.
- No target: apply no bracket limits; only report where the deck lands.
- Check a list with `python3 .claude/scripts/bracket_check.py check --deck <path> --target N` (omit `--target` when none was given). It finds known two-card combos; read the oracle text of everything under `review`. Still look for combos with new or obscure cards, which its databases may lack. If it reports `combo_check_incomplete`, run it again.

### Phase 1: Parse Decklist + Validate Commander (INLINE — no agent)

Run directly — do NOT spawn an agent for this phase.

**Step 1 — Load the decklist**:
- **File source**: Read the file with the Read tool. Extract card names from the Moxfield Import code block (lines like `1 Card Name #Tag` → extract `Card Name`). The `#Commander` tagged card is the commander.
- **Also extract the Theme section** if present (the `theme` code block): `archetype`, `edhrec_theme`, `bracket`, `strategy`, `board_profile`, `commander_dependence`, `win_routes`, `vulnerabilities`, `key_mechanics`, `slot_budget`, `protected_cards`. Older files may lack the Game Plan fields — Phase 2 fills them in.
- **Paste source**: Prompt user to paste, then parse each line (`1 Card Name` or `1 Card Name #Tag` or `1 Card Name (SET) number`).
- **URL source**: Fetch via `curl -s "https://api2.moxfield.com/v3/decks/all/<deck_id>"` (extract deck_id from URL). Parse the JSON for mainboard card names and commander.

**Step 2 — Write parsed decklist**: `mkdir -p tmp` (its own Bash call), then use the Write tool to save the card list to `tmp/current_decklist.txt` — one card per line as `1 Card Name #Tag` (quantity first, so `compare` can parse it) with its existing tags, commander under a `## Commander` header at top. If a Theme section was found, append it at the bottom under `## Theme`.

**Step 3 — Validate commander**: `python3 .claude/scripts/scryfall_lookup.py named "Commander Name"`. Validate: exists, `legalities.commander == "legal"`, type_line has "Legendary Creature" or oracle_text has "can be your commander", not banned. If validation fails, stop and report. On success, extract: full name, color_identity, oracle_text, mana_cost, cmc.

**Step 4 — Current bracket**: `python3 .claude/scripts/bracket_check.py check --deck tmp/current_decklist.txt` (add `--target N` if there is a target). If the commander is itself a Game Changer and the target allows none, stop and tell the user.

### Phase 2: Game Plan + Framework Audit (1 agent)

Spawn ONE agent (model: "opus"):

**Agent — Strategist / Auditor**:
- Prompt: commander name, oracle text, color identity, budget, swap count, user focus areas (if any), BASH COMMAND RULES
- Read `CLAUDE.md` and `tmp/current_decklist.txt`
- **Look up EVERY card in the deck via Scryfall** (`named`, batches of 20) — the audit must be based on oracle text, not names or existing tags
- **Baseline (framework §0)**: pick the EDHRec theme slug in this order:
  1. `edhrec_theme` from the Theme block.
  2. Otherwise map `archetype` / `strategy` to a slug from `python3 .claude/scripts/edhrec_lookup.py themes "Commander Name"`.
  3. With no Theme block, run `compare` for the top 5 themes and use the one with the highest non-land overlap. That is the theme the deck actually plays, and the top theme is only right when it fits. Fall back to the most popular theme if overlaps are all under 20%.

  Then run `python3 .claude/scripts/edhrec_lookup.py average "Commander Name" <slug> --oracle` (plus `--budget` if the upgrade budget is ≤ 50 USD or the deck is budget-built) and `python3 .claude/scripts/edhrec_lookup.py compare "Commander Name" <slug> --deck tmp/current_decklist.txt`. Classify the baseline's non-land cards into framework roles from oracle text, and identify its win-more cards and nonbos.
- **Game Plan**: If the Theme section has Game Plan fields, verify them against the actual list (does each claimed win route / engine have cards that do it?). If missing or wrong, derive them from the commander's FULL oracle text (every clause) and the deck's contents, respecting the stated `archetype`/`strategy`/`protected_cards`. Record any strategy claim with no supporting cards.
- **Recount the Role Breakdown from oracle text** (framework §8), retagging mis-tagged cards. Compute every sub-bucket: ramp (MV ≤ 2, conditional, fixing), draw (engines / one-shot / themed), targeted removal (instant / noncreature-capable), wipes (ONE-SIDED / SELECTIVE / SYMMETRIC vs the board profile), stack interaction, graveyard hate, protection, tutors, win routes, avg MV, MV 6+ count
- **Condition check**: For every card with a condition (tribal type, color of source, MV cap, "if you control X", "whenever a [type]…"), verify the deck actually meets it. List cards that don't.
- **Nonbo check**: Card-vs-commander AND card-vs-deck conflicts (symmetric stax hitting your own plan, artifact wipes in an artifact deck, graveyard exile in a graveyard deck, cost-increase/−X effects killing your own tokens). Verify a suspected nonbo isn't actually a combo enabler.
- **Bracket audit (framework §9)**: run `bracket_check.py check`, read every review item, search for two-card combos (commander included), and judge the deck's speed. Record the current estimated bracket and each violation of the target.
- **Mana base audit**: land count vs Slot Budget, color sources vs pips, tapland count, colorless land count, utility land count, basic count vs basic-search ramp, missing dual tiers the budget allows (shock, pain, check, fast, etc.)
- Write `tmp/game_plan.md` with sections: `## Baseline`, `## Game Plan`, `## Bracket`, `## Slot Budget` (targets with reasons, starting from the baseline's role counts and clamped to the framework ranges), `## Interaction Profile`, `## Engine Requirements`, `## Nonbo Watchlist` (same format as `/build-deck` Phase 2)
- Write `tmp/audit.md` with sections:
  - `## Role Breakdown` — actual vs target per bucket, DEFICIT/EXCESS markers
  - `## Baseline Comparison` — the `compare` output as a table: type mix, avg MV, synergy tiers and overlap vs baseline, with DEVIATION markers outside the §0 tolerances; missing consensus-core cards; synergy traps and win-more cards in the deck, each marked "justified: …" or "cut"
  - `## Bracket` — target, current estimate, and violations (also list them under Broken)
  - `## Broken` — bracket violations, nonbos, unmet conditions, symmetry-rule violations, unsupported strategy claims
  - `## Off-plan cards` — cards failing framework §7, plus unjustified synergy traps and win-more cards beyond the baseline's count (never protected cards unless broken)
  - `## Mana base` — issues + land tier gaps
  - `## Search Briefs` — 3-6 Scryfall queries per research agent below, aimed at the deficits

### Phase 3: Research (2 agents, parallel)

Spawn BOTH agents in a SINGLE message. Each reads `CLAUDE.md`, `tmp/current_decklist.txt`, `tmp/game_plan.md`, and `tmp/audit.md` first.

**Research file format**: One line per card — `- Card Name {mana_cost} — role — reason` (5-10 words; state HOW it serves the Game Plan or which deficit it fixes).

**Agent A — Synergy + Plan Upgrades** (model: "haiku"):
- Start from the audit's `## Baseline Comparison`. The missing consensus-core cards are the first candidates; check each against the Engine Requirements and the Nonbo Watchlist.
- Query EDHRec for the wider pool: `python3 .claude/scripts/edhrec_lookup.py commander "Commander Name" <baseline slug>`. Prefer cards with high inclusion. Never suggest a card from the baseline's `high_synergy_not_in_average` list unless the game plan justifies it.
- Cross-reference: cards NOT in the deck that fill Engine Requirements or win routes; on-plan replacements for every card in `## Off-plan cards` (same role)
- Run Search Brief A with `--limit 20 --max-price N`
- Never suggest cutting a protected card unless it's listed under `## Broken`
- Write `tmp/research_additions.md`: `## Plan additions`, `## On-plan replacements` (cut → add, same role)

**Agent B — Infrastructure + Mana Base** (model: "sonnet"):
- Fill every DEFICIT in the Role Breakdown using Search Brief B: interaction by sub-bucket (allowed wipe types only), protection, MV ≤ 2 ramp, themed draw engines, graveyard hate
- Replacements for every card under `## Broken`, same role
- Mana base: specific land swaps (cut X → add Y) to fix color sources, taplands, colorless excess, and tier gaps; price candidates with `python3 .claude/scripts/scryfall_lookup.py cheapest "Land1" ...`
- Write `tmp/research_fixes.md`: `## Deficit fills` (by bucket), `## Broken-card replacements`, `## Land swaps`

### Phase 4: Build Swaps (1 agent)

Spawn ONE agent (model: "sonnet"):

**Agent — Swap Builder**:
- Prompt: commander name, oracle text, color identity, budget, swap count (from `cuts`), BASH COMMAND RULES
- Read `CLAUDE.md`, `tmp/current_decklist.txt`, `tmp/game_plan.md`, `tmp/audit.md`, `tmp/research_additions.md`, `tmp/research_fixes.md`
- Spend the swap count in the **swap priority order** above and obey the **anti-drift rules**. If the swap count is too small to fix all Broken + Deficit items, fix those first and list the rest as "deferred" — don't spend swaps on power upgrades while deficits remain.
- **Validate ALL additions via Scryfall** (`named`): oracle text does what you claim, conditions are met by this deck, color identity OK, not a reskin of a card already in the deck
- **Budget tracking — never cut on a guess**: Price all additions with `cheapest` (owned cards 0 USD) and keep a running upgrade total against the budget. Never skip a better addition "for budget" unless the real running total would exceed it. List every addition you wanted but skipped (for cost or swap count) under `## Upgrade Candidates` (`cut X → add Y — $price — tier`)
- **Self-validate**: exactly 100 cards, no duplicates, recompute the Role Breakdown — every bucket at/above target or justified, avg MV in range, land count ≥ Slot Budget
- **Bracket check**: run `bracket_check.py check` on `tmp/swap_plan.md` and look for two-card combos between additions and existing cards. Upgrade Candidates must fit the bracket too.
- **Baseline check**: write the post-swap list to `tmp/swap_plan.md`, then run `python3 .claude/scripts/edhrec_lookup.py compare "Commander Name" <baseline slug> --deck tmp/swap_plan.md`. No swap may push a baseline line further outside the §0 tolerances without a Game Plan reason.
- Write `tmp/swap_plan.md`:
  - Swap table: `| Cut | Add | Role | Reason |` (one row per swap; Reason names the priority tier: Broken / Deficit / On-plan / Mana / Power)
  - `## Deferred` — issues not fixed due to swap count
  - Complete post-swap decklist (`1 Card Name #Tag [#Tag2]`, grouped by `## Category`)
  - `## Role Breakdown` — before → after per bucket
  - `## Baseline Comparison` — before → after (type mix, avg MV, synergy tiers, overlap %, traps / win-more count)
  - `## Bracket` — before → after (framework §8 bracket section)
  - `## Budget` — running upgrade total, budget, headroom
  - `## Upgrade Candidates` — ranked same-role pairs not applied

### Phase 5: Swap Analyst (1 agent)

Spawn ONE agent (model: "opus"):

**Agent — Swap Analyst**:
- Prompt: commander name, oracle text, color identity, budget, BASH COMMAND RULES
- Read `CLAUDE.md`, `tmp/game_plan.md`, `tmp/audit.md`, `tmp/swap_plan.md`
- **Validate every addition via Scryfall** (batches of 20): exists, Commander-legal, in identity, does what it's included for, conditions met
- **Recount the post-swap Role Breakdown yourself** from oracle text; enforce all framework buckets, the board-wipe symmetry rule, protection vs commander dependence, win routes (primary + wipe-resilient backup), curve, land count and color sources
- **Verify the swap order was respected**: no Power swaps while Broken/Deficit items remain; no Plan card replaced by a generic staple; no protected card cut unless Broken
- **Nonbo check** across the whole post-swap list, including new additions vs existing cards
- **Baseline audit**: re-run `compare` on `tmp/swap_plan.md` yourself. Confirm the additions aren't synergy traps or win-more without a working "justified: …", and that deviations from the baseline shrank or are explained.
- **Bracket audit**: re-run `bracket_check.py check` on `tmp/swap_plan.md`, confirm review items from oracle text, and check for two-card combos across the whole post-swap list.
- Write `tmp/swap_review.md`: problems + fixes
- If problems are found, update `tmp/swap_plan.md` with fixes (read, apply, rewrite the Role Breakdown, write back)

### Phase 6: Price + Compile (1 agent)

Spawn ONE agent (model: "sonnet"):

**Agent — Pricer + Compiler**:
- Prompt: commander name, budget, bracket, bling flag, output filename (same as source file if updating, or slugified commander name), BASH COMMAND RULES
- Read `tmp/swap_plan.md` and `tmp/game_plan.md`
- **Price ONLY the new additions** in batches of 20:
  - Default: `python3 .claude/scripts/scryfall_lookup.py cheapest "Card1" "Card2" ...`
  - Bling: `python3 .claude/scripts/best_printing.py "Card1" "Card2" ...`
- If total upgrade cost exceeds budget: drop Power and Mana-tier swaps first, then On-plan swaps; keep Broken and Deficit fixes, using cheaper same-role alternatives (`--limit 5 --max-price N`) if needed. Re-price only changed cards.
- If total upgrade cost is under 85% of budget: within the requested swap count, upgrade already-planned swaps to the better (pricier) same-role option recorded in `## Upgrade Candidates` while staying ≤ budget and within the bracket. Don't add swaps beyond the `cuts` count; instead list the remaining candidates with prices under "Further upgrades" in the output.
- Owned cards are priced 0 USD and noted as "already owned", not put in the shopping list.
- **Compile the final markdown file** to `decks/` (`mkdir -p decks` first):
  1. **Commander & Strategy**: 2-3 sentence summary (must match the actual list — no claims about cards that aren't in it)
  2. **Theme** section — preserve the existing block, add/update the Game Plan fields from `tmp/game_plan.md`, and update `protected_cards` for any swaps. Format:
     ````
     ```theme
     commander: Full Commander Name
     archetype: one-word archetype
     edhrec_theme: EDHRec theme slug the baseline used, or overall
     bracket: target bracket 1-5, or none
     bracket_estimate: 1-5, where the updated deck lands
     strategy: 1-2 sentence core game plan
     board_profile: creature-go-wide | creature-tall | noncreature | graveyard | group-hug/politics
     commander_dependence: high | medium | low
     win_routes:
       - primary: how the deck wins
       - backup: second route (wipe-resilient)
     vulnerabilities:
       - what beats this deck
     key_mechanics:
       - mechanic 1
     slot_budget: {lands: N, ramp: N, draw: N, interaction: N, protection: N}
     protected_cards:
       - Card Name — why this card is essential to the theme
     ```
     ````
     Include 10-15 theme-critical cards in `protected_cards` (not generic staples).
  3. **Role Breakdown**: post-swap framework §8 table (with before → after)
  4. **Baseline Comparison**: framework §8 baseline table, before → after. Re-run `compare` on the final list after any budget swap.
  5. **Bracket**: framework §8 bracket section, before → after. Re-run `bracket_check.py check` on the final list after any budget swap.
  6. **Swap Table**: `| Cut | Add | Role | Reason |` with set code + collector number + finish marker for additions; then `## Deferred` items if any
  7. **Moxfield Import**: complete post-swap 100-card decklist in a code block
     - Format: `1 Card Name #Tag [#Tag2]` (no set codes unless bling)
     - If bling: `1 Card Name (SET) collector_number #Tag`
  8. **TCGPlayer Shopping List**: ONLY the new additions
     - Format: `1 Card Name [SET] collector_number`
     - If set code unlikely to resolve on TCGPlayer, omit it and add to a Printing guide table
- **Verify total = exactly 100 cards** before writing.
- **Consistency pass** (after any budget swap): regenerate EVERY section from the final list — the swap table, Moxfield import, Role Breakdown, shopping list, basic land counts, protected_cards, strategy text, and price total must all agree. The shopping list contains exactly the swap table's additions; every card named in the strategy/theme is in the list; every import line has at least one `#Tag`. Remove any working notes or scratch text — the file is a deliverable.
- Include total upgrade cost at the top

### Phase 7: Summary (orchestrator)

Read the output file. Present to the user:
- Number of swaps made, grouped by priority tier (Broken / Deficit / On-plan / Mana / Power)
- Role Breakdown before → after for buckets that changed
- Baseline: EDHRec theme used (and why, if it isn't from the Theme block), overlap % before → after, and synergy traps / win-more cards cut
- Bracket: target vs estimate, before → after, Game Changers added / cut, and any violations still deferred
- Total upgrade cost vs budget (owned cards noted), remaining headroom, and the top "further upgrades"
- Card count verification (must be 100)
- Deferred issues, if any
- Path to the output file

## Error Recovery

- If a card fails validation, find a replacement via Scryfall search with similar criteria and the same role
- If EDHRec returns no data (new commander), rely more heavily on Scryfall searches by color/type/keyword, write "none" in `## Baseline`, and skip the `compare` steps
- If `average` returns "Theme not found", pick the closest slug from `available_themes` and retry. Never invent a slug.
- If budget is impossible (upgrades require expensive pieces), warn the user and suggest a realistic minimum
- If rate-limited by Scryfall, wait and retry — do not skip validation
- If the decklist source can't be parsed, stop and ask the user to provide the list in a different format
