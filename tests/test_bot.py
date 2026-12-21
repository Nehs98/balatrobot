import csv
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


def test_step_rejects_unknown_game_state():
    try:
        bot.step({"state": "NEW_UNKNOWN_STATE"})
    except RuntimeError as error:
        assert "Unknown game state" in str(error)
        assert "NEW_UNKNOWN_STATE" in str(error)
    else:
        assert False, "Unknown game states must raise RuntimeError"


def test_step_rejects_missing_game_state():
    try:
        bot.step({})
    except RuntimeError as error:
        assert "missing" in str(error)
    else:
        assert False, "Missing game states must raise RuntimeError"


def test_play_hand_rejects_missing_hand_instead_of_polling(monkeypatch):
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        return {}

    monkeypatch.setattr(bot, "rpc", fake_rpc)

    try:
        bot.play_hand({"state": "SELECTING_HAND", "hand": {"cards": []}})
    except RuntimeError as error:
        assert "no cards" in str(error)
    else:
        assert False, "Missing hands must raise RuntimeError"

    assert calls == []


def test_planet_use_reports_no_progress(monkeypatch):
    state = {
        "consumables": {
            "cards": [{"set": "PLANET", "key": "c_mars"}],
        },
    }
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: state)

    try:
        bot.use_held_planets(state)
    except RuntimeError as error:
        assert "no progress" in str(error)
    else:
        assert False, "Planet use loops must report lack of progress"


def test_shop_reports_no_progress(monkeypatch):
    state = {
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "consumables": {"cards": [], "count": 0, "limit": 2},
        "shop": {"cards": []},
        "vouchers": {"cards": [{"cost": {"buy": 1}}]},
        "money": 20,
        "round": {"reroll_cost": 5},
    }
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: state)

    try:
        bot.shop(state)
    except RuntimeError as error:
        assert "no progress" in str(error)
    else:
        assert False, "Shop loops must report lack of progress"


def test_load_seeds_requires_exact_fixed_seed_set(tmp_path, monkeypatch):
    seeds_file = tmp_path / "seeds.json"
    seeds = [f"SEED{index}" for index in range(bot.GAMES_PER_TEST)]
    seeds_file.write_text(json.dumps(seeds))
    monkeypatch.setattr(bot, "SEEDS_FILE", seeds_file)

    assert bot.load_seeds() == seeds

    seeds_file.write_text(json.dumps(["SEED1"] * (bot.GAMES_PER_TEST - 1)))
    try:
        bot.load_seeds()
    except ValueError as error:
        assert "exactly 20" in str(error)
    else:
        assert False, "The benchmark seed set must contain exactly 20 seeds"


def test_load_seeds_rejects_duplicate_seeds(tmp_path, monkeypatch):
    seeds_file = tmp_path / "seeds.json"
    seeds = [f"SEED{index}" for index in range(bot.GAMES_PER_TEST)]
    seeds[-1] = seeds[0]
    seeds_file.write_text(json.dumps(seeds))
    monkeypatch.setattr(bot, "SEEDS_FILE", seeds_file)

    try:
        bot.load_seeds()
    except ValueError as error:
        assert "distinct" in str(error)
    else:
        assert False, "Duplicate benchmark seeds must be rejected"


def test_benchmark_contract():
    assert bot.GAMES_PER_TEST == 20
    assert bot.BENCHMARK_DECK == "RED"
    assert bot.BENCHMARK_STAKE == "WHITE"
    assert "planet_action_limit" not in bot.PARAMS
    assert "shop_action_limit" not in bot.PARAMS
    assert "max_state_repeats" not in bot.PARAMS
    assert "planet_action_limit" not in bot.TWEAKS
    assert "shop_action_limit" not in bot.TWEAKS
    assert "max_state_repeats" not in bot.TWEAKS


def test_last_observed_context_uses_documented_state_fields():
    state = {
        "state": "GAME_OVER",
        "ante_num": 3,
        "round_num": 8,
        "won": False,
        "money": 12,
        "round": {
            "hands_left": 0,
            "hands_played": 4,
            "discards_left": 1,
            "discards_used": 2,
            "chips": 500,
        },
        "blinds": [
            {
                "type": "Boss",
                "status": "DEFEATED",
                "name": "The Wall",
                "effect": "Halves hand size",
                "score": 3000,
            }
        ],
    }

    context = bot.last_observed_context(state)

    assert context["state"] == "GAME_OVER"
    assert context["ante_num"] == 3
    assert context["round_num"] == 8
    assert context["won"] is False
    assert context["money"] == 12
    assert context["round"]["hands_left"] == 0
    assert context["blinds"][0]["status"] == "DEFEATED"
    assert "defeat_reason" not in context
    assert "reason" not in context


