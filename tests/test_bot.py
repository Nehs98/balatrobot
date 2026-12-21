import csv
import json
import re
from types import SimpleNamespace

import pytest

from balatrobot import bot


def card(
    rank,
    suit,
    *,
    key=None,
    cost=None,
    edition=None,
    enhancement=None,
    seal=None,
    debuffed=False,
):
    return {
        "key": key,
        "set": "JOKER" if key else "DEFAULT",
        "value": {"rank": rank, "suit": suit, "effect": "effect"},
        "modifier": {
            "edition": edition,
            "enhancement": enhancement,
            "seal": seal,
            "rental": False,
            "eternal": False,
        },
        "state": {"debuff": debuffed},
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


@pytest.mark.parametrize(
    ("cards", "expected"),
    [
        ([("9", "H"), ("9", "H"), ("9", "H"), ("9", "H"), ("9", "H")], "flush five"),
        ([("8", "H"), ("8", "H"), ("8", "H"), ("K", "H"), ("K", "H")], "flush house"),
        (
            [("9", "H"), ("9", "D"), ("9", "C"), ("9", "S"), ("9", "H")],
            "five of a kind",
        ),
        (
            [("2", "H"), ("3", "H"), ("4", "H"), ("5", "H"), ("6", "H")],
            "straight flush",
        ),
        (
            [("8", "H"), ("8", "D"), ("8", "C"), ("8", "S"), ("K", "H")],
            "four of a kind",
        ),
        ([("8", "H"), ("8", "D"), ("8", "C"), ("K", "S"), ("K", "H")], "full house"),
        ([("2", "H"), ("5", "H"), ("7", "H"), ("9", "H"), ("K", "H")], "flush"),
        ([("2", "H"), ("3", "D"), ("4", "C"), ("5", "S"), ("6", "H")], "straight"),
        (
            [("8", "H"), ("8", "D"), ("8", "C"), ("K", "S"), ("Q", "H")],
            "three of a kind",
        ),
        ([("8", "H"), ("8", "D"), ("K", "C"), ("K", "S"), ("A", "H")], "two pair"),
        ([("8", "H"), ("8", "D"), ("K", "C"), ("Q", "S"), ("2", "H")], "pair"),
        ([("A", "H"), ("K", "D"), ("9", "C"), ("6", "S"), ("3", "H")], "high card"),
    ],
)
def test_best_hand_recognizes_every_standard_type(cards, expected):
    hand = [card(rank, suit) for rank, suit in cards]

    name, _, _ = bot.best_hand(hand)

    assert name == expected


def test_secret_hand_priority_precedes_existing_hands():
    hand = [card("8", suit) for suit in ("H", "D", "C", "S", "H")] + [
        card(rank, "S") for rank in ("2", "3", "4", "5", "6")
    ]

    assert bot.best_hand(hand)[0] == "five of a kind"

    hand = (
        [card("8", "H") for _ in range(3)]
        + [card("8", "D"), card("8", "C")]
        + [card("K", "H") for _ in range(3)]
    )

    assert bot.best_hand(hand)[0] == "flush house"

    hand = [card("9", "H") for _ in range(5)] + [
        card(rank, "S") for rank in ("2", "3", "4", "5", "6")
    ]

    assert bot.best_hand(hand)[0] == "flush five"


def test_five_of_a_kind_also_matches_four_of_a_kind_finder():
    hand = [card("8", suit) for suit in ("H", "D", "C", "S", "H")]

    indices = bot.find_four_of_a_kind(hand)
    assert indices is not None
    assert len(indices) == 4
    assert bot.best_hand(hand)[0] == "five of a kind"


def test_wild_card_completes_flush_and_straight_flush():
    flush = [
        card("2", "H"),
        card("5", "H"),
        card("7", "H"),
        card("9", "H"),
        card("K", "D", enhancement="WILD"),
    ]
    straight_flush = [
        card("2", "H"),
        card("3", "H"),
        card("4", "H"),
        card("5", "H"),
        card("6", "D", enhancement="WILD"),
    ]

    assert bot.best_hand(flush)[0] == "flush"
    assert bot.best_hand(straight_flush)[0] == "straight flush"


def test_four_fingers_recognizes_four_card_straights_and_flushes():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}

    assert (
        bot.best_hand(
            [card("2", "H"), card("3", "D"), card("4", "C"), card("5", "S")],
            state,
        )[0]
        == "straight"
    )
    assert (
        bot.best_hand(
            [card("2", "H"), card("5", "H"), card("7", "H"), card("9", "H")],
            state,
        )[0]
        == "flush"
    )
    assert (
        bot.best_hand(
            [card("2", "H"), card("3", "H"), card("4", "H"), card("5", "H")],
            state,
        )[0]
        == "straight flush"
    )
    duplicate_rank = [
        card("2", "H"),
        card("3", "D"),
        card("4", "C"),
        card("5", "S"),
        card("5", "H"),
    ]

    assert bot.best_hand(duplicate_rank, state)[0] == "straight"


def test_four_fingers_allows_four_suit_flush_five_and_flush_house():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    flush_five = [
        card("9", "H"),
        card("9", "H"),
        card("9", "H"),
        card("9", "D", enhancement="WILD"),
        card("9", "C"),
    ]
    flush_house = [
        card("8", "H"),
        card("8", "H"),
        card("8", "H"),
        card("K", "H"),
        card("K", "D"),
    ]

    assert bot.best_hand(flush_five, state)[0] == "flush five"
    assert bot.find_flush_five(flush_five) is None
    assert bot.find_flush_five(flush_five[:4], state) is None
    indices = bot.find_flush_five(flush_five, state)
    assert indices is not None
    assert len(indices) == 5
    assert bot.best_hand(flush_house, state)[0] == "flush house"


def test_four_fingers_flush_five_requires_four_matching_suits():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    hand = [card("9", suit) for suit in ("H", "H", "H", "D", "C")]

    assert bot.find_flush_five(hand, state) is None
    assert bot.best_hand(hand, state)[0] == "five of a kind"

    state["jokers"]["cards"].append(card("A", "H", key="j_smeared"))
    indices = bot.find_flush_five(hand, state)
    assert indices is not None
    assert set(indices) == set(range(5))


@pytest.mark.parametrize(
    ("ranks", "expected"),
    [
        (("2", "2", "2", "3", "4", "5"), {"2", "3", "4", "5"}),
        (("A", "A", "2", "3", "4"), {"A", "2", "3", "4"}),
    ],
)
def test_four_fingers_straight_selects_one_card_per_rank(ranks, expected):
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    hand = [card(rank, "H") for rank in ranks]

    indices = bot.find_straight(hand, state)

    assert indices is not None
    assert len(indices) == 4
    assert {hand[i]["value"]["rank"] for i in indices} == expected


def test_four_fingers_straight_flush_selects_one_card_per_rank():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    hand = [card(rank, "H") for rank in ("A", "A", "2", "3", "4")]

    indices = bot.find_straight_flush(hand, state)

    assert indices is not None
    assert len(indices) == 4
    assert {hand[i]["value"]["rank"] for i in indices} == {"A", "2", "3", "4"}


def test_four_fingers_combines_overlapping_straight_and_flush_sets():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    hand = [
        card("2", "H"),
        card("3", "H"),
        card("4", "H"),
        card("5", "D"),
        card("6", "H"),
    ]

    indices = bot.find_straight_flush(hand, state)
    assert indices is not None
    assert set(indices) == set(range(5))
    assert bot.best_hand(hand, state)[0] == "straight flush"
    assert bot.find_straight_flush(hand) is None


