import importlib
import math
from itertools import product

import numpy as np
import pytest

import env
from balatrobot import bot


def state(name="SELECTING_HAND", *, count=8, chips=0, round_num=1, psychic=False, won=False):
    blind = {
        "status": "CURRENT",
        "type": "BOSS" if psychic else "SMALL",
        "name": "The Psychic" if psychic else "Small Blind",
        "effect": "Must play 5 cards" if psychic else "No special effect",
        "score": 100,
    }
    return {
        "state": name,
        "won": won,
        "ante_num": 1,
        "round_num": round_num,
        "money": 4,
        "round": {"chips": chips, "hands_left": 4, "discards_left": 3},
        "blinds": {"current": blind},
        "hand": {
            "cards": [
                {"value": {"rank": "A", "suit": "H"}, "state": {}}
                for _ in range(count)
            ]
        },
        "consumables": {"cards": []},
    }


def action(*indices, discard=False):
    result = np.zeros(env.MAX_CARDS + 1, dtype=np.int8)
    for index in indices:
        result[index] = 1
    result[-1] = int(discard)
    return result


@pytest.fixture
def game(monkeypatch):
    monkeypatch.setattr(bot, "load_best", lambda: ({}, None))
    monkeypatch.setattr(bot, "use_held_planets", lambda current: current)
    monkeypatch.setattr(bot, "use_consumable", lambda current: current)
    return env.BalatroEnv()


def test_import_uses_packaged_bot():
    assert importlib.import_module("env").bot is bot


@pytest.mark.parametrize(
    "invalid",
    [
        [0] * 10,
        [0] * 12,
        [[0] * 11],
        [0.0] * 11,
        [0] * 10 + [2],
        ["0"] * 11,
    ],
)
def test_invalid_action_shape_or_type_rejected(invalid):
    with pytest.raises(ValueError):
        env.choose_cards(state(), invalid)


@pytest.mark.parametrize(
    ("requested", "expected", "adjustment"),
    [
        (action(), [0], "empty selection replaced with first card"),
        (action(0, 1, 2, 3, 4, 5), [0, 1, 2, 3, 4], "selection limited to first five cards"),
        (action(9), [0], "unavailable cards omitted"),
    ],
)
def test_empty_over_limit_and_missing_cards_are_reported(requested, expected, adjustment):
    method, selected, adjustments = env.choose_cards(state(), requested)
    assert method == "play"
    assert selected == expected
    assert adjustment in adjustments


def test_discard_requires_available_discards():
    current = state()
    current["round"]["discards_left"] = 0
    assert env.choose_cards(current, action(0, discard=True)) == (
        "play", [0], ["discard unavailable; playing instead"]
    )


def test_psychic_pads_selected_cards_deterministically():
    assert env.choose_cards(state(count=5, psychic=True), action(3)) == (
        "play",
        [3, 0, 1, 2, 4],
        ["Psychic play padded to five cards"],
    )
    assert env.choose_cards(state(count=5, psychic=True), action(0, 1, 2, 3, 4)) == (
        "play",
        [0, 1, 2, 3, 4],
        [],
    )
    assert env.choose_cards(state(count=4, psychic=True), action(1, discard=True)) == (
        "discard",
        [1],
        [],
    )


def test_psychic_rejects_play_with_fewer_than_five_cards():
    current = state(count=4, psychic=True)
    assert env.choose_cards(current, action(0)) == (
        "discard", [0], ["Psychic play impossible; discarding instead"]
    )
    current["round"]["discards_left"] = 0
    with pytest.raises(ValueError, match="five cards"):
        env.choose_cards(current, action(0))


def test_hands_beyond_capacity_are_rejected():
    current = state(count=env.MAX_CARDS + 1)
    with pytest.raises(ValueError, match="capacity"):
        env.observe(current)
    with pytest.raises(ValueError, match="capacity"):
        env.choose_cards(current, action(0))


def test_reset_rejects_unrepresentable_hand(game, monkeypatch):
    def rpc(method, params=None):
        if method == "menu":
            return {"state": "MENU"}
        if method == "start":
            return state(count=env.MAX_CARDS + 1)
        pytest.fail(f"unexpected RPC: {method}")

    monkeypatch.setattr(bot, "rpc", rpc)
    with pytest.raises(ValueError, match="capacity"):
        game.reset(seed=1)
    assert game.state is None


