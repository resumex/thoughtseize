# Build Deck

Build a complete Commander/EDH deck from scratch given a commander, optional theme, and budget.

## Usage

```
/build-deck <commander name> [theme:<theme>] [budget:<amount>] [bracket:<1-5>] [bling:yes] [owned:"Card A;Card B"]
```

Examples:
- `/build-deck Karumonix, the Rat King theme:tribal budget:150`
- `/build-deck Atraxa, Praetors' Voice theme:superfriends budget:300 bracket:3`
- `/build-deck Rankle, Master of Pranks budget:75`
- `/build-deck Tymna the Weaver theme:lifegain budget:500 bling:yes`

## Arguments

Parse the following from `$ARGUMENTS`:
- **Commander** (required): The commander card name. Everything before the first `keyword:`.
- **Theme** (optional): Deck archetype/theme (e.g., tribal, aristocrats, voltron, combo, control, tokens, superfriends, reanimator). Keyword: `theme:<value>`. If omitted, the deck uses the commander's most popular EDHRec theme (framework §0).
- **Budget** (optional but ask if missing): Total deck budget in USD excluding the commander. Keyword: `budget:<value>`
- **Bracket** (optional): Target Commander Bracket, 1-5 or a name (Exhibition, Battlecruiser, Clash, High-Power, Unlimited). Keyword: `bracket:<value>`. See framework §9. Anything else: ask before starting. If omitted, no bracket limits apply and the summary reports where the deck landed.
- **Bling** (optional, default: no): Whether to look up premium printings. Keyword: `bling:yes`
- **Owned** (optional): Cards the user already owns, separated by `;`. Keyword: `owned:"Cyclonic Rift;Smothering Tithe"`. Owned cards cost 0 USD against the budget, appear in the decklist but not the shopping list, and are listed as "already owned". If the user mentions owning a card mid-run, add it to this list.

## Missing Information Protocol

All prompting MUST happen BEFORE the pipeline starts. Once Phase 1 begins, the pipeline runs silently to completion with no user interaction.

