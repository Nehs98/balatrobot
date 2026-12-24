# /// script
# requires-python = ">=3.15"
# dependencies = [
#   "requests",
# ]
# ///

import copy
import csv
import hashlib
import json
import os
import random
import time
from collections import Counter
from datetime import datetime
from itertools import combinations, pairwise
from pathlib import Path

import requests

URL = "http://127.0.0.1:12346"
RPC_TIMEOUT_SECONDS = 120
BASE_DIR = Path(__file__).resolve().parent
LOG_FILE = BASE_DIR / "results.csv"
ARCHIVE_DIR = BASE_DIR / "old"
LOG_HEADER = [
    "time",
    "seed",
    "ante",
    "round",
    "won",
    "params",
    "actions",
    "joker_field_shapes",
    "last_observed_context",
]
BEST_FILE = BASE_DIR / "best_params.json"
SEEDS_FILE = BASE_DIR / "seeds.json"
SEED_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456789"
RANKS = "23456789TJQKA"
HAND_SIZE = 5
GAMES_PER_TEST = 20
ROUNDS_OF_TUNING = 15
TUNING_RANDOM_SEED = 0
CRASH_FILE = BASE_DIR / "crashes.jsonl"
MAX_STEPS_PER_GAME = 2000
CODE_VERSION = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
BENCHMARK_DECK = "RED"
BENCHMARK_STAKE = "WHITE"
PLANET_ACTION_LIMIT = 10
SHOP_ACTION_LIMIT = 50
MAX_STATE_REPEATS = 5

PARAMS = {
    "keep_high_cards": 3,
    "flush_draw_size": 4,
    "straight_draw_size": 4,
    "joker_hand_focus": True,
    "joker_suit_draw_size": 3,
    "max_joker_price": 6,
    "joker_effect_bonus": 2,
    "joker_edition_bonus": 2,
    "joker_debuff_penalty": 8,
    "joker_synergy_bonus": 3,
    "swap_score_margin": 2,
    "buy_planets": True,
    "reroll_reserve": 10,
    "max_rerolls": 2,
    "buy_vouchers": True,
    "sell_weak_jokers": True,
    "sell_price_margin": 2,
    "skip_blinds": False,
    "buy_packs": True,
    "max_pack_price": 6,
    "sell_weak_consumables": True,
    "rearrange_for_effects": False,
    "buy_consumables": True,
    "buy_playing_cards": True,
    "shop_joker_value": 14,
    "shop_planet_value": 9,
    "shop_consumable_value": 7,
    "shop_risky_consumable_penalty": 10,
    "shop_playing_card_value": 3,
    "shop_playing_modifier_bonus": 3,
    "shop_pack_value": 10,
    "shop_jumbo_pack_bonus": 1,
    "shop_mega_pack_bonus": 3,
    "shop_voucher_value": 16,
    "shop_cost_weight": 1,
    "shop_min_value": 1,
    "reroll_expected_value": 8,
    "reroll_keep_value": 4,
    "credit_card_debt": 20,
}

TWEAKS = {
    "keep_high_cards": (1, 5, 1),
    "flush_draw_size": (3, 4, 1),
    "straight_draw_size": (3, 4, 1),
    "joker_suit_draw_size": (2, 5, 1),
    "max_joker_price": (3, 12, 1),
    "joker_effect_bonus": (0, 6, 1),
    "joker_edition_bonus": (0, 6, 1),
    "joker_debuff_penalty": (0, 12, 2),
    "reroll_reserve": (0, 25, 5),
    "max_rerolls": (0, 5, 1),
    "sell_price_margin": (0, 6, 1),
    "joker_synergy_bonus": (0, 8, 1),
    "swap_score_margin": (1, 6, 1),
    "max_pack_price": (0, 12, 1),
    "shop_joker_value": (0, 30, 1),
    "shop_planet_value": (0, 30, 1),
    "shop_consumable_value": (0, 30, 1),
    "shop_risky_consumable_penalty": (0, 20, 1),
    "shop_playing_card_value": (0, 30, 1),
    "shop_playing_modifier_bonus": (0, 12, 1),
    "shop_pack_value": (0, 30, 1),
    "shop_jumbo_pack_bonus": (0, 10, 1),
    "shop_mega_pack_bonus": (0, 10, 1),
    "shop_voucher_value": (0, 30, 1),
    "shop_cost_weight": (0, 5, 1),
    "shop_min_value": (0, 20, 1),
    "reroll_expected_value": (0, 20, 1),
    "reroll_keep_value": (0, 20, 1),
    "credit_card_debt": (0, 20, 5),
}

ACTION_COUNTS = Counter()
JOKER_FIELD_SHAPES = set()
DEBT = {"limit": 0}


def rpc(method, params=None):
    response = requests.post(
        URL,
        json={
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
            "id": 1,
        },
        timeout=RPC_TIMEOUT_SECONDS,
    )
    data = response.json()
    if "error" in data:
        error = RuntimeError(data["error"]["message"])
        vars(error)["rpc_error"] = data["error"]
        raise error
    ACTION_COUNTS[method] += 1
    if method == "buy" and params:
        for key in ("card", "voucher", "pack"):
            if key in params:
                ACTION_COUNTS[f"buy_{key}"] += 1
                break
    return data["result"]


def observe_joker_field_shapes(state):
    for area_name in ("jokers", "shop"):
        cards = state.get(area_name, {}).get("cards", [])
        for card in cards:
            if card.get("set") != "JOKER":
                continue
            for field in ("value", "modifier", "state", "cost"):
                JOKER_FIELD_SHAPES.add(
                    f"{area_name}.{field}:{type(card.get(field)).__name__}"
                )


def card_field_maps(card, field):
    value = card.get(field)
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def valid_rank(rank):
    return isinstance(rank, str) and rank in RANKS


def rank_value(rank):
    return RANKS.index(rank) if valid_rank(rank) else -1


def card_ranks(hand):
    return [
        card.get("value", {}).get("rank")
        if card_modifier(card, "enhancement") != "STONE"
        else None
        for card in hand
    ]


def card_suits(hand):
    return [
        card.get("value", {}).get("suit")
        if card_modifier(card, "enhancement") != "STONE"
        else None
        for card in hand
    ]


def card_modifier(card, name):
    for modifier in card_field_maps(card, "modifier"):
        if name in modifier:
            return modifier[name]
    return None


def card_is_debuffed(card):
    for state in card_field_maps(card, "state"):
        if state.get("debuff"):
            return True
    return False


def has_active_joker(state, key):
    jokers = state.get("jokers", {}) if isinstance(state, dict) else {}
    cards = jokers.get("cards", []) if isinstance(jokers, dict) else []
    return any(card.get("key") == key and not card_is_debuffed(card) for card in cards)


def card_is_wild(card):
    return card_modifier(card, "enhancement") == "WILD" and not card_is_debuffed(card)


def card_matches_suit(card, suit, state=None):
    if card_modifier(card, "enhancement") == "STONE":
        return False
    card_suit = card.get("value", {}).get("suit")
    if card_suit == suit or card_is_wild(card):
        return True
    if not has_active_joker(state, "j_smeared"):
        return False
    return (card_suit in {"H", "D"} and suit in {"H", "D"}) or (
        card_suit in {"S", "C"} and suit in {"S", "C"}
    )


def card_rank_chips(card):
    rank = card_ranks([card])[0]
    if rank is None:
        return 0
    if rank == "A":
        return 11
    return min(rank_value(rank) + 2, 10)


def indices_of(values, target):
    return [i for i, value in enumerate(values) if value == target]


def sorted_by_rank(hand, indices):
    ranks = card_ranks(hand)
    return sorted(
        indices,
        key=lambda i: (
            rank_value(ranks[i]),
            card_rank_chips(hand[i]),
        ),
        reverse=True,
    )


