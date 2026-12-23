import subprocess
import sys
import time
from pathlib import Path

import gymnasium as gym
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, CallbackList, CheckpointCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

from balatrobot import bot
from cleanup import clear_logs
from dagger import quiet_print
from env import BalatroEnv

PROJECT_DIR = Path(__file__).resolve().parent.parent
RUN_DIR = PROJECT_DIR / "runs"
START_FILE = RUN_DIR / "ppo_imitation_v5.zip"
MODEL_FILE = RUN_DIR / "ppo_finetune.zip"
FIRST_PORT = 12346
WARMUP_MOVES = 20000
ATTEMPTS = 6


class ResilientEnv(gym.Env):
    def __init__(self, port):
        bot.URL = f"http://127.0.0.1:{port}"
        bot.print = quiet_print
        self.port = port
        self.server = None
        self.last = None
        self.env = BalatroEnv()
        self.action_space = self.env.action_space
        self.observation_space = self.env.observation_space
        time.sleep((port - FIRST_PORT) * 5)
        self.start_server()

    def start_server(self):
        command = ["uvx", "balatrobot", "serve", "--headless", "--fast", "--port", str(self.port)]
        self.server = subprocess.Popen(
            command, cwd=PROJECT_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        for _ in range(90):
            try:
                bot.rpc("gamestate")
                return
            except Exception:
                time.sleep(1)

    def stop_server(self):
        if self.server:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.server.pid)], capture_output=True)

    def reset(self, seed=None, options=None):
        for attempt in range(ATTEMPTS):
            try:
                self.last, info = self.env.reset()
                return self.last, info
            except Exception as error:
                print(f"Port {self.port} reset failed: {error}")
                if attempt:
                    self.stop_server()
                    self.start_server()
        raise RuntimeError(f"Port {self.port} could not be restarted")

    def step(self, action):
        try:
            self.last, reward, done, truncated, info = self.env.step(action)
            return self.last, reward, done, truncated, info
        except Exception as error:
            print(f"Port {self.port} step failed: {error}")
            return self.last, 0.0, False, True, {}

    def close(self):
        self.stop_server()


class Progress(BaseCallback):
    def __init__(self):
        super().__init__()
        self.rounds = []

    def _on_step(self):
        for done, info in zip(self.locals["dones"], self.locals["infos"]):
            if done and "round" in info:
                self.rounds = (self.rounds + [info["round"]])[-100:]
        return True

    def _on_rollout_end(self):
        temporary = RUN_DIR / "ppo_finetune_temp.zip"
        self.model.save(temporary)
        temporary.replace(MODEL_FILE)
        if self.rounds:
            print(f"Average round, last {len(self.rounds)} games: {sum(self.rounds) / len(self.rounds):.2f}")


def make_env(port):
    return lambda: ResilientEnv(port)


def set_policy_frozen(model, frozen):
    for part in (model.policy.mlp_extractor.policy_net, model.policy.action_net):
        for parameter in part.parameters():
            parameter.requires_grad = not frozen


def main():
    copies = int(sys.argv[1])
    moves = int(sys.argv[2])
    clear_logs()
    env = VecMonitor(SubprocVecEnv([make_env(FIRST_PORT + i) for i in range(copies)]))
    try:
        model = PPO.load(
            MODEL_FILE if MODEL_FILE.exists() else START_FILE,
            env=env,
            device="cpu",
            learning_rate=0.00003,
            clip_range=0.1,
            n_steps=256,
            batch_size=256,
            n_epochs=4,
            target_kl=0.03,
            verbose=1,
        )
        callbacks = CallbackList([
            Progress(),
            CheckpointCallback(
                save_freq=max(20000 // copies, 1),
                save_path=str(RUN_DIR / "checkpoints_finetune"),
                name_prefix="ppo_finetune",
            ),
        ])
        if model.num_timesteps < WARMUP_MOVES:
            set_policy_frozen(model, True)
            model.learn(WARMUP_MOVES - model.num_timesteps, callback=callbacks, reset_num_timesteps=False)
            set_policy_frozen(model, False)
        model.learn(moves, callback=callbacks, reset_num_timesteps=False)
        model.save(MODEL_FILE)
    finally:
        env.close()


if __name__ == "__main__":
    main()