@pytest.mark.parametrize(
    ("hand", "extra_jokers"),
    [
        (
            [
                card("A", "H"),
                card("2", "H"),
                card("3", "H"),
                card("4", "D"),
                card("7", "H"),
            ],
            [],
        ),
        (
            [
                card("2", "H"),
                card("4", "H"),
                card("6", "H"),
                card("8", "D"),
                card("T", "H"),
            ],
            ["j_shortcut"],
        ),
        (
            [
                card("2", "H"),
                card("3", "H"),
                card("4", "S", enhancement="WILD"),
                card("5", "D"),
                card("7", "H"),
            ],
            [],
        ),
        (
            [
                card("2", "H"),
                card("3", "D"),
                card("4", "H"),
                card("5", "S"),
                card("7", "D"),
            ],
            ["j_smeared"],
        ),
    ],
)
def test_four_fingers_combines_subsets_with_special_rules(hand, extra_jokers):
    state = {
        "jokers": {
            "cards": [
                card("A", "H", key=key) for key in ["j_four_fingers", *extra_jokers]
            ],
        },
    }

    indices = bot.find_straight_flush(hand, state)
    draw = bot.straight_flush_draw(hand, state)
    assert indices is not None
    assert draw is not None
    assert set(indices) == set(range(5))
    assert set(draw) == set(range(5))


def test_four_fingers_does_not_combine_sets_requiring_more_than_five_cards():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    hand = [
        card("2", "C"),
        card("3", "D"),
        card("4", "C"),
        card("5", "D"),
        card("8", "H"),
        card("J", "H"),
        card("K", "H"),
        card("A", "H"),
    ]

    assert bot.find_straight(hand, state)
    assert bot.find_flush(hand, state)
    assert bot.find_straight_flush(hand, state) is None


def test_four_fingers_and_shortcut_apply_to_straight_draws():
    state = {
        "jokers": {
            "cards": [
                card("A", "H", key="j_four_fingers"),
                card("A", "H", key="j_shortcut"),
            ],
        },
    }
    hand = [
        card("2", "H"),
        card("4", "H"),
        card("6", "H"),
        card("8", "D"),
        card("K", "S"),
    ]

    draw = bot.straight_draw(hand, 4, state)
    flush_draw = bot.straight_flush_draw(hand, state)
    assert draw is not None
    assert flush_draw is not None
    assert set(draw) == {0, 1, 2, 3}
    assert set(flush_draw) == {0, 1, 2, 3}


def test_four_fingers_straight_flush_draw_combines_overlapping_sets():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    hand = [
        card("2", "H"),
        card("3", "H"),
        card("4", "H"),
        card("5", "D"),
        card("6", "H"),
    ]

    draw = bot.straight_flush_draw(hand, state)

    assert set(draw) == set(range(5))
    assert bot.joker_target_keep(hand, ("hand", "straight flush"), state) == set(draw)


def test_four_fingers_straight_flush_draw_does_not_keep_incompatible_sets():
    state = {"jokers": {"cards": [card("A", "H", key="j_four_fingers")]}}
    hand = [
        card("2", "C"),
        card("3", "D"),
        card("4", "C"),
        card("5", "D"),
        card("8", "H"),
        card("J", "H"),
        card("K", "H"),
        card("A", "H"),
    ]

    draw = bot.straight_flush_draw(hand, state)
    held = [hand[i] for i in draw]

    assert len(draw) <= 4
    assert any(
        bot.find_straight_flush(held + [card(rank, suit)], state)
        for rank in bot.RANKS
        for suit in "HDCS"
    )


def test_four_fingers_straight_flush_draw_uses_wild_and_smeared_suits():
    state = {
        "jokers": {
            "cards": [
                card("A", "H", key="j_four_fingers"),
                card("A", "H", key="j_smeared"),
            ],
        },
    }
    hand = [
        card("A", "H"),
        card("2", "D"),
        card("3", "S", enhancement="WILD"),
        card("K", "C"),
    ]

    assert set(bot.straight_flush_draw(hand, state)) == {0, 1, 2}


def test_shortcut_allows_one_rank_gaps_without_wrapping_ace():
    state = {"jokers": {"cards": [card("A", "H", key="j_shortcut")]}}
    hand = [
        card("2", "H"),
        card("4", "D"),
        card("5", "C"),
        card("7", "S"),
        card("9", "H"),
    ]
    wrapping = [
        card("K", "H"),
        card("A", "D"),
        card("2", "C"),
        card("3", "S"),
        card("4", "H"),
    ]

    assert bot.best_hand(hand, state)[0] == "straight"
    assert bot.best_hand(wrapping, state)[0] == "high card"


def test_smeared_joker_groups_suits_for_flush_hands():
    state = {"jokers": {"cards": [card("A", "H", key="j_smeared")]}}
    flush = [
        card("2", "H"),
        card("5", "D"),
        card("7", "H"),
        card("9", "D"),
        card("K", "H"),
    ]
    straight_flush = [
        card("2", "H"),
        card("3", "D"),
        card("4", "H"),
        card("5", "D"),
        card("6", "H"),
    ]
    flush_house = [
        card("8", "H"),
        card("8", "D"),
        card("8", "H"),
        card("K", "D"),
        card("K", "H"),
    ]
    flush_five = [card("9", suit) for suit in ("H", "D", "H", "D", "H")]

    assert bot.best_hand(flush, state)[0] == "flush"
    assert bot.best_hand(straight_flush, state)[0] == "straight flush"
    assert bot.best_hand(flush_house, state)[0] == "flush house"
    assert bot.best_hand(flush_five, state)[0] == "flush five"


def test_debuffed_four_fingers_does_not_change_hand_size():
    state = {
        "jokers": {
            "cards": [card("A", "H", key="j_four_fingers", debuffed=True)],
        },
    }
    hand = [card("2", "H"), card("3", "D"), card("4", "C"), card("5", "S")]

    assert bot.best_hand(hand, state)[0] == "high card"


def test_wild_card_counts_for_suit_joker_targets():
    hand = [
        card("2", "H"),
        card("5", "H"),
        card("K", "D", enhancement="WILD"),
        card("9", "S"),
    ]
    state = {"jokers": {"cards": [{"key": "j_lusty_joker"}]}}

    assert bot.joker_hand_target(hand, state) == ("suit", "H")
    assert bot.joker_target_keep(hand, ("suit", "H")) == {0, 1, 2}


def test_debuffed_suit_joker_does_not_change_card_target():
    hand = [card("2", "H"), card("5", "H"), card("9", "H")]
    state = {
        "jokers": {
            "cards": [
                card("A", "H", key="j_lusty_joker", debuffed=True),
            ],
        },
    }

    assert bot.joker_hand_target(hand, state) is None


def test_debuffed_wild_keeps_its_original_suit():
    hand = [
        card("2", "H"),
        card("5", "H"),
        card("7", "H"),
        card("9", "H"),
        card("K", "D", enhancement="WILD", debuffed=True),
    ]

    assert bot.best_hand(hand)[0] == "high card"


def test_stone_card_does_not_count_as_rank_or_suit():
    hand = [
        card("2", "H"),
        card("5", "H"),
        card("7", "H"),
        card("9", "H"),
        {
            "value": {"effect": "Stone Card"},
            "modifier": {"enhancement": "STONE"},
            "state": {"debuff": False},
        },
    ]

    assert bot.best_hand(hand)[0] == "high card"


@pytest.mark.parametrize("debuffed", [False, True])
def test_decide_plays_scoring_stone_cards_with_their_hand(debuffed):
    hand = [
        card("K", "H"),
        card("2", "D", enhancement="STONE", debuffed=debuffed),
        card("3", "C"),
        card("5", "S"),
        card("7", "H"),
    ]

    play, _ = bot.decide(hand, {"round": {"discards_left": 1}})

    assert 1 in play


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


def psychic_state(discards=0):
    return {
        "blinds": {
            "boss": {
                "type": "BOSS",
                "status": "CURRENT",
                "name": "The Psychic",
                "effect": "Must play 5 cards",
                "score": 1000,
            },
        },
        "round": {"chips": 0, "hands_left": 2, "discards_left": discards},
    }


def test_psychic_plays_five_even_when_short_hand_reaches_target():
    hand = [
        card("A", "H"),
        card("A", "D"),
        card("2", "C"),
        card("5", "S"),
        card("8", "H"),
        card("K", "D"),
    ]
    state = psychic_state(discards=1)
    state["blinds"]["boss"]["score"] = 20
    state["hands"] = {"Pair": {"chips": 10, "mult": 2}}

    play, discard = bot.decide(hand, state)

    assert len(play) == len(set(play)) == 5
    assert {0, 1}.issubset(play)
    assert discard == []


