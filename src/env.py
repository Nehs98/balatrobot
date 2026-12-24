import math

import gymnasium as gym
import numpy as np

from balatrobot import bot

MAX_CARDS = 10
MAX_JOKERS = 10
NUMERIC_LIMIT = 1e30
EDITIONS = ("FOIL", "HOLO", "POLYCHROME", "NEGATIVE")
ENHANCEMENTS = ("BONUS", "MULT", "WILD", "GLASS", "STEEL", "STONE", "GOLD", "LUCKY")
SEALS = ("RED", "BLUE", "GOLD", "PURPLE")
HAND_NAMES = (
    "high card", "pair", "two pair", "three of a kind", "straight", "flush",
    "full house", "four of a kind", "straight flush", "five of a kind",
    "flush house", "flush five",
)
HAND_FIELDS = ("level", "chips", "mult", "played", "played_this_round")
ROUND_FIELDS = ("hands_left", "hands_played", "discards_left", "discards_used", "chips")
JOKER_KEYS = (
    "j_joker", "j_greedy_joker", "j_lusty_joker", "j_wrathful_joker",
    "j_gluttenous_joker", "j_jolly", "j_zany", "j_mad", "j_crazy",
    "j_droll", "j_sly", "j_wily", "j_clever", "j_devious", "j_crafty",
    "j_half", "j_stencil", "j_four_fingers", "j_mime", "j_credit_card",
    "j_ceremonial", "j_banner", "j_mystic_summit", "j_marble",
    "j_loyalty_card", "j_8_ball", "j_misprint", "j_dusk", "j_raised_fist",
    "j_chaos", "j_fibonacci", "j_steel_joker", "j_scary_face",
    "j_abstract", "j_delayed_grat", "j_hack", "j_pareidolia",
    "j_gros_michel", "j_even_steven", "j_odd_todd", "j_scholar",
    "j_business", "j_supernova", "j_ride_the_bus", "j_space", "j_egg",
    "j_burglar", "j_blackboard", "j_runner", "j_ice_cream", "j_dna",
    "j_splash", "j_blue_joker", "j_sixth_sense", "j_constellation",
    "j_hiker", "j_faceless", "j_green_joker", "j_superposition",
    "j_todo_list", "j_cavendish", "j_card_sharp", "j_red_card",
    "j_madness", "j_square", "j_seance", "j_riff_raff", "j_vampire",
    "j_shortcut", "j_hologram", "j_vagabond", "j_baron", "j_cloud_9",
    "j_rocket", "j_obelisk", "j_midas_mask", "j_luchador",
    "j_photograph", "j_gift", "j_turtle_bean", "j_erosion",
    "j_reserved_parking", "j_mail", "j_to_the_moon", "j_hallucination",
    "j_fortune_teller", "j_juggler", "j_drunkard", "j_stone", "j_golden",
    "j_lucky_cat", "j_baseball", "j_bull", "j_diet_cola", "j_trading",
    "j_flash", "j_popcorn", "j_trousers", "j_ancient", "j_ramen",
    "j_walkie_talkie", "j_selzer", "j_castle", "j_smiley", "j_campfire",
    "j_ticket", "j_mr_bones", "j_acrobat", "j_sock_and_buskin",
    "j_swashbuckler", "j_troubadour", "j_certificate", "j_smeared",
    "j_throwback", "j_hanging_chad", "j_rough_gem", "j_bloodstone",
    "j_arrowhead", "j_onyx_agate", "j_glass", "j_ring_master",
    "j_flower_pot", "j_blueprint", "j_wee", "j_merry_andy", "j_oops",
    "j_idol", "j_seeing_double", "j_matador", "j_hit_the_road", "j_duo",
    "j_trio", "j_family", "j_order", "j_tribe", "j_stuntman",
    "j_invisible", "j_brainstorm", "j_satellite", "j_shoot_the_moon",
    "j_drivers_license", "j_cartomancer", "j_astronomer", "j_burnt",
    "j_bootstraps", "j_caino", "j_triboulet", "j_yorick", "j_chicot",
    "j_perkeo",
)
BOSS_BLINDS = (
    "The Hook", "The Ox", "The House", "The Wall", "The Wheel",
    "The Arm", "The Club", "The Fish", "The Psychic", "The Goad",
    "The Water", "The Window", "The Manacle", "The Eye", "The Mouth",
    "The Plant", "The Serpent", "The Pillar", "The Needle", "The Head",
    "The Tooth", "The Flint", "The Mark", "Amber Acorn", "Verdant Leaf",
    "Violet Vessel", "Crimson Heart", "Cerulean Bell",
)


