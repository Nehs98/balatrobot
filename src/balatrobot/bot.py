# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "requests",
# ]
# ///

import copy
import csv
import json
import os
import random
import time
from collections import Counter
from pathlib import Path

import requests

URL = "http://127.0.0.1:12346"
BASE_DIR = Path(__file__).resolve().parent
LOG_FILE = BASE_DIR / "results.csv"
LOG_HEADER = ["time", "seed", "ante", "round", "won", "params"]
BEST_FILE = BASE_DIR / "best_params.json"
SEEDS_FILE = BASE_DIR / "seeds.json"
SEED_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456789"
RANKS = "23456789TJQKA"
HAND_SIZE = 5
GAMES_PER_TEST = 20
ROUNDS_OF_TUNING = 15
TUNING_RANDOM_SEED = 0

PARAMS = {
    "keep_high_cards": 3,
    "flush_draw_size": 4,
    "straight_draw_size": 4,
    "max_joker_price": 6,
    "joker_effect_bonus": 2,
    "joker_edition_bonus": 2,
    "joker_debuff_penalty": 8,
    "buy_planets": True,
    "reroll_reserve": 10,
    "max_rerolls": 2,
    "buy_vouchers": True,
    "sell_weak_jokers": True,
    "sell_price_margin": 2,
}

TWEAKS = {
    "keep_high_cards": (1, 5, 1),
    "flush_draw_size": (4, 5, 1),
    "straight_draw_size": (4, 5, 1),
    "max_joker_price": (3, 12, 1),
    "joker_effect_bonus": (0, 6, 1),
    "joker_edition_bonus": (0, 6, 1),
    "joker_debuff_penalty": (0, 12, 2),
    "reroll_reserve": (0, 25, 5),
    "max_rerolls": (0, 5, 1),
    "sell_price_margin": (0, 6, 1),
}


def rpc(method, params=None):
    response = requests.post(URL, json={
        "jsonrpc": "2.0",
        "method": method,
        "params": params or {},
        "id": 1,
    })
    data = response.json()
    if "error" in data:
        raise Exception(data["error"]["message"])
    return data["result"]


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


def cards_to_keep(hand, play):
    if not hand:
        return set()
    ranks, groups = rank_groups(hand)
    if not groups:
        return set(sorted(range(len(hand)), key=lambda i: rank_value(ranks[i]), reverse=True)[:PARAMS["keep_high_cards"]])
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
    if state.get("round", {}).get("discards_left", 1) <= 0:
        return pad_with_junk(hand, play), []
    keep = cards_to_keep(hand, play)
    junk = [i for i in range(len(hand)) if i not in keep][:HAND_SIZE]
    return play, junk


def planet_indices(state):
    held = state.get("consumables", {}).get("cards", [])
    return [i for i, card in enumerate(held) if card.get("set") == "PLANET"]


def use_held_planets(state):
    planets = planet_indices(state)
    while planets:
        held = state.get("consumables", {}).get("cards", [])
        index = planets[0]
        if index >= len(held):
            break
        consumed = copy.deepcopy(held[index])
        state = rpc("use", {"consumable": index})
        remaining = state.get("consumables", {}).get("cards", [])
        consumed_count = sum(card == consumed for card in held)
        remaining_count = sum(card == consumed for card in remaining)
        planet_count = len(planet_indices(state))
        consumed_verified = remaining_count < consumed_count or planet_count < len(planets)
        if not consumed_verified:
            break
        planets = planet_indices(state)
    return state


def is_full(area):
    return area["count"] >= area["limit"]


def shop_options(state):
    joker_full = is_full(state["jokers"])
    consumables_full = is_full(state["consumables"])
    options = []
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
        if card["cost"]["buy"] <= state["money"]:
            return index
    return None


def weakest_joker(state):
    jokers = state["jokers"]["cards"]
    sellable = [
        i for i, card in enumerate(jokers)
        if not (
            isinstance(card.get("modifier"), dict)
            and card["modifier"].get("eternal")
        )
    ]
    if not sellable:
        return None
    return min(sellable, key=lambda i: joker_score(jokers[i]))


def joker_score(card):
    cost = card.get("cost")
    score = cost.get("sell", 0) if isinstance(cost, dict) else 0
    value = card.get("value")
    if isinstance(value, dict) and value.get("effect"):
        score += PARAMS["joker_effect_bonus"]
    modifier = card.get("modifier")
    if isinstance(modifier, dict):
        if modifier.get("edition"):
            score += PARAMS["joker_edition_bonus"]
        if modifier.get("rental"):
            score -= PARAMS["joker_debuff_penalty"]
    state = card.get("state")
    if isinstance(state, dict) and state.get("debuff"):
        score -= PARAMS["joker_debuff_penalty"]
    return score