def straight_windows(state=None):
    length = 4 if has_active_joker(state, "j_four_fingers") else HAND_SIZE
    max_gap = 2 if has_active_joker(state, "j_shortcut") else 1
    windows = [
        list(values)
        for values in combinations(range(len(RANKS)), length)
        if all(1 <= right - left <= max_gap for left, right in pairwise(values))
    ]
    windows.sort(key=lambda values: values[-1], reverse=True)
    ace_low_limit = max_gap * (length - 1) - 1
    for low_values in combinations(range(ace_low_limit + 1), length - 1):
        values = (-1, *low_values)
        if all(1 <= right - left <= max_gap for left, right in pairwise(values)):
            windows.append([len(RANKS) - 1, *low_values])
    return windows


def find_straight_in(hand, indices, state=None):
    ranks = card_ranks(hand)
    rank_indices = {}
    for i in indices:
        if valid_rank(ranks[i]):
            rank_indices.setdefault(rank_value(ranks[i]), []).append(i)
    for window in straight_windows(state):
        if all(value in rank_indices for value in window):
            return [rank_indices[value][0] for value in window]
    return None


def find_flush(hand, state=None):
    required = 4 if has_active_joker(state, "j_four_fingers") else HAND_SIZE
    for suit in "HDCS":
        matches = [
            i for i, card in enumerate(hand) if card_matches_suit(card, suit, state)
        ]
        if len(matches) >= required:
            return sorted_by_rank(hand, matches)[:required]
    return None


def find_straight_flush(hand, state=None):
    required = 4 if has_active_joker(state, "j_four_fingers") else HAND_SIZE
    for size in range(required, min(HAND_SIZE, len(hand)) + 1):
        for selected in combinations(range(len(hand)), size):
            straight = find_straight_in(hand, selected, state)
            if not straight:
                continue
            for suit in "HDCS":
                suited = [
                    i for i in selected if card_matches_suit(hand[i], suit, state)
                ]
                if len(suited) >= required:
                    return list(selected)
    return None


def find_flush_five(hand, state=None):
    ranks, groups = rank_groups(hand)
    required = 4 if has_active_joker(state, "j_four_fingers") else HAND_SIZE
    for rank, count in groups:
        if count < HAND_SIZE:
            continue
        indices = indices_of(ranks, rank)
        for selected in combinations(indices, HAND_SIZE):
            if any(
                sum(card_matches_suit(hand[i], suit, state) for i in selected)
                >= required
                for suit in "HDCS"
            ):
                return list(selected)
    return None


def find_flush_house(hand, state=None):
    ranks, groups = rank_groups(hand)
    triples = [rank for rank, count in groups if count >= 3]
    pairs = [rank for rank, count in groups if count >= 2]
    required = 4 if has_active_joker(state, "j_four_fingers") else HAND_SIZE
    for triple in triples:
        for pair in pairs:
            if triple == pair:
                continue
            triple_indices = indices_of(ranks, triple)
            pair_indices = indices_of(ranks, pair)
            for selected_triple in combinations(triple_indices, 3):
                for selected_pair in combinations(pair_indices, 2):
                    selected = selected_triple + selected_pair
                    if any(
                        sum(card_matches_suit(hand[i], suit, state) for i in selected)
                        >= required
                        for suit in "HDCS"
                    ):
                        return list(selected)
    return None


def find_five_of_a_kind(hand, state=None):
    ranks, groups = rank_groups(hand)
    for rank, count in groups:
        if count >= HAND_SIZE:
            return indices_of(ranks, rank)[:HAND_SIZE]
    return None


def find_straight(hand, state=None):
    return find_straight_in(hand, range(len(hand)), state)


def rank_groups(hand):
    ranks = card_ranks(hand)
    ranked_cards = [rank for rank in ranks if valid_rank(rank)]
    if not ranked_cards:
        return [], []
    groups = sorted(
        Counter(ranked_cards).items(),
        key=lambda item: (item[1], rank_value(item[0])),
        reverse=True,
    )
    return ranks, groups


def find_four_of_a_kind(hand, state=None):
    ranks, groups = rank_groups(hand)
    for rank, count in groups:
        if count >= 4:
            return indices_of(ranks, rank)[:4]
    return None


def find_full_house(hand, state=None):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 3 and len(groups) > 1 and groups[1][1] >= 2:
        return indices_of(ranks, groups[0][0])[:3] + indices_of(ranks, groups[1][0])[:2]
    return None


def find_three_of_a_kind(hand, state=None):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 3:
        return indices_of(ranks, groups[0][0])[:3]
    return None


def find_two_pair(hand, state=None):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 2 and len(groups) > 1 and groups[1][1] >= 2:
        return indices_of(ranks, groups[0][0])[:2] + indices_of(ranks, groups[1][0])[:2]
    return None


def find_pair(hand, state=None):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 2:
        return indices_of(ranks, groups[0][0])[:2]
    return None


def find_high_card(hand, state=None):
    if not hand:
        return []
    return sorted_by_rank(hand, range(len(hand)))[:1]


HAND_FINDERS = [
    ("flush five", find_flush_five, True),
    ("flush house", find_flush_house, True),
    ("five of a kind", find_five_of_a_kind, True),
    ("straight flush", find_straight_flush, True),
    ("four of a kind", find_four_of_a_kind, True),
    ("full house", find_full_house, True),
    ("flush", find_flush, True),
    ("straight", find_straight, True),
    ("three of a kind", find_three_of_a_kind, True),
    ("two pair", find_two_pair, False),
    ("pair", find_pair, False),
    ("high card", find_high_card, False),
]

HAND_JOKER_TARGETS = {
    "j_jolly": "pair",
    "j_zany": "three of a kind",
    "j_mad": "two pair",
    "j_crazy": "straight",
    "j_droll": "flush",
    "j_seance": "straight flush",
}

SUIT_JOKERS = {
    "j_greedy_joker": "D",
    "j_rough_gem": "D",
    "j_lusty_joker": "H",
    "j_bloodstone": "H",
    "j_wrathful_joker": "S",
    "j_arrowhead": "S",
    "j_gluttenous_joker": "C",
    "j_onyx_agate": "C",
}

TARGET_HAND_FINDERS = {
    name: finder
    for name, finder, _ in HAND_FINDERS
    if name
    in {"straight flush", "flush", "straight", "three of a kind", "two pair", "pair"}
}


def best_hand(hand, state=None):
    for name, finder, is_made in HAND_FINDERS:
        found = finder(hand, state)
        if found:
            return name, found, is_made
    return "high card", find_high_card(hand, state), False


def add_scoring_stones(hand, play):
    stones = [
        i
        for i, card in enumerate(hand)
        if card_modifier(card, "enhancement") == "STONE" and i not in play
    ]
    return play + stones[: max(0, HAND_SIZE - len(play))]


def normalized_hand_name(name):
    return " ".join(str(name).replace("_", " ").replace("-", " ").lower().split())


def hand_level_info(state, hand_name):
    hands = state.get("hands")
    if not isinstance(hands, dict):
        return None
    expected = normalized_hand_name(hand_name)
    for name, info in hands.items():
        if normalized_hand_name(name) != expected or not isinstance(info, dict):
            continue
        chips = info.get("chips")
        mult = info.get("mult")
        if isinstance(chips, (int, float)) and isinstance(mult, (int, float)):
            return chips, mult
    return None


def current_blind_score(state):
    blinds = state.get("blinds", {})
    if isinstance(blinds, dict):
        entries = blinds.values()
    elif isinstance(blinds, list):
        entries = blinds
    else:
        return None
    for blind in entries:
        if not isinstance(blind, dict):
            continue
        score = blind.get("score")
        if str(blind.get("status", "")).strip().upper() == "CURRENT" and isinstance(
            score, (int, float)
        ):
            return score
    return None


