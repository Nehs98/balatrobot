import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest


POWERSHELL = shutil.which("pwsh")
SCRIPT = Path(__file__).resolve().parent.parent / "start_servers.ps1"

pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="PowerShell 7 unavailable")


def run_launcher(count=None):
    script = str(SCRIPT).replace("'", "''")
    argument = "" if count is None else f" -Count {count}"
    harness = f"""
$global:launches = @()
function Get-Command {{
    param($Name, $CommandType)
    if ($Name -eq 'powershell.exe') {{ return @{{ Source = 'powershell.exe' }} }}
    return @{{ Source = "C:\\O'Name\\uvx.exe" }}
}}
function Start-Process {{
    param($FilePath, $ArgumentList)
    $global:launches += ,@($FilePath, $ArgumentList)
}}
& '{script}'{argument}
if (-not $?) {{ exit 1 }}
ConvertTo-Json -Compress -InputObject @($global:launches)
"""
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", harness],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(("count", "expected"), [(None, 8), (10, 10), (55, 55)])
def test_launches_requested_ports_with_two_digit_titles(count, expected):
    result = run_launcher(count)
    assert result.returncode == 0, result.stderr
    launches = json.loads(result.stdout)
    assert len(launches) == expected
    for port, (shell, arguments) in enumerate(launches, start=12346):
        assert shell == "powershell.exe"
        assert arguments[:2] == ["-NoExit", "-EncodedCommand"]
        command = base64.b64decode(arguments[2]).decode("utf-16-le")
        assert command == (
            f"$Host.UI.RawUI.WindowTitle = '{port % 100:02d}'; "
            f"& 'C:\\O''Name\\uvx.exe' balatrobot serve --headless --fast --port {port}"
        )


@pytest.mark.parametrize("count", [0, -1, 53191])
def test_rejects_invalid_server_counts(count):
    result = run_launcher(count)
    assert result.returncode != 0
