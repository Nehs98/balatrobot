# Blind state and play

- The [Blind schema](https://coder.github.io/balatrobot/latest/api/#blind) exposes `type`, `status`, `name`, `effect`, and `score`. The [blind type and status enums](https://coder.github.io/balatrobot/latest/api/#blind-type) include `BOSS` and `CURRENT`.
- The [play method](https://coder.github.io/balatrobot/latest/api/#play) accepts one to five zero-based card indices. This is the general API limit, not a boss-specific selection rule.
- A structured boss constraint or required-card-count field is not in the docs. The Blind example shows descriptive `effect` text; the docs do not specify The Psychic's exact name or effect values.
- Historical observed state in `src\balatrobot\results.csv` identifies the current boss as `The Psychic` with effect `Must play 5 cards`.
- The [discard method](https://coder.github.io/balatrobot/latest/api/#discard) accepts card indices.

- [`gamestate`](https://coder.github.io/balatrobot/latest/api/#gamestate) documents no parameters and returns a [GameState](https://coder.github.io/balatrobot/latest/api/#gamestate-schema), whose example includes `state`, `blinds`, and `hand`; the structure of `blinds` is not specified.
- [`play`](https://coder.github.io/balatrobot/latest/api/#play) requires `cards` (integer array), returns GameState, requires `SELECTING_HAND`, and documents `BAD_REQUEST`.
- The [Area schema](https://coder.github.io/balatrobot/latest/api/#area) shows `count`, `limit`, `highlighted_limit`, and `cards`; `highlighted_limit` is not documented as a minimum. Inspect raw `rpc("gamestate")` while the blind is active to check its actual values.
