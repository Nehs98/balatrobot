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
}

ACTION_COUNTS = Counter()
JOKER_FIELD_SHAPES = set()


def rpc(method, params=None):
    response = requests.post(URL, json={
        "jsonrpc": "2.0",
        "method": method,
        "params": params or {},
        "id": 1,
    }, timeout=RPC_TIMEOUT_SECONDS)
    data = response.json()
    if "error" in data:
        raise Exception(data["error"]["message"])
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
                JOKER_FIELD_SHAPES.add(f"{area_name}.{field}:{type(card.get(field)).__name__}")


def card_field_maps(card, field):
    value = card.get(field)
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def rank_value(rank):
    return RANKS.index(rank)


def card_ranks(hand):
    return [card["value"]["rank"] for card in hand]


def card_suits(hand):
    return [card["value"]["suit"] for card in hand]


def indices_of(values, target):
    return [i for i, value in enumerate(values) if value == target]


def sorted_by_rank(hand, indices):
    ranks = card_ranks(hand)
    return sorted(indices, key=lambda i: rank_value(ranks[i]), reverse=True)


def straight_windows():
    values = list(range(len(RANKS)))
    windows = [values[i:i + HAND_SIZE] for i in range(len(values) - HAND_SIZE + 1)]
    ace_low = [values[-1]] + values[:HAND_SIZE - 1]
    return windows[::-1] + [ace_low]


def find_straight_in(hand, indices):
    ranks = card_ranks(hand)
    first_index = {}
    for i in indices:
        first_index.setdefault(rank_value(ranks[i]), i)
    for window in straight_windows():
        if all(value in first_index for value in window):
            return [first_index[value] for value in window]
    return None


def find_flush(hand):
    suits = card_suits(hand)
    for suit, count in Counter(suits).items():
        if count >= HAND_SIZE:
            return sorted_by_rank(hand, indices_of(suits, suit))[:HAND_SIZE]
    return None


def find_straight_flush(hand):
    suits = card_suits(hand)
    for suit, count in Counter(suits).items():
        if count >= HAND_SIZE:
            found = find_straight_in(hand, indices_of(suits, suit))
            if found:
                return found
    return None


def find_straight(hand):
    return find_straight_in(hand, range(len(hand)))


def rank_groups(hand):
    ranks = card_ranks(hand)
    if not ranks:
        return [], []
    groups = sorted(
        Counter(ranks).items(),
        key=lambda item: (item[1], rank_value(item[0])),
        reverse=True,
    )
    return ranks, groups


def find_four_of_a_kind(hand):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 4:
        return indices_of(ranks, groups[0][0])[:4]
    return None


def find_full_house(hand):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 3 and len(groups) > 1 and groups[1][1] >= 2:
        return indices_of(ranks, groups[0][0])[:3] + indices_of(ranks, groups[1][0])[:2]
    return None


def find_three_of_a_kind(hand):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 3:
        return indices_of(ranks, groups[0][0])[:3]
    return None


def find_two_pair(hand):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 2 and len(groups) > 1 and groups[1][1] >= 2:
        return indices_of(ranks, groups[0][0])[:2] + indices_of(ranks, groups[1][0])[:2]
    return None


def find_pair(hand):
    ranks, groups = rank_groups(hand)
    if groups and groups[0][1] >= 2:
        return indices_of(ranks, groups[0][0])[:2]
    return None


def find_high_card(hand):
    if not hand:
        return []
    return sorted_by_rank(hand, range(len(hand)))[:1]


HAND_FINDERS = [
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
    name: finder for name, finder, _ in HAND_FINDERS
    if name in {"straight flush", "flush", "straight", "three of a kind", "two pair", "pair"}
}


def best_hand(hand):
    for name, finder, is_made in HAND_FINDERS:
        found = finder(hand)
        if found:
            return name, found, is_made
    return "high card", find_high_card(hand), False


def suit_draw(hand, size):
    suits = card_suits(hand)
    for suit, count in Counter(suits).items():
        if count == size:
            return indices_of(suits, suit)
    return None


def straight_draw(hand, size):
    ranks = card_ranks(hand)
    first_index = {}
    for i, rank in enumerate(ranks):
        first_index.setdefault(rank_value(rank), i)
    for window in straight_windows():
        have = [first_index[value] for value in window if value in first_index]
        if len(have) == size:
            return have
    return None


