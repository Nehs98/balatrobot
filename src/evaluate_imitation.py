from pathlib import Path

from stable_baselines3 import PPO

from balatrobot import bot
from env import BalatroEnv

MODEL_FILE = Path(__file__).resolve().parent.parent / "runs" / "ppo_imitation_v5.zip"
ATTEMPTS = 3


def play(env, model, seed):
    observation, _ = env.reset(options={"game_seed": seed})
    done = False
    while not done:
        action, _ = model.predict(observation, deterministic=True)
        observation, _, done, _, info = env.step(action)
    return info["round"]


def play_with_retries(env, model, seed):
    for attempt in range(ATTEMPTS):
        try:
            return play(env, model, seed)
        except Exception as error:
            print(f"Retrying {seed}: {error}")
    raise RuntimeError(f"Seed {seed} failed {ATTEMPTS} times")


def main():
    env = BalatroEnv(evaluation=True)
    model = PPO.load(MODEL_FILE, device="cpu")
    rounds = []
    for seed in bot.load_seeds():
        rounds.append(play_with_retries(env, model, seed))
        print(f"{seed}: round {rounds[-1]}")
    print(f"Average round: {sum(rounds) / len(rounds):.2f}")


if __name__ == "__main__":
    main()