def test_psychic_chooses_best_legal_five_card_hand():
    hand = [
        card("2", "H"),
        card("2", "D"),
        card("2", "C"),
        card("K", "H"),
        card("K", "D"),
        card("K", "C"),
        card("K", "S"),
    ]

    play, discard = bot.decide(hand, psychic_state())

    assert len(play) == 5
    assert {3, 4, 5, 6}.issubset(play)
    assert bot.best_hand([hand[i] for i in play])[0] == "four of a kind"
    assert discard == []


def test_psychic_keeps_steel_card_held_when_selecting_filler():
    hand = [
        card("A", "H"),
        card("A", "D"),
        card("2", "C"),
        card("5", "S"),
        card("8", "H"),
        card("K", "D", enhancement="STEEL"),
    ]
    state = psychic_state()
    state["hands"] = {"Pair": {"chips": 10, "mult": 2}}

    play, discard = bot.decide(hand, state)

    assert len(play) == 5
    assert 5 not in play
    assert discard == []


def test_play_hand_sends_five_cards_against_psychic(monkeypatch):
    state = psychic_state()
    state.update(
        state="SELECTING_HAND",
        hand={
            "cards": [
                card("A", "H"),
                card("A", "D"),
                card("2", "C"),
                card("5", "S"),
                card("8", "H"),
                card("K", "D"),
            ]
        },
    )
    calls = []
    monkeypatch.setattr(bot, "use_held_planets", lambda current: current)
    monkeypatch.setattr(bot, "use_consumable", lambda current: current)
    monkeypatch.setattr(bot, "rearrange_hand", lambda current, play: None)
    monkeypatch.setattr(
        bot, "rpc", lambda method, params: calls.append((method, params))
    )

    bot.play_hand(state)

    assert calls[0][0] == "play"
    assert len(set(calls[0][1]["cards"])) == 5


def test_psychic_discards_when_too_few_cards_but_never_plays_short():
    hand = [card("A", "H"), card("K", "D"), card("8", "C"), card("5", "S")]

    play, discard = bot.decide(hand, psychic_state(discards=1))

    assert play == []
    assert discard
    with pytest.raises(RuntimeError, match="requires five cards"):
        bot.decide(hand, psychic_state())


def test_unconstrained_play_can_use_fewer_than_five_cards():
    hand = [
        card("A", "H"),
        card("A", "D"),
        card("2", "C"),
        card("5", "S"),
        card("8", "H"),
    ]
    state = {
        "blinds": [{"type": "SMALL", "status": "CURRENT", "score": 20}],
        "hands": {"Pair": {"chips": 10, "mult": 2}},
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
    }

    play, discard = bot.decide(hand, state)

    assert set(play) == {0, 1}
    assert discard == []


def test_unsupported_current_boss_falls_back_and_is_reported(capsys):
    state = psychic_state()
    state["blinds"]["boss"].update(
        name="The Eye", effect="No repeat hand types this round"
    )
    hand = [card("A", "H"), card("2", "D")]

    assert bot.decide(hand, state) == bot.decide_unconstrained(hand, state)
    assert "Unsupported active boss blind: 'The Eye'" in capsys.readouterr().out


@pytest.mark.parametrize("as_list", [False, True])
def test_psychic_identifiers_are_case_insensitive(as_list):
    state = psychic_state()
    boss = state["blinds"]["boss"]
    boss.update(
        type="boss",
        status="current",
        name="the psychic",
        effect="must play 5 cards",
        score=20,
    )
    state["hands"] = {"Pair": {"chips": 10, "mult": 2}}
    if as_list:
        state["blinds"] = [boss]
    hand = [
        card("A", "H"),
        card("A", "D"),
        card("2", "C"),
        card("5", "S"),
        card("8", "H"),
    ]

    play, discard = bot.decide(hand, state)

    assert len(play) == 5
    assert discard == []


@pytest.mark.parametrize(
    "blinds",
    [
        None,
        "malformed",
        [{"type": "BOSS", "status": None}],
        [{"type": None, "status": "CURRENT"}],
        [{"type": "OTHER", "status": "CURRENT"}],
        [{"type": "BOSS", "status": "CURRENT", "effect": "Must play 5 cards"}],
        [{"type": "BOSS", "status": "CURRENT", "name": "The Psychic"}],
        [{"type": "BOSS", "status": "CURRENT", "name": "The Psychic", "effect": 5}],
        [{"type": "BOSS", "status": "CURRENT", "name": None, "effect": []}],
        [
            {"type": "BOSS", "status": "CURRENT"},
            {"type": "SMALL", "status": "CURRENT"},
        ],
    ],
)
def test_unidentified_boss_state_falls_back_and_is_reported(blinds, capsys):
    state = {"blinds": blinds, "round": {"discards_left": 0}}
    hand = [card("A", "H"), card("2", "D")]

    assert bot.decide(hand, state) == bot.decide_unconstrained(hand, state)
    assert "using unconstrained decisions" in capsys.readouterr().out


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


def test_decide_plays_when_levelled_hand_reaches_blind():
    hand = [
        card("2", "C"),
        card("4", "D"),
        card("7", "H"),
        card("9", "S"),
        card("K", "H"),
    ]
    state = {
        "hands": {"High Card": {"level": 4, "chips": 10, "mult": 5}},
        "blinds": [{"status": "CURRENT", "score": 110}],
        "round": {"chips": 10, "hands_left": 2, "discards_left": 1},
    }

    play, discard = bot.decide(hand, state)

    assert play == [4]
    assert discard == []