def supported_scoring_joker(card):
    key = card.get("key")
    return (
        key == "j_joker"
        or key in HAND_JOKER_TARGETS
        or key in {"j_four_fingers", "j_shortcut", "j_smeared"}
    )


def hand_score_estimates(hand, hand_name, play, state, selected=None):
    level = hand_level_info(state, hand_name)
    if level is None:
        return None
    jokers = state.get("jokers", {})
    joker_cards = jokers.get("cards", []) if isinstance(jokers, dict) else []
    active_jokers = [card for card in joker_cards if not card_is_debuffed(card)]
    if any(not supported_scoring_joker(card) for card in active_jokers):
        return None
    base_chips, base_mult = level
    played = set(play)
    selected = played if selected is None else set(selected)
    chips = base_chips
    mult = base_mult
    xmult = 1
    lucky_mult = 0
    played_cards = [hand[index] for index in selected]
    for index, card in enumerate(hand):
        if index in played:
            enhancement = card_modifier(card, "enhancement")
            if card_is_debuffed(card):
                continue
            edition = card_modifier(card, "edition")
            repeat = 2 if card_modifier(card, "seal") == "RED" else 1
            card_chips = card_rank_chips(card)
            if enhancement == "STONE":
                card_chips = 50
            elif enhancement == "BONUS":
                card_chips += 30
            if edition == "FOIL":
                card_chips += 50
            chips += card_chips * repeat
            card_mult = 4 if enhancement == "MULT" else 0
            if enhancement == "LUCKY":
                lucky_mult += 4 * repeat
            if edition == "HOLO":
                card_mult += 10
            mult += card_mult * repeat
            card_xmult = 1
            if enhancement == "GLASS":
                card_xmult *= 2
            if edition == "POLYCHROME":
                card_xmult *= 1.5
            xmult *= card_xmult**repeat
        elif (
            index not in selected
            and not card_is_debuffed(card)
            and card_modifier(card, "enhancement") == "STEEL"
        ):
            xmult *= 1.5
    if any(card.get("key") == "j_joker" for card in active_jokers):
        mult += 4 * sum(card.get("key") == "j_joker" for card in active_jokers)
    joker_mults = {
        "j_jolly": 8,
        "j_zany": 12,
        "j_mad": 10,
        "j_crazy": 12,
        "j_droll": 10,
    }
    for card in active_jokers:
        key = card.get("key")
        target = HAND_JOKER_TARGETS.get(key)
        if key == "j_mad":
            _, groups = rank_groups(played_cards)
            matches = sum(count == 2 for _, count in groups) >= 2
        else:
            matches = target in TARGET_HAND_FINDERS and TARGET_HAND_FINDERS[target](
                played_cards, state
            )
        if key in joker_mults and matches:
            mult += joker_mults[key]
    blind_score = current_blind_score(state)
    round_state = state.get("round", {})
    round_chips = round_state.get("chips") if isinstance(round_state, dict) else None
    if blind_score is None or not isinstance(round_chips, (int, float)):
        return None
    guaranteed_score = chips * mult * xmult + round_chips
    expected_score = chips * (mult + lucky_mult) * xmult + round_chips
    return guaranteed_score, expected_score


def estimated_hand_score(hand, hand_name, play, state):
    estimates = hand_score_estimates(hand, hand_name, play, state)
    return estimates[1] if estimates is not None else None


def best_scoring_play(hand, hand_name, current_play, current_is_made, state):
    round_state = state.get("round", {})
    if (
        hand_level_info(state, hand_name) is None
        or current_blind_score(state) is None
        or not isinstance(round_state, dict)
        or not isinstance(round_state.get("chips"), (int, float))
    ):
        return hand_name, current_play, current_is_made
    hand_priority = {name: index for index, (name, _, _) in enumerate(HAND_FINDERS)}
    choices = {
        hand_name: (
            current_play,
            current_is_made,
            hand_score_estimates(hand, hand_name, current_play, state),
        )
    }
    if choices[hand_name][2] is None:
        return hand_name, current_play, current_is_made
    for size in range(1, min(HAND_SIZE, len(hand)) + 1):
        for indices in combinations(range(len(hand)), size):
            subset = [hand[i] for i in indices]
            candidate_name, candidate_play, is_made = best_hand(subset, state)
            mapped_play = [indices[i] for i in candidate_play]
            score = hand_score_estimates(hand, candidate_name, mapped_play, state)
            previous = choices.get(candidate_name)
            if score is not None and (previous is None or score[1] > previous[2][1]):
                choices[candidate_name] = (mapped_play, is_made, score)
    blind_score = current_blind_score(state)
    reaching = [
        (name, choice)
        for name, choice in choices.items()
        if choice[2] is not None and choice[2][0] >= blind_score
    ]
    if reaching:
        name, (play, is_made, _) = min(
            reaching,
            key=lambda item: (
                hand_priority[item[0]],
                -item[1][2][0],
            ),
        )
        return name, play, is_made
    if round_state.get("discards_left", 1) <= 0:
        name, (play, is_made, _) = min(
            choices.items(),
            key=lambda item: (
                -item[1][2][1],
                hand_priority[item[0]],
            ),
        )
        return name, play, is_made
    play, is_made, _ = choices[hand_name]
    return hand_name, play, is_made


def blind_is_reached(hand, hand_name, play, state):
    round_state = state.get("round", {})
    hands_left = (
        round_state.get("hands_left") if isinstance(round_state, dict) else None
    )
    if not isinstance(hands_left, (int, float)) or hands_left <= 0:
        return None
    estimates = hand_score_estimates(hand, hand_name, play, state)
    target = current_blind_score(state)
    if estimates is None or target is None:
        return None
    return estimates[0] >= target


def suit_draw(hand, size, state=None):
    for suit in "HDCS":
        matches = [
            i for i, card in enumerate(hand) if card_matches_suit(card, suit, state)
        ]
        if len(matches) == size:
            return matches
    return None


def straight_draw(hand, size, state=None):
    ranks = card_ranks(hand)
    first_index = {}
    for i, rank in enumerate(ranks):
        if valid_rank(rank):
            first_index.setdefault(rank_value(rank), i)
    for window in straight_windows(state):
        have = [first_index[value] for value in window if value in first_index]
        if len(have) == size:
            return have
    return None


def best_straight_draw(hand, state=None):
    ranks = card_ranks(hand)
    first_index = {}
    for i, rank in enumerate(ranks):
        if valid_rank(rank):
            first_index.setdefault(rank_value(rank), i)
    best = []
    for window in straight_windows(state):
        found = [first_index[value] for value in window if value in first_index]
        if len(found) > len(best):
            best = found
    return best


def best_suit_draw(hand, state=None):
    if not hand:
        return []
    draws = [
        [i for i, card in enumerate(hand) if card_matches_suit(card, suit, state)]
        for suit in "HDCS"
    ]
    return max(
        draws,
        key=lambda indices: (
            len(indices),
            sum(card_rank_chips(hand[i]) for i in indices),
        ),
    )


