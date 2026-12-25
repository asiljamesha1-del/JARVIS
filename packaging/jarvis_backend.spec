from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs


packaging_root = Path(SPECPATH)
project_root = packaging_root.parent

datas = []
datas += collect_data_files("tzdata")
datas += collect_data_files(
    "faster_whisper",
    includes=["assets/silero_vad_v6.onnx"],
)
datas.append(
    (
        str(packaging_root / "THIRD_PARTY_LICENSES.md"),
        "licenses",
    )
)

binaries = []
for package in ("av", "ctranslate2", "onnxruntime"):
    binaries += collect_dynamic_libs(package)

hiddenimports = [
    "av",
    "ctranslate2",
    "faster_whisper",
    "faster_whisper.vad",
    "openwakeword",
    "openwakeword.model",
    "openwakeword.utils",
    "onnxruntime",
    "uvicorn.protocols.websockets.websockets_impl",
    "websockets.legacy.server",
    "winotify",
]

analysis = Analysis(
    [str(project_root / "app" / "desktop_bootstrap.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "tests",
        "openwakeword.train",
        "onnxruntime.datasets",
        "piper_tts",
        "piper_tts.train",
    ],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(analysis.pure)
executable = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="jarvis-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="backend",
)
