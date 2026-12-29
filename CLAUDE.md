# Thoughtseize — MTG Commander/EDH Deck Builder

## Purpose

This project uses `/build-deck` and `/update-deck` pipelines to build and optimize Commander (EDH) decks. For ad-hoc card lookups and manual advice outside the pipelines, use the Scryfall and EDHRec APIs via the helper scripts in `.claude/scripts/`.

The **Deck Construction Framework** below is the single source of truth for what a finished deck must look like. Both pipelines, every agent in `.claude/agents/`, and any ad-hoc advice MUST apply it. When a pipeline step says "per the framework", it means this section.

## Scryfall API Usage Guidelines

- **Use the helper scripts** in `.claude/scripts/` for every Scryfall, EDHRec and Commander Spellbook request. They share `api_client.py`, which handles rate limits, caching and the headers Scryfall requires. Don't call these APIs with your own curl loops, which bypass all of that.
- **Rate limits**: Scryfall allows 2 requests/second for search, named and collection lookups and may ban IPs that keep exceeding it. The scripts stay under that, and use about 5/second for EDHRec and 2/second for Commander Spellbook (neither publishes a number). The limit is shared by all running scripts, so parallel agents are safe but wait for each other.
- **Cache**: responses are kept for 24 hours in `~/.cache/mtg-deck-scripts`, so repeat lookups cost no request. Delete that folder to force fresh prices or data.
- **Batch lookups**: pass many names to one `named` or `cheapest` call. The script asks for 75 cards per request, so one call with 60 names is far cheaper than 60 calls.
- **Search endpoint**: `/cards/search` is better for discovery queries (finding cards by criteria). `/cards/named` is better for validating specific known cards.
- **Oracle tags for role searches**: Scryfall's `otag:` (oracle tag) filters find cards by *function* across the whole alphabet far better than `o:` text matching. Useful tags: `otag:ramp`, `otag:mana-rock`, `otag:card-advantage`, `otag:draw`, `otag:removal`, `otag:creature-removal`, `otag:artifact-removal`, `otag:enchantment-removal`, `otag:board-wipe`, `otag:sweeper-one-sided`, `otag:counterspell`, `otag:graveyard-hate`, `otag:gives-hexproof`, `otag:gives-indestructible`. Combine with `id<=XY f:commander` and add `order:edhrec` to get the most-played results first instead of alphabetical. **Don't use bare `otag:tutor`** — it's dominated by fetch lands and land-search ramp. Use `otag:tutor -t:land -o:"land card" -o:"basic land"` (catches unrestricted and typed tutors like Mystical Tutor, Fabricate, Spellseeker; still verify each result's oracle text).
- **Price filtering**: `--max-price N` in the helper script filters server-side with Scryfall's `usd<=N` (a card passes if any printing is ≤ N; cards with no USD price at all are excluded). `cheapest` returns the lowest-priced playable printing (nonfoil first; no gold-bordered or oversized cards) and reports `price_unknown` rather than $0 when no printing has a USD price.
- **Error handling**: Always check for `c.get('object') == 'error'` before accessing card fields. Rate limit errors return status 429.

## Deck Construction Framework

A deck is a **plan**, not a pile of good cards. Build it in this order and never skip steps 0 and 1.

### 0. Baseline: the EDHRec average deck for the theme

EDHRec's per-card **synergy** score only measures how *specific* a card is to this commander, not whether it makes the deck play well. A list built from the top of the synergy rankings turns into a pile of narrow payoffs, win-more cards and nonbos. The **average deck** is a better guide. It aggregates hundreds of real lists for the same commander and theme, so it shows how many of each card type, how much synergy and how much infrastructure players actually settle on.

- **Fetch it**: `python3 .claude/scripts/edhrec_lookup.py average "Commander" [theme] --oracle`.
  - **User gave a theme**: map it to the closest EDHRec theme slug (`themes "Commander"` lists them; e.g. "superfriends" → `planeswalkers`, "rat tribal" → `rats`). If no slug is close (e.g. "pump spells"), use the theme that best contains it, or `--overall`, and say which in the Game Plan. User-named pillars still get their §1 counts regardless.
  - **No theme given**: the script defaults to the commander's **most popular theme**. That theme becomes the deck's theme, and the Game Plan says so.
  - **Budget ≤ $150**: also fetch with `--budget`. The budget average deck shows which expensive staples players replace and with what, and it usually runs more basics.
  - **Small sample** (`sample_decks` < 50) or no data (new commander): treat the baseline as weak evidence and lean on the framework alone; say so.