If the commander is not provided or `$ARGUMENTS` is empty, use AskUserQuestion to gather:
1. Commander name (required)
2. Theme/archetype (optional, offer common ones based on the commander's colors/abilities)
3. Budget in USD (required — offer tiers: 50 USD, 100 USD, 150 USD, 250 USD, 500 USD, no limit)
4. Target bracket (optional — offer 2 Battlecruiser, 3 Clash, 4 High-Power, no target)

If only the budget is missing, ask for it before starting the pipeline. If the bracket is also missing, include it in that same prompt, but never prompt for the bracket alone. If theme is missing, do NOT ask. Phase 2 uses the commander's most popular EDHRec theme.

## The Framework

Every phase applies the **Deck Construction Framework** in `CLAUDE.md` (EDHRec average-deck baseline → Game Plan → slot budget → ramp/draw calibration → interaction package with board-wipe symmetry rule → protection → coherence rules → Role Breakdown → Commander Bracket). Agents MUST read `CLAUDE.md` with the Read tool before doing anything else. Do not restate its numbers in prompts — point agents at it so there is one source of truth.

The Game Plan written in Phase 2 is the spine of the build. Every later phase reads `tmp/game_plan.md` and judges cards against it, not against "is this a good card".

The **EDHRec average deck** for the theme (framework §0) is the reference for proportions. It sets the card-type mix, curve, synergy density, role mix and consensus core. Raw EDHRec synergy rankings are NOT a reason to include a card: a high-synergy card that most players for the theme leave out is presumed win-more, too narrow or a nonbo until shown otherwise.

## Orchestration Pipeline

Execute this pipeline. All phases run silently — no user interaction after start.

**TOKEN EFFICIENCY RULES**:
- Agents write intermediate results to `tmp/` files. Downstream agents read from those files via the Read tool.
- Do NOT paste full agent output into downstream prompts. Pass only: commander name/identity, theme, budget, bracket, and which files to read.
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
python3 .claude/scripts/edhrec_lookup.py compare "Karumonix, the Rat King" rats --deck tmp/decklist.txt
python3 .claude/scripts/scryfall_lookup.py cheapest "Sol Ring" "Arcane Signet"
```

**BRACKET RULES** (include in EVERY agent prompt, with the target bracket or "none given"):
- Target given: every card added in any phase must keep the deck within its limits (`CLAUDE.md` framework §9). Add `-is:game-changer` to searches when the bracket allows no Game Changers or the limit is already used.
- No target: apply no bracket limits; only report where the deck lands.
- Check a list with `python3 .claude/scripts/bracket_check.py check --deck <path> --target N` (omit `--target` when none was given). It finds known two-card combos; read the oracle text of everything under `review`. Still look for combos with new or obscure cards, which its databases may lack. If it reports `combo_check_incomplete`, run it again.

### Phase 1: Commander Validation (INLINE — no agent)

Run directly via Bash — do NOT spawn an agent. Run these as TWO SEPARATE Bash calls (do NOT chain with `&&` — compound commands trigger permission prompts):
1. `mkdir -p tmp`
2. `python3 .claude/scripts/scryfall_lookup.py named "Commander Name"`

Parse the JSON and validate:
1. **Exists**: No error in response
2. **Commander-legal**: `legalities.commander` equals `"legal"`
3. **Can be commander**: type_line contains "Legendary Creature" OR oracle_text contains "can be your commander"
4. **Not banned**
5. **Bracket fit** (target given): `python3 .claude/scripts/bracket_check.py list` shows whether the commander is a Game Changer. If the target allows none, stop and tell the user before building.

If any check fails, report to user and stop. On success, extract and remember: full name, color_identity, oracle_text, mana_cost, cmc.

### Phase 2: Game Plan (1 agent)

Spawn ONE agent (model: "opus"):

**Agent — Strategist**:
- Prompt: commander name, oracle text, color identity, mana cost, theme (if given), budget, BASH COMMAND RULES
- Read `CLAUDE.md` (Deck Construction Framework §0-§7, §9)
- **Baseline first (framework §0)**:
  - Theme given: run `python3 .claude/scripts/edhrec_lookup.py themes "Commander Name"` and map the user's theme to the closest slug, then `python3 .claude/scripts/edhrec_lookup.py average "Commander Name" <slug> --oracle`. If no slug fits, use the closest containing theme or `--overall` and record the choice.
  - No theme: `python3 .claude/scripts/edhrec_lookup.py average "Commander Name" --oracle`. This uses the most popular theme, which becomes the deck's theme.
  - Budget ≤ 150 USD: also run it with `--budget` and note which consensus cards the budget lists swap out, and for what.
  - Classify every non-land baseline card into a framework role from its oracle text. Identify the baseline's win-more cards and nonbos (with this commander or with each other).
- Also query `python3 .claude/scripts/edhrec_lookup.py commander "Commander Name" <slug>` for the wider card pool. Synergy scores show how specific a card is to this commander, not whether it belongs in the deck.
- Write `tmp/game_plan.md` with these sections, filled in concretely for THIS commander:
  - `## Baseline` — EDHRec theme slug used (and whether it came from the user or was the most popular), sample size, the baseline's type counts, land/basic count, avg MV, synergy tiers, and its role counts per framework bucket (ramp / draw engines / one-shot draw / targeted removal / wipes / counters / protection / tutors / engine / payoff / enabler / finisher). Then: **Targets** (this deck's type mix, avg MV and synergy-density targets within the §0 tolerances, with a reason for any planned deviation), **Consensus core** (baseline cards with inclusion ≥ 50% that pass §7, plus any excluded and why), **Synergy traps** (`high_synergy_not_in_average` cards, each marked "avoid" or "include because…"), and **Win-more / nonbo list** (baseline or popular cards that are win-more or conflict with this plan; win-more cap = the baseline's count)
  - `## Game Plan` — win routes (primary + backup, at least one wipe-resilient), engine, turn targets (T2-3 / T4-6 / T7+), board profile (one of the five in the framework), commander dependence (high/medium/low), vulnerabilities (2-3)
  - `## Bracket` — target bracket (or "none given"), its limits, planned Game Changers by name in priority order (within the limit), consensus-core or premium cards excluded by the bracket, and whether the win routes and turn targets match its setup turns. In Brackets 1-3 no win route may be a two-card combo.
  - `## Slot Budget` — the framework's role table with THIS deck's adjusted targets and a one-line reason for each adjustment (e.g., "Draw 7: commander draws each upkeep", "Ramp 12: plan casts 7-drops")
  - `## Interaction Profile` — target counts per bucket (targeted / wipes / stack / graveyard hate), which wipe types are allowed under the symmetry rule for this board profile, and which theme-aligned interaction to prefer (e.g., "edicts and sac-outlet removal" for aristocrats)
  - `## Engine Requirements` — the 3-6 effect types the deck needs redundancy on (e.g., "sac outlets ×4", "death-trigger drain ×4", "token makers ×10"), with target counts. **Every element the user named in the theme is its own requirement** (framework §1 "User-named theme pillars", normally 5-8 cards), marked `(user pillar)`.
  - `## Search Briefs` — for each research agent (A-D below), 3-6 concrete Scryfall queries (with `id<=XX f:commander`) tailored to this plan. Include themed-infrastructure queries (draw/ramp/removal that also advance the plan).
  - `## Nonbo Watchlist` — card types/effects that conflict with this plan (e.g., "symmetric creature wipes", "graveyard exile", "artifact wipes"), plus the specific cards from the Baseline's win-more / nonbo list
  - `## Budget Plan` — dollar allocation per category from the Budget Allocation Guide below (e.g., "lands 120 USD, ramp 25 USD, plan 140 USD, interaction 50 USD, draw 40 USD"), a default per-card `--max-price` for research searches (roughly budget ÷ 20, min 5 USD), and a **Premium list**: 0-5 named cards that exceed the per-card cap but are worth paying for because they directly serve the engine or cover a listed vulnerability (with price via `cheapest`). Premium cards are exempt from the per-card cap in research and building.
- The Slot Budget starts from the baseline's role counts and is then clamped to the framework ranges. Each line says where it sits relative to the baseline (e.g., "Interaction 10 — baseline 7, raised to framework floor 8 + 2 for vulnerabilities").
- Keep it under ~170 lines.

### Phase 3: Research (4 agents, parallel)

Spawn ALL FOUR agents in a SINGLE message. Every agent reads `CLAUDE.md` and `tmp/game_plan.md` first and runs its Search Briefs plus its own queries.

**Research file format**: One line per card — `- Card Name {mana_cost} — role — reason` (5-10 words, state HOW it serves the Game Plan). Be comprehensive but dense. No filler text.

**Scryfall search coverage**: Scryfall returns results alphabetically by default. Add `order:edhrec` to role queries, use `otag:` filters, and vary criteria. Aim for 30-50 unique cards per agent.

**Price cap**: Use the per-card `--max-price` from the game plan's `## Budget Plan`, not a guess. Premium-list cards are exempt. Pass the user's owned-card list to every agent; owned cards are always eligible regardless of price.

**Agent A — EDHRec Baseline + Core Synergy** (model: "haiku"):
- Start from the `## Baseline` in the game plan, not raw synergy rankings. Query `python3 .claude/scripts/edhrec_lookup.py commander "Commander Name" <baseline slug>` for the wider pool.
- Run Search Brief A and 2-3 more synergy searches with `--limit 20 --max-price N`
- Write `tmp/research_synergy.md`:
  - `## Consensus core` — the baseline's non-land cards with inclusion %, synergy and the Engine Requirement / role each fills
  - `## Alternatives` — EDHRec and Scryfall cards outside the baseline that fill an Engine Requirement, each with inclusion % and synergy and a note on why it beats the baseline card it would replace
  - `## Synergy traps` — high-synergy cards the baseline leaves out, each with a one-line guess at why (win-more, too narrow, nonbo with X, too slow). Don't recommend them.

**Agent B — Commander Mechanic Payoffs + Win Conditions** (model: "sonnet"):
- Focus on cards whose value MULTIPLIES because of what the commander does — not generic good cards
- Run Search Brief B with `--limit 20 --max-price N`, varying terms to avoid alphabetical clustering
- Find at least 3 cards for the primary win route and 2 for the backup route
- Write `tmp/research_payoffs.md`: cards grouped by Engine Requirement / win route, each with the specific interaction with the commander

**Agent C — Ramp + Card Advantage** (model: "haiku"):
- Follow framework §3 and §5 and the Slot Budget in the game plan
- Run Search Brief C. Required searches: (1) MV ≤ 2 ramp in identity, (2) ramp that advances the plan (treasure, cost reducers, land ramp for landfall, etc.), (3) repeatable draw engines that trigger off the deck's theme, (4) mass refill if board profile is `creature-go-wide`, (5) tutors/impulse/recursion instead of draw if the commander punishes drawing
- Write `tmp/research_ramp_draw.md` with sections `## Ramp (MV≤2)`, `## Ramp (themed)`, `## Ramp (other)`, `## Draw engines (themed)`, `## Draw engines (generic)`, `## One-shot draw / refill`. Mark conditional ramp explicitly.

**Agent D — Interaction, Protection, Mana Base** (model: "sonnet"):
- Follow framework §4, §6 and the Mana Base Guidelines in CLAUDE.md, and the Interaction Profile in the game plan
- Required searches: (1) instant-speed targeted removal that hits noncreature permanents, (2) themed removal per the Interaction Profile, (3) board wipes of the ALLOWED types only — for `creature-*` profiles search `otag:sweeper-one-sided` and selective wipes, not Wrath effects, (4) stack interaction appropriate to colors, (5) protection for the commander and for the board (mass protection if go-wide), (6) graveyard hate
- **Mana base**: list EVERY dual-land cycle member in the deck's color pairs from Tier 1 → Tier 3 (shock, pain, horizon, pathway, battlebond, filter, check, fast, slow, reveal, triome, surveil, etc.) with current price, plus 4-6 utility lands that fit the Game Plan. Use `python3 .claude/scripts/scryfall_lookup.py cheapest "Land1" "Land2" ...` for prices.
- Write `tmp/research_interaction.md` with sections `## Targeted removal`, `## Board wipes` (each labeled ONE-SIDED / SELECTIVE / SYMMETRIC and whether allowed for this profile), `## Stack interaction`, `## Protection`, `## Graveyard hate`, `## Lands` (grouped by tier, with prices), `## Utility lands`

### Phase 4: Build (1 agent)

Spawn ONE agent (model: "sonnet"):

**Agent — Deck Builder**:
- Prompt: commander name, oracle text, color identity, theme, budget, BASH COMMAND RULES
- Read `CLAUDE.md`, `tmp/game_plan.md`, and ALL FOUR research files (`tmp/research_synergy.md`, `tmp/research_payoffs.md`, `tmp/research_ramp_draw.md`, `tmp/research_interaction.md`)
- **Build in this order** (framework §0, §2-§7) — do not start with "best cards":
  0. **Consensus core**: Start with the game plan's Consensus core list (cards excluded there stay out). Each one goes into the bucket its oracle text fills.
  1. **Engine + win routes**: Fill each Engine Requirement to its target count and both win routes. These are the Plan cards. Prefer enablers and engines over payoffs; keep win-more cards at or below the baseline's count. Synergy traps go in only where the game plan says "include because…".
  2. **Ramp** to the Slot Budget count, preferring themed ramp, ≥ 6 at MV ≤ 2.
  3. **Card advantage** to budget, ≥ 4 repeatable engines, preferring themed draw.
  4. **Interaction** by bucket per the Interaction Profile. Every wipe must be an allowed type for the board profile.
  5. **Protection** per commander dependence.
  6. **Lands**: tiered duals first, then utility, then basics. Respect color-source targets from pip counts.
  7. **Remaining slots** go to more Plan cards (redundancy), never to unaffiliated goodstuff.
- If a bucket is underfilled by research, run additional targeted Scryfall searches rather than including weak or off-plan cards.
- **Validate EVERY non-land card via Scryfall** after drafting (`named`, batches of 20): read oracle_text, confirm color identity, confirm the card does the role you assigned it.
- **Ramp quality check**: Max 2 conditional ramp pieces, and only if the deck reliably meets the condition.
- **Budget tracking — never cut on a guess**: After drafting, price the full non-basic list with `python3 .claude/scripts/scryfall_lookup.py cheapest ...` (batches of 20, sequential; owned cards count 0 USD). Work from the **actual running total** against the budget. Only cut a card "for budget" if the real total exceeds the budget; if a card was left out for cost while there's headroom, put it back. Record every card you wanted but skipped (for cost or slots) under `## Upgrade Candidates` as `cut X → add Y — $price — reason`.
- **Tagging**: Tag each card by its ACTUAL function from oracle text, using this vocabulary: `#Commander #Ramp #Draw #Removal #Wipe #Counter #Protection #Tutor #Recursion #Engine #Payoff #Enabler #Finisher #Combo #Stax #GraveHate #Lands` (CLAUDE.md tagging rules apply). Primary tag first; a second tag is allowed for dual-role cards (e.g., `1 Skullclamp #Draw #Engine`).
- **Self-validate before writing**: exactly 100 cards, no duplicates, color identity confirmed, every Slot Budget line met (or justified), avg MV in the framework range, no card from the Nonbo Watchlist.
- **Bracket check**: run `bracket_check.py check` on `tmp/decklist.txt`. Fix every violation and every confirmed review item with a same-role replacement, then re-run it. `## Upgrade Candidates` must also fit the bracket.
- **Baseline check**: after writing the draft, run `python3 .claude/scripts/edhrec_lookup.py compare "Commander Name" <baseline slug> --deck tmp/decklist.txt`. Fix or justify every line outside the §0 tolerances (type mix ±3, lands ±1, avg MV ±0.3, high+medium synergy ±5, overlap 40-70%), then re-run it.
- Write `tmp/decklist.txt`:
  - `## Commander` at top, then one card per line grouped under functional `## Category` headers, each line `1 Card Name #Tag [#Tag2]`
  - `## Role Breakdown` — the framework §8 table with actual counts vs Slot Budget targets
  - `## Baseline Comparison` — the §8 baseline table from `compare`, with reasons for deviations
  - `## Bracket` — the framework §8 bracket section
  - `## Budget` — running total (owned cards at 0 USD), budget, and headroom
  - `## Upgrade Candidates` — ranked `cut X → add Y — $price — reason` pairs (same role), best first

### Phase 5: Theme Coherence Critic (loop, up to 2 revision passes)

After Phase 4 (and after each Phase 6 revision), spawn ONE critic agent (model: "sonnet"):

**IMPORTANT**: This agent is intentionally given NO research context — it must not see `tmp/research_*.md` or `tmp/game_plan.md`. The whole point is a fresh, unbiased read. It MAY read `CLAUDE.md`.

**Agent — Theme Coherence Critic**:
- Prompt: commander name, oracle text, color identity, stated theme intent (from user), revision number, BASH COMMAND RULES
- Read `CLAUDE.md` §7 (coherence rules) and `tmp/decklist.txt`
- **Fresh read**: Before looking up any cards, write 2-3 sentences describing what strategy and win route you perceive from the card names alone. If you can't describe a coherent strategy and how it wins, that is itself a finding.
- **Validate non-land cards in batches of 20** via Scryfall to read oracle text:
  `python3 .claude/scripts/scryfall_lookup.py named "Card1" "Card2" ...`
- **For each non-land, non-basic card**, apply this test:
  1. **Direct synergy test**: Does this card's oracle text directly interact with the commander's mechanic or the deck's evident theme? If yes → KEEP.
  2. **Enabler test**: Does this card enable the strategy to function (fills graveyard for a reanimator, tutors a key piece, protects the commander)? If yes → KEEP.
  3. **Infrastructure test**: Is it ramp / draw / interaction / protection? If yes → KEEP, but if an on-plan alternative clearly exists (framework §7), suggest it as an upgrade, not a flag.
  4. **Generic goodstuff test**: Would this card slot into any deck of these colors regardless of commander, AND it failed tests 1-3? → FLAG.
- **Theme pillar check**: For each element of the user's stated theme intent (e.g., "pump spells", "counters", "infect"), count the cards that actually deliver it, from oracle text. Fewer than 4 for any named pillar is a Coherence Gap by itself — name the pillar, the count, and 3+ specific cards to add.
- **Win-more / playstyle check**: Imagine the deck's first 6 turns. Flag payoffs that do nothing unless the deck is already ahead, and count payoffs vs the enablers that turn them on. More than ~1 payoff per 2 enablers/engines, or more than 4 win-more cards, is a Coherence Gap.
- **Bracket check** (target given): flag any two-card combo in Brackets 1-3, and say whether the deck plays much faster or slower than the bracket's setup turns. An illegal combo means `REVISION NEEDED` regardless of the flag count.
- **Symmetry check**: Flag any symmetric creature wipe in a deck whose perceived strategy is creature-based, and any artifact/enchantment wipe in a deck built on those permanents.
- **Produce a specific cut list**: For each flagged card, name it and explain in one sentence why it fails. Suggest a more on-theme replacement in the SAME structural role — a specific card name or a Scryfall query.
- **Do NOT flag**: Lands, efficient format-staple ramp (Sol Ring, Arcane Signet, signets/talismans), and cards that are the deck's only answer of their kind (the only counterspell, the only artifact removal).
- **Write findings to `tmp/theme_critique.md`** with sections:
  - `## Perceived Strategy` — what the deck looks like from the outside, and how you think it wins
  - `## Coherence Gaps` — flagged cards with reasons and suggested replacements
  - `## Infrastructure Upgrades` — optional on-plan swaps for generic infrastructure
  - `## Verdict` — end with exactly one of:
    - `VERDICT: PASS` (fewer than 5 meaningful flags, or deck feels cohesive)
    - `VERDICT: REVISION NEEDED — N cards flagged` (5+ meaningful coherence gaps, or a two-card combo the bracket bars)

**Orchestrator loop logic** (run inline by the orchestrator, not as an agent):
1. After Phase 5 completes, read `tmp/theme_critique.md`
2. Find the `VERDICT` line:
   - `VERDICT: PASS` → proceed directly to Phase 7
   - `VERDICT: REVISION NEEDED` AND revision count < 2 → spawn Phase 6, increment revision count, then re-run Phase 5
   - `VERDICT: REVISION NEEDED` AND revision count = 2 → proceed to Phase 7 anyway (terminate loop)
3. Start revision count at 0. Track it in the orchestrator context.

### Phase 6: Revision Builder (only spawned when Phase 5 returns REVISION NEEDED)

Spawn ONE agent (model: "sonnet"):

**Agent — Revision Builder**:
- Prompt: commander name, oracle text, color identity, theme, budget, revision number (1 or 2), BASH COMMAND RULES
- Read `CLAUDE.md`, `tmp/game_plan.md`, `tmp/decklist.txt` (current deck), and `tmp/theme_critique.md` (critic's feedback)
- **Address EVERY card in the Coherence Gaps section**:
  - For cards with a suggested replacement: look it up via Scryfall (`python3 .claude/scripts/scryfall_lookup.py named "Suggested Card"`), verify it exists, is in color identity, and fits the Game Plan, and swap it in
  - For cards with only a search suggestion: run that search and pick the best result
  - Do NOT remove a card without replacing it with something in the same structural role (ramp for ramp, draw for draw, removal for removal — just more on-theme). The Role Breakdown counts must not drop below the Slot Budget.
- Apply Infrastructure Upgrades when they don't cost more than ~1 MV extra
- **Preserve all cards the critic did NOT flag** — this is a targeted revision, not a rebuild
- Re-validate the changed cards via Scryfall, recompute the `## Role Breakdown`, and re-run `compare` to refresh `## Baseline Comparison`. Prefer replacements from the game plan's Consensus core or the research `## Alternatives`, and never add a card listed as a synergy trap or win-more unless the game plan says "include because…".
- Self-validate: exactly 100 cards, no duplicates, all cards within commander's color identity, `bracket_check.py check` clean for the target bracket (refresh `## Bracket`)
- Write revised list back to `tmp/decklist.txt` (overwrite)

### Phase 7: Deck Analyst — Framework Audit (1 agent)

Spawn ONE agent (model: "opus"):

**Agent — Deck Analyst**:
- Prompt: commander name, oracle text, color identity, theme, budget, BASH COMMAND RULES
- Read `CLAUDE.md`, `tmp/game_plan.md`, and `tmp/decklist.txt`
- **Validate every non-land, non-basic card via Scryfall** in batches of 20: exists, Commander-legal, in color identity, and actually does the role it's tagged with (re-tag if wrong)
- **Recount the Role Breakdown yourself from oracle text** — do not trust the builder's table. Check every sub-bucket against the Slot Budget:
  - Ramp: total, count at MV ≤ 2, conditional count, fixing count (3+ colors), rocks vs the deck's own artifact hate
  - Draw: engines vs one-shots, themed vs generic, mass refill for go-wide
  - Targeted removal: instant-speed count, noncreature-capable count
  - Wipes: classify each ONE-SIDED / SELECTIVE / SYMMETRIC; enforce the symmetry rule for the board profile; verify no wipe kills the deck's own engine
  - Stack interaction, graveyard hate, protection (vs commander dependence; mass protection for go-wide)
  - Win routes: primary + backup exist, at least one survives a wipe
  - Engine Requirements: each at its redundancy target
- **Coherence**: count pure color-staples with no link to the plan (cap ~12); flag cards that fail framework §7
- **Baseline audit (framework §0)**: run `python3 .claude/scripts/edhrec_lookup.py compare "Commander Name" <baseline slug> --deck tmp/decklist.txt` yourself. Enforce the tolerances. For each consensus-core card left out, check the reason holds. For each synergy trap or win-more card included, check its "include because…" actually works from this deck's typical board. Cut the ones that don't, replacing them with same-role baseline cards.
- **Mana base audit**: land count vs Slot Budget; color sources vs pip requirements (count pips per color); dual tiers used vs available in budget (flag a missing shock/pain/check/fast/etc. cycle member the budget can afford); tapland count; colorless land count; basic count vs basic-search ramp
- **Curve**: avg MV, count at MV 6+
- **Bracket audit (framework §9)**: run `bracket_check.py check` yourself, read every review item, and search the list for two-card combos (commander included). Fix anything over the target's limits. Judge whether the deck's real speed fits the bracket. With no target, estimate the bracket.
- **Nonbo check** against the Nonbo Watchlist (verify a suspected nonbo isn't actually a combo enabler before cutting)
- **Upgrade Candidates**: Review and re-rank the builder's `## Upgrade Candidates`, and add your own. Rank by: (1) covers a Game Plan vulnerability, (2) strengthens the engine or win routes, (3) land tier upgrades, (4) raw power. Each pair is same-role, validated via Scryfall, priced via `cheapest`.
- Write `tmp/deck_review.md`: problems (card + issue), fixes (specific swaps), corrected Role Breakdown, corrected Baseline Comparison, corrected Bracket section, mana base grade, an overall verdict on whether the deck executes the Game Plan, and `## Upgrade Candidates` (ranked `cut X → add Y — $price — reason`)
- Apply the fixes to `tmp/decklist.txt` (read, swap, rewrite the `## Role Breakdown`, write back). Every fix keeps the deck at 100 and keeps all buckets at or above target.

### Phase 8: Price + Compile (1 agent)

Spawn ONE agent (model: "sonnet"):

**Agent — Pricer + Compiler**:
- Prompt: commander name, theme, budget, bracket, bling flag, owned cards, output filename (slugified commander name + theme; never overwrite an existing deck file for a different build), BASH COMMAND RULES
- Read `tmp/decklist.txt`, `tmp/game_plan.md`, and `tmp/deck_review.md`
- **Price all non-basic-land cards** in batches of 20:
  - Default: `python3 .claude/scripts/scryfall_lookup.py cheapest "Card1" "Card2" ...`
  - Bling: `python3 .claude/scripts/best_printing.py "Card1" "Card2" ...`
- If total exceeds budget:
  - Cut cost from generic staples and the most expensive lands first (drop a land tier before cutting Plan cards); never cut Engine/Payoff/Finisher cards for budget
  - Replacements must keep the same role tag so the Role Breakdown doesn't change. First choice: the card the budget baseline (game plan `## Baseline`) uses in that role. Otherwise search with `--limit 5 --max-price N`
  - Re-price only the changed cards
- **If total is under 85% of budget — spend the headroom**: Read `## Upgrade Candidates` in `tmp/deck_review.md`. Apply pairs in ranked order while each one keeps the total ≤ budget (skip a pair that would exceed it or break the target bracket, and try the next). Verify each added card with `named` before applying. Do not invent upgrades beyond that list. List applied pairs in a `## Budget Upgrades` section of the output; list skipped ones under "Further upgrades" with their prices.
- Owned cards (from the `owned:` list) are priced at 0 USD, excluded from the shopping list, and noted as "already owned".
- **Compile the final markdown file** to `decks/` (`mkdir -p decks` first):
  1. **Commander & Strategy**: 2-3 sentence summary
  2. **Theme** section (YAML-style metadata in a code block tagged `theme`). Machine-readable by `/update-deck`. Format:
     ````
     ```theme
     commander: Full Commander Name
     archetype: one-word archetype (e.g., flicker, lock, tribal, aristocrats, voltron)
     edhrec_theme: EDHRec theme slug the baseline used (e.g., rats, planeswalkers), or overall
     bracket: target bracket 1-5, or none
     bracket_estimate: 1-5, where the finished deck lands
     strategy: 1-2 sentence description of the core game plan
     board_profile: creature-go-wide | creature-tall | noncreature | graveyard | group-hug/politics
     commander_dependence: high | medium | low
     win_routes:
       - primary: how the deck wins
       - backup: second route (wipe-resilient)
     vulnerabilities:
       - what beats this deck
     key_mechanics:
       - mechanic 1 (e.g., "ETB doubling", "no-draw lock", "rat tribal")
       - mechanic 2
     slot_budget: {lands: N, ramp: N, draw: N, interaction: N, protection: N}
     protected_cards:
       - Card Name — why this card is essential to the theme (one line each)
     ```
     ````
     `protected_cards` = 10-15 cards chosen specifically for this deck's theme — not generic staples, but cards that would look off-theme to a pipeline that doesn't understand the strategy. They should NOT be cut during updates unless the user changes the theme.
  3. **Role Breakdown**: the final framework §8 table (counts vs targets, justification for any out-of-range line)
  4. **Baseline Comparison**: the framework §8 baseline table. After any budget swap, re-run `compare` on the final list.
  5. **Bracket**: the framework §8 bracket section. After any budget swap, re-run `bracket_check.py check` on the final list.
  6. **Moxfield Import**: complete 100-card decklist in a code block
     - Format: `1 Card Name #Tag [#Tag2]` (no set codes unless bling)
     - If bling: `1 Card Name (SET) collector_number #Tag`
  7. **TCGPlayer Shopping List**: all non-basic cards
     - Format: `1 Card Name [SET] collector_number`
     - If set code unlikely to resolve on TCGPlayer, omit it and add to a Printing guide table below
- **Verify total = exactly 100 cards** before writing the file
- **Consistency pass** (after any budget swap): regenerate EVERY section from the final list — the Moxfield import, Role Breakdown, shopping list, basic land counts, protected_cards, strategy text, and price total must all agree. Every shopping-list card is in the import and vice versa; every card named in the strategy/theme is in the list. Every import line has at least one `#Tag`. Remove any working notes or scratch text — the file is a deliverable.
- Include total deck cost at the top

### Phase 9: Summary (orchestrator)

Read the output file. Present to the user:
- Commander, Game Plan (win routes + board profile), 2-3 sentences
- Total deck cost vs budget (owned cards noted), budget upgrades applied, and remaining headroom with the next-best "further upgrades"
- Card count verification (must be 100)
- Role Breakdown highlights (ramp / draw engines / interaction by bucket / protection) and any justified out-of-range counts
- Baseline: which EDHRec theme and sample size, overlap %, and the main deliberate deviations from it
- Bracket: target vs estimate, the Game Changers included, and anything to mention in the pregame conversation (combos, fast wins, a Game Changer commander). With no target, say which bracket it lands in and why.
- Notable includes and synergies
- Path to the output file

## Budget Allocation Guide

Distribute the budget roughly as:
- Mana base (lands + ramp): 30-40% of budget
- Core strategy (Plan) cards: 30-40% of budget
- Interaction/removal/protection: 10-20% of budget
- Card draw/advantage: 10-15% of budget

If total exceeds budget, replace the most expensive non-essential cards with budget alternatives in the same role. Never cut essential Plan pieces for budget — cut generic staples and drop land tiers first.

## Error Recovery

- If a card fails validation, find a replacement via Scryfall search with similar criteria and the same role
- If EDHRec returns no data (new commander), the Strategist relies on the oracle text and Scryfall searches by color/type/keyword. With no baseline, write "none" in `## Baseline`, pick the theme from the commander's actual ability (not merely its colors), and skip the `compare` steps.
- If `average` returns "Theme not found", pick the closest slug from `available_themes` and retry. Never invent a slug.
- If budget is impossible (commander requires expensive pieces), warn the user and suggest a realistic minimum
- If rate-limited by Scryfall, wait and retry — do not skip validation
