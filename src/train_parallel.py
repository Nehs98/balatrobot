import sys
import time
from pathlib import Path

import gymnasium as gym
import requests
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import CheckpointCallback
from stable_baselines3.common.monitor import Monitor
from stable_baselines3.common.vec_env import SubprocVecEnv

from balatrobot import bot
from env import BalatroEnv

RUN_DIR = Path(__file__).resolve().parent.parent / "runs"
CHECKPOINT_DIR = RUN_DIR / "checkpoints"
FIRST_PORT = 12346
ROLLOUT_STEPS = 1024
CHECKPOINT_STEPS = 5000
MAX_CHECKPOINTS = 3
RESET_ATTEMPTS = 5
RETRY_SECONDS = 3
GAME_ERRORS = (RuntimeError, ValueError, requests.exceptions.RequestException)


def prune_checkpoints(checkpoint_dir, keep=MAX_CHECKPOINTS):
    checkpoint_dir = Path(checkpoint_dir)
    checkpoints = list(checkpoint_dir.glob("ppo_parallel_*.zip"))
    checkpoints.sort(key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True)
    for checkpoint in checkpoints[keep:]:
        checkpoint.unlink()


class RetainingCheckpointCallback(CheckpointCallback):
    def _on_step(self):
        result = super()._on_step()
        if self.n_calls % self.save_freq == 0:
            prune_checkpoints(self.save_path)
        return result


class SafeGame(gym.Wrapper):
    def __init__(self, game, port):
        super().__init__(game)
        self.port = port
        self.last_observation = None
        self.last_round = 0

    def reset(self, **kwargs):
        for attempt in range(1, RESET_ATTEMPTS + 1):
            try:
                self.last_observation, info = self.env.reset(**kwargs)
                return self.last_observation, info
            except GAME_ERRORS as error:
                print(f"Port {self.port}: reset failed ({attempt}): {error}")
                if attempt == RESET_ATTEMPTS:
                    raise
                kwargs = {}
                time.sleep(RETRY_SECONDS)

    def step(self, action):
        try:
            result = self.env.step(action)
        except GAME_ERRORS as error:
            print(f"Port {self.port}: game abandoned: {error}")
            return self.last_observation, 0.0, False, True, {"round": self.last_round}
        self.last_observation = result[0]
        self.last_round = result[4]["round"]
        return result


def make_env(index):
    def build():
        port = FIRST_PORT + index
        bot.URL = f"http://127.0.0.1:{port}"
        return Monitor(
            SafeGame(BalatroEnv(), port),
            str(RUN_DIR / f"parallel_{index}_{int(time.time())}"),
            info_keywords=("round",),
        )

    return build


def latest_model():
    saved = list(CHECKPOINT_DIR.glob("ppo_parallel_*.zip"))
    final = RUN_DIR / "ppo_parallel.zip"
    if final.exists():
        saved.append(final)
    return max(saved, key=lambda path: path.stat().st_mtime, default=None)


def build_model(games, n_steps):
    path = latest_model()
    if path is None:
        print("Starting a new model")
        return PPO(
            "MultiInputPolicy",
            games,
            n_steps=n_steps,
            batch_size=64,
            seed=0,
            verbose=1,
            device="cpu",
        )
    print(f"Continuing from {path.name}")
    return PPO.load(path, env=games, n_steps=n_steps, device="cpu")


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    total_steps = int(sys.argv[2]) if len(sys.argv) > 2 else 1024
    RUN_DIR.mkdir(exist_ok=True)
    games = SubprocVecEnv([make_env(index) for index in range(workers)])
    model = build_model(games, ROLLOUT_STEPS // workers)
    checkpoint = RetainingCheckpointCallback(
        save_freq=max(CHECKPOINT_STEPS // workers, 1),
        save_path=str(CHECKPOINT_DIR),
        name_prefix="ppo_parallel",
    )
    model.learn(
        total_timesteps=total_steps,
        callback=checkpoint,
        reset_num_timesteps=False,
    )
    model.save(RUN_DIR / "ppo_parallel")
    games.close()
    print("Training finished")


if __name__ == "__main__":
    main()