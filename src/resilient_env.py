
import gymnasium as gym

from balatrobot import bot
from balatro_server import BalatroServer, quiet_print
from env import BalatroEnv

ATTEMPTS = 6


class ResilientEnv(gym.Env):
    def __init__(self, port, restart_connection=None, *, manage_server=True):
        super().__init__()

        self.port = port
        self.restart_connection = restart_connection
        self.server = BalatroServer(port) if manage_server else None
        self.env = BalatroEnv()
        self.last = None

        bot.URL = f"http://127.0.0.1:{port}"
        bot.print = quiet_print

        self.action_space = self.env.action_space
        self.observation_space = self.env.observation_space

        if self.server:
            self.server.start()

    def reset(self, seed=None, options=None):
        for attempt in range(ATTEMPTS):
            try:
                self.last, info = self.env.reset(
                    seed=seed,
                    options=options,
                )
                return self.last, info

            except Exception as error:
                print(f"Port {self.port} reset failed: {error}")

                if attempt < ATTEMPTS - 1:
                    if self.server:
                        self.server.restart()
                    else:
                        if self.restart_connection is None:
                            raise RuntimeError(f"Port {self.port} has no restart connection")
                        self.restart_connection.send("restart")
                        failure = self.restart_connection.recv()
                        if failure is not None:
                            raise RuntimeError(f"Port {self.port} restart failed: {failure}")

        raise RuntimeError(f"Port {self.port} reset failed after {ATTEMPTS} attempts")

    def step(self, action):
        try:
            self.last, reward, done, truncated, info = (
                self.env.step(action)
            )

            return self.last, reward, done, truncated, info

        except Exception as error:
            print(f"Port {self.port} step failed: {error}")

            return self.last, 0.0, False, True, {}

    def close(self):
        try:
            if self.server:
                self.server.stop()
            if self.restart_connection:
                self.restart_connection.close()
        finally:
            self.env.close()