@pytest.mark.parametrize("psychic,count", [(False, 8), (True, 5), (True, 4)])
def test_all_binary_actions_choose_visible_legal_cards(psychic, count):
    current = state(count=count, psychic=psychic)
    for bits in product((0, 1), repeat=env.MAX_CARDS + 1):
        method, cards, _ = env.choose_cards(current, bits)
        assert method in {"play", "discard"}
        assert 1 <= len(cards) <= 5
        assert len(cards) == len(set(cards))
        assert all(0 <= index < count for index in cards)
        if psychic and method == "play":
            assert len(cards) == 5


def test_reset_and_step_reject_before_reset_and_after_termination(game, monkeypatch):
    with pytest.raises(RuntimeError, match="reset"):
        game.step(action(0))

    calls = []

    def rpc(method, params=None):
        calls.append((method, params))
        if method == "menu":
            return {"state": "MENU"}
        if method == "start":
            return state()
        if method == "play":
            return state("GAME_OVER")
        raise AssertionError(method)

    monkeypatch.setattr(bot, "rpc", rpc)
    obs, info = game.reset(seed=42, options={"game_seed": "TEST123"})
    assert game.observation_space.contains(obs)
    assert info == {}
    assert calls[1] == (
        "start",
        {"deck": bot.BENCHMARK_DECK, "stake": bot.BENCHMARK_STAKE, "seed": "TEST123"},
    )
    obs, reward, terminated, truncated, info = game.step(action(0))
    assert game.observation_space.contains(obs)
    assert reward == -1
    assert terminated and not truncated
    assert info["round"] == 1
    with pytest.raises(RuntimeError, match="reset"):
        game.step(action(0))
    assert len(calls) == 3


def test_effective_action_and_adjustments_are_returned(game, monkeypatch):
    game.state = state()
    calls = []

    def rpc(method, params):
        calls.append((method, params))
        return state()

    monkeypatch.setattr(bot, "rpc", rpc)
    _, _, _, _, info = game.step(action(0, 1, 2, 3, 4, 5, 9))
    assert calls == [("play", {"cards": [0, 1, 2, 3, 4]})]
    assert info["cards"] == [0, 1, 2, 3, 4]
    assert info["action_adjustments"] == [
        "unavailable cards omitted",
        "selection limited to first five cards",
    ]


@pytest.mark.parametrize("discard", [False, True])
def test_face_down_card_remains_selectable(game, monkeypatch, discard):
    game.state = state(count=2)
    game.state["hand"]["cards"][1]["state"]["hidden"] = True
    calls = []

    def rpc(method, params):
        calls.append((method, params))
        return state("GAME_OVER")

    monkeypatch.setattr(bot, "rpc", rpc)
    game.step(action(1, discard=discard))
    assert calls == [("discard" if discard else "play", {"cards": [1]})]


def test_reward_counts_clear_and_not_new_blind_reset(game, monkeypatch):
    initial = state(chips=60)
    cleared = state("ROUND_EVAL", chips=0)
    shop = state("SHOP", chips=0)
    next_hand = state(chips=0, round_num=2)
    game.state = initial
    monkeypatch.setattr(bot, "rpc", lambda method, params: cleared)
    monkeypatch.setattr(bot, "step", lambda current: shop if current is cleared else next_hand)

    obs, reward, terminated, truncated, _ = game.step(action(0))

    assert game.observation_space.contains(obs)
    assert reward == pytest.approx(1.4)
    assert not terminated and not truncated


def test_clear_during_advance_and_later_loss_both_count(game, monkeypatch):
    game.state = state(chips=60)
    intermediate = state(chips=80)
    cleared = state("ROUND_EVAL")
    terminal = state("GAME_OVER")
    monkeypatch.setattr(bot, "rpc", lambda method, params: intermediate)
    monkeypatch.setattr(bot, "use_held_planets", lambda current: cleared)
    monkeypatch.setattr(bot, "step", lambda current: terminal)

    _, reward, terminated, truncated, _ = game.step(action(0))

    assert reward == pytest.approx(0.4)
    assert terminated and not truncated


def test_terminal_from_held_planets_does_not_use_another_consumable(game, monkeypatch):
    game.state = state()
    monkeypatch.setattr(bot, "rpc", lambda method, params: state())
    monkeypatch.setattr(bot, "use_held_planets", lambda current: state("GAME_OVER"))
    monkeypatch.setattr(
        bot, "use_consumable", lambda current: pytest.fail("used after termination")
    )
    _, reward, terminated, _, _ = game.step(action(0))
    assert reward == -1
    assert terminated