def best_straight_draw(hand):
    ranks = card_ranks(hand)
    first_index = {}
    for i, rank in enumerate(ranks):
        first_index.setdefault(rank_value(rank), i)
    best = []
    for window in straight_windows():
        found = [first_index[value] for value in window if value in first_index]
        if len(found) > len(best):
            best = found
    return best


def best_suit_draw(hand):
    suits = card_suits(hand)
    if not suits:
        return []
    counts = Counter(suits)
    suit = max(counts, key=lambda value: (counts[value], max(rank_value(card["value"]["rank"]) for card in hand if card["value"]["suit"] == value)))
    return indices_of(suits, suit)


def straight_flush_draw(hand):
    best = []
    suits = card_suits(hand)
    ranks = card_ranks(hand)
    for suit in dict.fromkeys(suits):
        suited_indices = indices_of(suits, suit)
        first_index = {}
        for i in suited_indices:
            first_index.setdefault(rank_value(ranks[i]), i)
        for window in straight_windows():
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
        key = card.get("key")
        if key in HAND_JOKER_TARGETS:
            target = ("hand", HAND_JOKER_TARGETS[key])
            support = len(joker_target_keep(hand, target))
        elif key in SUIT_JOKERS:
            target = ("suit", SUIT_JOKERS[key])
            support = len(indices_of(card_suits(hand), target[1]))
            if support < PARAMS["joker_suit_draw_size"]:
                continue
        else:
            continue
        if support > best_support:
            best_target = target
            best_support = support
    return best_target


def joker_target_keep(hand, target):
    kind, value = target
    if kind == "suit":
        return set(indices_of(card_suits(hand), value))
    made_hand = TARGET_HAND_FINDERS[value](hand)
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
            extras = [i for i in sorted_by_rank(hand, range(len(hand))) if i not in keep]
            keep.update(extras[:1])
        elif not pairs:
            keep.update(sorted_by_rank(hand, range(len(hand)))[:2])
        return keep
    if value == "three of a kind":
        if groups and groups[0][1] == 2:
            keep = set(indices_of(ranks, groups[0][0]))
            extras = [i for i in sorted_by_rank(hand, range(len(hand))) if i not in keep]
            keep.update(extras[:1])
            return keep
        if groups and groups[0][1] >= 2:
            return set(indices_of(ranks, groups[0][0])[:3])
        return set(sorted_by_rank(hand, range(len(hand)))[:2])
    if value == "straight":
        return set(best_straight_draw(hand))
    if value == "flush":
        return set(best_suit_draw(hand))
    if value == "straight flush":
        return set(straight_flush_draw(hand))
    return set()


def cards_to_keep(hand, play):
    if not hand:
        return set()
    ranks, groups = rank_groups(hand)
    best_count = groups[0][1]
    if best_count >= 2:
        return set(play)
    draw = suit_draw(hand, PARAMS["flush_draw_size"]) or straight_draw(hand, PARAMS["straight_draw_size"])
    if draw:
        return set(draw)
    ranks = card_ranks(hand)
    by_rank = sorted(range(len(hand)), key=lambda i: rank_value(ranks[i]), reverse=True)
    return set(by_rank[:PARAMS["keep_high_cards"]])


def pad_with_junk(hand, play):
    extra = [i for i in range(len(hand)) if i not in play]
    return play + extra[:HAND_SIZE - len(play)]


def decide(hand, state):
    if not hand:
        return [], []
    name, play, is_made = best_hand(hand)
    if is_made:
        return play, []
    discards_left = state.get("round", {}).get("discards_left", 1)
    target = joker_hand_target(hand, state)
    if target and discards_left > 0:
        kind, value = target
        if kind == "hand" and TARGET_HAND_FINDERS[value](hand):
            return play, []
        keep = joker_target_keep(hand, target)
        junk = [i for i in range(len(hand)) if i not in keep][:HAND_SIZE]
        if junk:
            return [], junk
    if discards_left <= 0:
        return pad_with_junk(hand, play), []
    keep = cards_to_keep(hand, play)
    junk = [i for i in range(len(hand)) if i not in keep][:HAND_SIZE]
    return play, junk


def planet_indices(state):
    held = state.get("consumables", {}).get("cards", [])
    return [i for i, card in enumerate(held) if card.get("set") == "PLANET"]