def straight_flush_draw(hand, state=None):
    if has_active_joker(state, "j_four_fingers"):
        made_hand = find_straight_flush(hand, state)
        if made_hand:
            return made_hand
        ranks = card_ranks(hand)
        windows = straight_windows(state)
        for size in range(min(HAND_SIZE - 1, len(hand)), 0, -1):
            for selected in combinations(range(len(hand)), size):
                for suit in "HDCS":
                    suited = {
                        i for i in selected if card_matches_suit(hand[i], suit, state)
                    }
                    if size - len(suited) > 1:
                        continue
                    for window in windows:
                        if any(
                            not valid_rank(ranks[i])
                            or rank_value(ranks[i]) not in window
                            for i in selected
                            if i not in suited
                        ):
                            continue
                        present = {
                            rank_value(ranks[i])
                            for i in selected
                            if valid_rank(ranks[i]) and rank_value(ranks[i]) in window
                        }
                        if size + max(4 - len(present), 4 - len(suited)) <= HAND_SIZE:
                            return list(selected)
        return []
    best = []
    ranks = card_ranks(hand)
    for suit in "HDCS":
        suited_indices = [
            i for i, card in enumerate(hand) if card_matches_suit(card, suit, state)
        ]
        first_index = {}
        for i in suited_indices:
            if valid_rank(ranks[i]):
                first_index.setdefault(rank_value(ranks[i]), i)
        for window in straight_windows(state):
            found = [first_index[value] for value in window if value in first_index]
            if len(found) > len(best):
                best = found
    return best


def joker_hand_target(hand, state):
    if not PARAMS["joker_hand_focus"]:
        return None
    cards = state.get("jokers", {}).get("cards", [])
    best_target = None
    best_support = 0
    for card in cards:
        if card_is_debuffed(card):
            continue
        key = card.get("key")
        if key in HAND_JOKER_TARGETS:
            target = ("hand", HAND_JOKER_TARGETS[key])
            support = len(joker_target_keep(hand, target, state))
        elif key in SUIT_JOKERS:
            target = ("suit", SUIT_JOKERS[key])
            support = sum(
                card_matches_suit(playing_card, target[1], state)
                for playing_card in hand
            )
            if support < PARAMS["joker_suit_draw_size"]:
                continue
        else:
            continue
        if support > best_support:
            best_target = target
            best_support = support
    return best_target


def joker_target_keep(hand, target, state=None):
    kind, value = target
    if kind == "suit":
        return {
            i for i, card in enumerate(hand) if card_matches_suit(card, value, state)
        }
    made_hand = TARGET_HAND_FINDERS[value](hand, state)
    if made_hand:
        return set(made_hand)
    ranks, groups = rank_groups(hand)
    if value == "pair":
        return set(find_high_card(hand))
    if value == "two pair":
        pairs = [rank for rank, count in groups if count >= 2]
        keep = set()
        for rank in pairs[:2]:
            keep.update(indices_of(ranks, rank))
        if len(pairs) == 1:
            extras = [
                i for i in sorted_by_rank(hand, range(len(hand))) if i not in keep
            ]
            keep.update(extras[:1])
        elif not pairs:
            keep.update(sorted_by_rank(hand, range(len(hand)))[:2])
        return keep
    if value == "three of a kind":
        if groups and groups[0][1] == 2:
            keep = set(indices_of(ranks, groups[0][0]))
            extras = [
                i for i in sorted_by_rank(hand, range(len(hand))) if i not in keep
            ]
            keep.update(extras[:1])
            return keep
        if groups and groups[0][1] >= 2:
            return set(indices_of(ranks, groups[0][0])[:3])
        return set(sorted_by_rank(hand, range(len(hand)))[:2])
    if value == "straight":
        return set(best_straight_draw(hand, state))
    if value == "flush":
        return set(best_suit_draw(hand, state))
    if value == "straight flush":
        return set(straight_flush_draw(hand, state))
    return set()


def cards_to_keep(hand, play, state=None):
    if not hand:
        return set()
    stones = {
        i
        for i, card in enumerate(hand)
        if card_modifier(card, "enhancement") == "STONE"
    }
    ranks, groups = rank_groups(hand)
    best_count = groups[0][1] if groups else 0
    if best_count >= 2:
        return set(play) | stones
    draw = suit_draw(hand, PARAMS["flush_draw_size"], state) or straight_draw(
        hand, PARAMS["straight_draw_size"], state
    )
    if draw:
        return set(draw) | stones
    ranks = card_ranks(hand)
    by_rank = sorted(
        range(len(hand)),
        key=lambda i: (
            i in play,
            rank_value(ranks[i]),
        ),
        reverse=True,
    )
    return set(by_rank[: PARAMS["keep_high_cards"]]) | stones


def discard_priority(hand, index):
    card = hand[index]
    seal = card_modifier(card, "seal")
    enhancement = card_modifier(card, "enhancement")
    edition = card_modifier(card, "edition")
    ranks = card_ranks(hand)
    return (
        0 if seal == "PURPLE" else 1,
        1
        if (
            seal in {"RED", "GOLD", "BLUE"}
            or enhancement in {"GOLD", "STEEL", "STONE"}
            or edition in {"FOIL", "HOLO", "POLYCHROME"}
        )
        else 0,
        rank_value(ranks[index]),
        card_rank_chips(card),
    )


def junk_cards(hand, keep):
    junk = [i for i in range(len(hand)) if i not in keep]
    return sorted(junk, key=lambda i: discard_priority(hand, i))[:HAND_SIZE]


def pad_with_junk(hand, play):
    extra = [i for i in range(len(hand)) if i not in play]
    return play + extra[: HAND_SIZE - len(play)]


def decide_unconstrained(hand, state):
    if not hand:
        return [], []
    priority_name, priority_play, priority_is_made = best_hand(hand, state)
    name, play, is_made = best_scoring_play(
        hand,
        priority_name,
        priority_play,
        priority_is_made,
        state,
    )
    play = add_scoring_stones(hand, play)
    score_reaches_blind = blind_is_reached(hand, name, play, state)
    if score_reaches_blind is True:
        return play, []
    round_state = state.get("round", {})
    discards_left = round_state.get("discards_left", 1)
    if score_reaches_blind is False and discards_left <= 0:
        return pad_with_junk(hand, play), []
    if is_made and (score_reaches_blind is not False or len(play) == HAND_SIZE):
        return play, []
    target = joker_hand_target(hand, state)
    if target and discards_left > 0:
        kind, value = target
        if (
            kind == "hand"
            and TARGET_HAND_FINDERS[value](hand, state)
            and score_reaches_blind is not False
        ):
            return play, []
        keep = joker_target_keep(hand, target, state)
        keep.update(
            i
            for i, card in enumerate(hand)
            if card_modifier(card, "enhancement") == "STONE"
        )
        junk = junk_cards(hand, keep)
        if junk:
            return [], junk
    if discards_left <= 0:
        return pad_with_junk(hand, play), []
    keep = cards_to_keep(hand, priority_play, state)
    junk = junk_cards(hand, keep)
    return play, junk


def active_boss_effect(state):
    blinds = state.get("blinds")
    if isinstance(blinds, dict):
        blinds = list(blinds.values())
    elif isinstance(blinds, list):
        blinds = list(blinds)
    else:
        print("Cannot determine active blind; using unconstrained decisions")
        return None
    current = [
        blind
        for blind in blinds
        if isinstance(blind, dict)
        and str(blind.get("status", "")).strip().upper() == "CURRENT"
    ]
    if len(current) > 1:
        print("Multiple active blinds; using unconstrained decisions")
        return None
    if not current:
        print("Cannot identify active blind; using unconstrained decisions")
        return None
    blind_type = current[0].get("type")
    if not isinstance(blind_type, str) or not blind_type.strip():
        print(
            "Active blind type is missing or malformed; using unconstrained decisions"
        )
        return None
    blind_type = blind_type.strip().upper()
    if blind_type in {"SMALL", "BIG"}:
        return None
    if blind_type != "BOSS":
        print(
            f"Unknown active blind type: {blind_type!r}; using unconstrained decisions"
        )
        return None
    boss = current[0]
    name = boss.get("name")
    effect = boss.get("effect")
    if (
        isinstance(name, str)
        and name.strip().casefold() == "the psychic"
        and isinstance(effect, str)
        and effect.strip().casefold() == "must play 5 cards"
    ):
        return "five_cards"
    print(
        f"Unsupported active boss blind: {name!r}, effect: {effect!r}; "
        "using unconstrained decisions"
    )
    return None


