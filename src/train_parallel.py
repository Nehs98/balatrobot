import sys
from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import CheckpointCallback
from stable_baselines3.common.monitor import Monitor
from stable_baselines3.common.vec_env import SubprocVecEnv

from balatrobot import bot
from env import BalatroEnv

RUN_DIR = Path(__file__).resolve().parent.parent / "runs"
FIRST_PORT = 12346
ROLLOUT_STEPS = 1024
CHECKPOINT_STEPS = 5000


def make_env(index):
    def build():
        bot.URL = f"http://127.0.0.1:{FIRST_PORT + index}"
        return Monitor(
            BalatroEnv(),
            str(RUN_DIR / f"parallel_{index}"),
            info_keywords=("round",),
        )

    return build


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    total_steps = int(sys.argv[2]) if len(sys.argv) > 2 else 1024
    RUN_DIR.mkdir(exist_ok=True)
    games = SubprocVecEnv([make_env(index) for index in range(workers)])
    model = PPO(
        "MultiInputPolicy",
        games,
        n_steps=ROLLOUT_STEPS // workers,
        batch_size=64,
        seed=0,
        verbose=1,
        device="cpu",
    )
    checkpoint = CheckpointCallback(
        save_freq=max(CHECKPOINT_STEPS // workers, 1),
        save_path=str(RUN_DIR / "checkpoints"),
        name_prefix="ppo_parallel",
    )
    model.learn(total_timesteps=total_steps, callback=checkpoint)
    model.save(RUN_DIR / "ppo_parallel")
    games.close()
    print("Training finished")


if __name__ == "__main__":
    main()