def advance(state, transitions=None):
    for _ in range(bot.MAX_STEPS_PER_GAME):
        if state["state"] == "GAME_OVER" or state.get("won"):
            return state
        if state["state"] == "SELECTING_HAND":
            state = bot.use_held_planets(state)
            if transitions is not None:
                transitions.append(state)
            if state["state"] == "GAME_OVER" or state.get("won"):
                return state
            if state["state"] != "SELECTING_HAND":
                continue
            state = bot.use_consumable(state)
            if transitions is not None:
                transitions.append(state)
            if state["state"] == "SELECTING_HAND":
                return state
        else:
            state = bot.step(state)
            if transitions is not None:
                transitions.append(state)
    raise RuntimeError(f"Stuck in state {state['state']}")


def hand_cards(state, capacity=MAX_CARDS):
    area = state.get("hand")
    cards = area.get("cards", []) if isinstance(area, dict) else []
    if not isinstance(cards, list):
        raise ValueError("Hand cards must be a list")
    return cards[:capacity]


def blind_progress(state):
    target = bot.current_blind_score(state)
    if not target:
        return 0.0
    return min(state.get("round", {}).get("chips", 0) / target, 1.0)


def observation_space(card_capacity=MAX_CARDS, joker_capacity=MAX_JOKERS):
    def box(shape):
        return gym.spaces.Box(-1, 1, shape=shape, dtype=np.float32)

    return gym.spaces.Dict({
        "cards": box((card_capacity, 9)),
        "jokers": box((joker_capacity, 3 + len(JOKER_KEYS) + 1)),
        "areas": box((2, 4, 2)),
        "joker_overflow": box((1,)),
        "round": box((len(ROUND_FIELDS) + 3, 2)),
        "hands": box((len(HAND_NAMES), len(HAND_FIELDS), 2)),
        "blind_type": box((4,)),
        "boss_blind": box((len(BOSS_BLINDS) + 1,)),
        "blind_score": box((2,)),
        "progress": box((3,)),
    })