def psychic_play(hand, state):
    priority = {name: index for index, (name, _, _) in enumerate(HAND_FINDERS)}
    choices = []
    for selected in combinations(range(len(hand)), HAND_SIZE):
        subset = [hand[i] for i in selected]
        name, scoring, _ = best_hand(subset, state)
        scoring = add_scoring_stones(subset, scoring)
        scoring = [selected[i] for i in scoring]
        score = hand_score_estimates(hand, name, scoring, state, selected)
        strength = sum(card_rank_chips(hand[i]) for i in scoring)
        choices.append((selected, name, scoring, score, strength))
    if not choices:
        return None
    target = current_blind_score(state)
    reaching = [
        choice
        for choice in choices
        if choice[3] is not None and target is not None and choice[3][0] >= target
    ]
    if reaching:
        choices = reaching
    all_scored = all(choice[3] is not None for choice in choices)
    discards_left = state.get("round", {}).get("discards_left", 1)
    if all_scored and not reaching and discards_left <= 0:
        key = lambda choice: (-choice[3][1], priority[choice[1]], -choice[4])
    else:
        key = lambda choice: (
            priority[choice[1]],
            -(choice[3][1] if all_scored else choice[4]),
        )
    selected, name, scoring, score, _ = min(choices, key=key)
    filler = sorted(
        (i for i in selected if i not in scoring),
        key=lambda i: discard_priority(hand, i),
    )
    return name, scoring + filler, score


def decide(hand, state):
    effect = active_boss_effect(state)
    if effect != "five_cards":
        return decide_unconstrained(hand, state)
    choice = psychic_play(hand, state)
    discards_left = state.get("round", {}).get("discards_left", 1)
    if choice is None:
        if discards_left > 0 and hand:
            return [], junk_cards(hand, set())
        raise RuntimeError("The Psychic requires five cards, but fewer are available")
    _, play, score = choice
    target = current_blind_score(state)
    if score is not None and target is not None and score[0] >= target:
        return play, []
    _, discard = decide_unconstrained(hand, state)
    if discard:
        return [], discard
    return play, []


def planet_indices(state):
    held = state.get("consumables", {}).get("cards", [])
    return [i for i, card in enumerate(held) if card.get("set") == "PLANET"]


def consumable_use_rejected(error, card):
    details = getattr(error, "rpc_error", {})
    if not isinstance(details, dict) or not isinstance(details.get("data"), dict):
        return False
    return (
        details.get("code") == -32003
        and details.get("data", {}).get("name") == "NOT_ALLOWED"
        and details.get("message")
        == f"Consumable '{card.get('label')}' cannot be used at this time"
    )


def use_held_planets(state):
    if state.get("state") != "SELECTING_HAND":
        return state
    planets = planet_indices(state)
    actions = 0
    while planets:
        if actions >= PLANET_ACTION_LIMIT:
            raise RuntimeError(
                f"Planet use loop reached {actions} actions without completing"
            )
        held = state.get("consumables", {}).get("cards", [])
        index = planets[0]
        if index >= len(held):
            break
        consumed = copy.deepcopy(held[index])
        try:
            state = rpc("use", {"consumable": index})
        except RuntimeError as error:
            if not consumable_use_rejected(error, consumed):
                raise
            print(f"Deferring planet: {error}")
            planets = planets[1:]
            continue
        actions += 1
        remaining = state.get("consumables", {}).get("cards", [])
        consumed_count = sum(card == consumed for card in held)
        remaining_count = sum(card == consumed for card in remaining)
        planet_count = len(planet_indices(state))
        consumed_verified = remaining_count < consumed_count or planet_count < len(
            planets
        )
        if not consumed_verified:
            raise RuntimeError("Planet use made no progress")
        planets = [i for i in planet_indices(state) if i >= index]
    return state


CONSUMABLE_TARGET_COUNTS = {
    "c_fool": 0,
    "c_high_priestess": 0,
    "c_emperor": 0,
    "c_hermit": 0,
    "c_wheel_of_fortune": 0,
    "c_temperance": 0,
    "c_judgement": 0,
    "c_lovers": 1,
    "c_chariot": 1,
    "c_justice": 1,
    "c_devil": 1,
    "c_tower": 1,
    "c_magician": 2,
    "c_empress": 2,
    "c_heirophant": 2,
    "c_strength": 2,
    "c_hanged_man": 2,
    "c_death": 2,
    "c_star": 3,
    "c_moon": 3,
    "c_sun": 3,
    "c_world": 3,
    "c_familiar": 0,
    "c_grim": 0,
    "c_incantation": 0,
    "c_wraith": 0,
    "c_sigil": 0,
    "c_ouija": 0,
    "c_ectoplasm": 0,
    "c_immolate": 0,
    "c_ankh": 0,
    "c_hex": 0,
    "c_soul": 0,
    "c_black_hole": 0,
    "c_talisman": 1,
    "c_aura": 1,
    "c_deja_vu": 1,
    "c_trance": 1,
    "c_medium": 1,
    "c_cryptid": 1,
}

UP_TO_TARGET_KEYS = {
    "c_strength",
    "c_hanged_man",
    "c_star",
    "c_moon",
    "c_sun",
    "c_world",
}


def consumable_target_count(card):
    key = card.get("key")
    if card.get("set") == "PLANET":
        return 0
    if key not in CONSUMABLE_TARGET_COUNTS:
        return None
    return CONSUMABLE_TARGET_COUNTS[key]


def consumable_targets(card, hand):
    target_count = consumable_target_count(card)
    if target_count is None:
        return None
    if target_count == 0:
        return []
    if card.get("key") in UP_TO_TARGET_KEYS:
        if not hand:
            return None
        return list(range(min(target_count, len(hand))))
    if len(hand) < target_count:
        return None
    return list(range(target_count))


def area_has_room(area):
    if not isinstance(area, dict):
        return False
    return area.get("count", len(area.get("cards", []))) < area.get("limit", 0)


def has_joker_without_edition(state):
    for joker in state.get("jokers", {}).get("cards", []):
        modifiers = card_field_maps(joker, "modifier")
        if not any(modifier.get("edition") for modifier in modifiers):
            return True
    return False


def consumable_is_usable(card, state):
    key = card.get("key")
    jokers = state.get("jokers", {}).get("cards", [])
    hand = state.get("hand", {}).get("cards", [])
    if key in {"c_judgement", "c_wraith", "c_soul"} and not area_has_room(
        state.get("jokers")
    ):
        return False
    if key == "c_ankh" and not jokers:
        return False
    if key == "c_hex" and (not jokers or not has_joker_without_edition(state)):
        return False
    if key == "c_wheel_of_fortune" and not has_joker_without_edition(state):
        return False
    if key == "c_ectoplasm" and not jokers:
        return False
    if (
        key in {"c_familiar", "c_grim", "c_incantation", "c_sigil", "c_ouija"}
        and not hand
    ):
        return False
    if key == "c_immolate" and len(hand) < 5:
        return False
    return not (
        key in {"c_fool", "c_high_priestess", "c_emperor"}
        and not area_has_room(state.get("consumables"))
    )


def use_consumable(state):
    if state.get("state") != "SELECTING_HAND":
        return state
    held = state.get("consumables", {}).get("cards", [])
    hand = state.get("hand", {}).get("cards", [])
    for index, card in enumerate(held):
        if not consumable_is_usable(card, state):
            continue
        targets = consumable_targets(card, hand)
        if targets is None:
            continue
        params: dict[str, object] = {"consumable": index}
        if targets:
            params["cards"] = targets
        elif card.get("set") not in {"TAROT", "SPECTRAL"}:
            continue
        try:
            return rpc("use", params)
        except RuntimeError as error:
            if not consumable_use_rejected(error, card):
                raise
            print(f"Deferring consumable: {error}")
            return rpc("gamestate")
    return state