@pytest.mark.parametrize(
    ("terminal", "expected"),
    [(state("GAME_OVER"), -1.0), (state(won=True), 1.0)],
)
def test_reward_includes_terminal_reached_during_advance(game, monkeypatch, terminal, expected):
    game.state = state(chips=20)
    intermediate = state("SHOP", chips=20)
    monkeypatch.setattr(bot, "rpc", lambda method, params: intermediate)
    monkeypatch.setattr(bot, "step", lambda current: terminal)

    _, reward, terminated, truncated, _ = game.step(action(0))

    assert reward == expected
    assert terminated and not truncated


def test_reward_progress_within_same_blind(game, monkeypatch):
    game.state = state(chips=20)
    monkeypatch.setattr(bot, "rpc", lambda method, params: state(chips=70))
    _, reward, terminated, truncated, _ = game.step(action(0))
    assert reward == pytest.approx(0.5)
    assert not terminated and not truncated


def test_progress_is_not_compared_when_blind_identity_is_missing():
    before = state(chips=60)
    after = state(chips=0, round_num=2)
    del before["round_num"]
    del after["round_num"]
    assert env.reward_for(before, [after]) == 0


def test_progress_is_not_compared_across_blind_change():
    before = state(chips=60)
    after = state(chips=10, round_num=2)
    assert env.reward_for(before, [after]) == 0


def test_terminal_progress_does_not_disappear(game, monkeypatch):
    game.state = state(chips=60)
    monkeypatch.setattr(bot, "rpc", lambda method, params: state("GAME_OVER", chips=85))
    _, reward, terminated, _, _ = game.step(action(0))
    assert reward == pytest.approx(-0.75)
    assert terminated


def test_gymnasium_contract_with_fake_rpc(game, monkeypatch):
    from gymnasium.utils.env_checker import check_env

    def rpc(method, params=None):
        if method == "menu":
            return {"state": "MENU"}
        if method in {"start", "play", "discard"}:
            return state()
        raise AssertionError(method)

    monkeypatch.setattr(bot, "rpc", rpc)
    check_env(game, skip_render_check=True)


def test_observation_empty_and_missing_areas(game):
    current = state(count=0)
    obs = env.observe(current)
    assert game.observation_space.contains(obs)
    assert not obs["cards"].any()
    assert not obs["jokers"].any()
    assert obs["areas"][1, 3].tolist() == [0, 0]
    current["jokers"] = {"cards": [], "count": 0, "limit": 5}
    obs = env.observe(current)
    assert obs["areas"][1, 0].tolist() == [1, 0]
    assert obs["areas"][1, 1].tolist() == pytest.approx([1, 5 / 6])
    assert obs["areas"][1, 3].tolist() == [1, 0]


def test_observation_jokers_exactly_at_capacity(monkeypatch):
    monkeypatch.setattr(bot, "load_best", lambda: ({}, None))
    game = env.BalatroEnv(joker_capacity=2)
    current = state()
    current["jokers"] = {
        "count": 2,
        "limit": 2,
        "cards": [{"key": "j_joker"}, {"key": "j_blueprint"}],
    }
    obs = env.observe(current, joker_capacity=2)
    assert game.observation_space.contains(obs)
    assert obs["jokers"][:, 0].tolist() == [1, 1]
    assert np.argmax(obs["jokers"][0, 3:]) == env.JOKER_KEYS.index("j_joker")
    assert np.argmax(obs["jokers"][1, 3:]) == env.JOKER_KEYS.index("j_blueprint")
    assert obs["areas"][1, 1].tolist() == pytest.approx([1, 2 / 3])
    assert obs["areas"][1, 3].tolist() == pytest.approx([1, 2 / 3])
    assert obs["joker_overflow"].tolist() == [0]


