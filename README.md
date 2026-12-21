## Phase 1 benchmark

The benchmark uses exactly the fixed 20 seeds in `src/balatrobot/seeds.json`, the RED deck,
and the WHITE stake for every game. The score for a candidate is the average
`round_num` reached across those seeds. Each tuning candidate changes exactly one numeric
entry in `PARAMS`; `TWEAKS` defines the allowed range and step for that entry.