def sellable_consumable(state):
    consumables = state.get("consumables", {})
    if not PARAMS["sell_weak_consumables"]:
        return None
    if consumables.get("count", len(consumables.get("cards", []))) < consumables.get(
        "limit", 0
    ):
        return None
    cards = consumables.get("cards", [])
    for index, card in enumerate(cards):
        if card.get("set") != "PLANET" and card_modifier(card, "edition") != "NEGATIVE":
            return index
    return None


def rearrange_hand(state, play):
    if not PARAMS["rearrange_for_effects"]:
        return None
    hand = state.get("hand", {}).get("cards", [])
    jokers = state.get("jokers", {}).get("cards", [])
    order_keys = {"j_hanging_chad"}
    if not hand or not any(card.get("key") in order_keys for card in jokers):
        return None
    ordered = list(play)
    if any(card.get("key") == "j_hanging_chad" for card in jokers) and ordered:
        ordered = [ordered[0]] + [index for index in play if index not in {ordered[0]}]
    remaining = [index for index in range(len(hand)) if index not in ordered]
    permutation = ordered + remaining
    if permutation == list(range(len(hand))):
        return None
    return permutation


def is_full(area):
    return area["count"] >= area["limit"]


def shop_affordable(money, price):
    floor = -DEBT["limit"] if DEBT["limit"] else PARAMS["reroll_reserve"]
    return price == 0 or money - price >= floor


def shop_card_value(card, state):
    card_set = card.get("set")
    if card_set == "JOKER":
        if card["cost"]["buy"] > PARAMS["max_joker_price"]:
            return None
        if is_full(state["jokers"]) and card_modifier(card, "edition") != "NEGATIVE":
            return None
        return PARAMS["shop_joker_value"] + joker_score(card)
    if card_set in {"PLANET", "TAROT", "SPECTRAL"}:
        if is_full(state["consumables"]) and card_modifier(card, "edition") != "NEGATIVE":
            return None
        if card_set == "PLANET":
            return PARAMS["shop_planet_value"] if PARAMS["buy_planets"] else None
        if not PARAMS["buy_consumables"] or consumable_target_count(card) is None:
            return None
        if card.get("key") in {"c_judgement", "c_wraith", "c_soul"} and is_full(
            state["jokers"]
        ):
            return None
        value = PARAMS["shop_consumable_value"]
        if card.get("key") in {
            "c_wraith",
            "c_ankh",
            "c_hex",
            "c_ectoplasm",
            "c_ouija",
            "c_immolate",
        }:
            value -= PARAMS["shop_risky_consumable_penalty"]
        return value
    if card_set in {"DEFAULT", "ENHANCED"} and PARAMS["buy_playing_cards"]:
        bonus = any(
            card_modifier(card, field) for field in ("enhancement", "edition", "seal")
        )
        return PARAMS["shop_playing_card_value"] + (
            PARAMS["shop_playing_modifier_bonus"] if bonus else 0
        )
    return None


def shop_net_value(value, price):
    return value - price * PARAMS["shop_cost_weight"]


def matching_shop_offers(cards, offer):
    signature = {
        key: value
        for key, value in offer.items()
        if key not in {"id", "state"}
    }
    return [
        index
        for index, card in enumerate(cards)
        if {
            key: value
            for key, value in card.items()
            if key not in {"id", "state"}
        }
        == signature
    ]


def shop_options(state):
    options = []
    for index, card in enumerate(state["shop"]["cards"]):
        price = card["cost"]["buy"]
        value = shop_card_value(card, state)
        if value is not None and shop_affordable(state["money"], price):
            options.append((shop_net_value(value, price), 0, price, index))
    if PARAMS["buy_packs"]:
        for index, pack in enumerate(state.get("packs", {}).get("cards", [])):
            cost = pack.get("cost", {}).get("buy")
            key = pack.get("key", "")
            if (
                isinstance(cost, int)
                and cost <= PARAMS["max_pack_price"]
                and shop_affordable(state["money"], cost)
                and not (key.startswith("p_buffoon_") and is_full(state["jokers"]))
            ):
                value = PARAMS["shop_pack_value"]
                if "_jumbo_" in key:
                    value += PARAMS["shop_jumbo_pack_bonus"]
                elif "_mega_" in key:
                    value += PARAMS["shop_mega_pack_bonus"]
                options.append(
                    (shop_net_value(value, cost), 2, cost, index)
                )
    if PARAMS["buy_vouchers"]:
        for index, voucher in enumerate(state.get("vouchers", {}).get("cards", [])):
            price = voucher["cost"]["buy"]
            if shop_affordable(state["money"], price):
                options.append(
                    (shop_net_value(PARAMS["shop_voucher_value"], price), 3, price, index)
                )
    replacement = joker_replacement(state)
    if replacement is not None:
        weakest, index = replacement
        old = state["jokers"]["cards"][weakest]
        card = state["shop"]["cards"][index]
        net_price = card["cost"]["buy"] - old.get("cost", {}).get("sell", 0)
        value = PARAMS["shop_joker_value"] + joker_score(card) - joker_score(old)
        options.append((shop_net_value(value, net_price), 4, net_price, index))
    sale = shop_consumable_sale(state)
    if sale is not None:
        held_index, offer_index = sale
        held = state["consumables"]["cards"][held_index]
        offer = state["shop"]["cards"][offer_index]
        net_price = offer["cost"]["buy"] - held.get("cost", {}).get("sell", 0)
        value = shop_net_value(PARAMS["shop_planet_value"], net_price)
        options.append((value, 5, net_price, offer_index))
    eligible = [option for option in options if option[0] >= PARAMS["shop_min_value"]]
    return [
        (kind, price, index)
        for _, kind, price, index in sorted(
            eligible, key=lambda option: (-option[0], option[2], option[1], option[3])
        )
    ]


def affordable_voucher(state):
    if not PARAMS["buy_vouchers"]:
        return None
    for index, card in enumerate(state["vouchers"]["cards"]):
        if shop_affordable(state["money"], card["cost"]["buy"]):
            return index
    return None


def weakest_joker(state):
    jokers = state["jokers"]["cards"]
    sellable = [
        i
        for i, card in enumerate(jokers)
        if not any(
            modifier.get("eternal") for modifier in card_field_maps(card, "modifier")
        )
           and card_modifier(card, "edition") != "NEGATIVE"
           and card.get("key") != "j_credit_card"
    ]
    if not sellable:
        return None
    return min(sellable, key=lambda i: joker_score(jokers[i]))


def joker_score(card):
    score = 0
    if card.get("key") in HAND_JOKER_TARGETS or card.get("key") in SUIT_JOKERS:
        score += PARAMS["joker_synergy_bonus"]
    if any(value.get("effect") for value in card_field_maps(card, "value")):
        score += PARAMS["joker_effect_bonus"]
    modifiers = card_field_maps(card, "modifier")
    if any(modifier.get("edition") for modifier in modifiers):
        score += PARAMS["joker_edition_bonus"]
    if any(modifier.get("rental") for modifier in modifiers):
        score -= PARAMS["joker_debuff_penalty"]
    if any(state.get("debuff") for state in card_field_maps(card, "state")):
        score -= PARAMS["joker_debuff_penalty"]
    return score