def test_last_observed_context_accepts_blinds_mapping():
    state = {
        "state": "GAME_OVER",
        "blinds": {
            "boss": {
                "type": "Boss",
                "status": "DEFEATED",
                "name": "The Needle",
            }
        },
    }

    context = bot.last_observed_context(state)

    assert context["blinds"][0]["name"] == "The Needle"


def test_log_result_preserves_columns_and_adds_last_context(tmp_path, monkeypatch):
    log_file = tmp_path / "results.csv"
    monkeypatch.setattr(bot, "LOG_FILE", log_file)
    bot.ACTION_COUNTS.clear()
    bot.ACTION_COUNTS.update({"play": 4, "discard": 2})
    bot.JOKER_FIELD_SHAPES.clear()
    bot.JOKER_FIELD_SHAPES.update({"jokers.value:dict"})
    state = {
        "seed": "DISTINCT1",
        "ante_num": 2,
        "round_num": 5,
        "won": False,
        "money": 7,
        "state": "GAME_OVER",
        "round": {"hands_left": 0, "discards_left": 1},
        "blinds": [{"type": "Boss", "status": "DEFEATED", "name": "The Eye"}],
    }
    params = {"keep_high_cards": 3}

    bot.log_result(state, params)

    with log_file.open(newline="") as file:
        rows = list(csv.reader(file))
    assert rows[0] == bot.LOG_HEADER
    assert len(rows) == 2
    assert rows[1][1:5] == ["DISTINCT1", "2", "5", "False"]
    assert json.loads(rows[1][5]) == params
    assert json.loads(rows[1][6]) == {"play": 4, "discard": 2}
    assert json.loads(rows[1][7]) == ["jokers.value:dict"]
    context = json.loads(rows[1][8])
    assert context["state"] == "GAME_OVER"
    assert context["round"]["hands_left"] == 0
    assert context["blinds"][0]["status"] == "DEFEATED"


def test_log_crash_preserves_existing_crash_record(tmp_path, monkeypatch):
    crash_file = tmp_path / "crashes.jsonl"
    monkeypatch.setattr(bot, "CRASH_FILE", crash_file)
    state = {"state": "SHOP", "ante_num": 2, "round_num": 6}

    bot.log_crash("DISTINCT1", state, RuntimeError("Shop loop made no progress"))

    record = json.loads(crash_file.read_text().strip())
    assert record["seed"] == "DISTINCT1"
    assert record["error"] == "RuntimeError('Shop loop made no progress')"
    assert record["params"] == bot.PARAMS
    assert record["state"] == state


def test_blind_select_calls_select(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})

    bot.blind_action({"blinds": {"small": {"type": "SMALL", "status": "SELECT"}}})

    assert calls == [("select", None)]


def test_blind_skip_calls_skip_for_selected_small_blind(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    monkeypatch.setitem(bot.PARAMS, "skip_blinds", True)
    state = {"blinds": {"small": {"type": "SMALL", "status": "SELECT"}}}

    bot.blind_action(state)

    assert calls == [("skip", None)]


def test_shop_options_include_affordable_packs():
    state = {
        "money": 6,
        "jokers": {"count": 0, "limit": 5},
        "consumables": {"count": 0, "limit": 2},
        "packs": {
            "cards": [
                {"key": "p_arcana_normal_1", "cost": {"buy": 4}},
                {"key": "p_spectral_mega_1", "cost": {"buy": 8}},
            ]
        },
        "shop": {"cards": []},
    }

    assert bot.shop_options(state)[0][:2] == (2, 4)


def test_pack_selection_uses_pack_card_target_argument(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "state": "SMODS_BOOSTER_OPENED",
        "pack": {"cards": [{"key": "c_magician", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0, "targets": [0, 1]})]


def test_pack_selection_can_skip(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})

    bot.pack_action({"state": "SMODS_BOOSTER_OPENED", "pack": {"cards": []}})

    assert calls == [("pack", {"skip": True})]


def test_targeted_consumable_use_uses_cards_argument(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_magician", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0, "cards": [0, 1]})]


def test_untargeted_consumable_use_does_not_add_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {
            "cards": [{"key": "c_fool", "set": "TAROT"}],
            "count": 1,
            "limit": 2,
        },
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0})]


