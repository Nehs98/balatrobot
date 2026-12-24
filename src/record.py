import multiprocessing
import queue
import sys
from pathlib import Path
from cleanup import clear_logs

import numpy as np

from balatrobot import bot
from balatro_server import FIRST_PORT, start_servers, stop_servers
from env import MAX_CARDS, BalatroEnv, choose_cards, observe

DATA_FILE = Path(__file__).resolve().parent.parent / "runs" / "demos.npz"
SAVE_EVERY = 2000
MAX_FAILURES = 5


class Captured(BaseException):
    def __init__(self, method, cards):
        super().__init__(method)
        self.method = method
        self.cards = cards


def bot_choice(state):
    real_rpc = bot.rpc

    def capture(method, params=None):
        if method in ("play", "discard"):
            raise Captured(method, params["cards"])
        return real_rpc(method, params)

    bot.rpc = capture
    try:
        bot.step(state)
    except Captured as choice:
        return choice.method, choice.cards
    finally:
        bot.rpc = real_rpc
    raise RuntimeError("bot.py made no card choice")


def encode(method, cards):
    action = np.zeros(MAX_CARDS + 1, dtype=np.int8)
    action[[i for i in cards if i < MAX_CARDS]] = 1
    action[MAX_CARDS] = method == "discard"
    return action


def load():
    if not DATA_FILE.exists():
        return []
    with np.load(DATA_FILE) as data:
        arrays = {key: data[key] for key in data.files}
    return [{key: array[i] for key, array in arrays.items()} for i in range(len(arrays["action"]))]


def save(samples):
    DATA_FILE.parent.mkdir(exist_ok=True)
    temporary = DATA_FILE.with_name("demos_temp.npz")
    np.savez_compressed(temporary, **{key: np.stack([s[key] for s in samples]) for key in samples[0]})
    temporary.replace(DATA_FILE)


def quiet_print(*args, **kwargs):
    hidden = ("Unsupported active boss blind", "Deferring")
    if not (args and str(args[0]).startswith(hidden)):
        print(*args, **kwargs)


def worker(port, results):
    bot.URL = f"http://127.0.0.1:{port}"
    bot.print = quiet_print
    env = BalatroEnv()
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
            action = encode(method, cards)
            used_method, used_cards, _ = choose_cards(env.state, action)
            changed = used_method != method or sorted(used_cards) != sorted(cards)
            _, _, done, _, _ = env.step(action)
            results.put(({**observation, "action": action}, changed))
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
    changed = 0
    servers = start_servers(copies)
    started = []
    try:
        for process in workers:
            process.start()
            started.append(process)
        while len(samples) < target:
            try:
                sample, was_changed = results.get(timeout=5)
            except queue.Empty:
                if not any(process.is_alive() for process in workers):
                    break
                continue
            samples.append(sample)
            changed += was_changed
            if len(samples) % SAVE_EVERY == 0:
                save(samples)
                print(f"Recorded {len(samples)} moves, changed by env: {changed}")
    finally:
        try:
            for process in started:
                process.terminate()
                process.join()
            if samples:
                save(samples)
            print(f"Saved {len(samples)} moves to {DATA_FILE}, changed by env: {changed}")
        finally:
            stop_servers(servers)


if __name__ == "__main__":
    main()