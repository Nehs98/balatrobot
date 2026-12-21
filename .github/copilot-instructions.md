# Balatro bot project

## Goal
Python bot that plays Balatro by itself and improves over many runs. Phase 1: simple decision rules driven by a PARAMS dictionary, tuned between runs. Phase 2 (later): Gymnasium environment and Stable-Baselines3, in separate files, using the current script as the benchmark.

## How to answer
- Give complete code that can be pasted in. Never partial snippets without saying where they go.
- Always name the exact file and the exact function or part to replace.
- Do not write code comments.
- Keep answers short and one step at a time.
- Every decision rule must read its numbers and switches from the PARAMS dictionary, so the tuner can change them. Add a matching entry in TWEAKS for numeric params.
- Never guess BalatroBot API field names or method parameters. If unsure, check the local API reference, then the official docs if needed.
- Do not fetch pages from balatrogame.fandom.com; use other sources instead.

## Agent delegation
- Do not use dynamic workflows or workflow runners. Dynamic workflows are not available in this environment.
- Delegate to custom agents only through the agent task/delegation mechanism and invoke their tools directly when needed.

## Project layout
- Single script: src/balatrobot/bot.py. Small functions, no classes.
- Run: start the game with `uvx balatrobot serve --fast`, then in a second terminal `uv run src\balatrobot\bot.py`.
- Windows, Balatro 1.0.1o, Lovely Injector, Steamodded, balatrobot mod 1.5.1.

## Bot behaviour
- Hands, best first: straight flush, four of a kind, full house, flush, straight, three of a kind, two pair, pair, high card.
- Discards while the hand is weak, keeps pairs and flush or straight draws.
- Shop: buys cheap jokers, buys and uses planets, buys vouchers, sells the weakest joker when full, rerolls with a money reserve.
- Tuning: every candidate plays the same fixed 20 seeds from seeds.json, score is the average round reached, one param is tweaked per round, the best is kept.
- results.csv also records per-game RPC action counts and observed Joker field shapes.
- At the start of each run, the previous `results.csv` is moved into `src/balatrobot/old/` with a timestamped filename. `best_params.json` remains the tuning baseline and `seeds.json` remains the fixed comparison set.

## API facts already used (JSON-RPC 2.0 at http://127.0.0.1:12346)
- Methods: menu, start (deck, stake, seed), select, play, discard, cash_out, next_round, gamestate, buy, sell, reroll, use.
- buy takes card or voucher, sell takes joker, use takes consumable.
- Game state fields used: state, ante_num, round_num, won, seed, money, hand, jokers, consumables, shop, vouchers, round.
- Cards: value.rank (2-9, T, J, Q, K, A), value.suit (H, D, C, S), set, cost.buy, cost.sell.
- Areas have cards, count and limit. round has discards_left and reroll_cost.

## Known issue
start.lua line 116 in the Mods folder copy of balatrobot must be: if G.GAME.viewed_back then G.GAME.viewed_back:change_to(deck_data) end. Balatro must be fully restarted after editing mod files.

## Local references
- Before researching a BalatroBot API detail or Joker mechanic, search `.github\reference\api.md` or `.github\reference\jokers.md`, respectively.
- If the relevant detail is missing, verify it using reliable sources: use https://coder.github.io/balatrobot/latest/api/ for API details and never use balatrogame.fandom.com. Save concise verified entries with source links in the applicable reference, creating the directory and file as needed.
- A missing reference entry is not verified evidence. Never guess or treat an unverified detail as fact.