def test_sell_consumable_uses_consumable_argument():
    state = {
        "consumables": {
            "cards": [{"key": "c_fool", "set": "TAROT"}],
            "count": 2,
            "limit": 2,
        }
    }

    assert bot.sellable_consumable(state) == 0


def test_rearrange_hand_only_runs_for_enabled_order_effect(monkeypatch):
    monkeypatch.setitem(bot.PARAMS, "rearrange_for_effects", True)
    state = {
        "hand": {"cards": [card("A", "H"), card("K", "H"), card("Q", "H")]},
        "jokers": {"cards": [{"key": "j_hanging_chad"}]},
    }

    assert bot.rearrange_hand(state, [1, 2]) == [1, 2, 0]


def test_rearrange_hand_skips_normal_hand_policy(monkeypatch):
    monkeypatch.setitem(bot.PARAMS, "rearrange_for_effects", False)
    state = {
        "hand": {"cards": [card("A", "H"), card("K", "H"), card("Q", "H")]},
        "jokers": {"cards": [{"key": "j_hanging_chad"}]},
    }

    assert bot.rearrange_hand(state, [0, 1]) is None


def test_step_handles_each_normal_game_state(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    monkeypatch.setitem(bot.PARAMS, "skip_blinds", False)

    bot.step({"state": "BLIND_SELECT"})
    bot.step({"state": "ROUND_EVAL"})
    bot.step({"state": "SMODS_BOOSTER_OPENED", "pack": {"cards": []}})

    assert calls == [
        ("select", None),
        ("cash_out", None),
        ("pack", {"skip": True}),
    ]


def test_consumable_target_counts_cover_1_2_and_3_targets():
    assert bot.consumable_target_count({"key": "c_lovers", "set": "TAROT"}) == 1
    assert bot.consumable_target_count({"key": "c_magician", "set": "TAROT"}) == 2
    assert bot.consumable_target_count({"key": "c_star", "set": "TAROT"}) == 3
    assert bot.consumable_target_count({"key": "c_talisman", "set": "SPECTRAL"}) == 1


def test_unsupported_consumable_is_not_sent(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_unknown", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H")]},
    }

    assert bot.use_consumable(state) == state
    assert calls == []


def test_three_target_consumable_use_uses_three_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_star", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H"), card("Q", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0, "cards": [0, 1, 2]})]


def test_pack_uses_targets_not_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "c_star", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H"), card("Q", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0, "targets": [0, 1, 2]})]


def test_pack_unsupported_card_is_skipped(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "c_unknown", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"skip": True})]


def test_play_hand_recomputes_play_and_discard_after_rearrange(monkeypatch):
    monkeypatch.setitem(bot.PARAMS, "rearrange_for_effects", True)
    original = {"cards": [card("2", "C"), card("K", "H"), card("Q", "D")]}
    updated = {"cards": [card("K", "H"), card("Q", "D"), card("2", "C")]}
    state = {"state": "SELECTING_HAND", "hand": original, "jokers": {"cards": [{"key": "j_hanging_chad"}]}}
    calls = []
    decisions = iter([
        ([1, 2], [0]),
        ([0, 1], []),
    ])
    monkeypatch.setattr(bot, "decide", lambda hand, state: next(decisions))

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "rearrange":
            return {"state": "SELECTING_HAND", "hand": updated, "jokers": {"cards": [{"key": "j_hanging_chad"}]}}
        return {}

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.play_hand(state)

    assert calls == [
        ("rearrange", {"hand": [1, 2, 0]}),
        ("play", {"cards": [0, 1]}),
    ]


def test_up_to_target_consumable_uses_available_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_strength", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0, "cards": [0, 1]})]


def test_insufficient_exact_targets_pack_is_skipped(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "c_death", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"skip": True})]


def test_planet_pack_card_is_selected_without_targets(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "c_mercury", "set": "PLANET"}]},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


def test_ankh_is_used_without_cards_when_preconditions_are_met(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_ankh", "set": "SPECTRAL"}]},
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0})]


def test_hex_is_used_without_cards_when_preconditions_are_met(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_hex", "set": "SPECTRAL"}]},
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0})]


