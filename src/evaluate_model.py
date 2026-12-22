import json
import sys
from pathlib import Path

from stable_baselines3 import PPO

from balatrobot import bot
from env import BalatroEnv

RUN_DIR = Path(__file__).resolve().parent.parent / "runs"


def play_seed(game, model, seed):
    obs, _ = game.reset(options={"game_seed": seed})
    done = False
    while not done:
        action, _ = model.predict(obs, deterministic=True)
        obs, _, terminated, truncated, info = game.step(action)
        done = terminated or truncated
    return info["round"]


def baseline_score():
    if not bot.BEST_FILE.exists():
        return None
    with open(bot.BEST_FILE) as file:
        return json.load(file).get("score")


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "ppo_parallel"
    seeds = bot.load_seeds()
    model = PPO.load(RUN_DIR / name, device="cpu")
    game = BalatroEnv(evaluation=True)
    rounds = []
    for seed in seeds:
        rounds.append(play_seed(game, model, seed))
        print(f"{seed}: round {rounds[-1]}")
    print(f"Model mean: {sum(rounds) / len(rounds):.2f}")
    print(f"bot.py best score: {baseline_score()}")


if __name__ == "__main__":
    main()