def better_shop_joker(state, weakest_card):
    cost = weakest_card.get("cost")
    weakest_sell_value = cost.get("sell", 0) if isinstance(cost, dict) else 0
    weakest_score = joker_score(weakest_card)
    candidates = []
    for card_index, card in enumerate(state["shop"]["cards"]):
        price = card["cost"]["buy"]
        if (
            card["set"] != "JOKER"
            or card.get("key") is None
            or card_modifier(card, "edition") == "NEGATIVE"
            or price > PARAMS["max_joker_price"]
            or len(matching_shop_offers(state["shop"]["cards"], card)) != 1
        ):
            continue
        if (
            price > weakest_sell_value + PARAMS["sell_price_margin"]
            or not shop_affordable(state["money"] + weakest_sell_value, price)
        ):
            continue
        score = joker_score(card)
        if score >= weakest_score + PARAMS["swap_score_margin"]:
            candidates.append((-score, price, card_index))
    return min(candidates)[2] if candidates else None


def joker_replacement(state):
    if not PARAMS["sell_weak_jokers"] or not is_full(state["jokers"]):
        return None
    weakest_index = weakest_joker(state)
    if weakest_index is None:
        return None
    weakest = state["jokers"]["cards"][weakest_index]
    replacement_index = better_shop_joker(state, weakest)
    if replacement_index is None:
        return None
    return weakest_index, replacement_index


def can_reroll(state, rerolls_done):
    if rerolls_done >= PARAMS["max_rerolls"]:
        return False
    cost = state["round"]["reroll_cost"]
    if cost > state["money"]:
        return False
    if not shop_affordable(state["money"], cost):
        return False
    if cost * PARAMS["shop_cost_weight"] > PARAMS["reroll_expected_value"]:
        return False
    replacement = joker_replacement(state)
    if replacement is not None:
        weakest, index = replacement
        old = state["jokers"]["cards"][weakest]
        card = state["shop"]["cards"][index]
        price = card["cost"]["buy"] - old.get("cost", {}).get("sell", 0)
        value = PARAMS["shop_joker_value"] + joker_score(card) - joker_score(old)
        if shop_net_value(value, price) >= PARAMS["reroll_keep_value"]:
            return False
    for card in state["shop"]["cards"]:
        price = card["cost"]["buy"]
        value = shop_card_value(card, state)
        if (
            value is not None
            and shop_affordable(state["money"], price)
            and shop_net_value(value, price) >= PARAMS["reroll_keep_value"]
        ):
            return False
    return True


def shop_consumable_sale(state):
    index = sellable_consumable(state)
    if index is None or not PARAMS["buy_planets"]:
        return None
    card = state["consumables"]["cards"][index]
    sale_value = card.get("cost", {}).get("sell", 0)
    candidates = []
    for offer_index, offer in enumerate(state["shop"]["cards"]):
        if (
            offer.get("set") != "PLANET"
            or offer.get("key") is None
            or card_modifier(offer, "edition") == "NEGATIVE"
            or len(matching_shop_offers(state["shop"]["cards"], offer)) != 1
        ):
            continue
        price = offer["cost"]["buy"]
        if (
            shop_affordable(state["money"] + sale_value, price)
            and shop_net_value(PARAMS["shop_planet_value"], price - sale_value)
            >= PARAMS["shop_min_value"]
        ):
            candidates.append((price, offer_index))
    return (index, min(candidates)[1]) if candidates else None


def buy_unique_shop_offer(state, offer, description):
    matches = matching_shop_offers(state["shop"]["cards"], offer)
    if not matches:
        raise RuntimeError(f"{description} disappeared after sale")
    if len(matches) != 1:
        raise RuntimeError(f"{description} became ambiguous after sale")
    if not shop_affordable(state["money"], offer["cost"]["buy"]):
        raise RuntimeError(f"{description} became unaffordable after sale")
    return rpc("buy", {"card": matches[0]})


def shop(state):
    rerolls_done = 0
    actions = 0
    while actions < SHOP_ACTION_LIMIT:
        previous = copy.deepcopy(state)
        DEBT["limit"] = PARAMS["credit_card_debt"] if has_active_joker(state, "j_credit_card") else 0
        options = shop_options(state)
        if options and options[0][0] in {4, 5} and actions + 2 > SHOP_ACTION_LIMIT:
            raise RuntimeError("Shop loop cannot complete replacement within action limit")
        if options and options[0][0] == 4:
            weakest_index, replacement_index = joker_replacement(state)
            replacement_card = copy.deepcopy(state["shop"]["cards"][replacement_index])
            state = rpc("sell", {"joker": weakest_index})
            actions += 1
            state = buy_unique_shop_offer(state, replacement_card, "Joker replacement")
            actions += 1
        elif options and options[0][0] == 5:
            held_index, offer_index = shop_consumable_sale(state)
            offer = copy.deepcopy(state["shop"]["cards"][offer_index])
            state = rpc("sell", {"consumable": held_index})
            actions += 1
            state = buy_unique_shop_offer(state, offer, "Planet offer")
            actions += 1
        elif options:
            kind, _price, index = options[0]
            if kind == 2:
                state = rpc("buy", {"pack": index})
            elif kind == 3:
                state = rpc("buy", {"voucher": index})
            else:
                state = rpc("buy", {"card": index})
            if state.get("state") == "SMODS_BOOSTER_OPENED":
                return state
            actions += 1
        elif can_reroll(state, rerolls_done):
            state = rpc("reroll")
            rerolls_done += 1
            actions += 1
        else:
            break
        if state == previous:
            raise RuntimeError("Shop action made no progress")
    if actions >= SHOP_ACTION_LIMIT and (
        shop_options(state) or can_reroll(state, rerolls_done)
    ):
        raise RuntimeError(f"Shop loop reached {actions} actions without completing")
    return rpc("next_round")


def play_hand(state):
    state = use_held_planets(state)
    state = use_consumable(state)
    if state.get("state") != "SELECTING_HAND":
        return state
    hand = state.get("hand", {}).get("cards", [])
    if not hand:
        raise RuntimeError("SELECTING_HAND has no cards")
    play, discard = decide(hand, state)
    permutation = rearrange_hand(state, play)
    if permutation is not None:
        state = rpc("rearrange", {"hand": permutation})
        hand = state.get("hand", {}).get("cards", hand)
        play, discard = decide(hand, state)
    if discard:
        return rpc("discard", {"cards": discard})
    return rpc("play", {"cards": play})


def blind_action(state):
    if not PARAMS["skip_blinds"]:
        return rpc("select")
    blinds = state.get("blinds", {})
    if isinstance(blinds, dict):
        entries = list(blinds.values())
    elif isinstance(blinds, list):
        entries = blinds
    else:
        entries = []
    for blind in entries:
        if not isinstance(blind, dict):
            continue
        blind_type = str(blind.get("type", "")).upper()
        blind_name = str(blind.get("name", "")).lower()
        status = str(blind.get("status", "")).upper()
        if status != "SELECT":
            continue
        if (
            blind_type in {"SMALL", "BIG"}
            or "small blind" in blind_name
            or "big blind" in blind_name
        ):
            return rpc("skip")
    return rpc("select")


def pack_action(state):
    pack = state.get("pack", {})
    cards = pack.get("cards", []) if isinstance(pack, dict) else []
    if not cards:
        return rpc("pack", {"skip": True})
    hand = state.get("hand", {}).get("cards", [])
    for index, card in enumerate(cards):
        card_set = card.get("set")
        if card_set in {"JOKER", "PLANET"}:
            is_negative = any(
                modifier.get("edition") == "NEGATIVE"
                for modifier in card_field_maps(card, "modifier")
            )
            area = "jokers" if card_set == "JOKER" else "consumables"
            if area_has_room(state.get(area)) or is_negative:
                return rpc("pack", {"card": index})
            continue
        if card_set in {"DEFAULT", "ENHANCED"}:
            return rpc("pack", {"card": index})
        if card_set in {"TAROT", "SPECTRAL"}:
            if not consumable_is_usable(card, state):
                continue
            targets = consumable_targets(card, hand)
            if targets is None:
                continue
            if targets:
                return rpc("pack", {"card": index, "targets": targets})
            return rpc("pack", {"card": index})
    return rpc("pack", {"skip": True})


