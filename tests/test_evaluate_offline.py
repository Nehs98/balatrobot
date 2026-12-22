import copy

import numpy as np
import pytest

import env
import evaluate_offline
from balatrobot import bot


def terminal(seed, round_num):
    return {
        "state": "GAME_OVER",
        "seed": seed,
        "deck": bot.BENCHMARK_DECK,
        "stake": bot.BENCHMARK_STAKE,
        "round_num": round_num,
    }


def test_paired_results_from_fake_game_sequences(monkeypatch):
    seeds = ["FIXED1", "FIXED2"]
    monkeypatch.setattr(bot, "load_seeds", lambda: seeds)
    monkeypatch.setattr(bot, "load_best", lambda: ({}, None))
    monkeypatch.setattr(bot, "use_held_planets", lambda current: current)
    monkeypatch.setattr(bot, "use_consumable", lambda current: current)
    active_seed = None

    def rpc(method, params=None):
        nonlocal active_seed
        if method == "menu":
            return {"state": "MENU"}
        if method == "start":
            active_seed = params["seed"]
            return {
                "state": "SELECTING_HAND",
                "hand": {"cards": [{"value": {"rank": "A", "suit": "H"}}]},
                "round": {"discards_left": 0},
            }
        if method == "play":
            return terminal(active_seed, 3 if active_seed == seeds[0] else 5)
        pytest.fail(f"unexpected RPC: {method}")

    monkeypatch.setattr(bot, "rpc", rpc)
    game = env.BalatroEnv(evaluation=True)
    policy = {}
    for seed in seeds:
        game.reset(options={"game_seed": seed})
        _, _, done, _, info = game.step(np.array([1] + [0] * 10, dtype=np.int8))
        assert done and info["round"] == game.state["round_num"]
        policy[seed] = copy.deepcopy(game.state)
    benchmark = {seeds[0]: terminal(seeds[0], 2), seeds[1]: terminal(seeds[1], 6)}
    assert evaluate_offline.paired_results(policy, benchmark) == {
        "results": [
            {"seed": "FIXED1", "policy": 3, "benchmark": 2, "difference": 1},
            {"seed": "FIXED2", "policy": 5, "benchmark": 6, "difference": -1},
        ],
        "mean_policy": 4,
        "mean_benchmark": 4,
        "mean_difference": 0,
    }


@pytest.mark.parametrize("problem", ["missing", "extra", "seed", "deck", "stake", "terminal", "round"])
def test_paired_results_rejects_incomplete_or_incomparable_records(monkeypatch, problem):
    monkeypatch.setattr(bot, "load_seeds", lambda: ["FIXED1"])
    policy = {"FIXED1": terminal("FIXED1", 4)}
    benchmark = copy.deepcopy(policy)
    if problem == "missing":
        policy.clear()
    elif problem == "extra":
        policy["OTHER"] = terminal("OTHER", 4)
    elif problem in {"seed", "deck", "stake"}:
        policy["FIXED1"][problem] = "OTHER"
    elif problem == "terminal":
        policy["FIXED1"]["state"] = "SHOP"
    else:
        del policy["FIXED1"]["round_num"]
    with pytest.raises(ValueError):
        evaluate_offline.paired_results(policy, benchmark)


@pytest.mark.parametrize("win_side", ["policy", "benchmark", "both"])
def test_paired_results_rejects_non_game_over_wins(monkeypatch, win_side):
    monkeypatch.setattr(bot, "load_seeds", lambda: ["FIXED1"])
    policy = {"FIXED1": terminal("FIXED1", 4)}
    benchmark = copy.deepcopy(policy)
    if win_side in ("policy", "both"):
        policy["FIXED1"].update(state="ROUND_EVAL", won=True)
    if win_side in ("benchmark", "both"):
        benchmark["FIXED1"].update(state="ROUND_EVAL", won=True)
    with pytest.raises(ValueError, match="GAME_OVER"):
        evaluate_offline.paired_results(policy, benchmark)


def test_paired_results_accepts_game_over_after_win(monkeypatch):
    monkeypatch.setattr(bot, "load_seeds", lambda: ["FIXED1"])
    policy = {"FIXED1": terminal("FIXED1", 8)}
    policy["FIXED1"]["won"] = True
    benchmark = {"FIXED1": terminal("FIXED1", 7)}
    result = evaluate_offline.paired_results(policy, benchmark)
    assert result["results"][0]["difference"] == 1
