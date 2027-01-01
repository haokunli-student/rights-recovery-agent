# PyInstaller spec for the Windows exe (onedir).
#
# onedir + zip (not onefile): starts instantly (onefile re-extracts the
# whole OCR stack to %TEMP% on every launch), and antivirus false-positive
# rates are much lower than a single self-extracting exe. Users unzip once
# and double-click RightsRecovery.exe inside the folder.
#
# Build (Windows):  pyinstaller packaging/rights-recovery.spec --noconfirm
# Output:           dist/RightsRecovery/RightsRecovery.exe (+ _internal/)
import os
import sys

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SRC = os.path.join(ROOT, "src")
sys.path.insert(0, SRC)

datas = [
    # Frontend, read at runtime via Path(__file__).parent / "web" / "index.html"
    (os.path.join(SRC, "rights_agent", "web", "index.html"), "rights_agent/web"),
]
binaries = []
hiddenimports = []


def _collect(package):
    """Collect data/libs/submodules; skip cleanly if a package is absent
    (e.g. spec syntax check on a machine without the OCR stack)."""
    global datas, binaries, hiddenimports
    try:
        datas += collect_data_files(package)
    except Exception as exc:
        print(f"[spec] collect_data_files({package}) skipped: {exc}")
    try:
        binaries += collect_dynamic_libs(package)
    except Exception as exc:
        print(f"[spec] collect_dynamic_libs({package}) skipped: {exc}")
    try:
        hiddenimports += collect_submodules(package)
    except Exception as exc:
        print(f"[spec] collect_submodules({package}) skipped: {exc}")


# rapidocr_onnxruntime: ONNX model files + config yaml are package data.
# onnxruntime / cv2: native .dll/.pyd must ship alongside.
# reportlab: fonts/cmaps data for the CJK evidence binder.
for _pkg in ("rapidocr_onnxruntime", "onnxruntime", "cv2", "reportlab"):
    _collect(_pkg)

hiddenimports += [
    "rights_agent.web_server",
    "PIL",
    "pypdf",
]

a = Analysis(
    [os.path.join(ROOT, "packaging", "launcher.py")],
    pathex=[SRC],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # Not needed by the workbench; keeps the bundle smaller.
        "streamlit",
        "mcp",
        "tkinter",
        "matplotlib",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # onedir
    # English exe name: Chinese exe/folder names still break on some
    # Windows codepages and unzip tools; the UI itself is Chinese.
    name="RightsRecovery",
    debug=False,
    strip=False,
    upx=False,  # UPX compression raises antivirus false positives
    console=True,  # console window shows the URL; closing it exits
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RightsRecovery",
)