def test_decide_selects_modifier_boosted_hand_that_reaches_blind():
    hand = [
        card("2", "H", edition="POLYCHROME"),
        card("2", "D", edition="POLYCHROME"),
        card("3", "H"),
        card("3", "D"),
        card("4", "H"),
        card("4", "D"),
    ]
    state = {
        "hands": {"Two Pair": {"level": 1, "chips": 100, "mult": 10}},
        "blinds": [{"status": "CURRENT", "score": 2000}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
    }

    play, discard = bot.decide(hand, state)

    assert set(play) == {0, 1, 4, 5}
    assert discard == []


def test_best_scoring_play_accounts_for_supported_joker_effects():
    hand = [
        card("2", "H", edition="POLYCHROME"),
        card("2", "D", edition="POLYCHROME"),
        card("3", "H"),
        card("3", "D"),
        card("4", "H"),
        card("4", "D"),
    ]
    state = {
        "hands": {"Two Pair": {"level": 1, "chips": 100, "mult": 10}},
        "blinds": [{"status": "CURRENT", "score": 2000}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
        "jokers": {"cards": [{"key": "j_joker"}]},
    }

    name, play, made = bot.best_scoring_play(
        hand,
        "two pair",
        [4, 5, 2, 3],
        False,
        state,
    )

    assert name == "two pair"
    assert play == [4, 5, 0, 1]
    assert not made


def test_decide_plays_lower_priority_hand_when_only_it_reaches_blind():
    hand = [
        card("2", "C"),
        card("3", "D"),
        card("4", "H"),
        card("5", "S"),
        card("6", "C"),
    ]
    state = {
        "hands": {
            "Straight": {"level": 1, "chips": 0, "mult": 1},
            "High Card": {"level": 5, "chips": 100, "mult": 10},
        },
        "blinds": [{"status": "CURRENT", "score": 500}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
    }

    play, discard = bot.decide(hand, state)

    assert play == [4]
    assert discard == []


def test_decide_keeps_documented_priority_when_multiple_hands_reach_blind():
    hand = [
        card("2", "C"),
        card("3", "D"),
        card("4", "H"),
        card("5", "S"),
        card("6", "C"),
    ]
    state = {
        "hands": {
            "Straight": {"level": 1, "chips": 100, "mult": 10},
            "High Card": {"level": 5, "chips": 1000, "mult": 10},
        },
        "blinds": [{"status": "CURRENT", "score": 500}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
    }

    play, discard = bot.decide(hand, state)

    assert set(play) == set(range(5))
    assert discard == []


def test_decide_draws_when_current_hand_cannot_reach_blind():
    hand = [
        card("2", "C"),
        card("4", "D"),
        card("7", "H"),
        card("9", "S"),
        card("K", "H"),
    ]
    state = {
        "hands": {"High Card": {"level": 1, "chips": 5, "mult": 1}},
        "blinds": [{"status": "CURRENT", "score": 106}],
        "round": {"chips": 90, "hands_left": 2, "discards_left": 1},
    }

    play, discard = bot.decide(hand, state)

    assert play == [4]
    assert discard == [0, 1]


def test_decide_plays_instead_of_drawing_without_discards():
    hand = [
        card("2", "C"),
        card("4", "D"),
        card("7", "H"),
        card("9", "S"),
        card("K", "H"),
    ]
    state = {
        "hands": {"High Card": {"level": 1, "chips": 5, "mult": 1}},
        "blinds": [{"status": "CURRENT", "score": 500}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 0},
    }

    play, discard = bot.decide(hand, state)

    assert len(play) == 5
    assert discard == []


def test_decide_uses_last_discard_before_final_hand():
    hand = [
        card("2", "C"),
        card("4", "D"),
        card("7", "H"),
        card("9", "S"),
        card("K", "H"),
    ]
    state = {
        "hands": {"High Card": {"level": 1, "chips": 5, "mult": 1}},
        "blinds": [{"status": "CURRENT", "score": 500}],
        "round": {"chips": 0, "hands_left": 1, "discards_left": 1},
    }

    play, discard = bot.decide(hand, state)

    assert play == [4]
    assert discard == [0, 1]


@pytest.mark.parametrize(
    ("playing_modifiers", "held_modifiers", "expected"),
    [
        ({"enhancement": "BONUS"}, {}, 92),
        ({"enhancement": "MULT"}, {}, 96),
        ({"enhancement": "GLASS"}, {}, 64),
        ({"enhancement": "LUCKY"}, {}, 96),
        ({"enhancement": "GOLD"}, {}, 32),
        ({"edition": "FOIL"}, {}, 132),
        ({"edition": "HOLO"}, {}, 192),
        ({"edition": "POLYCHROME"}, {}, 48),
        ({"edition": "NEGATIVE"}, {}, 32),
        ({"seal": "RED"}, {}, 54),
        ({"seal": "GOLD"}, {}, 32),
        ({"seal": "BLUE"}, {}, 32),
        ({"seal": "PURPLE"}, {}, 32),
        ({}, {"enhancement": "STEEL"}, 48),
    ],
)
def test_estimated_hand_score_uses_playing_card_modifiers(
    playing_modifiers,
    held_modifiers,
    expected,
):
    hand = [
        card("A", "H", **playing_modifiers),
        card("2", "D", **held_modifiers),
    ]
    state = {
        "hands": {"High Card": {"level": 2, "chips": 5, "mult": 2}},
        "blinds": [{"status": "CURRENT", "score": 1000}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
    }

    assert bot.estimated_hand_score(hand, "high card", [0], state) == expected


@pytest.mark.parametrize(("stone_debuffed", "expected"), [(False, 132), (True, 32)])
def test_estimated_hand_score_respects_stone_card_debuff(stone_debuffed, expected):
    hand = [
        card("A", "H"),
        card("2", "D", enhancement="STONE", debuffed=stone_debuffed),
        card("K", "S", enhancement="BONUS", edition="FOIL", debuffed=True),
    ]
    state = {
        "hands": {"High Card": {"level": 2, "chips": 5, "mult": 2}},
        "blinds": [{"status": "CURRENT", "score": 1000}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
    }

    assert bot.estimated_hand_score(hand, "high card", [0, 1, 2], state) == expected


def test_lucky_expected_mult_does_not_count_as_guaranteed_blind_score():
    hand = [
        card("A", "H", enhancement="LUCKY"),
        card("K", "D"),
        card("Q", "C"),
        card("9", "S"),
        card("2", "H"),
    ]
    state = {
        "hands": {"High Card": {"level": 1, "chips": 0, "mult": 1}},
        "blinds": [{"status": "CURRENT", "score": 50}],
        "round": {"chips": 0, "hands_left": 2, "discards_left": 1},
    }

    assert bot.estimated_hand_score(hand, "high card", [0], state) == 55
    assert not bot.blind_is_reached(hand, "high card", [0], state)
    _, discard = bot.decide(hand, state)
    assert discard


def test_estimated_hand_score_includes_supported_joker_mult():
    hand = [card("2", "H"), card("2", "D")]
    state = {
        "hands": {"Pair": {"level": 1, "chips": 0, "mult": 1}},
        "blinds": [{"status": "CURRENT", "score": 1000}],
        "round": {"chips": 0},
        "jokers": {"cards": [card("A", "H", key="j_jolly")]},
    }

    assert bot.estimated_hand_score(hand, "pair", [0, 1], state) == 36


def test_mad_joker_requires_two_distinct_pair_ranks():
    state = {
        "hands": {
            "Full House": {"level": 1, "chips": 0, "mult": 1},
            "Two Pair": {"level": 1, "chips": 0, "mult": 1},
        },
        "blinds": [{"status": "CURRENT", "score": 1000}],
        "round": {"chips": 0},
        "jokers": {"cards": [card("A", "H", key="j_mad")]},
    }
    full_house = [
        card("8", "H"),
        card("8", "D"),
        card("8", "C"),
        card("K", "S"),
        card("K", "H"),
    ]
    two_pair = [
        card("8", "H"),
        card("8", "D"),
        card("K", "S"),
        card("K", "H"),
    ]

    assert (
        bot.estimated_hand_score(full_house, "full house", list(range(5)), state) == 44
    )
    assert bot.estimated_hand_score(two_pair, "two pair", list(range(4)), state) == 396


def test_estimated_hand_score_declines_unmodeled_joker_effects():
    hand = [card("A", "H")]
    state = {
        "hands": {"High Card": {"level": 1, "chips": 0, "mult": 1}},
        "blinds": [{"status": "CURRENT", "score": 1000}],
        "round": {"chips": 0},
        "jokers": {"cards": [card("A", "H", key="j_lusty_joker")]},
    }

    assert bot.estimated_hand_score(hand, "high card", [0], state) is None


def test_discard_prioritizes_purple_seal_and_preserves_scoring_modifiers():
    hand = [
        card("A", "H"),
        card("A", "D"),
        card("2", "C", seal="GOLD"),
        card("3", "C", seal="PURPLE"),
        card("4", "C"),
        card("5", "C"),
        card("6", "C"),
        card("7", "C"),
        card("2", "S", enhancement="STONE", debuffed=True),
    ]

    discard = bot.junk_cards(hand, {0, 1})

    assert discard[0] == 3
    assert 2 not in discard
    assert 8 not in discard


def test_joker_replacement_requires_a_quality_improvement(monkeypatch):
    monkeypatch.setitem(bot.PARAMS, "reroll_reserve", 0)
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


def test_joker_replacement_uses_sale_proceeds_but_respects_affordability(monkeypatch):
    monkeypatch.setitem(bot.PARAMS, "reroll_reserve", 0)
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


def test_joker_replacement_picks_best_upgrade_then_lowest_price(monkeypatch):
    monkeypatch.setitem(bot.PARAMS, "reroll_reserve", 0)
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
            lambda options, name=name: next(
                option for option in options if option[0] == name
            ),
        )

        assert bot.tweak(dict(bot.PARAMS))[name] == 3


def test_load_best_recalculates_score_for_old_parameter_schema(tmp_path, monkeypatch):
    best_file = tmp_path / "best_params.json"
    best_file.write_text(
        json.dumps(
            {
                "params": {"keep_high_cards": 3, "max_joker_price": 7},
                "score": 9.75,
            }
        )
    )
    monkeypatch.setattr(bot, "BEST_FILE", best_file)

    params, score = bot.load_best()

    assert params["max_joker_price"] == 7
    assert params["joker_synergy_bonus"] == bot.PARAMS["joker_synergy_bonus"]
    assert score is None


def test_load_best_discards_retired_tuning_parameters(tmp_path, monkeypatch):
    best_file = tmp_path / "best_params.json"
    best_file.write_text(
        json.dumps(
            {
                "params": {"keep_high_cards": 4, "shop_full_buffoon_penalty": 8},
                "score": 9.75,
            }
        )
    )
    monkeypatch.setattr(bot, "BEST_FILE", best_file)

    params, score = bot.load_best()

    assert params["keep_high_cards"] == 4
    assert "shop_full_buffoon_penalty" not in params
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
        "state": "SELECTING_HAND",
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


def test_planet_use_defers_rejection_and_retries_on_next_hand(monkeypatch, capsys):
    planet = {"set": "PLANET", "key": "c_mars", "label": "Mars"}
    state = {"state": "SELECTING_HAND", "consumables": {"cards": [planet]}}
    after_use = {"state": "SELECTING_HAND", "consumables": {"cards": []}}
    responses = iter(
        [
            {
                "error": {
                    "code": -32003,
                    "data": {"name": "NOT_ALLOWED"},
                    "message": "Consumable 'Mars' cannot be used at this time",
                }
            },
            {"result": after_use},
        ]
    )
    calls = []

    def fake_post(url, json, timeout):
        calls.append(json)
        return SimpleNamespace(json=lambda: next(responses))

    monkeypatch.setattr(bot.requests, "post", fake_post)

    assert bot.use_held_planets(state) == state
    assert "Deferring planet" in capsys.readouterr().out
    assert bot.use_held_planets(state) == after_use
    assert [call["params"] for call in calls] == [{"consumable": 0}] * 2


def test_planet_use_tries_later_planets_after_rejection(monkeypatch):
    mars = {"set": "PLANET", "key": "c_mars", "label": "Mars"}
    jupiter = {"set": "PLANET", "key": "c_jupiter", "label": "Jupiter"}
    state = {"state": "SELECTING_HAND", "consumables": {"cards": [mars, jupiter]}}
    after_use = {"state": "SELECTING_HAND", "consumables": {"cards": [mars]}}
    responses = iter(
        [
            {
                "error": {
                    "code": -32003,
                    "data": {"name": "NOT_ALLOWED"},
                    "message": "Consumable 'Mars' cannot be used at this time",
                }
            },
            {"result": after_use},
        ]
    )
    calls = []

    def fake_post(url, json, timeout):
        calls.append(json)
        return SimpleNamespace(json=lambda: next(responses))

    monkeypatch.setattr(bot.requests, "post", fake_post)

    assert bot.use_held_planets(state) == after_use
    assert [call["params"] for call in calls] == [
        {"consumable": 0},
        {"consumable": 1},
    ]


@pytest.mark.parametrize(
    "error",
    [
        {"code": -32003, "data": {"name": "NOT_ALLOWED"}, "message": "Other error"},
        {
            "code": -32001,
            "data": {"name": "BAD_REQUEST"},
            "message": "Consumable 'Mars' cannot be used at this time",
        },
        {
            "code": -32003,
            "data": {"name": "NOT_ALLOWED"},
            "message": "Consumable 'Jupiter' cannot be used at this time",
        },
    ],
)
def test_planet_use_propagates_other_rpc_errors(monkeypatch, error):
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"set": "PLANET", "label": "Mars"}]},
    }
    monkeypatch.setattr(
        bot.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(json=lambda: {"error": error}),
    )

    with pytest.raises(RuntimeError, match=re.escape(error["message"])) as raised:
        bot.use_held_planets(state)

    assert vars(raised.value)["rpc_error"] == error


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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )

    bot.blind_action({"blinds": {"small": {"type": "SMALL", "status": "SELECT"}}})

    assert calls == [("select", None)]


