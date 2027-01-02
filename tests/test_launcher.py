"""Launcher (packaging/launcher.py) smoke tests: port walk + tracker path."""

import importlib.util
import json
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

_spec = importlib.util.spec_from_file_location(
    "launcher", ROOT / "packaging" / "launcher.py"
)
launcher = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(launcher)


def test_tracker_db_path_is_writable(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "_exe_dir", lambda: tmp_path)
    db = launcher.tracker_db_path()
    assert db == tmp_path / "data" / "claims_tracker.db"
    assert db.parent.is_dir()


def test_start_server_walks_to_free_port(tmp_path):
    db = tmp_path / "claims_tracker.db"
    first, port1 = launcher.start_server("127.0.0.1", 18765, db)
    try:
        # Same preferred port again: must walk to the next free one.
        second, port2 = launcher.start_server("127.0.0.1", 18765, db)
        started = False
        try:
            assert port2 != port1
            thread = threading.Thread(target=second.serve_forever, daemon=True)
            thread.start()
            started = True
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port2}/api/health", timeout=5
            ) as resp:
                health = json.loads(resp.read().decode("utf-8"))
            assert health["status"] == "ok"
        finally:
            if started:
                second.shutdown()
            second.server_close()
    finally:
        first.server_close()
