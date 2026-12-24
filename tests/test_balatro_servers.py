from types import SimpleNamespace

import gymnasium as gym
import pytest
from stable_baselines3.common.vec_env import SubprocVecEnv

import balatro_server
import dagger
import record
import train_finetune
from resilient_env import ResilientEnv


class ConnectionEnv(gym.Env):
    def __init__(self):
        self.action_space = gym.spaces.Discrete(2)
        self.observation_space = gym.spaces.Discrete(2)
        self.restart_connection = None

    def trigger_restart(self):
        self.restart_connection.send("restart")
        return self.restart_connection.recv()


def test_server_starts_headless_without_window_and_checks_readiness(monkeypatch):
    calls = {}
    process = SimpleNamespace(pid=99, poll=lambda: None)
    monkeypatch.setattr(balatro_server, "check_port", lambda port: None)
    monkeypatch.setattr(balatro_server.shutil, "which", lambda name: "C:\\O'Name\\uvx.exe")

    def popen(command, **kwargs):
        calls["command"] = command
        calls["kwargs"] = kwargs
        return process

    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"result": {}})
    monkeypatch.setattr(balatro_server.subprocess, "Popen", popen)
    monkeypatch.setattr(balatro_server.requests, "post", lambda *args, **kwargs: response)
    server = balatro_server.BalatroServer(12346)
    server.start()

    assert calls["command"] == [
        "C:\\O'Name\\uvx.exe", "balatrobot", "serve", "--headless", "--fast", "--port", "12346"
    ]
    assert calls["kwargs"]["stdout"] == balatro_server.subprocess.DEVNULL
    assert calls["kwargs"]["stderr"] == balatro_server.subprocess.DEVNULL
    assert calls["kwargs"]["creationflags"] == balatro_server.subprocess.CREATE_NO_WINDOW


def test_port_in_use_is_rejected():
    import socket

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with pytest.raises(RuntimeError, match="already in use"):
            balatro_server.check_port(listener.getsockname()[1])


def test_server_cleans_up_if_readiness_times_out(monkeypatch):
    process = SimpleNamespace(pid=99, poll=lambda: None)
    stopped = []
    monkeypatch.setattr(balatro_server, "check_port", lambda port: None)
    monkeypatch.setattr(balatro_server.shutil, "which", lambda name: name)
    monkeypatch.setattr(balatro_server.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(balatro_server, "START_TIMEOUT", 0)
    monkeypatch.setattr(balatro_server.BalatroServer, "stop", lambda self: stopped.append(self.port))
    with pytest.raises(TimeoutError, match="12346"):
        balatro_server.BalatroServer(12346).start()
    assert stopped == [12346]


def test_start_servers_staggers_and_cleans_up_on_failure(monkeypatch):
    events = []
    now = [0]

    class FakeServer:
        def __init__(self, port):
            self.port = port

        def start(self):
            events.append(("start", self.port, now[0]))
            if self.port == 12348:
                raise RuntimeError("failed")

        def stop(self):
            events.append(("stop", self.port, now[0]))

    monkeypatch.setattr(balatro_server, "BalatroServer", FakeServer)
    monkeypatch.setattr(balatro_server, "check_port", lambda port: None)
    monkeypatch.setattr(balatro_server.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(balatro_server.time, "sleep", lambda delay: now.__setitem__(0, now[0] + delay))
    with pytest.raises(RuntimeError, match="failed"):
        balatro_server.start_servers(3)
    assert events == [
        ("start", 12346, 0), ("start", 12347, 5), ("start", 12348, 10),
        ("stop", 12348, 10), ("stop", 12347, 10), ("stop", 12346, 10),
    ]


@pytest.mark.parametrize("copies", [0, -1, 53191, True])
def test_rejects_invalid_counts(copies):
    with pytest.raises(ValueError):
        balatro_server.start_servers(copies)


def test_restart_handler_works_across_spawned_environment():
    calls = []
    servers = [
        SimpleNamespace(port=12346 + i, restart=lambda i=i: calls.append(i))
        for i in range(2)
    ]
    handlers = balatro_server.start_restart_handlers(servers)
    try:
        clients = handlers[0]
        env = SubprocVecEnv([ConnectionEnv, ConnectionEnv], start_method="spawn")
        try:
            for i, client in enumerate(clients):
                env.set_attr("restart_connection", client, indices=i)
            assert env.env_method("trigger_restart", indices=1) == [None]
            assert calls == [1]
            assert env.env_method("trigger_restart", indices=0) == [None]
            assert calls == [1, 0]
        finally:
            env.close()
    finally:
        balatro_server.stop_restart_handlers(*handlers)


def test_resilient_env_forwards_reset_and_requests_restart(monkeypatch):
    class FakeEnv:
        action_space = object()
        observation_space = object()

        def __init__(self):
            self.calls = []

        def reset(self, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                raise RuntimeError("disconnected")
            return "observation", {}

        def close(self):
            pass

    connection = SimpleNamespace(
        send=lambda message: messages.append(message),
        recv=lambda: None,
        close=lambda: None,
    )
    messages = []
    monkeypatch.setattr("resilient_env.BalatroEnv", FakeEnv)
    env = ResilientEnv(12346, connection, manage_server=False)
    assert env.reset(seed=7, options={"x": 1}) == ("observation", {})
    assert env.env.calls == [{"seed": 7, "options": {"x": 1}}] * 2
    assert messages == ["restart"]
    env.close()


@pytest.mark.parametrize("module", [record, dagger])
def test_recorders_stop_servers_when_worker_start_fails(module, monkeypatch):
    events = []

    class Process:
        def __init__(self, **kwargs):
            pass

        def start(self):
            raise RuntimeError("worker failed")

    monkeypatch.setattr(module.sys, "argv", ["script", "1", "1"])
    monkeypatch.setattr(module, "clear_logs", lambda: None)
    monkeypatch.setattr(module, "load", lambda: [])
    monkeypatch.setattr(module.multiprocessing, "Process", Process)
    monkeypatch.setattr(module, "start_servers", lambda copies: ["server"])
    monkeypatch.setattr(module, "stop_servers", lambda servers: events.append(servers))
    with pytest.raises(RuntimeError, match="worker failed"):
        module.main()
    assert events == [["server"]]


def test_finetune_stops_servers_if_environment_creation_fails(monkeypatch):
    events = []
    monkeypatch.setattr(train_finetune.sys, "argv", ["script", "1", "1"])
    monkeypatch.setattr(train_finetune, "clear_logs", lambda: None)
    monkeypatch.setattr(train_finetune, "start_servers", lambda copies: ["server"])
    monkeypatch.setattr(train_finetune, "start_restart_handlers", lambda servers: (["client"], "stop", []))
    monkeypatch.setattr(train_finetune, "stop_restart_handlers", lambda *args: events.append("handlers"))
    monkeypatch.setattr(train_finetune, "stop_servers", lambda servers: events.append("servers"))
    monkeypatch.setattr(
        train_finetune, "SubprocVecEnv",
        lambda factories: (_ for _ in ()).throw(RuntimeError("worker failed")),
    )
    with pytest.raises(RuntimeError, match="worker failed"):
        train_finetune.main()
    assert events == ["handlers", "servers"]
