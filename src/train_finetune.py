import sys
from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, CallbackList, CheckpointCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

from balatro_server import (
    FIRST_PORT,
    start_restart_handlers,
    start_servers,
    stop_restart_handlers,
    stop_servers,
)
from cleanup import clear_logs
from resilient_env import ResilientEnv

PROJECT_DIR = Path(__file__).resolve().parent.parent
RUN_DIR = PROJECT_DIR / "runs"
START_FILE = RUN_DIR / "ppo_imitation_v5.zip"
MODEL_FILE = RUN_DIR / "ppo_finetune.zip"
WARMUP_MOVES = 20000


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
    return lambda: ResilientEnv(port, manage_server=False)


def set_policy_frozen(model, frozen):
    for part in (model.policy.mlp_extractor.policy_net, model.policy.action_net):
        for parameter in part.parameters():
            parameter.requires_grad = not frozen


def main():
    copies = int(sys.argv[1])
    moves = int(sys.argv[2])
    clear_logs()
    servers = start_servers(copies)
    env = None
    handlers = None
    try:
        handlers = start_restart_handlers(servers)
        clients, _, _ = handlers
        env = SubprocVecEnv([make_env(FIRST_PORT + i) for i in range(copies)])
        for i, client in enumerate(clients):
            env.set_attr("restart_connection", client, indices=i)
        env = VecMonitor(env)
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
        try:
            if env is not None:
                env.close()
        finally:
            try:
                if handlers is not None:
                    stop_restart_handlers(*handlers)
            finally:
                stop_servers(servers)


if __name__ == "__main__":
    main()