def use_held_planets(state):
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
        state = rpc("use", {"consumable": index})
        actions += 1
        remaining = state.get("consumables", {}).get("cards", [])
        consumed_count = sum(card == consumed for card in held)
        remaining_count = sum(card == consumed for card in remaining)
        planet_count = len(planet_indices(state))
        consumed_verified = remaining_count < consumed_count or planet_count < len(planets)
        if not consumed_verified:
            raise RuntimeError("Planet use made no progress")
        planets = planet_indices(state)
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
    if key in {"c_judgement", "c_wraith", "c_soul"}:
        if not area_has_room(state.get("jokers")):
            return False
    if key == "c_ankh" and not jokers:
        return False
    if key == "c_hex" and (not jokers or not has_joker_without_edition(state)):
        return False
    if key == "c_wheel_of_fortune" and not has_joker_without_edition(state):
        return False
    if key == "c_ectoplasm" and not jokers:
        return False
    if key in {"c_familiar", "c_grim", "c_incantation", "c_sigil", "c_ouija"} and not hand:
        return False
    if key == "c_immolate" and len(hand) < 5:
        return False
    if key in {"c_fool", "c_high_priestess", "c_emperor"}:
        if not area_has_room(state.get("consumables")):
            return False
    return True


def use_consumable(state):
    held = state.get("consumables", {}).get("cards", [])
    hand = state.get("hand", {}).get("cards", [])
    for index, card in enumerate(held):
        if not consumable_is_usable(card, state):
            continue
        targets = consumable_targets(card, hand)
        if targets is None:
            continue
        if targets:
            return rpc("use", {"consumable": index, "cards": targets})
        if card.get("set") in {"TAROT", "SPECTRAL"}:
            return rpc("use", {"consumable": index})
    return state


def sellable_consumable(state):
    consumables = state.get("consumables", {})
    if not PARAMS["sell_weak_consumables"]:
        return None
    if consumables.get("count", len(consumables.get("cards", []))) < consumables.get("limit", 0):
        return None
    cards = consumables.get("cards", [])
    for index, card in enumerate(cards):
        if card.get("set") != "PLANET":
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


def shop_options(state):
    joker_full = is_full(state["jokers"])
    consumables_full = is_full(state["consumables"])
    options = []
    packs = state.get("packs", {}).get("cards", [])
    if PARAMS["buy_packs"]:
        for index, pack in enumerate(packs):
            cost = pack.get("cost", {}).get("buy")
            if isinstance(cost, int) and cost <= state["money"] and cost <= PARAMS["max_pack_price"]:
                options.append((2, cost, index))
    for index, card in enumerate(state["shop"]["cards"]):
        price = card["cost"]["buy"]
        if price > state["money"]:
            continue
        if card["set"] == "JOKER" and not joker_full and price <= PARAMS["max_joker_price"]:
            options.append((0, price, index))
        elif card["set"] == "PLANET" and PARAMS["buy_planets"] and not consumables_full:
            options.append((1, price, index))
    return sorted(options)


def affordable_voucher(state):
    if not PARAMS["buy_vouchers"]:
        return None
    for index, card in enumerate(state["vouchers"]["cards"]):
        available = max(0, state["money"] - PARAMS["reroll_reserve"])
        if card["cost"]["buy"] <= available:
            return index
    return None