- **The baseline sets proportions, never the plan.** Board profile, win routes, engine and pillars come from the commander's oracle text and the user's theme (§1). An average deck blends many lists, so its shape may not be the user's. When the user's theme describes a different shape than the baseline (e.g., one pumped threat vs the baseline's go-wide tokens), follow the user. Treat the baseline's numbers for the affected buckets (protection type, refill, wipes, payoff mix) as reference only, and say so in the Game Plan.
- **What the baseline sets** (record it in the Game Plan's `## Baseline` section):
  1. **Card-type mix**: build within ±3 of the baseline's creature / instant / sorcery / artifact / enchantment / planeswalker counts and ±1 of its land count. A bigger deviation needs a one-line reason tied to this Game Plan (e.g., "+5 instants: user asked for pump spells").
  2. **Curve**: avg non-land MV within ±0.3 of the baseline's `avg_mv_nonland`.
  3. **Synergy density**: the baseline's `synergy_tiers_nonland` (high ≥ 0.25 / medium ≥ 0.10 / staple) is the target mix of theme cards vs infrastructure. Stay within about ±5 of its high+medium count. Far more high-synergy cards means payoffs with no infrastructure to support them. Far fewer means goodstuff.
  4. **Role mix**: classify the baseline's non-land cards into framework roles (ramp, draw engine / one-shot, removal, wipes, counters, protection, tutors, engine, payoff, enabler, finisher) from their oracle text. The **payoff-to-enabler ratio** and the infrastructure counts are how real lists for this theme are put together. Where they disagree with §2, the framework's floors win (e.g., interaction never below 8); within the allowed ranges, lean toward the baseline.
  5. **Consensus core**: baseline cards with inclusion ≥ 50% that pass §7 are presumptive includes. Leaving one out needs a reason: budget, a nonbo with this plan, or a strictly better on-plan option.
  6. **Synergy traps**: `high_synergy_not_in_average` lists high-synergy cards that most players for this theme leave out. Treat them as **presumed win-more, too narrow or nonbo** until shown otherwise. Each one included needs a specific reason it does something in THIS deck beyond being "high synergy" (e.g., the deck enables its condition from an empty board).
  7. **Win-more test**: a card is win-more if it does nothing unless the deck is already ahead: a payoff whose condition needs an established board, an anthem in a deck with few bodies, an extra-combat card with no wide board yet. Cap win-more cards at the baseline's count of them (usually 2-4). Enablers and engines that make the board come first.
- **Don't copy it**: an average deck is a blend of many lists and inherits their padding. Expect roughly **40-70% of non-land cards to overlap** with the baseline. Below 30% means the build has drifted from how the theme actually plays, and the Role Breakdown must explain why. Above 80% means the deck adds nothing of its own (user pillars, a backup route, the framework's fixes).
- **Check a finished list** with `python3 .claude/scripts/edhrec_lookup.py compare "Commander" theme --deck path`. It reports type counts vs baseline, avg MV, synergy tiers, overlap %, consensus-core cards left out, and synergy traps included.

### 1. Write the Game Plan first

Before selecting any card, write a short Game Plan (stored in the deck file's `theme` block, see the pipelines):

- **Read the commander's FULL oracle text** and list every clause. Each clause is either used by the plan or explicitly declined with a reason (e.g., "party clause ignored — deck has no creatures"). Commanders with half their text ignored are a recurring failure.
- **User-named theme pillars**: Every element the user explicitly names in the theme ("pump spells", "+1/+1 counters", "Tainted Strike-style infect") becomes its own Engine Requirement with a real count — normally 5-8 cards, never fewer than 4 — unless the Game Plan states why it can't be met. These are what the user asked for; they outrank generic infrastructure for slots.
- **Win route(s)**: Exactly how the deck wins — the specific board state or card(s) that end the game. Name a primary route and at least one backup route that does not rely on the same permanent type (e.g., combat + drain, or combo + combat). At least one route must survive a board wipe.
- **Engine**: What the deck does every turn to generate advantage (the commander's ability, a sac loop, an ETB doubler, etc.).
- **Turn targets**: What the deck wants to be doing on turns 2-3, 4-6, and 7+.
- **Board profile** — pick one; it drives removal choices (§4). Pick by **where the win comes from**, not by creature count. A deck that makes many small bodies only to feed one big threat (counters, auras or equipment on a single carrier, a sacrifice-one-big-creature outlet) is `creature-tall`. `creature-go-wide` means the board as a whole is the threat.
  - `creature-go-wide` (tokens, tribal, aristocrats, 25+ creatures)
  - `creature-tall` (voltron, a few big threats, commander damage)
  - `noncreature` (spellslinger, artifacts/enchantments-matter, superfriends, control, stax)
  - `graveyard` (reanimator, self-mill, death triggers — your dead creatures are a resource)
  - `group-hug/politics` (wins via symmetrical effects plus a closing engine)
- **Commander dependence**: `high` (deck doesn't function without it), `medium`, `low`. Drives protection count (§6).
- **Vulnerabilities**: The 2-3 things that beat this deck (e.g., graveyard hate, artifact wipes, commander removal, fliers). Interaction and protection choices should cover these.

### 2. Slot budget (baseline, then adjust)

Every non-land card gets ONE primary role. Cards that fill two roles are the goal, but count them once (in their primary role) for the totals below and note the secondary role in its tags.

| Role | Baseline | Adjust when… |
|------|----------|--------------|
| Lands | 36 | −1 per 3 cheap ramp pieces beyond 10; −1 if avg MV ≤ 2.6; +1 if avg MV ≥ 3.6 or landfall. Floor 33, ceiling 38. MDFCs count as ½. |
| Ramp | 10 | See §3. Range 8-14. |
| Card advantage | 10 | See §5. Range 7-13. |
| Interaction (all forms) | 10-12 | See §4. Never below 8 in any deck. |
| Protection | 2-5 | See §6. |
| Plan cards (engine / enablers / payoffs) | 20-28 | These are the cards that make THIS deck different from every other deck in its colors. |
| Win conditions | 3-5 | Often overlap with Plan cards; must cover primary + backup route. |
| Tutors | 0-3 | Only to find the engine or win cons. 0-1 if the commander already tutors. No tutors that hand opponents a tutor too (Wishclaw Talisman, Scheming Symmetry) outside group-hug decks. |
| Recursion | 0-4 | Only to rebuy the engine, commander, or win cons. |

**Total mana sources** (lands + ramp, MDFCs as ½): ~44-47 for a typical deck; ~40-43 when avg MV ≤ 2.6; 48+ only for decks casting 7+ drops or with mana sinks as the win route.

**Win-condition discipline**: Win cards must share the deck's engine or be findable by its tutors. Don't scatter 5-7 unrelated alt-win one-offs; 2-4 win cards on the primary route plus 1-2 on the backup is the norm. A **combo** win route must list every piece; if any piece is missing from the list, the route doesn't exist. Count how many tutors/draw steps it takes to assemble.

**Tagging rules** (counts are only honest if tags are): tag by what the oracle text does in THIS deck, not by intent or the research section it came from.
- Counterspells are `#Counter`, never `#Removal`. Hand disruption, stax, taxes, and mass bounce-your-own tricks are not removal. Cyclonic Rift is `#Wipe`/`#Removal`, not `#Counter`.
- Card selection (Brainstorm, Sensei's Divining Top, Scroll Rack, Ponder) is not `#Tutor` and not a draw *engine*; cantrips count as one-shot draw at most.
- Pump/haste spells (Berserk) are not `#Protection`. Static anthems (Banners, lords) are not pump *spells* — count them separately from instant/sorcery pump. Combo pieces are `#Combo`, not `#Finisher`, unless they win on their own. Cost reducers for one card type only (Sapphire Medallion) count as ramp only if that type is ≥ 25 cards.
- Land Tax-style effects that put lands in hand are not ramp. Rituals are one-shot ramp and count as ½.
- A card counts toward a bucket only if this deck meets its condition (see §7 Condition check).


### 3. Ramp calibration

- **Quantity** tracks curve and the plan's power spike: avg MV ≤ 2.6 → 8-9; 2.7-3.3 → 10-11; ≥ 3.4 or the commander costs 6+ or the plan casts 7+ drops → 12-14.
- **Speed**: At least 6 ramp pieces at MV ≤ 2 so turn-2/3 acceleration is reliable.
- **Unconditional**: Ramp must work on an empty board. "If an opponent controls more lands" or "if you control an X" ramp is allowed only when the deck reliably meets the condition; max 2 conditional pieces.
- **Type fit**: Green prefers land ramp (wipe-resilient, landfall). Artifact-synergy decks prefer rocks. Decks that run artifact wipes or symmetrical stax (e.g., Collector Ouphe, Vandalblast) must not lean on rocks. Mana dorks are fine in `creature-*` profiles but die to the deck's own symmetric creature wipes — account for that.
- **Fixing**: In 3+ colors, at least half the ramp should fix colors (signets, talismans, land fetch, Arcane Signet). In mono-color, fixing rocks (Arcane Signet, Fellwar Stone, Thought Vessel without a hand-size reason) are just generic 2-mana rocks; prefer ramp with upside for the plan.
- **Ramp should serve the plan when possible**: e.g., Treasure makers in an artifacts/sacrifice deck, Smothering Tithe in a group-hug deck, cost reducers for the deck's dominant card type.

### 4. Interaction package

Count interaction in sub-buckets; totals alone hide problems (e.g., "10 removal" that is 4 sorcery wipes and 0 answers to an artifact).

| Bucket | Target | Notes |
|--------|--------|-------|
| Targeted removal | 5-8 | ≥ 3 at instant speed; ≥ 3 that hit **noncreature** permanents (artifact / enchantment / any nonland permanent). Prefer MV ≤ 3. |
| Board wipes | 0-4, chosen by board profile (below) | |
| Stack interaction | Blue: 3-6 counterspells; non-blue: 0-2 (e.g., Red Elemental Blast effects, Silence effects, Deflecting Swat) | |
| Graveyard hate | 1-2 (a land like Bojuka Bog counts) | 2-3 if the meta is reanimator-heavy; 0 if the deck itself is graveyard-based and runs symmetric hate only when it's one-shot and timeable. |

**Board-wipe symmetry rule** — evaluate every wipe against THIS deck's board profile:

- `creature-go-wide` / `creature-tall`: **No symmetric creature wipes by default.** Use one-sided or selective wipes (Cyclonic Rift, Kindred Dominance, Crux of Fate, In Garruk's Wake, Ruinous Ultimatum, Settle the Wreckage, Evacuation-style bounce when the deck has ETB value, −X/−X effects tuned below your creatures' toughness, "creatures with power ≥ N" wipes when your board is small-bodied). A symmetric wipe is allowed (max 1) only with a stated reason it nets out ahead — e.g., you hold up Teferi's Protection, your commander or key creatures are indestructible, or the deck reanimates en masse.
- `noncreature`: Symmetric creature wipes are **good** — run 2-4. Check they don't hit your own engines (e.g., Austere Command artifact/enchantment modes, Vandalblast in an artifact deck, Merciless Eviction modes).
- `graveyard`: Symmetric creature wipes are acceptable to good (they fuel the yard / trigger deaths) — 1-3, ideally paired with mass recursion.
- `group-hug/politics`: 1-3; symmetric wipes are fine as table resets, but prefer ones you can time after deploying protection or that leave your non-creature engine intact.
- For **any** profile: artifact/enchantment mass removal (Vandalblast, Austere Command, Farewell, Bane of Progress) must be checked against your own permanents before inclusion.

**Flexibility over efficiency**: A 3-MV instant that answers "any nonland permanent" usually beats a 1-MV "destroy target creature" in Commander, because the real threats are often artifacts, enchantments, and planeswalkers.

**Theme-aligned interaction**: Prefer removal that also advances the plan — sac-outlet removal in aristocrats, flicker-based removal (Oblivion Ring effects) in blink decks, fight/bite in big-creature green, counters that draw in spellslinger, edicts in decks that make tokens.

### 5. Card advantage calibration

- **Engines vs one-shots**: At least 4 of the draw slots should be repeatable engines (permanents or the commander). One-shot draw is a refill tool, not a plan.
- **Commander draws**: If the commander itself draws/generates card advantage every turn, reduce draw by 2-3 and spend the slots on protection.
- **Draw that rides the theme**: Strongly prefer draw that triggers off what the deck already does — Skullclamp/Grim Haruspex in aristocrats, Guardian Project/tribal draw in creature decks, Rhystic Study-style taxes in politics, Mystic Remora/Archmage Emeritus in spellslinger, ETB-draw creatures in blink. A generic Divination-style card is the last resort.
- **Refill for go-wide**: `creature-go-wide` decks dump their hand by turn 5-6 — include 2+ mass refill effects (Shamanic Revelation, Return of the Wildspeaker, Toski, Kindred Discovery) beyond incremental draw.
- **No-draw / draw-punishing commanders** (e.g., Maralen, Narset effects): Replace draw with tutors, impulse/exile "play" effects, and recursion, and say so in the Game Plan.

### 6. Protection

- Commander dependence `high`: 4-6 protection pieces (Lightning Greaves, Swiftfoot Boots, Heroic Intervention, Teferi's Protection, Flawless Maneuver, Deflecting Swat, counterspells count here if blue, Tamiyo's Safekeeping, Mithril Coat). Commander must not be killable at sorcery speed on curve with zero answer.
- `medium`: 2-4. `low`: 1-2 (team protection like Heroic Intervention or Teferi's Protection that saves the board from a wipe).
- For `creature-go-wide`: at least 1 mass protection (Heroic Intervention, Flawless Maneuver, Boros Charm, Unbreakable Formation, Teferi's Protection) — this is how the deck survives opponents' symmetric wipes.

### 7. Coherence — anti-goodstuff rules

- **Every non-land card passes one of**: (a) directly references or is amplified by the commander's ability / deck theme, (b) is infrastructure (ramp/draw/interaction/protection/lands) counted in a budgeted slot above, or (c) is a win condition on the stated route. Cards that pass none are cut.
- **Infrastructure should be on-plan where an on-plan option exists at reasonable cost.** Swap a generic option for a themed one when the themed one is at most ~1 MV more expensive or modestly weaker (e.g., Skullclamp over Night's Whisper in aristocrats; Eldrazi Displacer over Swords in blink).
- **Generic staples cap**: Format staples that are "good in any deck of these colors" (Sol Ring, Arcane Signet, Swords, Cultivate, Rhystic Study, etc.) are fine as infrastructure, but at most ~12 non-land cards may be pure color-staples with no link to the plan. Everything else should be explainable by the Game Plan.
- **Redundancy**: The engine must not depend on one card. Have 3+ cards (or tutors) that provide the core engine effect, and 2+ of each key payoff type.
- **Curve discipline**: Average MV of non-land cards 2.6-3.3 for most decks (up to 3.6 for ramp-into-fatties decks with 12+ ramp). Max ~8 cards at MV 6+ unless the deck cheats them into play.
- **Condition check**: Every card with a condition must have that condition reliably met by THIS deck — creature type ("Wizards and Shamans"), color of source ("red sources you control"), mana-value caps tied to the commander, "if you control an X", basic land type counts (Mystic Sanctuary needs 3+ other Islands, Cabal Coffers needs Swamps), card type restrictions (Isochron Scepter only imprints instants), target requirements (Decimate needs four different targets), and blink targets that actually have ETBs (and don't sacrifice themselves). If not, cut the card or build the deck to meet it.
- **Archetype fit**: Infrastructure must suit the archetype's posture. A group-hug deck shouldn't run a hard-control counter suite; a control deck shouldn't run wheels and symmetric refills (Hive Mind, Windfall) that rebuild opponents unless the deck is built to exploit them; a graveyard deck can't run cards that exile its own graveyard (Delve cards, Murktide) without a reason.
- **Strategy claims must be backed by cards**: Every engine, combo, or win route named in the strategy text must map to specific cards in the list. No claims about cards that aren't there.
- **Popular-staple padding**: High-EDHRec "bombs" (Craterhoof, Hornet Queen, Cyclonic Rift, Pact of Negation, Urza's Saga, Reliquary Tower…) go in only when they serve this deck's Game Plan and slot budget, not because they're popular for the colors.
- **Nonbo check**: Check card-vs-commander AND card-vs-deck conflicts — symmetric stax or taxes that hit your own plan (Torpor Orb in an ETB deck, Trinisphere/Sphere of Resistance in a cheap-spells deck, Static Orb in an untap deck), cost/−X effects that kill your own tokens (Heartless Summoning with 1/1 makers), "symmetric" cards misread as one-sided (Knowledge Pool, Eye of the Storm). No card may conflict with the commander, the engine, or another included card (e.g., graveyard exile in a reanimator deck, symmetric creature wipes in tribal, artifact hate in a rock-heavy deck, Rest in Peace with death triggers). Before cutting a suspected nonbo, verify it isn't actually a combo enabler.

### 8. Required deck self-report

Every built or updated deck file must include a **Role Breakdown** table with counts for: Lands (basics / duals / utility), Ramp (≤2 MV / total), Draw (engines / one-shot), Targeted removal (instant / noncreature-capable / total), Board wipes (one-sided / symmetric — with the reason each symmetric one is OK), Stack interaction, Graveyard hate, Protection, Tutors, Win cons (primary / backup), and average MV. Any count outside the framework's range must have a one-line justification.

It must also include a **Baseline Comparison** table from `edhrec_lookup.py compare` (§0): the EDHRec theme and sample size used, card-type counts vs baseline, avg MV vs baseline, synergy tiers vs baseline, non-land overlap %, consensus-core cards left out (with reasons), and synergy traps included (with reasons). Any line outside the §0 tolerances needs a one-line justification.

It must also include a **Bracket** section (§9): target bracket (or "none given") and estimated bracket, Game Changers by name with the count vs the limit, permanent fast mana count, extra-turn cards, mass land denial, two-card combos found, and expected setup turns. Any mismatch with the target must be stated plainly.

### 9. Commander Brackets

Source: [Wizards' Commander page](https://magic.wizards.com/en/formats/commander) and the [December 14, 2026 update](https://magic.wizards.com/en/news/announcements/commander-brackets-beta-update-december-14-2026). These replaced the older bracket names and limits (Core / Upgraded / Optimized / cEDH, late-game two-card combos in Bracket 3), so don't apply those from memory. Wizards revises brackets several times a year.

The user picks a target with `bracket:<1-5>` (number or name).

| Bracket | Experience | Setup before a player loses | Game Changers | Permanent Fast Mana | Two-card combos | Extra turns | Mass land denial |
|---|---|---|---|---|---|---|---|
| 1 Exhibition | Theme, flavor and novelty over power | ~9 turns | 0 | 0 | No | No intent to take multiple | No |
| 2 Battlecruiser | Low early pressure, incremental wins | ~8 turns | 0 | 0 | No | No intent to take multiple | No |
| 3 Clash | More disruption, consistency and power | ~7 turns | 0-3 | 0 | No | No intent to take multiple | No |
| 4 High-Power | Explosive, well tuned | ~5 turns | 0-6 | 0-3 (within the 6) | Yes | Yes | No |
| 5 Unlimited | Strongest possible deck; includes cEDH but isn't only cEDH | Not stated | No limit | No limit | Yes | Yes | Yes |

**Reading the limits**
- **Game Changers** are maximums, not quotas. Scryfall has the live list: `is:game-changer` (exclude with `-is:game-changer`). Sol Ring is not a Game Changer or Permanent Fast Mana. Wizards doesn't say how a Game Changer commander counts; count it toward the limit and tell the user.
- **Two-card combos**: two cards (the commander can be one) that together win, go infinite or lock the table. Barred in 1-3 at any stage of the game. The rule covers what the deck is built to do, so combos with an opponent's cards don't count. Check every pair that shares an untap, copy, blink, recursion or "whenever" loop, including pairs that got in by accident, and cut one half.
- **Extra turns** (1-3): at most one extra-turn card, and no way to loop or reuse it.
- **Mass land denial**: Wizards' update doesn't define it. Treat it as effects that destroy, exile, bounce, keep tapped, or shut off the mana of many lands (Armageddon, Winter Orb, Blood Moon). Single-target land removal is fine.
- **Tutors**: no separate rule. The strongest are Game Changers and count there.

**Game Changers** (59, as of 2026-12-14; Scryfall wins if they differ. When the list changes, update this and `CATEGORIES` in `bracket_check.py`):
- *Permanent Fast Mana*: Ancient Tomb, Chrome Mox, Gaea's Cradle, Gemstone Caverns, Grim Monolith, Lion's Eye Diamond, Mana Vault, Mishra's Workshop, Mox Amber, Mox Diamond, Mox Opal, Serra's Sanctum
- *Tutors*: Crop Rotation, Demonic Consultation, Demonic Tutor, Enlightened Tutor, Entomb, Gamble, Gifts Ungiven, Imperial Seal, Intuition, Mystical Tutor, Natural Order, Survival of the Fittest, Tainted Pact, Vampiric Tutor, Worldly Tutor
- *Disruption*: Aura Shards, Braids Cabal Minion, Cyclonic Rift, Drannith Magistrate, Farewell, Fierce Guardianship, Force of Will, Glacial Chasm, Grand Arbiter Augustin IV, Humility, Narset Parter of Veils, Notion Thief, Opposition Agent, Orcish Bowmasters, Teferi's Protection, Tergrid God of Fright, The Tabernacle at Pendrell Vale
- *Resource Advantage*: Bolas's Citadel, Field of the Dead, Griselbrand, Jeska's Will, Mana Drain, Necropotence, Rhystic Study, Seedborn Muse, Smothering Tithe, Sylvan Primordial, The One Ring
- *Combo Pieces*: Ad Nauseam, Displacer Kitten, Thassa's Oracle, Underworld Breach

**Applying a target bracket**
- **It outranks the baseline and card suggestions.** Being consensus core, a premium card, an upgrade candidate or an example elsewhere in this file (several are Game Changers) doesn't exempt a card. "Over the bracket limit" is a valid reason to leave out a consensus-core card. If a user pillar conflicts with the bracket (e.g., a two-card combo theme in Bracket 2), keep to the bracket, get as close to the theme as it allows, and tell the user.
- **Spend limited Game Changer slots on the plan first**: engine and win routes, then listed vulnerabilities, then generic power.
- **Match the experience, not just the limits.** A deck with 0 Game Changers that wins on turn 5 is not Bracket 2. Compare the Game Plan's turn targets with the setup column.
- **Project calibration** (ours, not Wizards'; it overrides §2 and §7 where they differ): Brackets 1-3 use the framework as written, and Bracket 1 may trade power for flavor. Bracket 4 may run up to 5 tutors. Bracket 5 has no tutor cap, may run avg MV below 2.6, and may drop to 28 lands with enough cheap ramp. For 4-5, justify deviations from the baseline by the bracket, since average decks blend all power levels.
- **No target given**: apply no bracket limits, and report the bracket the finished deck lands in.
- Brackets are a pregame conversation tool, not a guarantee. Report the result as an estimate.

**Check a list** with `python3 .claude/scripts/bracket_check.py check --deck path [--target N]`. It counts Game Changers and fast mana, finds two-card combos, and flags extra-turn and mass-land-denial cards to review by oracle text. `two_card_combos` need no other piece and violate Brackets 1-3. `review_two_cards_plus_piece` also need an unnamed piece, listed under `needs` (e.g., "Persist Creature"): that is really a three-card combo, so it isn't a violation by itself, but report it if the deck has the piece, and treat it as a two-card combo when nearly any card in the deck can be the piece. If `combo_check_incomplete` appears, re-run it. Combo data comes from EDHRec and Commander Spellbook, so still look for combos with new or obscure cards, and judge speed yourself. `bracket_check.py list` prints the live Game Changers by category.

## Mana Base Guidelines

A well-tuned Commander mana base minimizes basic lands unless the deck is budget-constrained or has a basics-matter theme. Evaluate the mana base separately from the rest of the deck.

- **Land count**: See the Slot budget above (33-38; baseline 36). MDFCs count as half a land.
- **Color sources**: Match pip distribution, not card count. Rough targets for 99 cards: a color with many double/triple pips (e.g., {B}{B}) or the commander's color requirement → 20+ sources; a main color → 16-20; a light splash → 10-12. Count ramp that fixes (signets, talismans, land fetch) toward sources.
- **Untapped sources**: Prioritize lands that enter untapped. Max ~4 lands that always enter tapped (excluding triomes/surveil lands in 3+ color decks that use fetches), and each must justify its tempo loss.
- **Dual land tiers** (best first; take everything in a tier the budget allows before dropping a tier; the pricer handles budget trade-offs):
  - **Tier 1 — untapped with essentially no drawback**: Original duals (no-limit budgets), **shock lands** (e.g., Watery Grave, Steam Vents — untapped for 2 life, have basic land types so they're fetchable and turn on check lands), fetch lands (only if there are enough fetchable typed targets: shocks, triomes, surveil lands, basics), Command Tower (2+ colors), City of Brass / Mana Confluence, **battlebond lands** (e.g., Morphic Pool — untapped in multiplayer), **pain lands**, **horizon lands** (e.g., Silent Clearing — pain + cycle), **pathways** (always untapped, choose a color), **filter lands** (e.g., Sunken Ruins).
  - **Tier 2 — usually untapped**: Check lands, fast lands (great on turns 1-3, fine later in Commander as the deck runs few lands early), slow lands, reveal/shadow lands, tainted lands (when the deck runs enough basics of the key type), canopy lands, battle/tango lands (when running 2+ basics), Exotic Orchard (depends on opponents' colors).
  - **Tier 3 — tapped but high value**: **Triomes** (3-color: fetchable, cycling — the best tapland in 3+ color decks), **surveil lands** (fetchable typed duals), bounce lands / Karoos (card advantage; also synergy for landfall or ETB-land decks), creature lands and utility duals that matter to the plan.
  - **Avoid**: Guildgates, gain-1-life taplands, scry-1 temples, and other strictly-worse taplands — unless the deck is under ~$50 total or a specific synergy demands them.
- **3+ color decks**: Run the relevant triome(s), the relevant shocks, and Tier 1-2 duals for every color pair before adding generic five-color lands. Avoid Exotic Orchard as a fixer when the deck's colors rarely overlap opponents.
- **Fetch lands** need fetchable targets: count the shocks, triomes, surveil lands, and basics of each type in the deck. A fetch that can only find one land type is just a mono-color land that costs life.
- **MDFCs** count as ½ land in the land count, never as a full land.
- **Synergy exceptions** to "avoid" (gainlands for lifegain, bounce lands for landfall) need real payoffs in the deck — a tag alone doesn't justify a tapland.
- **Utility lands**: 2-4 (mono-color: up to 6-8) that advance the game plan — each justified by this deck, never auto-included. Reliquary Tower only if the deck routinely holds 8+ cards; Mystic Sanctuary / Cabal Coffers / Urborg-style lands only if their land-type condition is reliably met (Reliquary Tower, tribal lands, Bojuka Bog, Rogue's Passage for voltron, Phyrexian Tower for aristocrats, Cabal Coffers + Urborg for heavy black, War Room, Castle cycle in mono/heavy-color). Utility lands that produce colorless count against color requirements — keep colorless lands ≤ 4 in 2-color and ≤ 2 in 3+ color decks.
- **Mono-color decks**: Colored sources are the constraint. With many double-pip costs ({1}{B}{B} creatures, {U}{U} counters), keep 26+ lands that make the deck's color; colorless utility lands come out of that margin. If the deck has {C} costs (Eldrazi), count colorless sources separately (target 10+).
- **Basic land counts**: Mono-color 22-30 (minus utility). 2-color with a proper mana base: 8-15 basics; more than 18 in a non-budget 2-color deck is a red flag. 3-color: 5-10. 4-5 color: 2-6. More basics are fine when the deck has a basics-matter or basic-fetch ramp theme (Cultivate, Kodama's Reach, Myriad Landscape all need basics — count how many basic searchers the deck has and keep enough of each type).

## Rules & Constraints

- All 100 cards must be Commander-legal (check format legality via Scryfall)
- Respect color identity of the commander
- No banned cards (check the official Commander banlist)
- If the user gave a target bracket, the deck must meet its limits (framework §9)
- Only one copy of each card (except basic lands and cards that say "A deck can have any number of cards named…")
- Validate that recommended cards actually exist and do what you claim (use Scryfall oracle text)
- **Check for Secret Lair / reskin duplicates**: Cards like "Rodents of Unusual Size" are cosmetic reskins of existing cards (in this case, Pack Rat). Before recommending an addition, verify the card isn't already in the deck under a different name by checking the Scryfall API using the set code and collector number (e.g., `https://api.scryfall.com/cards/{set}/{collector_number}`) for any unfamiliar card names