def test_ankh_is_not_used_without_jokers(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_ankh", "set": "SPECTRAL"}]},
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == []


def test_ankh_is_used_with_joker_when_slots_are_full(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_ankh", "set": "SPECTRAL"}]},
        "jokers": {
            "cards": [card("A", "H", key=f"j_{index}") for index in range(5)],
            "count": 5,
            "limit": 5,
        },
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0})]


def test_hex_is_not_used_when_all_jokers_have_editions(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "consumables": {"cards": [{"key": "c_hex", "set": "SPECTRAL"}]},
        "jokers": {
            "cards": [card("A", "H", key="j_joker", edition="POLYCHROME")],
            "count": 1,
            "limit": 5,
        },
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == []


def test_ankh_pack_selection_has_no_targets(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "c_ankh", "set": "SPECTRAL"}]},
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


def test_shop_returns_opened_pack_state(monkeypatch):
    state = {
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "consumables": {"cards": [], "count": 0, "limit": 2},
        "packs": {
            "cards": [{"key": "p_arcana_normal_1", "cost": {"buy": 4}}],
        },
        "shop": {"cards": []},
        "vouchers": {"cards": []},
        "money": 10,
        "round": {"reroll_cost": 5},
    }
    opened = {
        "state": "SMODS_BOOSTER_OPENED",
        "pack": {"cards": [{"key": "c_fool", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H")]},
    }
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "buy":
            return opened
        return opened

    monkeypatch.setattr(bot, "rpc", fake_rpc)

    assert bot.shop(state) == opened
    assert calls == [("buy", {"pack": 0})]


def test_pack_selects_joker_card_when_room(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "j_joker", "set": "JOKER"}]},
        "jokers": {"cards": [], "count": 0, "limit": 5},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


def test_pack_selects_negative_joker_when_slots_are_full(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {
            "cards": [
                card("A", "H", key="j_negative", edition="NEGATIVE"),
            ],
        },
        "jokers": {
            "cards": [card("A", "H", key=f"j_{index}") for index in range(5)],
            "count": 5,
            "limit": 5,
        },
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


def test_pack_skips_full_joker_slots_then_selects_standard_card(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {
            "cards": [
                {"key": "j_joker", "set": "JOKER"},
                {"key": "H_A", "set": "DEFAULT"},
            ]
        },
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 1},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 1})]


def test_pack_skips_full_joker_slots_when_no_other_card(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "j_joker", "set": "JOKER"}]},
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 1},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"skip": True})]


def test_pack_selects_standard_card(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {"cards": [{"key": "S_K", "set": "DEFAULT"}]},
        "jokers": {"cards": [], "count": 0, "limit": 5},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


def test_pack_attempts_later_card_after_unsuitable_first(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    state = {
        "pack": {
            "cards": [
                {"key": "c_death", "set": "TAROT"},
                {"key": "j_joker", "set": "JOKER"},
            ]
        },
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 1})]


def test_boss_blind_is_never_skipped(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    monkeypatch.setitem(bot.PARAMS, "skip_blinds", True)
    state = {
        "blinds": {
            "boss": {"type": "Boss", "status": "SELECT", "name": "The Wall"},
        }
    }

    bot.blind_action(state)

    assert calls == [("select", None)]


def test_blind_statuses_other_than_select_are_not_skipped(monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "rpc", lambda method, params=None: calls.append((method, params)) or {})
    monkeypatch.setitem(bot.PARAMS, "skip_blinds", True)
    for status in ("SKIPPED", "UPCOMING", "DEFEATED", "CURRENT"):
        state = {
            "blinds": {
                "small": {"type": "Small", "status": status, "name": "Small Blind"},
            }
        }
        bot.blind_action(state)

    assert calls == [("select", None)] * 4


def test_shop_consumable_sell_rechecks_fresh_indices(monkeypatch):
    calls = []
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    state = {
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "consumables": {
            "cards": [{"key": "c_fool", "set": "TAROT"}],
            "count": 1,
            "limit": 1,
        },
        "shop": {"cards": []},
        "vouchers": {"cards": []},
        "money": 20,
        "round": {"reroll_cost": 5},
    }

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "sell":
            state["consumables"] = {"cards": [], "count": 0, "limit": 1}
            return state
        if method == "next_round":
            return state
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.shop(state)

    assert calls == [("sell", {"consumable": 0}), ("next_round", None)]