def weakest_joker(state):
    jokers = state["jokers"]["cards"]
    sellable = [
        i for i, card in enumerate(jokers)
        if not any(modifier.get("eternal") for modifier in card_field_maps(card, "modifier"))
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
        if card["set"] != "JOKER" or price > PARAMS["max_joker_price"]:
            continue
        if (
                price > state["money"] + weakest_sell_value
                or price > weakest_sell_value + PARAMS["sell_price_margin"]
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
    if is_full(state["jokers"]):
        return False
    cost = state["round"]["reroll_cost"]
    return state["money"] - cost >= PARAMS["reroll_reserve"]


def shop(state):
    state = use_held_planets(state)
    state = use_consumable(state)
    rerolls_done = 0
    actions = 0
    while actions < SHOP_ACTION_LIMIT:
        previous = copy.deepcopy(state)
        options = shop_options(state)
        voucher = affordable_voucher(state)
        replacement = joker_replacement(state)
        consumable_to_sell = sellable_consumable(state)
        if voucher is not None:
            state = rpc("buy", {"voucher": voucher})
            actions += 1
        elif consumable_to_sell is not None:
            state = rpc("sell", {"consumable": consumable_to_sell})
            actions += 1
        elif replacement is not None:
            weakest_index, replacement_index = replacement
            replacement_card = state["shop"]["cards"][replacement_index]
            replacement_key = replacement_card.get("key")
            replacement_price = replacement_card["cost"]["buy"]
            state = rpc("sell", {"joker": weakest_index})
            current_replacement = next(
                (
                    index for index, card in enumerate(state["shop"]["cards"])
                    if replacement_key is not None
                    and card.get("key") == replacement_key
                    and card["set"] == "JOKER"
                    and card["cost"]["buy"] == replacement_price
                    and card["cost"]["buy"] <= state["money"]
                ),
                None,
            )
            if current_replacement is not None:
                state = rpc("buy", {"card": current_replacement})
            state = use_held_planets(state)
            actions += 1
        elif options:
            kind, price, index = options[0]
            if kind == 2:
                state = rpc("buy", {"pack": index})
            else:
                state = rpc("buy", {"card": index})
            if state.get("state") == "SMODS_BOOSTER_OPENED":
                return state
            state = use_held_planets(state)
            state = use_consumable(state)
            actions += 1
        elif can_reroll(state, rerolls_done):
            state = rpc("reroll")
            rerolls_done += 1
            actions += 1
        else:
            break
        if state == previous:
            raise RuntimeError("Shop action made no progress")
    if actions >= SHOP_ACTION_LIMIT:
        raise RuntimeError(
            f"Shop loop reached {actions} actions without completing"
        )
    return rpc("next_round")


def play_hand(state):
    state = use_consumable(state)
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
        if blind_type in {"SMALL", "BIG"} or "small blind" in blind_name or "big blind" in blind_name:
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
        if card_set == "JOKER":
            is_negative = any(
                modifier.get("edition") == "NEGATIVE"
                for modifier in card_field_maps(card, "modifier")
            )
            if area_has_room(state.get("jokers")) or is_negative:
                return rpc("pack", {"card": index})
            continue
        if card_set in {"DEFAULT", "ENHANCED", "PLANET"}:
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
        print(f"Game over at ante {state.get('ante_num', 0)}, round {overall_round_score(state)}")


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
            for name in ("hands_left", "hands_played", "discards_left", "discards_used", "chips")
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
        raise ValueError(
            f"{SEEDS_FILE} must contain 20 distinct seeds"
        )
    return seeds


def archive_results():
    if LOG_FILE.exists():
        ARCHIVE_DIR.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        LOG_FILE.replace(ARCHIVE_DIR / f"results_{timestamp}.csv")


def log_crash(seed, state, error):
    with open(CRASH_FILE, "a") as file:
        file.write(json.dumps({
            "time": int(time.time()),
            "seed": seed,
            "error": repr(error),
            "params": PARAMS,
            "state": state,
        }) + "\n")


def play_game(seed):
    ACTION_COUNTS.clear()
    JOKER_FIELD_SHAPES.clear()
    rpc("menu")
    state = rpc("start", {
        "deck": BENCHMARK_DECK,
        "stake": BENCHMARK_STAKE,
        "seed": seed,
    })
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
    except Exception as error:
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
        writer.writerow([
            int(time.time()),
            state.get("seed"),
            state.get("ante_num", 0),
            overall_round_score(state),
            state.get("won", False),
            json.dumps(params),
            json.dumps(dict(ACTION_COUNTS), sort_keys=True),
            json.dumps(sorted(JOKER_FIELD_SHAPES)),
            json.dumps(last_observed_context(state), sort_keys=True),
        ])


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
        json.dump({"params": params, "score": score, "code_version": CODE_VERSION}, file)


def load_best():
    if not os.path.exists(BEST_FILE):
        return copy.deepcopy(PARAMS), None
    with open(BEST_FILE) as file:
        data = json.load(file)
    params = copy.deepcopy(PARAMS)
    params.update(data["params"])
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
        except Exception as error:
            print(f"Round {round_number + 1}: skipped after error: {error}")
            continue
        print(f"Round {round_number + 1}: {score:.2f} vs best {best_score:.2f}")
        if score > best_score:
            best_params, best_score = candidate, score
            save_best(best_params, best_score)
            print(f"New best: {best_params}")


if __name__ == "__main__":
    main()