from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.monitor import Monitor

from env import BalatroEnv

RUN_DIR = Path(__file__).resolve().parent.parent / "runs"
TOTAL_STEPS = 1024


def main():
    RUN_DIR.mkdir(exist_ok=True)
    game = Monitor(BalatroEnv(), str(RUN_DIR / "short"), info_keywords=("round",))
    model = PPO(
        "MultiInputPolicy",
        game,
        n_steps=256,
        batch_size=64,
        seed=0,
        verbose=1,
        device="cpu",
    )
    model.learn(total_timesteps=TOTAL_STEPS)
    model.save(RUN_DIR / "ppo_short")
    print("Training finished")


if __name__ == "__main__":
    main()