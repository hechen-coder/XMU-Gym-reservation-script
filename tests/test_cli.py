import subprocess
import sys
import os

def _env():
    env = os.environ.copy()
    env["PATH"] = "D:\\Anaconda3;D:\\Anaconda3\\Scripts;D:\\Anaconda3\\Library\\bin;" + env.get("PATH", "")
    env["PYTHONPATH"] = "."
    return env


def test_cli_help():
    res = subprocess.run([sys.executable, "main.py", "--help"], capture_output=True, text=True, env=_env())
    assert res.returncode == 0
    assert "厦大体育馆自动预约" in res.stdout
    assert "book" in res.stdout
    assert "heartbeat" in res.stdout
    assert "check" in res.stdout
    assert "harvest" in res.stdout
    assert "query" in res.stdout


def test_cli_rejects_poll_interval_below_15_seconds():
    res = subprocess.run(
        [sys.executable, "main.py", "--poll-interval", "5", "snipe"],
        capture_output=True, text=True, env=_env())
    assert res.returncode == 2
    assert "15" in res.stderr
