import shutil
import socket
import subprocess
import threading
import time
from multiprocessing import Pipe
from pathlib import Path

import requests

PROJECT_DIR = Path(__file__).resolve().parent.parent
FIRST_PORT = 12346
START_TIMEOUT = 90
START_INTERVAL = 5


def quiet_print(*args, **kwargs):
    hidden = ("Unsupported active boss blind", "Deferring")
    if not (args and str(args[0]).startswith(hidden)):
        print(*args, **kwargs)


def check_port(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as error:
            raise RuntimeError(f"Port {port} is already in use or unavailable") from error


class BalatroServer:
    def __init__(self, port):
        self.port = port
        self.process = None
        self.url = f"http://127.0.0.1:{port}"

    def start(self):
        if self.process and self.process.poll() is None:
            return

        check_port(self.port)
        uvx = shutil.which("uvx.exe")
        if not uvx:
            raise FileNotFoundError("uvx.exe must be available on PATH")

        self.process = subprocess.Popen(
            [uvx, "balatrobot", "serve", "--headless", "--fast", "--port", str(self.port)],
            cwd=PROJECT_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        deadline = time.monotonic() + START_TIMEOUT
        last_error = None
        try:
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(
                        f"Server on port {self.port} exited with code {self.process.returncode}"
                    )
                try:
                    response = requests.post(
                        self.url,
                        json={"jsonrpc": "2.0", "method": "gamestate", "params": {}, "id": 1},
                        timeout=2,
                    )
                    response.raise_for_status()
                    data = response.json()
                    if "result" in data and "error" not in data:
                        print(f"Balatro server ready on port {self.port}")
                        return
                    last_error = str(data.get("error", "missing result"))
                except (requests.RequestException, ValueError) as error:
                    last_error = str(error)
                time.sleep(1)
            raise TimeoutError(f"Server on port {self.port} failed to start: {last_error}")
        except BaseException:
            self.stop()
            raise

    def stop(self):
        if not self.process:
            return
        if self.process.poll() is None:
            result = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(self.process.pid)],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode and self.process.poll() is None:
                raise RuntimeError(f"Could not stop port {self.port}: {result.stderr.strip()}")
            self.process.wait(timeout=10)
        self.process = None

    def restart(self):
        self.stop()
        self.start()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()


def start_servers(copies, first_port=FIRST_PORT):
    if isinstance(first_port, bool) or not isinstance(first_port, int) or not 1 <= first_port <= 65535:
        raise ValueError("First port must be between 1 and 65535")
    if isinstance(copies, bool) or not isinstance(copies, int) or not 1 <= copies <= 65536 - first_port:
        raise ValueError(f"Server count must be between 1 and {65536 - first_port}")
    for port in range(first_port, first_port + copies):
        check_port(port)

    servers = []
    try:
        for port in range(first_port, first_port + copies):
            server = BalatroServer(port)
            servers.append(server)
            started = time.monotonic()
            server.start()
            if port + 1 < first_port + copies:
                time.sleep(max(0, START_INTERVAL - (time.monotonic() - started)))
        return servers
    except BaseException:
        stop_servers(servers)
        raise


def stop_servers(servers):
    errors = []
    for server in reversed(servers):
        try:
            server.stop()
        except Exception as error:
            errors.append(str(error))
    if errors:
        raise RuntimeError("; ".join(errors))


def start_restart_handlers(servers):
    stop = threading.Event()
    clients = []
    threads = []

    def handle(server, connection):
        try:
            while not stop.is_set():
                if not connection.poll(0.2):
                    continue
                try:
                    connection.recv()
                except EOFError:
                    break
                try:
                    server.restart()
                except Exception as error:
                    failure = str(error)
                else:
                    failure = None
                try:
                    connection.send(failure)
                except (BrokenPipeError, OSError) as error:
                    if not stop.is_set():
                        print(f"Port {server.port} restart response failed: {error}")
                    break
        finally:
            connection.close()

    try:
        for server in servers:
            parent, client = Pipe()
            thread = threading.Thread(target=handle, args=(server, parent), daemon=True)
            try:
                thread.start()
            except BaseException:
                parent.close()
                client.close()
                raise
            clients.append(client)
            threads.append(thread)
    except BaseException:
        stop_restart_handlers(clients, stop, threads)
        raise
    return clients, stop, threads


def stop_restart_handlers(clients, stop, threads):
    stop.set()
    for client in clients:
        client.close()
    for thread in threads:
        thread.join()
