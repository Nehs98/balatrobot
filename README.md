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