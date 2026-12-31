"""Mandatory Phase D binary audit for LGPL-only PyAV builds.

Checks:
1. av._core.library_meta configure flags and license strings.
2. av.codecs_available excludes GPL codecs (libx264, libx265).
3. Normal and delay-loaded PE imports of PyAV extensions and runtime DLLs.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import importlib.util
import os
from pathlib import Path
import re
import sys
from typing import Iterable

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
API_SET_RE = re.compile(r"^(?:api|ext)-ms-win-[a-z0-9_.-]+\.dll$", re.IGNORECASE)


def register_dll_directory(dll_dir: Path) -> object:
    """Register a DLL directory before importing PyAV."""
    resolved = dll_dir.resolve()
    if not resolved.is_dir():
        raise RuntimeError(f"DLL directory does not exist: {resolved}")
    add_dll_directory = getattr(os, "add_dll_directory", None)
    if add_dll_directory is None:
        raise RuntimeError("os.add_dll_directory() is required on Windows for this audit")
    try:
        return add_dll_directory(str(resolved))
    except Exception as exc:
        raise RuntimeError(f"Failed to register DLL directory {resolved}: {exc}") from exc


def close_dll_directory(handle: object | None) -> None:
    if handle is None:
        return
    close = getattr(handle, "close", None)
    if close is None:
        raise RuntimeError("DLL-directory handle does not provide close()")
    close()


@contextmanager
def registered_dll_directory(dll_dir: Path):
    handle = register_dll_directory(dll_dir)
    try:
        yield handle
    finally:
        close_dll_directory(handle)


@contextmanager
def registered_dll_directories(dll_dirs: Iterable[Path]):
    with ExitStack() as stack:
        for dll_dir in dll_dirs:
            stack.enter_context(registered_dll_directory(dll_dir))
        yield


def load_pefile() -> object:
    try:
        import pefile
    except ImportError as exc:
        raise RuntimeError("pefile is required to audit PE import tables") from exc
    return pefile


def get_import_dll_names(pe: object, pefile: object) -> tuple[list[str], list[str]]:
    """Return normal and delay-import names, failing closed on parse errors."""
    import_directories = [
        pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
    ]
    delay_key = "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"
    delay_directory = pefile.DIRECTORY_ENTRY.get(delay_key)
    if delay_directory is None:
        raise RuntimeError("pefile does not expose IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT")
    import_directories.append(delay_directory)

    try:
        pe.parse_data_directories(directories=import_directories)
    except Exception as exc:
        raise RuntimeError(f"Unable to parse PE import directories: {exc}") from exc

    normal_entries = getattr(pe, "DIRECTORY_ENTRY_IMPORT", []) or []
    delay_entries = getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", []) or []
    normal = [
        entry.dll.decode("utf-8", errors="replace")
        for entry in normal_entries
    ]
    delay = [
        entry.dll.decode("utf-8", errors="replace")
        for entry in delay_entries
    ]
    return normal, delay


def is_api_set(import_name: str) -> bool:
    return bool(API_SET_RE.fullmatch(import_name))


def windows_system_directories() -> tuple[Path, ...]:
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    directories = [
        system_root / "System32",
        system_root / "SysWOW64",
    ]
    return tuple(path for path in directories if path.is_dir())


def resolve_from_directory(import_name: str, directory: Path) -> Path | None:
    try:
        exact = directory / import_name
        if exact.is_file():
            return exact.resolve()
        wanted = import_name.casefold()
        for candidate in directory.iterdir():
            if candidate.is_file() and candidate.name.casefold() == wanted:
                return candidate.resolve()
    except OSError:
        return None
    return None


def resolve_dependency(
    import_name: str,
    trusted_directories: tuple[Path, ...],
    system_directories: tuple[Path, ...],
) -> tuple[Path | None, str]:
    if is_api_set(import_name):
        return None, "Windows API-set contract"

    for directory in trusted_directories:
        resolved = resolve_from_directory(import_name, directory)
        if resolved is not None:
            return resolved, f"trusted directory: {directory.resolve()}"

    for directory in system_directories:
        resolved = resolve_from_directory(import_name, directory)
        if resolved is not None:
            return resolved, f"verified Windows system directory: {directory.resolve()}"

    return None, "unresolved"


def audit_dependency_graph(
    roots: Iterable[Path],
    dll_dir: Path,
    pefile: object,
    approved_runtime_dirs: Iterable[Path] = (),
) -> tuple[list[str], set[Path], list[str]]:
    """Recursively audit normal and delay-loaded PE imports."""
    failures: list[str] = []
    inspected: set[Path] = set()
    provenance: list[str] = []
    pending = [root.resolve() for root in roots]

    dll_dir = dll_dir.resolve()
    trusted_directories = tuple(
        dict.fromkeys(
            (
                dll_dir,
                Path(sys.executable).resolve().parent,
                *(path.resolve() for path in approved_runtime_dirs),
            )
        )
    )
    system_directories = windows_system_directories()

    while pending:
        pe_path = pending.pop()
        resolved = pe_path.resolve()
        if resolved in inspected:
            continue
        inspected.add(resolved)
        if not resolved.is_file():
            failures.append(f"Required dependency is missing: {pe_path}")
            continue

        try:
            pe = pefile.PE(str(resolved), fast_load=True)
            normal_imports, delay_imports = get_import_dll_names(pe, pefile)
        except Exception as exc:
            failures.append(f"Unable to inspect PE dependencies for {resolved}: {exc}")
            continue

        print(f"Inspecting PE dependencies: {resolved}")
        for kind, import_name in (
            *(( "normal", name) for name in normal_imports),
            *(( "delay", name) for name in delay_imports),
        ):
            normalized_name = import_name.casefold()
            for marker in FORBIDDEN_DLL_MARKERS:
                if marker in normalized_name:
                    failures.append(
                        f"Forbidden {kind} PE import in {resolved.name}: {import_name}"
                    )

            dependency, origin = resolve_dependency(
                import_name,
                trusted_directories,
                system_directories,
            )
            if is_api_set(import_name):
                provenance.append(
                    f"{resolved.name} -> {import_name}: {origin}"
                )
                continue
            if dependency is None:
                failures.append(
                    f"Missing or untrusted {kind} PE dependency for "
                    f"{resolved.name}: {import_name}"
                )
                continue

            provenance.append(
                f"{resolved.name} -> {dependency} ({origin})"
            )
            if dependency.suffix.casefold() == ".dll":
                pending.append(dependency)

    return failures, inspected, provenance


def find_default_dll_dir() -> Path | None:
    spec = importlib.util.find_spec("av")
    if spec is None or spec.submodule_search_locations is None:
        return None
    av_package = Path(next(iter(spec.submodule_search_locations))).resolve()
    av_libs = av_package.parent / "av.libs"
    return av_libs if av_libs.is_dir() else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit PyAV build for LGPL-only compliance.")
    parser.add_argument(
        "--dll-dir",
        type=Path,
        default=None,
        help="Explicit directory containing FFmpeg DLLs.",
    )
    parser.add_argument(
        "--approved-runtime-dir",
        action="append",
        type=Path,
        default=[],
        help="Additional explicitly approved runtime dependency directory.",
    )
    args = parser.parse_args()

    try:
        dll_dir = args.dll_dir.resolve() if args.dll_dir else find_default_dll_dir()
        if dll_dir is None:
            print("AUDIT FAILED: unable to determine the PyAV DLL directory", file=sys.stderr)
            return 1
        if not dll_dir.is_dir():
            print(f"AUDIT FAILED: DLL directory does not exist: {dll_dir}", file=sys.stderr)
            return 1

        approved_runtime_dirs = [path.resolve() for path in args.approved_runtime_dir]
        for directory in approved_runtime_dirs:
            if not directory.is_dir():
                print(
                    f"AUDIT FAILED: Approved runtime directory does not exist: {directory}",
                    file=sys.stderr,
                )
                return 1

        try:
            with registered_dll_directories((dll_dir, *approved_runtime_dirs)):
                try:
                    import av
                except ImportError as exc:
                    print(
                        f"AUDIT FAILED: unable to import av after registering DLL directory: {exc}",
                        file=sys.stderr,
                    )
                    return 1

                return run_audit(av, dll_dir, approved_runtime_dirs)
        except RuntimeError as exc:
            print(f"AUDIT FAILED: {exc}", file=sys.stderr)
            return 1
    except Exception as exc:
        print(f"AUDIT FAILED: {exc}", file=sys.stderr)
        return 1


def run_audit(av: object, dll_dir: Path, approved_runtime_dirs: Iterable[Path]) -> int:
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

    av_libs = dll_dir
    dlls = sorted(av_libs.glob("*.dll"))
    if not dlls:
        failures.append(f"No DLLs found to audit in {av_libs}.")
    print(f"Checking {len(dlls)} DLL(s) in {av_libs}")
    try:
        pefile = load_pefile()
    except RuntimeError as exc:
        failures.append(str(exc))
        pefile = None

    approved_runtime_dirs = [path.resolve() for path in approved_runtime_dirs]
    for directory in approved_runtime_dirs:
        if not directory.is_dir():
            failures.append(f"Approved runtime directory does not exist: {directory}")

    for dll in dlls:
        low = dll.name.casefold()
        for marker in FORBIDDEN_DLL_MARKERS:
            if marker in low:
                failures.append(f"Forbidden DLL bundled: {dll.name}")

    if pefile is not None:
        for dll in dlls:
            try:
                dependency_failures, _, provenance = audit_dependency_graph(
                    [dll],
                    av_libs,
                    pefile,
                    approved_runtime_dirs,
                )
                failures.extend(dependency_failures)
                for record in provenance:
                    print(f"Provenance: {record}")
            except Exception as exc:
                failures.append(f"Unable to audit PE dependency graph for {dll}: {exc}")

        av_package = Path(av.__file__).resolve().parent
        pyds = sorted(av_package.rglob("*.pyd"))
        if not pyds:
            failures.append(f"No PyAV extension modules found under {av_package}.")
        dependency_failures, inspected, provenance = audit_dependency_graph(
            pyds,
            av_libs,
            pefile,
            approved_runtime_dirs,
        )
        failures.extend(dependency_failures)
        for record in provenance:
            print(f"Provenance: {record}")
        print(f"Inspected {len(inspected)} PE file(s) in the dependency graph.")

    if failures:
        print("\nAUDIT FAILED:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print("\nAUDIT PASSED: no forbidden GPL/nonfree flags, codecs, or DLLs detected.")
    return 0
