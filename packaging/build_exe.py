"""Build the Windows exe bundle: python packaging/build_exe.py

Runs PyInstaller with packaging/rights-recovery.spec and zips the onedir
output to dist/RightsRecovery-Windows.zip for sharing.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    subprocess.run(
        [sys.executable, "-m", "PyInstaller",
         str(ROOT / "packaging" / "rights-recovery.spec"), "--noconfirm"],
        cwd=ROOT, check=True,
    )
    bundle = ROOT / "dist" / "RightsRecovery"
    if not bundle.is_dir():
        print(f"bundle not found: {bundle}", file=sys.stderr)
        return 1
    archive = shutil.make_archive(
        str(ROOT / "dist" / "RightsRecovery-Windows"), "zip",
        root_dir=ROOT / "dist", base_dir="RightsRecovery",
    )
    size_mb = Path(archive).stat().st_size / 1024 / 1024
    print(f"done: {archive} ({size_mb:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
