import json
import re

from balatrobot import bot


def card(rank, suit, *, key=None, cost=None, edition=None):
    return {
        "key": key,
        "set": "JOKER" if key else "DEFAULT",
        "value": {"rank": rank, "suit": suit, "effect": "effect"},
        "modifier": {"edition": edition, "rental": False, "eternal": False},
        "state": {"debuff": False},
        "cost": cost or {"buy": 0, "sell": 0},
    }


def test_best_hand_prefers_straight_flush():
    hand = [
        card("2", "H"),
        card("3", "H"),
        card("4", "H"),
        card("5", "H"),
        card("6", "H"),
    ]

    name, indices, made = bot.best_hand(hand)

    assert name == "straight flush"
    assert set(indices) == set(range(5))
    assert made


def test_best_hand_finds_full_house():
    hand = [
        card("8", "H"),
        card("8", "D"),
        card("8", "C"),
        card("K", "S"),
        card("K", "H"),
    ]

    name, indices, made = bot.best_hand(hand)

    assert name == "full house"
    assert len(indices) == 5
    assert made


def test_decide_plays_made_flush_without_discarding():
    hand = [
        card("2", "H"),
        card("5", "H"),
        card("7", "H"),
        card("9", "H"),
        card("K", "H"),
    ]

    play, discard = bot.decide(hand, {"round": {"discards_left": 1}})

    assert set(play) == set(range(5))
    assert discard == []


def test_decide_discards_low_cards_from_weak_hand():
    hand = [
        card("2", "C"),
        card("4", "D"),
        card("7", "H"),
        card("9", "S"),
        card("K", "H"),
    ]

    play, discard = bot.decide(hand, {"round": {"discards_left": 1}})

    assert play == [4]
    assert discard == [0, 1]


def test_joker_replacement_requires_a_quality_improvement():
    existing = [
        card("2", "H", key=f"j_{index}", cost={"buy": 4, "sell": 2})
        for index in range(5)
    ]
    replacement = card(
        "2",
        "H",
        key="j_edition",
        cost={"buy": 4, "sell": 2},
        edition="FOIL",
    )
    state = {
        "jokers": {"cards": existing, "count": 5, "limit": 5},
        "shop": {"cards": [replacement]},
        "money": 2,
    }

    assert bot.joker_replacement(state) == (0, 0)

    state["shop"]["cards"] = [
        card("2", "H", key="j_ordinary", cost={"buy": 4, "sell": 2})
    ]
    assert bot.joker_replacement(state) is None


def test_joker_replacement_caps_cash_outlay_to_configured_margin():
    existing = [
        card("2", "H", key=f"j_{index}", cost={"buy": 4, "sell": 2})
        for index in range(5)
    ]
    replacement = card(
        "2",
        "H",
        key="j_edition",
        cost={"buy": 5, "sell": 2},
        edition="FOIL",
    )
    state = {
        "jokers": {"cards": existing, "count": 5, "limit": 5},
        "shop": {"cards": [replacement]},
        "money": 3,
    }

    assert bot.joker_replacement(state) is None


def test_joker_replacement_uses_sale_proceeds_but_respects_affordability():
    existing = [
        card("2", "H", key=f"j_{index}", cost={"buy": 4, "sell": 2})
        for index in range(5)
    ]
    replacement = card(
        "2",
        "H",
        key="j_edition",
        cost={"buy": 4, "sell": 2},
        edition="FOIL",
    )
    state = {
        "jokers": {"cards": existing, "count": 5, "limit": 5},
        "shop": {"cards": [replacement]},
        "money": 2,
    }

    assert bot.joker_replacement(state) == (0, 0)

    state["money"] = 1
    assert bot.joker_replacement(state) is None


def test_joker_replacement_picks_best_upgrade_then_lowest_price():
    existing = [
        card("2", "H", key=f"j_{index}", cost={"buy": 4, "sell": 2})
        for index in range(5)
    ]
    state = {
        "jokers": {"cards": existing, "count": 5, "limit": 5},
        "shop": {
            "cards": [
                card(
                    "2",
                    "H",
                    key="j_expensive_upgrade",
                    cost={"buy": 4, "sell": 2},
                    edition="FOIL",
                ),
                card("2", "H", key="j_equal_quality", cost={"buy": 3, "sell": 2}),
                card(
                    "2",
                    "H",
                    key="j_cheaper_upgrade",
                    cost={"buy": 3, "sell": 2},
                    edition="HOLO",
                ),
            ]
        },
        "money": 2,
    }

    assert bot.joker_replacement(state) == (0, 2)


def test_voucher_purchase_preserves_the_configured_cash_reserve():
    state = {
        "money": 13,
        "vouchers": {"cards": [{"cost": {"buy": 4}}]},
    }

    assert bot.affordable_voucher(state) is None

    state["money"] = 14
    assert bot.affordable_voucher(state) == 0

    state["money"] = 0
    state["vouchers"]["cards"][0]["cost"]["buy"] = 0
    assert bot.affordable_voucher(state) == 0


def test_tweak_at_boundaries_always_changes_one_parameter(monkeypatch):
    params = dict(bot.PARAMS)
    params["keep_high_cards"] = 1
    monkeypatch.setattr(bot.random, "choice", lambda options: options[0])

    candidate = bot.tweak(params)

    assert candidate["keep_high_cards"] == 2
    assert sum(candidate[name] != value for name, value in params.items()) == 1


def test_draw_tweaks_at_four_move_down_instead_of_up(monkeypatch):
    for name in ("flush_draw_size", "straight_draw_size"):
        monkeypatch.setattr(
            bot.random,
            "choice",
            lambda options, name=name: next(option for option in options if option[0] == name),
        )

        assert bot.tweak(dict(bot.PARAMS))[name] == 3


def test_load_best_recalculates_score_for_old_parameter_schema(tmp_path, monkeypatch):
    best_file = tmp_path / "best_params.json"
    best_file.write_text(json.dumps({
        "params": {"keep_high_cards": 3, "max_joker_price": 7},
        "score": 9.75,
    }))
    monkeypatch.setattr(bot, "BEST_FILE", best_file)

    params, score = bot.load_best()

    assert params["max_joker_price"] == 7
    assert params["joker_synergy_bonus"] == bot.PARAMS["joker_synergy_bonus"]
    assert score is None


def test_archive_results_moves_existing_log_with_timestamp(tmp_path, monkeypatch):
    log_file = tmp_path / "results.csv"
    archive_dir = tmp_path / "old"
    log_file.write_text("existing run\n")
    monkeypatch.setattr(bot, "LOG_FILE", log_file)
    monkeypatch.setattr(bot, "ARCHIVE_DIR", archive_dir)

    bot.archive_results()

    archived = list(archive_dir.glob("results_*.csv"))
    assert len(archived) == 1
    assert re.fullmatch(r"results_\d{8}_\d{6}_\d{6}\.csv", archived[0].name)
    assert archived[0].read_text() == "existing run\n"
    assert not log_file.exists()
