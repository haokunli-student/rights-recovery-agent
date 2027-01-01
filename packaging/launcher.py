"""Double-click launcher for the packaged Windows exe.

Starts the existing local workbench server (rights_agent.web_server) on a
free port (8765 preferred), opens the default browser, and keeps running
until the console window is closed. No business logic lives here.

CI / headless use:
    RightsRecovery.exe --no-browser --port 18765
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

# When run from a source checkout (not frozen), make src/ importable.
if not getattr(sys, "frozen", False):
    _SRC = Path(__file__).resolve().parent.parent / "src"
    if _SRC.is_dir() and str(_SRC) not in sys.path:
        sys.path.insert(0, str(_SRC))

from rights_agent.web_server import create_server  # noqa: E402


def _exe_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _is_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def tracker_db_path() -> Path:
    """SQLite tracker location.

    Prefer ``data/`` next to the exe: users can find/backup their ledger
    next to the program and it survives replacing the program folder's exe.
    If that folder is not writable (e.g. installed under Program Files),
    fall back to ``Documents/RightsRecovery/`` which is always user-writable.
    """
    beside_exe = _exe_dir() / "data"
    if _is_writable(beside_exe):
        return beside_exe / "claims_tracker.db"
    documents = Path.home() / "Documents" / "RightsRecovery"
    documents.mkdir(parents=True, exist_ok=True)
    return documents / "claims_tracker.db"


def start_server(host: str, preferred_port: int, tracker_db: Path):
    """Bind the workbench, walking up ports until one is free."""
    last_error: OSError | None = None
    for port in range(preferred_port, preferred_port + 100):
        try:
            return create_server(host=host, port=port, tracker_db=tracker_db), port
        except OSError as exc:  # port in use / not bindable
            last_error = exc
            continue
    raise RuntimeError(
        f"端口 {preferred_port}-{preferred_port + 99} 全部被占用，无法启动。"
    ) from last_error


def _wait_until_up(url: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)
    return False


def main(argv: list[str] | None = None) -> int:
    # Windows consoles may use a legacy codepage (cp1252 in CI, GBK on
    # Chinese Windows); never crash printing the Chinese banner.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="权益追回工作台启动器")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765,
                        help="首选端口，被占用时自动往后找空闲端口")
    parser.add_argument("--no-browser", action="store_true",
                        help="不自动打开浏览器（CI 冒烟测试用）")
    args = parser.parse_args(argv)

    db_path = tracker_db_path()
    server, port = start_server(args.host, args.port, db_path)
    url = f"http://{args.host}:{port}"

    print("=" * 56)
    print("  权益追回工作台已启动")
    print(f"  打开地址：{url}")
    print(f"  台账文件：{db_path}")
    print("  使用期间请保持此窗口打开；关闭此窗口即退出程序。")
    print("=" * 56, flush=True)

    if not args.no_browser:
        def _open() -> None:
            if _wait_until_up(url):
                webbrowser.open(url)

        threading.Thread(target=_open, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在退出…")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
