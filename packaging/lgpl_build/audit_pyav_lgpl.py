"""Mandatory Phase D binary audit for LGPL-only PyAV builds.

Checks:
1. av._core.library_meta configure flags and license strings.
2. av.codecs_available excludes GPL codecs (libx264, libx265).
3. PE import graph of every DLL in av.libs/ (when pefile is installed).

Exits non-zero if any forbidden GPL/nonfree flag, codec, or DLL is detected.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import av

FORBIDDEN_FLAGS = (
    "--enable-gpl",
    "--enable-nonfree",
    "--enable-version3",
    "--enable-libx264",
    "--enable-libx265",
    "--enable-libmp3lame",
    "--enable-nvenc",
    "--enable-nvdec",
)
FORBIDDEN_CODECS = ("libx264", "libx265")
FORBIDDEN_DLL_MARKERS = (
    "x264",
    "x265",
    "dav1d",
    "svtav1",
    "vmaf",
    "vpx",
    "webp",
    "mp3lame",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit PyAV build for LGPL-only compliance.")
    parser.add_argument(
        "--dll-dir",
        type=Path,
        default=None,
        help="Optional explicit directory containing FFmpeg DLLs to audit.",
    )
    args = parser.parse_args()

    failures: list[str] = []

    print(f"PyAV version: {av.__version__}")
    print(f"Library versions: {av.library_versions}")

    meta = getattr(getattr(av, "_core", None), "library_meta", {})
    if not meta:
        failures.append("av._core.library_meta is empty; cannot verify configure flags.")
    for lib_name, info in meta.items():
        license_text = str(info.get("license", ""))
        config = str(info.get("configuration", ""))
        print(f"  {lib_name}: license={license_text!r}")
        for flag in FORBIDDEN_FLAGS:
            if flag in config:
                failures.append(f"{lib_name}: forbidden configure flag {flag}")
        if "gpl" in license_text.casefold() and "lgpl" not in license_text.casefold():
            failures.append(f"{lib_name}: non-LGPL license string {license_text!r}")

    for codec in FORBIDDEN_CODECS:
        if codec in av.codecs_available:
            failures.append(f"Forbidden GPL codec available: {codec}")

    av_libs = (
        args.dll_dir
        if args.dll_dir is not None
        else Path(av.__file__).resolve().parent.parent / "av.libs"
    )
    if av_libs.is_dir():
        dlls = sorted(av_libs.glob("*.dll"))
        if not dlls:
            failures.append(f"No DLLs found to audit in {av_libs}.")
        print(f"Checking {len(dlls)} DLL(s) in {av_libs}")
        try:
            import pefile
        except ImportError:
            failures.append("pefile is required to audit PE import tables.")
            pefile = None

        for dll in dlls:
            low = dll.name.casefold()
            for marker in FORBIDDEN_DLL_MARKERS:
                if marker in low:
                    failures.append(f"Forbidden DLL bundled: {dll.name}")
            if pefile is not None:
                pe = pefile.PE(str(dll), fast_load=True)
                pe.parse_data_directories(
                    directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]]
                )
                if hasattr(pe, "DIRECTORY_ENTRY_IMPORT"):
                    for entry in pe.DIRECTORY_ENTRY_IMPORT:
                        imp = entry.dll.decode("utf-8", errors="replace").casefold()
                        for marker in FORBIDDEN_DLL_MARKERS:
                            if marker in imp:
                                failures.append(
                                    f"Forbidden PE import in {dll.name}: {imp}"
                                )
    else:
        failures.append(f"DLL directory does not exist for audit: {av_libs}")

    if failures:
        print("\nAUDIT FAILED:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print("\nAUDIT PASSED: no forbidden GPL/nonfree flags, codecs, or DLLs detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