def test_ordered_jokers_modifiers_blind_and_hands(game):
    current = state(count=env.MAX_CARDS, psychic=True)
    current["hand"]["cards"][0] = {
        "value": {"rank": "K", "suit": "S"},
        "modifier": {"enhancement": "GLASS", "edition": "FOIL", "seal": "RED"},
        "state": {"debuff": False, "hidden": True, "highlight": False},
    }
    current["jokers"] = {
        "count": 2, "limit": 6,
        "cards": [
            {"key": "j_blueprint", "modifier": {"edition": "NEGATIVE"}, "state": {"debuff": False}},
            {"key": "j_modded_unknown", "modifier": {"edition": "FOIL"}, "state": {"debuff": True}},
        ],
    }
    current["hands"] = {"Pair": {"level": 3, "chips": 40, "mult": 4, "played": 7, "played_this_round": 1}}
    obs = env.observe(current)
    assert game.observation_space.contains(obs)
    assert obs["cards"][0].tolist() == pytest.approx([1, 13/14, 1, 5/9, 2/5, 2/5, 0.5, 1, 0.5])
    assert obs["jokers"][0, :3].tolist() == pytest.approx([1, 1, 0.5])
    assert obs["jokers"][1, :3].tolist() == pytest.approx([1, 2/5, 1])
    assert np.argmax(obs["jokers"][0, 3:]) == env.JOKER_KEYS.index("j_blueprint")
    assert np.argmax(obs["jokers"][1, 3:]) == len(env.JOKER_KEYS)
    assert obs["jokers"][:2, 3:].sum(axis=1).tolist() == [1, 1]
    assert obs["areas"][1, 1].tolist() == pytest.approx([1, 6/7])
    assert obs["blind_type"].tolist() == [0, 0, 1, 0]
    assert np.argmax(obs["boss_blind"]) == env.BOSS_BLINDS.index("The Psychic")
    assert obs["blind_score"].tolist() == pytest.approx(env.number(100, logarithmic=True))
    np.testing.assert_allclose(obs["hands"][env.HAND_NAMES.index("pair")],
        [env.number(3), env.number(40, logarithmic=True), env.number(4),
         env.number(7), env.number(1)]
    )


def test_unknown_missing_and_joker_overflow(monkeypatch):
    monkeypatch.setattr(bot, "load_best", lambda: ({}, None))
    game = env.BalatroEnv(card_capacity=2, joker_capacity=2)
    current = state(count=2)
    current["hand"]["cards"][0]["value"] = {"rank": "23", "suit": "HD"}
    current["jokers"] = {"count": 3, "limit": 2, "cards": [
        {"modifier": {"edition": "UNRECOGNIZED"}, "state": {"debuff": "unknown"}},
        {"key": "j_unknown", "modifier": {"edition": None}},
        {"key": "j_joker"},
    ]}
    current["round"]["chips"] = float("nan")
    current["money"] = 10 ** 400
    obs = env.observe(current, 2, 2)
    assert game.observation_space.contains(obs)
    assert obs["cards"][0, 1:3].tolist() == [-1, -1]
    assert obs["jokers"][0, :3].tolist() == [1, -1, -1]
    assert obs["jokers"][1, :3].tolist() == pytest.approx([1, 0.2, 0])
    assert obs["jokers"][:, -1].tolist() == [1, 1]
    assert obs["joker_overflow"].tolist() == [0.5]
    assert obs["areas"][1, 3].tolist() == [1, 0.75]
    assert obs["round"][4].tolist() == [0, 0]
    assert obs["round"][-1, 0] == 0.5
    assert obs["round"][-1, 1] == 1
    current["hand"]["cards"].append({"value": {}})
    with pytest.raises(ValueError, match="capacity"):
        env.observe(current, 2, 2)


def test_observation_bounded_without_text_and_unknown_blinds(game):
    current = state(psychic=True)
    current["blinds"]["current"]["name"] = "Unlisted Boss"
    current["money"] = -100
    current["round"]["chips"] = 10000
    obs = env.observe(current)
    assert set(obs) == {"cards", "jokers", "areas", "joker_overflow", "round",
                        "hands", "blind_type", "boss_blind", "blind_score"}
    assert game.observation_space.contains(obs)
    assert all(np.isfinite(value).all() and np.all(np.abs(value) <= 1) for value in obs.values())
    assert obs["boss_blind"][-1] == 1 and obs["boss_blind"].sum() == 1
    assert obs["round"][4].tolist() == pytest.approx(env.number(10000, logarithmic=True))
    assert obs["round"][-1].tolist() == pytest.approx(env.number(-100, logarithmic=True))
    assert obs["round"][-1, 1] < 0
    current["blinds"] = {}
    obs = env.observe(current)
    assert obs["blind_type"].tolist() == [0, 0, 0, 1]
    assert not obs["boss_blind"].any()


