## Phase 1 benchmark

The benchmark uses exactly the fixed 20 seeds in `src/balatrobot/seeds.json`, the RED deck,
and the WHITE stake for every game. The score for a candidate is the average
`round_num` reached across those seeds. Each tuning candidate changes exactly one numeric
entry in `PARAMS`; `TWEAKS` defines the allowed range and step for that entry.

Poker-hand priority, highest first: Flush Five, Flush House, Five of a Kind,
Straight Flush, Four of a Kind, Full House, Flush, Straight, Three of a Kind,
Two Pair, Pair, High Card.

Hand recognition includes Four Fingers, Shortcut, and Smeared Joker effects.
Blind-score estimates include known playing-card modifiers, expected Lucky-card
mult, and the scoring effects of Joker, Jolly, Zany, Mad, Crazy, and Droll
Jokers. Debuffed card effects are excluded. Unknown active Joker effects
disable score-based estimates.

The Psychic's observed five-card play requirement is enforced. Unsupported or
unidentified blinds emit a warning and use the normal decision policy, which
may not satisfy their special rules.

Shop offers use tunable heuristic values, not measured win probabilities. The
bot compares value minus price for eligible Jokers, vouchers, packs, playing
cards, and supported consumables. Purchases preserve `reroll_reserve`, except
free offers; Joker upgrades also account for sale proceeds and the existing
replacement limits. Full slots and Negative editions are considered before
purchasing; Buffoon packs are skipped when Joker slots are full. A held
consumable is sold only for an affordable Planet purchase. Replacement sales
are skipped when the selected offer is indistinguishable from another offer;
matching after a sale is based on observable fields, not a guaranteed stable
identity. Rerolls retain their configured limit and reserve, and are skipped
when their cost exceeds the configured expected value or an affordable,
worthwhile shop card remains.

The bot skips non-Negative Planet pack choices when consumable slots are full.
This is a conservative policy; the API documents Celestial pack choices as
used immediately.

## Phase 2 environment draft

To start eight servers in separate PowerShell windows, run
`pwsh -NoProfile -File .\start_servers.ps1` from the project directory.
For ten servers, add `-Count 10`. Ports start at 12346, and each window is
titled with the last two port digits. Stop existing servers on the requested
ports before running it.

`src\record.py`, `src\dagger.py`, and `src\train_finetune.py` start their own
servers on consecutive ports beginning at 12346, with at least five seconds
between launches. Their first argument is the server count; the second is the
target number of recorded moves or training moves. Servers run without
separate windows and are stopped when the script finishes.
Stop any existing servers on the requested ports first; these scripts do not
reuse or stop servers they did not start. Server startup waits for a successful
`gamestate` response and reports failures.

`src\env.py` defaults to 11 binary integer or boolean values: ten hand slots
and a discard flag. `BalatroEnv(card_capacity=..., joker_capacity=...)` sets
fixed observation capacities and changes the action length to `card_capacity + 1`.
Both defaults are 10, implementation choices rather than game limits. Choose
capacities before training and use the same capacities for evaluation.
Invalid shapes or values raise `ValueError`. It omits
unavailable slots, keeps the first five selected cards, replaces an empty
selection with the first card, and plays when no discards remain. Against The
Psychic, plays are padded in hand order to five cards; if fewer are available,
the bot discards instead when possible, otherwise it raises `ValueError`.
`info` reports the effective method, indices, and every adjustment. Hands larger
than the configured capacity are rejected, including during reset. Joker
overflow is represented by `joker_overflow` and the total observed list length;
only the first configured number of Jokers are encoded, in order.
Face-down (`state.hidden`) cards remain selectable; hidden describes visibility,
not an API selection restriction.

The observation is a fixed-shape Gymnasium `Dict`, with every value in [-1, 1].
The default capacities produce 1,818 scalar values.
`cards` contains occupancy, rank, suit, enhancement, edition, seal, debuff,
hidden, and highlight, in that order. `jokers` contains occupancy, edition,
debuff, and a one-hot identity in slot order. `JOKER_KEYS` lists the 150 keys in
the [BalatroBot documentation](https://coder.github.io/balatrobot/latest/api/#joker-cards);
the last category represents missing or unknown keys. Empty slots are all zero.
Category fields use 0 for missing, 1/(N+1) for null, (index+2)/(N+1) for
recognized values, and -1 for unrecognized values. Boolean state fields use 0
for missing, 0.5 for false, 1 for true, and -1 for invalid.

`areas` has hand and Joker rows, with `count`, `limit`, `highlighted_limit`,
and actual list length. `round` holds the documented round counters plus ante,
round number, and money. `hands` holds level, chips, mult, played, and
played-this-round for the 12 hand names in `HAND_NAMES`; `blind_score` holds
the current blind target. Numeric fields are pairs: status 0 means missing or
invalid, 1 means present, and 0.5 means clipped to ±1e30. Chips, money, and
blind score use signed `log1p(abs(x))/log1p(1e30)`; other numbers use
`x/(1+abs(x))`. The overflow count uses the latter scaling without a status.
`blind_type` is one-hot for small, big, boss, or unknown; `boss_blind` is
one-hot over the [28 community-documented names](https://balatrowiki.org/w/Blinds_and_Antes#List_of_Blinds)
plus unknown, or all zero for non-boss/unknown blind types. The API does not
enumerate boss names or document a disabled-effect flag. The current blind is
encoded only when exactly one entry has status `CURRENT`. Unknown hand names,
unknown Joker/boss identities, Joker state not exposed by the API, and omitted
overflow Joker identities cannot be reconstructed.

Reward adds within-blind progress, the remaining progress and one point on
`ROUND_EVAL`, and a terminal loss penalty or win reward (without duplicating a
clear bonus). `round.chips` is documented, but its precise semantics require live
confirmation. The bot makes non-card decisions; the observation is not complete
game state.

### Training and offline paired evaluation

In default training mode, reset draws an eight-character seed from the
environment RNG and resamples any seed in `src\balatrobot\seeds.json`;
`reset(seed=...)` makes the stream reproducible. Explicit `game_seed` values
must use 1–8 characters from `bot.SEED_CHARS`, and training rejects fixed
evaluation seeds before calling the game. Create `BalatroEnv(evaluation=True)`
to reset with an explicit fixed `game_seed`; it rejects missing or non-fixed
seeds. Do not use evaluation mode for training. The offline comparison uses
exactly the fixed file, in order. These seeds also tune the benchmark, so they
are not an independent benchmark holdout.

`src\evaluate_offline.py` compares previously recorded terminal GameState
objects without connecting to the game or writing artifacts. Prepare two JSON
objects, one per policy, mapping every fixed seed to its terminal state,
including `seed`, `deck`, `stake`, `state`, `won` when applicable, and
`round_num`. Every record must have `state` equal to `GAME_OVER`, matching the
benchmark loop, and must come from the RED deck and WHITE stake. Then run
`uv run python src\evaluate_offline.py policy.json benchmark.json`; it prints
paired per-seed `bot.overall_round_score()` values and both means and their
mean difference. It rejects missing/extra seeds and mismatched metadata. Do not
use `bot.play_game()` to collect these records if benchmark artifacts must
remain untouched: its error path writes a crash log. Collection requires a
separate, explicitly authorized live session, with the benchmark's normal
`bot.step` decisions and parameters and the environment's card policy.
The environment stops at `won` or `GAME_OVER`, so its winning states cannot be
used directly: producing comparable winning records requires a separate
collector that continues the policy to `GAME_OVER`.