def test_blind_skip_calls_skip_for_selected_small_blind(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    monkeypatch.setitem(bot.PARAMS, "skip_blinds", True)
    state = {"blinds": {"small": {"type": "SMALL", "status": "SELECT"}}}

    bot.blind_action(state)

    assert calls == [("skip", None)]


def test_shop_options_include_affordable_packs():
    state = {
        "money": 14,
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SMODS_BOOSTER_OPENED",
        "pack": {"cards": [{"key": "c_magician", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0, "targets": [0, 1]})]


def test_pack_selection_can_skip(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )

    bot.pack_action({"state": "SMODS_BOOSTER_OPENED", "pack": {"cards": []}})

    assert calls == [("pack", {"skip": True})]


def test_targeted_consumable_use_uses_cards_argument(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"key": "c_magician", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0, "cards": [0, 1]})]


def test_untargeted_consumable_use_does_not_add_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {
            "cards": [{"key": "c_fool", "set": "TAROT"}],
            "count": 1,
            "limit": 2,
        },
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0})]


@pytest.mark.parametrize(
    ("key", "label", "expected_params"),
    [
        ("c_high_priestess", "The High Priestess", {"consumable": 0}),
        ("c_lovers", "The Lovers", {"consumable": 0, "cards": [0]}),
    ],
)
def test_consumable_use_defers_rejection_and_retries(
    monkeypatch, capsys, key, label, expected_params
):
    held = {"key": key, "label": label, "set": "TAROT"}
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [held], "count": 1, "limit": 2},
        "hand": {"cards": [card("A", "H")]},
    }
    after_use = {"state": "SELECTING_HAND", "consumables": {"cards": []}}
    responses = iter(
        [
            {
                "error": {
                    "code": -32003,
                    "data": {"name": "NOT_ALLOWED"},
                    "message": f"Consumable '{label}' cannot be used at this time",
                }
            },
            {"result": state},
            {"result": after_use},
        ]
    )
    calls = []

    def fake_post(url, json, timeout):
        calls.append((json["method"], json["params"]))
        return SimpleNamespace(json=lambda: next(responses))

    monkeypatch.setattr(bot.requests, "post", fake_post)

    assert bot.use_consumable(state) == state
    assert "Deferring consumable" in capsys.readouterr().out
    assert bot.use_consumable(state) == after_use
    assert calls == [
        ("use", expected_params),
        ("gamestate", {}),
        ("use", expected_params),
    ]


def test_consumable_use_refreshes_state_after_rejection(monkeypatch):
    state = {
        "state": "SELECTING_HAND",
        "consumables": {
            "cards": [
                {
                    "key": "c_high_priestess",
                    "label": "The High Priestess",
                    "set": "TAROT",
                },
                {"key": "c_lovers", "label": "The Lovers", "set": "TAROT"},
            ],
            "count": 2,
            "limit": 3,
        },
        "hand": {"cards": [card("A", "H")]},
    }
    refreshed = {"state": "ROUND_EVAL"}
    responses = iter(
        [
            {
                "error": {
                    "code": -32003,
                    "data": {"name": "NOT_ALLOWED"},
                    "message": "Consumable 'The High Priestess' cannot be used at this time",
                }
            },
            {"result": refreshed},
        ]
    )
    calls = []

    def fake_post(url, json, timeout):
        calls.append((json["method"], json["params"]))
        return SimpleNamespace(json=lambda: next(responses))

    monkeypatch.setattr(bot.requests, "post", fake_post)

    assert bot.use_consumable(state) == refreshed
    assert calls == [("use", {"consumable": 0}), ("gamestate", {})]


def test_play_hand_stops_if_refreshed_state_changed(monkeypatch):
    refreshed = {"state": "ROUND_EVAL"}
    monkeypatch.setattr(bot, "use_held_planets", lambda state: state)
    monkeypatch.setattr(bot, "use_consumable", lambda state: refreshed)

    assert bot.play_hand({"state": "SELECTING_HAND"}) == refreshed


@pytest.mark.parametrize(
    "error",
    [
        {"code": -32003, "data": {"name": "NOT_ALLOWED"}, "message": "Other error"},
        {
            "code": -32003,
            "data": None,
            "message": "Consumable 'The High Priestess' cannot be used at this time",
        },
        {
            "code": -32001,
            "data": {"name": "BAD_REQUEST"},
            "message": "Consumable 'The High Priestess' cannot be used at this time",
        },
        {
            "code": -32003,
            "data": {"name": "NOT_ALLOWED"},
            "message": "Consumable 'The Lovers' cannot be used at this time",
        },
    ],
)
def test_consumable_use_propagates_other_rpc_errors(monkeypatch, error):
    state = {
        "state": "SELECTING_HAND",
        "consumables": {
            "cards": [
                {
                    "key": "c_high_priestess",
                    "label": "The High Priestess",
                    "set": "TAROT",
                }
            ],
            "count": 1,
            "limit": 2,
        },
    }
    monkeypatch.setattr(
        bot.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(json=lambda: {"error": error}),
    )

    with pytest.raises(RuntimeError, match=re.escape(error["message"])) as raised:
        bot.use_consumable(state)

    assert vars(raised.value)["rpc_error"] == error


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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"key": "c_unknown", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H")]},
    }

    assert bot.use_consumable(state) == state
    assert calls == []