def test_score_features_use_signed_log_scaling():
    current = state(chips=10000)
    current["money"] = -100
    current["hands"] = {"Pair": {"chips": 40}}
    obs = env.observe(current)
    scale = math.log1p(1e30)
    assert obs["round"][4, 1] == pytest.approx(math.log1p(10000) / scale)
    assert obs["round"][-1, 1] == pytest.approx(-math.log1p(100) / scale)
    assert obs["blind_score"][1] == pytest.approx(math.log1p(100) / scale)
    assert obs["hands"][env.HAND_NAMES.index("pair"), 1, 1] == pytest.approx(
        math.log1p(40) / scale
    )


def test_custom_capacity_fake_rpc(monkeypatch):
    monkeypatch.setattr(bot, "load_best", lambda: ({}, None))
    monkeypatch.setattr(bot, "use_held_planets", lambda current: current)
    monkeypatch.setattr(bot, "use_consumable", lambda current: current)
    calls = []

    def rpc(method, params=None):
        calls.append((method, params))
        if method == "menu":
            return {"state": "MENU"}
        if method == "start":
            return state(count=3)
        if method == "play":
            return state("GAME_OVER", count=0, round_num=4)
        pytest.fail(f"unexpected RPC: {method}")

    monkeypatch.setattr(bot, "rpc", rpc)
    game = env.BalatroEnv(card_capacity=3, joker_capacity=1)
    obs, _ = game.reset(seed=9, options={"game_seed": "EVAL123"})
    assert game.observation_space.contains(obs)
    obs, _, terminated, _, info = game.step(np.array([0, 0, 1, 0], dtype=np.int8))
    assert game.observation_space.contains(obs)
    assert terminated and info["round"] == 4
    assert calls[-1] == ("play", {"cards": [2]})


def test_training_rejects_fixed_and_invalid_explicit_seeds_before_rpc(game, monkeypatch):
    monkeypatch.setattr(bot, "load_seeds", lambda: ["FIXED123"])
    monkeypatch.setattr(bot, "rpc", lambda *args: pytest.fail("RPC must not be called"))
    for seed in ("FIXED123", "fixed123", "FIXED123X", ""):
        with pytest.raises(ValueError):
            game.reset(options={"game_seed": seed})


def test_training_rejects_every_actual_fixed_seed(game, monkeypatch):
    fixed_seeds = bot.load_seeds()
    monkeypatch.setattr(bot, "rpc", lambda *args: pytest.fail("RPC must not be called"))
    for seed in fixed_seeds:
        with pytest.raises(ValueError, match="training/evaluation"):
            game.reset(options={"game_seed": seed})


def test_training_resamples_fixed_random_seed(game, monkeypatch):
    rng = np.random.default_rng(42)
    first = "".join(rng.choice(list(bot.SEED_CHARS), 8))
    second = "".join(rng.choice(list(bot.SEED_CHARS), 8))
    monkeypatch.setattr(bot, "load_seeds", lambda: [first])
    calls = []

    def rpc(method, params=None):
        calls.append((method, params))
        return state() if method == "start" else {"state": "MENU"}

    monkeypatch.setattr(bot, "rpc", rpc)
    game.reset(seed=42)
    assert calls[1][1]["seed"] == second


def test_evaluation_mode_requires_fixed_explicit_seed(monkeypatch):
    monkeypatch.setattr(bot, "load_best", lambda: ({}, None))
    monkeypatch.setattr(bot, "load_seeds", lambda: ["FIXED123"])
    monkeypatch.setattr(bot, "use_held_planets", lambda current: current)
    monkeypatch.setattr(bot, "use_consumable", lambda current: current)
    calls = []

    def rpc(method, params=None):
        calls.append((method, params))
        return state() if method == "start" else {"state": "MENU"}

    monkeypatch.setattr(bot, "rpc", rpc)
    game = env.BalatroEnv(evaluation=True)
    for options in (None, {"game_seed": "OTHER123"}):
        with pytest.raises(ValueError):
            game.reset(options=options)
    assert calls == []
    obs, _ = game.reset(options={"game_seed": "FIXED123"})
    assert game.observation_space.contains(obs)
    assert calls[1][1]["seed"] == "FIXED123"