def number(value, *, logarithmic=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return (0, 0)
    try:
        value = float(value)
    except OverflowError:
        return (0.5, 1 if value > 0 else -1)
    if not np.isfinite(value):
        return (0, 0)
    clipped = abs(value) > NUMERIC_LIMIT
    value = max(-NUMERIC_LIMIT, min(value, NUMERIC_LIMIT))
    if logarithmic:
        scaled = math.copysign(math.log1p(abs(value)) / math.log1p(NUMERIC_LIMIT), value)
    else:
        scaled = value / (1 + abs(value))
    return (0.5 if clipped else 1, scaled)


def category(value, choices, *, missing=False):
    if missing:
        return 0
    if value is None:
        return 1 / (len(choices) + 1)
    if isinstance(value, str) and value in choices:
        return (choices.index(value) + 2) / (len(choices) + 1)
    return -1


def field_value(card, field, name):
    for fields in bot.card_field_maps(card, field):
        if name in fields:
            return fields[name], False
    return None, True


def flag(card, name):
    value, missing = field_value(card, "state", name)
    if missing:
        return 0
    if isinstance(value, bool):
        return 1 if value else 0.5
    return -1


def one_hot(value, choices):
    result = np.zeros(len(choices) + 1, dtype=np.float32)
    index = choices.index(value) if isinstance(value, str) and value in choices else len(choices)
    result[index] = 1
    return result


def observe(state, card_capacity=MAX_CARDS, joker_capacity=MAX_JOKERS):
    space = observation_space(card_capacity, joker_capacity)
    values = {name: np.zeros(item.shape, dtype=np.float32) for name, item in space.spaces.items()}
    cards = hand_cards(state, card_capacity)
    for i, card in enumerate(cards):
        if not isinstance(card, dict):
            raise ValueError("Hand card must be an object")
        value = card.get("value")
        value = value if isinstance(value, dict) else {}
        modifiers = [field_value(card, "modifier", name) for name in ("enhancement", "edition", "seal")]
        values["cards"][i] = [
            1,
            category(value.get("rank"), tuple(bot.RANKS), missing="rank" not in value),
            category(value.get("suit"), tuple("HDCS"), missing="suit" not in value),
            *(category(v, choices, missing=missing) for (v, missing), choices in
              zip(modifiers, (ENHANCEMENTS, EDITIONS, SEALS))),
            flag(card, "debuff"),
            flag(card, "hidden"),
            flag(card, "highlight"),
        ]
    for index, name in enumerate(("hand", "jokers")):
        area = state.get(name)
        if not isinstance(area, dict):
            continue
        for field_index, field in enumerate(("count", "limit", "highlighted_limit")):
            values["areas"][index, field_index] = number(area.get(field))
        area_cards = area.get("cards")
        if isinstance(area_cards, list):
            values["areas"][index, 3] = number(len(area_cards))
    joker_area = state.get("jokers")
    jokers = joker_area.get("cards") if isinstance(joker_area, dict) else None
    if isinstance(jokers, list):
        values["joker_overflow"][0] = number(max(len(jokers) - joker_capacity, 0))[1]
        for i, card in enumerate(jokers[:joker_capacity]):
            if not isinstance(card, dict):
                raise ValueError("Joker card must be an object")
            edition, missing = field_value(card, "modifier", "edition")
            values["jokers"][i, :3] = [1, category(edition, EDITIONS, missing=missing), flag(card, "debuff")]
            values["jokers"][i, 3:] = one_hot(card.get("key"), JOKER_KEYS)
    round_state = state.get("round")
    round_state = round_state if isinstance(round_state, dict) else {}
    for i, field in enumerate(ROUND_FIELDS):
        values["round"][i] = number(round_state.get(field), logarithmic=field == "chips")
    for i, field in enumerate(("ante_num", "round_num", "money"), len(ROUND_FIELDS)):
        values["round"][i] = number(state.get(field), logarithmic=field == "money")
    hands = state.get("hands")
    if isinstance(hands, dict):
        for name, info in hands.items():
            normalized = bot.normalized_hand_name(name)
            if normalized in HAND_NAMES and isinstance(info, dict):
                i = HAND_NAMES.index(normalized)
                for j, field in enumerate(HAND_FIELDS):
                    values["hands"][i, j] = number(info.get(field), logarithmic=field == "chips")
    blinds = state.get("blinds")
    entries = blinds.values() if isinstance(blinds, dict) else blinds if isinstance(blinds, list) else ()
    current = [b for b in entries if isinstance(b, dict) and str(b.get("status", "")).upper() == "CURRENT"]
    if len(current) == 1:
        blind = current[0]
        values["blind_type"][:] = one_hot(blind.get("type"), ("SMALL", "BIG", "BOSS"))
        if blind.get("type") == "BOSS":
            values["boss_blind"][:] = one_hot(blind.get("name"), BOSS_BLINDS)
        values["blind_score"][:] = number(blind.get("score"), logarithmic=True)
    else:
        values["blind_type"][-1] = 1
    target = bot.current_blind_score(state)
    done = blind_progress(state)
    hands_total = round_state.get("hands_left", 0) + round_state.get("hands_played", 0)
    hands_share = round_state.get("hands_left", 0) / hands_total if hands_total else 0.0
    values["progress"][:] = [done, 1.0 - done if target else 0.0, hands_share]
    return values


def choose_cards(state, action, capacity=MAX_CARDS):
    hand = hand_cards(state, capacity)
    action = np.asarray(action)
    if (
        action.shape != (capacity + 1,)
        or action.dtype.kind not in "biu"
        or not np.all((action == 0) | (action == 1))
    ):
        raise ValueError(f"Action must contain exactly {capacity + 1} binary integers")
    if not hand:
        raise ValueError("Cannot act with an empty hand")
    requested = [i for i in range(capacity) if action[i]]
    selected = [i for i in requested if i < len(hand)]
    adjustments = []
    if len(selected) != len(requested):
        adjustments.append("unavailable cards omitted")
    if len(selected) > bot.HAND_SIZE:
        selected = selected[: bot.HAND_SIZE]
        adjustments.append("selection limited to first five cards")
    if not selected:
        selected = [0]
        adjustments.append("empty selection replaced with first card")
    discard = bool(action[capacity])
    if discard and state["round"]["discards_left"] <= 0:
        discard = False
        adjustments.append("discard unavailable; playing instead")
    if not discard and bot.active_boss_effect(state) == "five_cards":
        if len(hand) < bot.HAND_SIZE:
            if state["round"]["discards_left"] <= 0:
                raise ValueError("The Psychic requires five cards, but fewer are available")
            discard = True
            adjustments.append("Psychic play impossible; discarding instead")
        else:
            if len(selected) < bot.HAND_SIZE:
                adjustments.append("Psychic play padded to five cards")
            selected = bot.pad_with_junk(hand, selected)
    return "discard" if discard else "play", selected, adjustments


def blind_identity(state):
    blinds = state.get("blinds", {})
    if isinstance(blinds, dict):
        entries = blinds.values()
    elif isinstance(blinds, list):
        entries = blinds
    else:
        return None
    current = [
        blind
        for blind in entries
        if isinstance(blind, dict)
        and str(blind.get("status", "")).strip().upper() == "CURRENT"
    ]
    if (
        len(current) != 1
        or not current[0].get("type")
        or state.get("ante_num") is None
        or state.get("round_num") is None
    ):
        return None
    return (
        state.get("ante_num"),
        state.get("round_num"),
        current[0]["type"],
        current[0].get("name"),
    )


def reward_for(before, transitions):
    reward = 0.0
    identity = blind_identity(before)
    progress = blind_progress(before)
    cleared = False
    for state in transitions:
        if state["state"] == "ROUND_EVAL":
            reward += 1.0 + (1.0 - progress)
            identity = None
            progress = 0.0
            cleared = True
        elif state["state"] == "SELECTING_HAND" and not state.get("won"):
            next_identity = blind_identity(state)
            next_progress = blind_progress(state)
            if identity is not None and identity == next_identity:
                reward += next_progress - progress
            identity = next_identity
            progress = next_progress
        elif state["state"] == "GAME_OVER" or state.get("won"):
            if identity is not None and identity == blind_identity(state):
                reward += max(0.0, blind_progress(state) - progress)
        if state.get("won"):
            if not cleared:
                reward += 1.0
            break
        if state["state"] == "GAME_OVER":
            reward -= 1.0
            break
    return reward


class BalatroEnv(gym.Env):
    def __init__(self, card_capacity=MAX_CARDS, joker_capacity=MAX_JOKERS, *, evaluation=False):
        super().__init__()
        if any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in (card_capacity, joker_capacity)):
            raise ValueError("Observation capacities must be positive integers")
        self.card_capacity = card_capacity
        self.joker_capacity = joker_capacity
        if not isinstance(evaluation, bool):
            raise ValueError("evaluation must be a boolean")
        self.evaluation = evaluation
        self.action_space = gym.spaces.MultiBinary(card_capacity + 1)
        self.observation_space = observation_space(card_capacity, joker_capacity)
        self.state = None
        bot.PARAMS.update(bot.load_best()[0])

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.state = None
        fixed_seeds = set(bot.load_seeds())
        game_seed = (options or {}).get("game_seed")
        if game_seed is not None:
            if (
                not isinstance(game_seed, str)
                or not 1 <= len(game_seed) <= 8
                or any(char not in bot.SEED_CHARS for char in game_seed)
            ):
                raise ValueError("game_seed must be 1-8 uppercase seed characters")
            if self.evaluation != (game_seed in fixed_seeds):
                raise ValueError("game_seed does not belong to the selected training/evaluation split")
        elif self.evaluation:
            raise ValueError("Evaluation requires an explicit fixed game_seed")
        else:
            while True:
                game_seed = "".join(self.np_random.choice(list(bot.SEED_CHARS), 8))
                if game_seed not in fixed_seeds:
                    break
        bot.rpc("menu")
        state = bot.rpc(
            "start",
            {
                "deck": bot.BENCHMARK_DECK,
                "stake": bot.BENCHMARK_STAKE,
                "seed": game_seed,
            },
        )
        state = advance(state)
        if state["state"] == "GAME_OVER" or state.get("won"):
            raise RuntimeError("Game terminated during reset")
        observation = observe(state, self.card_capacity, self.joker_capacity)
        self.state = state
        return observation, {}

    def step(self, action):
        if self.state is None or self.state["state"] == "GAME_OVER" or self.state.get("won"):
            raise RuntimeError("Call reset before stepping or after termination")
        action = np.asarray(action)
        if action.dtype.kind == "f" and np.all((action == 0) | (action == 1)):
            action = action.astype(np.int8)
        method, cards, adjustments = choose_cards(self.state, action, self.card_capacity)
        before = self.state
        self.state = None
        result = bot.rpc(method, {"cards": cards})
        transitions = [result]
        state = advance(result, transitions)
        reward = reward_for(before, transitions)
        observation = observe(state, self.card_capacity, self.joker_capacity)
        self.state = state
        done = state["state"] == "GAME_OVER" or bool(state.get("won"))
        info = {
            "round": bot.overall_round_score(state),
            "method": method,
            "cards": cards,
            "action_adjustments": adjustments,
        }
        return observation, reward, done, False, info