def test_three_target_consumable_use_uses_three_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"key": "c_star", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H"), card("Q", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0, "cards": [0, 1, 2]})]


def test_pack_uses_targets_not_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {"cards": [{"key": "c_star", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H"), card("Q", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0, "targets": [0, 1, 2]})]


def test_pack_unsupported_card_is_skipped(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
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
    state = {
        "state": "SELECTING_HAND",
        "hand": original,
        "jokers": {"cards": [{"key": "j_hanging_chad"}]},
    }
    calls = []
    decisions = iter(
        [
            ([1, 2], [0]),
            ([0, 1], []),
        ]
    )
    monkeypatch.setattr(bot, "decide", lambda hand, state: next(decisions))

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "rearrange":
            return {
                "state": "SELECTING_HAND",
                "hand": updated,
                "jokers": {"cards": [{"key": "j_hanging_chad"}]},
            }
        return {}

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.play_hand(state)

    assert calls == [
        ("rearrange", {"hand": [1, 2, 0]}),
        ("play", {"cards": [0, 1]}),
    ]


def test_up_to_target_consumable_uses_available_cards(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"key": "c_strength", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H"), card("K", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0, "cards": [0, 1]})]


def test_insufficient_exact_targets_pack_is_skipped(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {"cards": [{"key": "c_death", "set": "TAROT"}]},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"skip": True})]


def test_planet_pack_card_is_selected_without_targets(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {"cards": [{"key": "c_mercury", "set": "PLANET"}]},
        "consumables": {"cards": [], "count": 0, "limit": 2},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


@pytest.mark.parametrize("count", [0, 2, 3])
@pytest.mark.parametrize("edition", [None, "NEGATIVE"])
def test_planet_pack_card_respects_consumable_room(monkeypatch, count, edition):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {
            "cards": [
                {
                    "key": "c_mercury",
                    "set": "PLANET",
                    "modifier": {"edition": edition},
                }
            ]
        },
        "consumables": {
            "cards": [{"key": "c_empress", "set": "TAROT"} for _ in range(count)],
            "count": count,
            "limit": 2,
        },
    }

    bot.pack_action(state)

    expected = {"skip": True} if count >= 2 and edition is None else {"card": 0}
    assert calls == [("pack", expected)]


def test_pack_skips_full_planet_slots_and_selects_later_card(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {
            "cards": [
                {"key": "c_mercury", "set": "PLANET"},
                {"key": "c_mars", "set": "PLANET", "modifier": {"edition": "NEGATIVE"}},
            ]
        },
        "consumables": {
            "cards": [{"key": "c_empress", "set": "TAROT"} for _ in range(2)],
            "count": 2,
            "limit": 2,
        },
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 1})]


def test_ankh_is_used_without_cards_when_preconditions_are_met(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"key": "c_ankh", "set": "SPECTRAL"}]},
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0})]


def test_hex_is_used_without_cards_when_preconditions_are_met(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"key": "c_hex", "set": "SPECTRAL"}]},
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == [("use", {"consumable": 0})]


def test_ankh_is_not_used_without_jokers(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
        "consumables": {"cards": [{"key": "c_ankh", "set": "SPECTRAL"}]},
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "hand": {"cards": [card("A", "H")]},
    }

    bot.use_consumable(state)

    assert calls == []


def test_ankh_is_used_with_joker_when_slots_are_full(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "state": "SELECTING_HAND",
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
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
        "money": 14,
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {"cards": [{"key": "j_joker", "set": "JOKER"}]},
        "jokers": {"cards": [], "count": 0, "limit": 5},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


def test_pack_selects_negative_joker_when_slots_are_full(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {"cards": [{"key": "j_joker", "set": "JOKER"}]},
        "jokers": {"cards": [card("A", "H", key="j_joker")], "count": 1, "limit": 1},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"skip": True})]


def test_pack_selects_standard_card(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    state = {
        "pack": {"cards": [{"key": "S_K", "set": "DEFAULT"}]},
        "jokers": {"cards": [], "count": 0, "limit": 5},
    }

    bot.pack_action(state)

    assert calls == [("pack", {"card": 0})]


def test_pack_attempts_later_card_after_unsuitable_first(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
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
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or {}
    )
    monkeypatch.setitem(bot.PARAMS, "skip_blinds", True)
    for status in ("SKIPPED", "UPCOMING", "DEFEATED", "CURRENT"):
        state = {
            "blinds": {
                "small": {"type": "Small", "status": status, "name": "Small Blind"},
            }
        }
        bot.blind_action(state)

    assert calls == [("select", None)] * 4


def test_shop_consumable_sell_only_for_affordable_planet(monkeypatch):
    calls = []
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    monkeypatch.setattr(bot, "SHOP_ACTION_LIMIT", 2)
    state = {
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "consumables": {
            "cards": [{"key": "c_fool", "set": "TAROT"}],
            "count": 1,
            "limit": 1,
        },
        "shop": {"cards": [{"key": "c_mars", "set": "PLANET", "cost": {"buy": 2}}]},
        "vouchers": {"cards": []},
        "money": 20,
        "round": {"reroll_cost": 5},
    }

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "sell":
            state["consumables"] = {"cards": [], "count": 0, "limit": 1}
            return state
        if method == "buy":
            state["shop"]["cards"] = []
            state["consumables"] = {
                "cards": [{"key": "c_mars", "set": "PLANET"}],
                "count": 1,
                "limit": 1,
            }
            return state
        if method == "next_round":
            return state
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.shop(state)

    assert calls == [
        ("sell", {"consumable": 0}),
        ("buy", {"card": 0}),
        ("next_round", None),
    ]


def shop_test_state():
    return {
        "money": 20,
        "jokers": {"cards": [], "count": 0, "limit": 5},
        "consumables": {"cards": [], "count": 0, "limit": 2},
        "shop": {"cards": []},
        "vouchers": {"cards": []},
        "packs": {"cards": []},
        "round": {"reroll_cost": 5},
    }


@pytest.mark.parametrize("kind", ["joker", "planet", "tarot", "playing", "pack", "voucher"])
def test_shop_offers_respect_reserve_and_free_offers(kind):
    state = shop_test_state()
    offers = {
        "joker": ("shop", {"set": "JOKER", "key": "j_joker", "cost": {"buy": 4}}),
        "planet": ("shop", {"set": "PLANET", "key": "c_mars", "cost": {"buy": 4}}),
        "tarot": ("shop", {"set": "TAROT", "key": "c_empress", "cost": {"buy": 4}}),
        "playing": (
            "shop",
            {"set": "ENHANCED", "modifier": {"enhancement": "MULT"}, "cost": {"buy": 4}},
        ),
        "pack": ("packs", {"key": "p_arcana_normal_1", "cost": {"buy": 4}}),
        "voucher": ("vouchers", {"cost": {"buy": 4}}),
    }
    area, offer = offers[kind]
    state[area]["cards"].append(offer)
    state["money"] = bot.PARAMS["reroll_reserve"] + 3
    assert bot.shop_options(state) == []
    state["money"] += 1
    assert len(bot.shop_options(state)) == 1
    state["money"] = 0
    offer["cost"]["buy"] = 0
    assert len(bot.shop_options(state)) == 1


def test_shop_compares_offers_by_net_value_then_price():
    state = shop_test_state()
    state["shop"]["cards"] = [
        {"set": "PLANET", "key": "c_mars", "cost": {"buy": 3}},
        {"set": "JOKER", "key": "j_joker", "cost": {"buy": 6}},
    ]
    state["vouchers"]["cards"] = [{"cost": {"buy": 10}}]
    state["packs"]["cards"] = [{"key": "p_arcana_normal_1", "cost": {"buy": 4}}]

    assert bot.shop_options(state)[0] == (0, 6, 1)
    state["shop"]["cards"][1]["state"] = {"debuff": True}
    assert bot.shop_options(state)[0] == (0, 3, 0)


def test_shop_respects_slots_and_supported_consumables():
    state = shop_test_state()
    state["jokers"].update(count=5, cards=[card("2", "H", key="j_existing")] * 5)
    state["consumables"].update(count=2, cards=[{"set": "PLANET"}] * 2)
    state["shop"]["cards"] = [
        {"set": "JOKER", "key": "j_joker", "cost": {"buy": 2}},
        {"set": "TAROT", "key": "c_empress", "cost": {"buy": 2}},
        {"set": "SPECTRAL", "key": "c_unknown", "cost": {"buy": 2}},
    ]
    state["packs"]["cards"] = [
        {"key": "p_buffoon_normal_1", "cost": {"buy": 4}},
        {"key": "p_celestial_normal_1", "cost": {"buy": 4}},
    ]
    assert bot.shop_options(state) == [(2, 4, 1)]
    state["shop"]["cards"][1]["modifier"] = {"edition": "NEGATIVE"}
    assert (0, 2, 1) in bot.shop_options(state)
    state["packs"]["cards"][0]["cost"]["buy"] = 0
    assert (2, 0, 0) not in bot.shop_options(state)


@pytest.mark.parametrize("price", [0, 4])
def test_shop_skips_buffoon_packs_when_joker_slots_are_full(monkeypatch, price):
    state = shop_test_state()
    state["jokers"].update(cards=[card("2", "H", key="j_old")], count=1, limit=1)
    state["packs"]["cards"] = [
        {"key": "p_buffoon_normal_1", "cost": {"buy": price}}
    ]
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or state
    )

    assert bot.shop_options(state) == []
    bot.shop(state)
    assert calls == [("next_round", None)]
    state["jokers"]["limit"] = 2
    assert bot.shop_options(state) == [(2, price, 0)]


