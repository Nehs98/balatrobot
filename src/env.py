import gymnasium as gym
import numpy as np

from balatrobot import bot

MAX_CARDS = 10
CARD_FEATURES = 19
EXTRA_FEATURES = 5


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


def hand_cards(state):
    cards = state.get("hand", {}).get("cards", [])
    if len(cards) > MAX_CARDS:
        raise ValueError(f"Hand has {len(cards)} cards; environment capacity is {MAX_CARDS}")
    return cards


def blind_progress(state):
    target = bot.current_blind_score(state)
    if not target:
        return 0.0
    return min(state.get("round", {}).get("chips", 0) / target, 1.0)


def observe(state):
    values = np.zeros(MAX_CARDS * CARD_FEATURES + EXTRA_FEATURES, dtype=np.float32)
    cards = hand_cards(state)
    ranks = bot.card_ranks(cards)
    suits = bot.card_suits(cards)
    for i, card in enumerate(cards):
        start = i * CARD_FEATURES
        values[start] = 1
        values[start + 1] = bot.card_is_debuffed(card)
        if bot.valid_rank(ranks[i]):
            values[start + 2 + bot.rank_value(ranks[i])] = 1
        if suits[i] in ("H", "D", "C", "S"):
            values[start + 15 + "HDCS".index(suits[i])] = 1
    round_state = state.get("round", {})
    values[-EXTRA_FEATURES:] = [
        round_state.get("hands_left", 0) / 10,
        round_state.get("discards_left", 0) / 10,
        blind_progress(state),
        state.get("ante_num", 0) / 8,
        min(state.get("money", 0) / 100, 1.0),
    ]
    return values


def choose_cards(state, action):
    hand = hand_cards(state)
    action = np.asarray(action)
    if (
        action.shape != (MAX_CARDS + 1,)
        or action.dtype.kind not in "biu"
        or not np.all((action == 0) | (action == 1))
    ):
        raise ValueError(f"Action must contain exactly {MAX_CARDS + 1} binary integers")
    if not hand:
        raise ValueError("Cannot act with an empty hand")
    requested = [i for i in range(MAX_CARDS) if action[i]]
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
    discard = bool(action[MAX_CARDS])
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
    def __init__(self):
        super().__init__()
        self.action_space = gym.spaces.MultiBinary(MAX_CARDS + 1)
        self.observation_space = gym.spaces.Box(
            -np.inf,
            np.inf,
            shape=(MAX_CARDS * CARD_FEATURES + EXTRA_FEATURES,),
            dtype=np.float32,
        )
        self.state = None
        bot.PARAMS.update(bot.load_best()[0])

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.state = None
        game_seed = (options or {}).get("game_seed") or "".join(
            self.np_random.choice(list(bot.SEED_CHARS), 8)
        )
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
        observation = observe(state)
        self.state = state
        return observation, {}

    def step(self, action):
        if self.state is None or self.state["state"] == "GAME_OVER" or self.state.get("won"):
            raise RuntimeError("Call reset before stepping or after termination")
        method, cards, adjustments = choose_cards(self.state, action)
        before = self.state
        self.state = None
        result = bot.rpc(method, {"cards": cards})
        transitions = [result]
        state = advance(result, transitions)
        reward = reward_for(before, transitions)
        observation = observe(state)
        self.state = state
        done = state["state"] == "GAME_OVER" or bool(state.get("won"))
        info = {
            "round": bot.overall_round_score(state),
            "method": method,
            "cards": cards,
            "action_adjustments": adjustments,
        }
        return observation, reward, done, False, info