def step(state):
    observe_joker_field_shapes(state)
    state_name = state.get("state")
    if not isinstance(state_name, str) or not state_name:
        raise RuntimeError("Game state is missing")
    match state_name:
        case "BLIND_SELECT":
            return blind_action(state)
        case "SELECTING_HAND":
            return play_hand(state)
        case "ROUND_EVAL":
            return rpc("cash_out")
        case "SHOP":
            return shop(state)
        case "SMODS_BOOSTER_OPENED":
            return pack_action(state)
        case "MENU":
            raise RuntimeError("MENU state requires an explicit start or menu action")
        case "GAME_OVER":
            raise RuntimeError("GAME_OVER state has no further game action")
        case _:
            raise RuntimeError(f"Unknown game state: {state_name!r}")


def report(state):
    if state.get("won"):
        print(f"Victory! Final ante: {state.get('ante_num', 0)}")
    else:
        print(
            f"Game over at ante {state.get('ante_num', 0)}, round {overall_round_score(state)}"
        )


def overall_round_score(state):
    return state.get("round_num", 0)


def last_observed_context(state):
    round_state = state.get("round")
    if not isinstance(round_state, dict):
        round_state = {}
    blinds = state.get("blinds")
    if isinstance(blinds, dict):
        blind_entries = list(blinds.values())
    elif isinstance(blinds, list):
        blind_entries = blinds
    else:
        blind_entries = []
    return {
        "state": state.get("state"),
        "ante_num": state.get("ante_num", 0),
        "round_num": state.get("round_num", 0),
        "won": state.get("won", False),
        "money": state.get("money"),
        "round": {
            name: round_state.get(name)
            for name in (
                "hands_left",
                "hands_played",
                "discards_left",
                "discards_used",
                "chips",
            )
            if name in round_state
        },
        "blinds": [
            {
                name: blind.get(name)
                for name in ("type", "status", "name", "effect", "score")
                if name in blind
            }
            for blind in blind_entries
            if isinstance(blind, dict)
        ],
    }


def random_seed():
    return "".join(random.choice(SEED_CHARS) for _ in range(8))


def load_seeds():
    if not os.path.exists(SEEDS_FILE):
        raise FileNotFoundError(f"Fixed benchmark seed file not found: {SEEDS_FILE}")
    with open(SEEDS_FILE) as file:
        seeds = json.load(file)
    if not isinstance(seeds, list) or len(seeds) != GAMES_PER_TEST:
        raise ValueError(
            f"{SEEDS_FILE} must contain exactly {GAMES_PER_TEST} fixed seeds"
        )
    if not all(isinstance(seed, str) and seed for seed in seeds):
        raise ValueError(f"{SEEDS_FILE} must contain only non-empty seed strings")
    if len(set(seeds)) != len(seeds):
        raise ValueError(f"{SEEDS_FILE} must contain 20 distinct seeds")
    return seeds


def archive_results():
    if LOG_FILE.exists():
        ARCHIVE_DIR.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        LOG_FILE.replace(ARCHIVE_DIR / f"results_{timestamp}.csv")


def log_crash(seed, state, error):
    with open(CRASH_FILE, "a") as file:
        file.write(
            json.dumps(
                {
                    "time": int(time.time()),
                    "seed": seed,
                    "error": repr(error),
                    "params": PARAMS,
                    "state": state,
                }
            )
            + "\n"
        )


def play_game(seed):
    ACTION_COUNTS.clear()
    JOKER_FIELD_SHAPES.clear()
    rpc("menu")
    state = rpc(
        "start",
        {
            "deck": BENCHMARK_DECK,
            "stake": BENCHMARK_STAKE,
            "seed": seed,
        },
    )
    if not isinstance(state, dict) or not state.get("state"):
        raise RuntimeError("Start returned a game state with no state field")
    print(f"Started game with seed: {state['seed']}")
    steps = 0
    previous_signature = None
    repeated_states = 0
    try:
        while state["state"] != "GAME_OVER":
            if steps >= MAX_STEPS_PER_GAME:
                raise RuntimeError(f"Stuck in state {state['state']}")
            signature = json.dumps(state, sort_keys=True, default=str)
            if signature == previous_signature:
                repeated_states += 1
            else:
                repeated_states = 0
            if repeated_states >= MAX_STATE_REPEATS:
                raise RuntimeError(
                    f"No progress in state {state['state']}: "
                    f"state repeated {repeated_states + 1} times"
                )
            previous_signature = signature
            state = step(state)
            steps += 1
    except (
        RuntimeError,
        KeyError,
        TypeError,
        ValueError,
        requests.exceptions.RequestException,
        OSError,
    ) as error:
        log_crash(seed, state, error)
        raise
    report(state)
    return state


def log_result(state, params):
    is_new_file = not os.path.exists(LOG_FILE)
    with open(LOG_FILE, "a", newline="") as file:
        writer = csv.writer(file)
        if is_new_file:
            writer.writerow(LOG_HEADER)
        writer.writerow(
            [
                int(time.time()),
                state.get("seed"),
                state.get("ante_num", 0),
                overall_round_score(state),
                state.get("won", False),
                json.dumps(params),
                json.dumps(dict(ACTION_COUNTS), sort_keys=True),
                json.dumps(sorted(JOKER_FIELD_SHAPES)),
                json.dumps(last_observed_context(state), sort_keys=True),
            ]
        )


def average_score(params, seeds):
    PARAMS.update(params)
    rounds = []
    for seed in seeds:
        final = play_game(seed)
        log_result(final, params)
        rounds.append(overall_round_score(final))
    return sum(rounds) / len(rounds)


def tweak(params):
    new = copy.deepcopy(params)
    moves = [
        (name, value)
        for name, (low, high, step_size) in TWEAKS.items()
        for value in (new[name] - step_size, new[name] + step_size)
        if low <= value <= high
    ]
    if not moves:
        raise ValueError("No valid parameter tweaks available")
    name, value = random.choice(moves)
    new[name] = value
    return new


def save_best(params, score):
    with open(BEST_FILE, "w") as file:
        json.dump(
            {"params": params, "score": score, "code_version": CODE_VERSION}, file
        )


def load_best():
    if not os.path.exists(BEST_FILE):
        return copy.deepcopy(PARAMS), None
    with open(BEST_FILE) as file:
        data = json.load(file)
    params = copy.deepcopy(PARAMS)
    params.update(
        {name: value for name, value in data["params"].items() if name in params}
    )
    if set(data["params"]) != set(PARAMS) or data.get("code_version") != CODE_VERSION:
        return params, None
    return params, data["score"]


def main():
    archive_results()
    run_number = len(list(ARCHIVE_DIR.glob("results_*.csv")))
    random.seed(f"{TUNING_RANDOM_SEED}-{run_number}")
    seeds = load_seeds()
    best_params, best_score = load_best()
    if best_score is None:
        best_score = average_score(best_params, seeds)
        save_best(best_params, best_score)
    print(f"Starting score: {best_score:.2f}")
    for round_number in range(ROUNDS_OF_TUNING):
        candidate = tweak(best_params)
        try:
            score = average_score(candidate, seeds)
        except (
            RuntimeError,
            KeyError,
            TypeError,
            ValueError,
            requests.exceptions.RequestException,
            OSError,
        ) as error:
            print(f"Round {round_number + 1}: skipped after error: {error}")
            continue
        print(f"Round {round_number + 1}: {score:.2f} vs best {best_score:.2f}")
        if score > best_score:
            best_params, best_score = candidate, score
            save_best(best_params, best_score)
            print(f"New best: {best_params}")


if __name__ == "__main__":
    main()
