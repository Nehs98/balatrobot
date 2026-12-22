import importlib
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