def test_shop_consumable_and_playing_card_switches(monkeypatch):
    state = shop_test_state()
    state["shop"]["cards"] = [
        {"set": "TAROT", "key": "c_empress", "cost": {"buy": 2}},
        {"set": "ENHANCED", "cost": {"buy": 2}},
    ]
    assert len(bot.shop_options(state)) == 2
    monkeypatch.setitem(bot.PARAMS, "buy_consumables", False)
    monkeypatch.setitem(bot.PARAMS, "buy_playing_cards", False)
    assert bot.shop_options(state) == []


def test_shop_penalizes_risky_spectral_consumables(monkeypatch):
    state = shop_test_state()
    state["shop"]["cards"] = [
        {"set": "SPECTRAL", "key": "c_wraith", "cost": {"buy": 0}},
        {"set": "SPECTRAL", "key": "c_black_hole", "cost": {"buy": 2}},
    ]
    assert bot.shop_options(state) == [(0, 2, 1)]
    monkeypatch.setitem(bot.PARAMS, "shop_risky_consumable_penalty", 0)
    assert bot.shop_options(state)[0] == (0, 0, 0)


def test_shop_replacement_respects_reserve_and_eternal_jokers():
    state = shop_test_state()
    existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
    state["jokers"].update(cards=[existing], count=1, limit=1)
    state["shop"]["cards"] = [
        card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    ]
    state["money"] = bot.PARAMS["reroll_reserve"] + 1
    assert bot.joker_replacement(state) is None
    state["money"] += 1
    assert bot.joker_replacement(state) == (0, 0)
    existing["modifier"]["eternal"] = True
    assert bot.joker_replacement(state) is None


def test_shop_never_sells_negative_joker_to_make_room():
    state = shop_test_state()
    existing = card(
        "2", "H", key="j_old", cost={"buy": 4, "sell": 2}, edition="NEGATIVE"
    )
    state["jokers"].update(cards=[existing], count=1, limit=1)
    state["shop"]["cards"] = [
        card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    ]
    assert bot.joker_replacement(state) is None
    state["shop"]["cards"][0]["modifier"]["edition"] = "NEGATIVE"
    assert bot.shop_options(state)[0] == (0, 4, 0)


def test_shop_does_not_sell_for_unidentified_replacements():
    state = shop_test_state()
    existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
    upgrade = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    del upgrade["key"]
    state["jokers"].update(cards=[existing], count=1, limit=1)
    state["shop"]["cards"] = [upgrade]
    assert bot.joker_replacement(state) is None
    state["consumables"].update(
        cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
    )
    state["shop"]["cards"] = [{"set": "PLANET", "cost": {"buy": 2}}]
    assert bot.shop_consumable_sale(state) is None


def test_shop_replacement_sells_then_buys_the_selected_joker(monkeypatch):
    state = shop_test_state()
    existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
    upgrade = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    state["jokers"].update(cards=[existing], count=1, limit=1)
    state["shop"]["cards"] = [upgrade]
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    monkeypatch.setattr(bot, "SHOP_ACTION_LIMIT", 2)
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "sell":
            state["jokers"].update(cards=[], count=0)
            state["money"] += 2
        elif method == "buy":
            state["jokers"].update(cards=[upgrade], count=1)
            state["shop"]["cards"] = []
            state["money"] -= 4
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.shop(state)
    assert calls == [
        ("sell", {"joker": 0}),
        ("buy", {"card": 0}),
        ("next_round", None),
    ]


@pytest.mark.parametrize("kind", ["joker", "consumable"])
def test_shop_buy_after_sale_matches_the_selected_edition(monkeypatch, kind):
    state = shop_test_state()
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        state["jokers"].update(cards=[existing], count=1, limit=1)
        other = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2})
        selected = card(
            "2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL"
        )
        state["shop"]["cards"] = [other, selected]
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        selected = {
            "set": "PLANET",
            "key": "c_mars",
            "cost": {"buy": 2},
            "modifier": {"edition": "FOIL"},
        }
        other = {
            "set": "PLANET",
            "key": "c_mars",
            "cost": {"buy": 2},
            "modifier": {"edition": "HOLO"},
        }
        state["shop"]["cards"] = [selected, other]
    selected["id"] = 1
    other["id"] = 2
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "sell":
            selected["id"] = 8
            other["id"] = 9
            state["shop"]["cards"] = [other, selected]
            state["jokers"].update(cards=[], count=0)
            state["consumables"].update(cards=[], count=0)
            state["money"] += 2
        elif method == "buy":
            state["shop"]["cards"] = []
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.shop(state)
    assert calls[1] == ("buy", {"card": 1})


