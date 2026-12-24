import multiprocessing
import queue
import sys
from pathlib import Path

import torch
from stable_baselines3 import PPO

from balatrobot import bot
from balatro_server import start_servers, stop_servers
from cleanup import clear_logs
from env import BalatroEnv, observe
from record import FIRST_PORT, MAX_FAILURES, SAVE_EVERY, bot_choice, encode, load, save

MODEL_FILE = Path(__file__).resolve().parent.parent / "runs" / "ppo_imitation_v4.zip"


def quiet_print(*args, **kwargs):
    hidden = ("Unsupported active boss blind", "Deferring")
    if not (args and str(args[0]).startswith(hidden)):
        print(*args, **kwargs)


def worker(port, results):
    torch.set_num_threads(1)
    bot.URL = f"http://127.0.0.1:{port}"
    bot.print = quiet_print
    env = BalatroEnv()
    model = PPO.load(MODEL_FILE, device="cpu")
    done = True
    failures = 0
    while failures < MAX_FAILURES:
        try:
            if done:
                env.reset()
                done = False
            method, cards = bot_choice(env.state)
            env.state = bot.rpc("gamestate")
            observation = observe(env.state)
            label = encode(method, cards)
            action, _ = model.predict(observation, deterministic=True)
            _, _, done, _, _ = env.step(action)
            results.put(({**observation, "action": label}, bool((action == label).all())))
            failures = 0
        except Exception as error:
            print(f"Port {port} retrying: {error}")
            failures += 1
            done = True
    print(f"Port {port} stopped")


def main():
    clear_logs()
    copies = int(sys.argv[1])
    target = int(sys.argv[2])
    samples = load()
    print(f"Starting with {len(samples)} moves")
    results = multiprocessing.Queue()
    workers = [
        multiprocessing.Process(target=worker, args=(FIRST_PORT + i, results), daemon=True)
        for i in range(copies)
    ]
    agreed = 0
    added = 0
    servers = start_servers(copies)
    started = []
    try:
        for process in workers:
            process.start()
            started.append(process)
        while len(samples) < target:
            try:
                sample, same = results.get(timeout=5)
            except queue.Empty:
                if not any(process.is_alive() for process in workers):
                    break
                continue
            samples.append(sample)
            agreed += same
            added += 1
            if len(samples) % SAVE_EVERY == 0:
                save(samples)
                print(f"Recorded {len(samples)} moves, agreement: {agreed / added:.1%}")
    finally:
        try:
            for process in started:
                process.terminate()
                process.join()
            if samples:
                save(samples)
            print(f"Saved {len(samples)} moves")
        finally:
            stop_servers(servers)


if __name__ == "__main__":
    main()