def better_shop_joker(state, weakest_card):
    cost = weakest_card.get("cost")
    weakest_sell_value = cost.get("sell", 0) if isinstance(cost, dict) else 0
    candidates = []
    for card_index, card in enumerate(state["shop"]["cards"]):
        price = card["cost"]["buy"]
        if card["set"] != "JOKER" or price > PARAMS["max_joker_price"]:
            continue
        if price > state["money"] + weakest_sell_value:
            continue
        if price >= weakest_sell_value + PARAMS["sell_price_margin"]:
            candidates.append((price, card_index))
    return min(candidates)[1] if candidates else None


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
    rerolls_done = 0
    while True:
        options = shop_options(state)
        voucher = affordable_voucher(state)
        replacement = joker_replacement(state)
        if voucher is not None:
            state = rpc("buy", {"voucher": voucher})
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
        elif options:
            state = rpc("buy", {"card": options[0][2]})
            state = use_held_planets(state)
        elif can_reroll(state, rerolls_done):
            state = rpc("reroll")
            rerolls_done += 1
        else:
            break
    return rpc("next_round")


def play_hand(state):
    hand = state.get("hand", {}).get("cards", [])
    if not hand:
        return rpc("gamestate")
    play, discard = decide(hand, state)
    if discard:
        return rpc("discard", {"cards": discard})
    return rpc("play", {"cards": play})


def step(state):
    match state["state"]:
        case "BLIND_SELECT":
            return rpc("select")
        case "SELECTING_HAND":
            return play_hand(state)
        case "ROUND_EVAL":
            return rpc("cash_out")
        case "SHOP":
            return shop(state)
        case _:
            return rpc("gamestate")


def report(state):
    if state.get("won"):
        print(f"Victory! Final ante: {state.get('ante_num', 0)}")
    else:
        print(f"Game over at ante {state.get('ante_num', 0)}, round {overall_round_score(state)}")


def overall_round_score(state):
    return state.get("round_num", 0)


def random_seed():
    return "".join(random.choice(SEED_CHARS) for _ in range(8))


def load_seeds():
    if os.path.exists(SEEDS_FILE):
        with open(SEEDS_FILE) as file:
            return json.load(file)
    seeds = [random_seed() for _ in range(GAMES_PER_TEST)]
    with open(SEEDS_FILE, "w") as file:
        json.dump(seeds, file)
    return seeds


def reset_results():
    if os.path.exists(LOG_FILE):
        os.remove(LOG_FILE)


def play_game(seed):
    rpc("menu")
    state = rpc("start", {"deck": "RED", "stake": "WHITE", "seed": seed})
    print(f"Started game with seed: {state['seed']}")
    while state["state"] != "GAME_OVER":
        state = step(state)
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
    name = random.choice(list(TWEAKS))
    low, high, step_size = TWEAKS[name]
    value = new[name] + random.choice([-step_size, step_size])
    new[name] = min(high, max(low, value))
    return new


def save_best(params, score):
    with open(BEST_FILE, "w") as file:
        json.dump({"params": params, "score": score}, file)


def load_best():
    if not os.path.exists(BEST_FILE):
        return copy.deepcopy(PARAMS), None
    with open(BEST_FILE) as file:
        data = json.load(file)
    params = copy.deepcopy(PARAMS)
    params.update(data["params"])
    if set(params) != set(PARAMS) or set(data["params"]) != set(PARAMS):
        return params, None
    return params, data["score"]


def main():
    random.seed(TUNING_RANDOM_SEED)
    reset_results()
    seeds = load_seeds()
    best_params, best_score = load_best()
    if best_score is None:
        best_score = average_score(best_params, seeds)
        save_best(best_params, best_score)
    print(f"Starting score: {best_score:.2f}")
    for round_number in range(ROUNDS_OF_TUNING):
        candidate = tweak(best_params)
        score = average_score(candidate, seeds)
        print(f"Round {round_number + 1}: {score:.2f} vs best {best_score:.2f}")
        if score > best_score:
            best_params, best_score = candidate, score
            save_best(best_params, best_score)
            print(f"New best: {best_params}")


if __name__ == "__main__":
    main()