@pytest.mark.parametrize("kind", ["joker", "consumable"])
def test_shop_does_not_sell_for_duplicate_offers(monkeypatch, kind):
    state = shop_test_state()
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        state["jokers"].update(cards=[existing], count=1, limit=1)
        offer = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        offer = {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
    state["shop"]["cards"] = [
        dict(offer, id=1, state={"highlight": False}),
        dict(
            offer,
            id=2,
            state={"highlight": True},
        ),
    ]
    calls = []
    monkeypatch.setattr(
        bot, "rpc", lambda method, params=None: calls.append((method, params)) or state
    )

    bot.shop(state)
    state["shop"]["cards"].reverse()
    bot.shop(state)
    assert calls == [("next_round", None), ("next_round", None)]


@pytest.mark.parametrize("kind", ["joker", "consumable"])
def test_shop_distinguishes_same_offer_at_different_prices(monkeypatch, kind):
    state = shop_test_state()
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        state["jokers"].update(cards=[existing], count=1, limit=1)
        selected = card(
            "2", "H", key="j_new", cost={"buy": 3, "sell": 2}, edition="FOIL"
        )
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        selected = {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
    other = {
        **selected,
        "cost": {**selected["cost"], "buy": selected["cost"]["buy"] + 1},
    }
    state["shop"]["cards"] = [dict(other, id=1), dict(selected, id=2)]
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "sell":
            state["jokers"].update(cards=[], count=0)
            state["consumables"].update(cards=[], count=0)
            state["money"] += 2
            state["shop"]["cards"] = [dict(selected, id=8), dict(other, id=9)]
        elif method == "buy":
            state["shop"]["cards"] = []
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.shop(state)

    assert calls[:2] == [("sell", {kind: 0}), ("buy", {"card": 0})]


@pytest.mark.parametrize("kind", ["joker", "consumable"])
@pytest.mark.parametrize(
    ("limit", "expected"), [(2, ["buy"]), (3, ["buy", "sell", "buy"])]
)
def test_shop_counts_both_replacement_actions(monkeypatch, kind, limit, expected):
    state = shop_test_state()
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        state["jokers"].update(cards=[existing], count=1, limit=1)
        offer = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        offer = {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
    state["shop"]["cards"] = [offer]
    state["vouchers"]["cards"] = [{"cost": {"buy": 1}}]
    state["packs"]["cards"] = [
        {"key": "p_arcana_normal_1", "cost": {"buy": 6}}
    ]
    monkeypatch.setattr(bot, "SHOP_ACTION_LIMIT", limit)
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "sell":
            state["jokers"].update(cards=[], count=0)
            state["consumables"].update(cards=[], count=0)
            state["money"] += 2
        elif method == "buy" and "voucher" in params:
            state["vouchers"]["cards"] = []
            state["money"] -= 1
        elif method == "buy":
            state["shop"]["cards"] = []
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    with pytest.raises(RuntimeError, match="Shop loop"):
        bot.shop(state)
    assert [method for method, _ in calls] == expected


@pytest.mark.parametrize("kind", ["joker", "consumable"])
def test_shop_reports_ambiguous_offers_after_sale(monkeypatch, kind):
    state = shop_test_state()
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        state["jokers"].update(cards=[existing], count=1, limit=1)
        offer = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        offer = {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
    state["shop"]["cards"] = [dict(offer, id=1)]
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        state["shop"]["cards"] = [dict(offer, id=2), dict(offer, id=3)]
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    with pytest.raises(RuntimeError, match="became ambiguous after sale"):
        bot.shop(state)
    assert len(calls) == 1
    assert calls[0][0] == "sell"


@pytest.mark.parametrize("kind", ["joker", "consumable"])
@pytest.mark.parametrize("changed_field", ["key", "set", "edition", "cost"])
def test_shop_reports_offer_changed_after_sale(monkeypatch, kind, changed_field):
    state = shop_test_state()
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        state["jokers"].update(cards=[existing], count=1, limit=1)
        offer = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        offer = {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
    state["shop"]["cards"] = [dict(offer, id=1)]

    def fake_rpc(method, params=None):
        assert method == "sell"
        changed = dict(offer, id=2)
        if changed_field == "key":
            changed["key"] = "different_key"
        elif changed_field == "set":
            changed["set"] = "DEFAULT"
        elif changed_field == "edition":
            changed["modifier"] = {"edition": "HOLO"}
        else:
            changed["cost"] = {**offer["cost"], "buy": offer["cost"]["buy"] + 1}
        state["shop"]["cards"] = [changed]
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    with pytest.raises(RuntimeError, match="disappeared after sale"):
        bot.shop(state)


@pytest.mark.parametrize("kind", ["joker", "consumable"])
def test_shop_accepts_mutable_offer_state_after_sale(monkeypatch, kind):
    state = shop_test_state()
    monkeypatch.setitem(bot.PARAMS, "max_rerolls", 0)
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        state["jokers"].update(cards=[existing], count=1, limit=1)
        offer = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        offer = {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
    state["shop"]["cards"] = [dict(offer, id=1)]
    calls = []

    def fake_rpc(method, params=None):
        calls.append((method, params))
        if method == "sell":
            state["shop"]["cards"] = [dict(offer, id=2, state={"debuff": True})]
            state["money"] += 2
        elif method == "buy":
            state["shop"]["cards"] = []
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    bot.shop(state)
    assert calls == [
        ("sell", {kind: 0}),
        ("buy", {"card": 0}),
        ("next_round", None),
    ]


@pytest.mark.parametrize("kind", ["joker", "consumable"])
def test_shop_reports_missing_offer_after_sale(monkeypatch, kind):
    state = shop_test_state()
    if kind == "joker":
        existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
        upgrade = card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
        state["jokers"].update(cards=[existing], count=1, limit=1)
        state["shop"]["cards"] = [upgrade]
    else:
        state["consumables"].update(
            cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
        )
        state["shop"]["cards"] = [
            {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
        ]

    def fake_rpc(method, params=None):
        assert method == "sell"
        state["shop"]["cards"] = []
        return state

    monkeypatch.setattr(bot, "rpc", fake_rpc)
    with pytest.raises(RuntimeError, match="disappeared after"):
        bot.shop(state)


def test_shop_does_not_sell_consumables_without_viable_planet():
    state = shop_test_state()
    state["consumables"].update(
        cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
    )
    assert bot.shop_consumable_sale(state) is None
    state["shop"]["cards"] = [
        {"set": "PLANET", "key": "c_mars", "cost": {"buy": 3}}
    ]
    state["money"] = bot.PARAMS["reroll_reserve"] + 2
    assert bot.shop_consumable_sale(state) is None


@pytest.mark.parametrize("consumable_value", [0, 100])
def test_planet_sale_is_independent_of_other_consumable_value(monkeypatch, consumable_value):
    state = shop_test_state()
    state["consumables"].update(
        cards=[{"set": "TAROT", "key": "c_empress"}], count=1, limit=1
    )
    state["shop"]["cards"] = [
        {"set": "PLANET", "key": "c_mars", "cost": {"buy": 4}}
    ]
    monkeypatch.setitem(bot.PARAMS, "shop_consumable_value", consumable_value)
    monkeypatch.setitem(bot.PARAMS, "shop_planet_value", 9)
    monkeypatch.setitem(bot.PARAMS, "shop_min_value", 5)
    assert bot.shop_consumable_sale(state) == (0, 0)
    monkeypatch.setitem(bot.PARAMS, "shop_planet_value", 8)
    assert bot.shop_consumable_sale(state) is None


def test_shop_does_not_sell_negative_consumable_to_make_room():
    state = shop_test_state()
    state["consumables"].update(
        cards=[{"set": "TAROT", "key": "c_empress", "modifier": {"edition": "NEGATIVE"}}],
        count=1,
        limit=1,
    )
    state["shop"]["cards"] = [
        {"set": "PLANET", "key": "c_mars", "cost": {"buy": 2}}
    ]
    assert bot.shop_consumable_sale(state) is None


def test_reroll_checks_cost_reserve_limit_and_kept_offers():
    state = shop_test_state()
    state["money"] = bot.PARAMS["reroll_reserve"] + 5
    assert bot.can_reroll(state, 0)
    assert not bot.can_reroll(state, bot.PARAMS["max_rerolls"])
    state["money"] -= 1
    assert not bot.can_reroll(state, 0)
    state["money"] = 30
    state["round"]["reroll_cost"] = bot.PARAMS["reroll_expected_value"]
    assert bot.can_reroll(state, 0)
    state["round"]["reroll_cost"] = bot.PARAMS["reroll_expected_value"] + 1
    assert not bot.can_reroll(state, 0)
    state["round"]["reroll_cost"] = 0
    state["shop"]["cards"] = [
        {"set": "JOKER", "key": "j_joker", "cost": {"buy": 4}}
    ]
    assert not bot.can_reroll(state, 0)
    state["shop"]["cards"][0]["state"] = {"debuff": True}
    assert bot.can_reroll(state, 0)


def test_reroll_can_search_with_full_joker_slots_but_keeps_an_upgrade():
    state = shop_test_state()
    existing = card("2", "H", key="j_old", cost={"buy": 4, "sell": 2})
    state["jokers"].update(cards=[existing], count=1, limit=1)
    assert bot.can_reroll(state, 0)
    state["shop"]["cards"] = [
        card("2", "H", key="j_new", cost={"buy": 4, "sell": 2}, edition="FOIL")
    ]
    assert not bot.can_reroll(state, 0)


def test_reroll_ignores_offer_that_would_spend_the_reserve():
    state = shop_test_state()
    state["money"] = bot.PARAMS["reroll_reserve"] + 5
    state["shop"]["cards"] = [
        {"set": "JOKER", "key": "j_joker", "cost": {"buy": 6}}
    ]
    assert bot.can_reroll(state, 0)
    state["shop"]["cards"][0]["cost"]["buy"] = 5
    assert not bot.can_reroll(state, 0)
