import time
from pathlib import Path

from stable_baselines3 import PPO

from balatrobot import bot
from dagger import quiet_print
from env import BalatroEnv

MODEL_FILE = Path(__file__).resolve().parent.parent / "runs" / "ppo_finetune.zip"
WATCH_PORT = 12345
PAUSE_SECONDS = 3


def load_model():
    for _ in range(5):
        try:
            return PPO.load(MODEL_FILE, device="cpu")
        except Exception:
            time.sleep(1)
    raise RuntimeError("Could not load the saved model")


def play_one_game(env, model):
    observation, _ = env.reset()
    done = False
    while not done:
        action, _ = model.predict(observation, deterministic=True)
        observation, _, done, _, info = env.step(action)
    return info["round"]


def main():
    bot.URL = f"http://127.0.0.1:{WATCH_PORT}"
    bot.print = quiet_print
    env = BalatroEnv()
    while True:
        model = load_model()
        try:
            print(f"Game finished at round {play_one_game(env, model)}")
        except Exception as error:
            print(f"Retrying: {error}")
        time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()