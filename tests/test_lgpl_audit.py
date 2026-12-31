from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
import unittest
from unittest.mock import Mock, patch

MODULE_PATH = Path(__file__).parents[1] / "packaging" / "lgpl_build" / "audit_pyav_lgpl.py"
SPEC = importlib.util.spec_from_file_location("audit_pyav_lgpl", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
audit_pyav_lgpl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit_pyav_lgpl)


class FakePeFile:
    DIRECTORY_ENTRY = {
        "IMAGE_DIRECTORY_ENTRY_IMPORT": "normal",
        "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT": "delay",
    }

    def __init__(self, graph):
        self.graph = graph

    def PE(self, path, fast_load=False):
        graph = self.graph
        resolved = str(Path(path).resolve())

        class FakePe:
            def parse_data_directories(self, directories):
                self.DIRECTORY_ENTRY_IMPORT = [
                    type("Entry", (), {"dll": name.encode("utf-8")})()
                    for name in graph[resolved].get("normal", [])
                ]
                self.DIRECTORY_ENTRY_DELAY_IMPORT = [
                    type("Entry", (), {"dll": name.encode("utf-8")})()
                    for name in graph[resolved].get("delay", [])
                ]

        return FakePe()


class DllAuditTests(unittest.TestCase):
    def test_workflow_resolves_and_passes_mingw_runtime_directory(self) -> None:
        workflow = (
            Path(__file__).parents[1]
            / ".github"
            / "workflows"
            / "lgpl-pyav-build.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("steps.msys2.outputs.msys2-location", workflow)
        self.assertIn("APPROVED_MINGW64_RUNTIME_DIR=", workflow)
        self.assertIn("--approved-runtime-dir $approvedRuntimeDir", workflow)
        self.assertIn("Test-Path -LiteralPath $approvedRuntimeDir -PathType Container", workflow)
        self.assertIn("CANONICAL_RUNTIME_DIR=\"${APPROVED_MINGW64_RUNTIME_DIR:-}\"", workflow)
        self.assertIn('if [[ "$MINGW64_RUNTIME_DIR" != "$CANONICAL_RUNTIME_DIR" ]];', workflow)
        self.assertNotIn(
            'printf \'APPROVED_MINGW64_RUNTIME_DIR=%s\\n\' "$MINGW64_RUNTIME_DIR" >> "$GITHUB_ENV"',
            workflow,
        )
        self.assertNotIn("C:\\msys64\\mingw64\\bin", workflow)
        self.assertNotIn("--approved-runtime-dir $env:PATH", workflow)

    def test_missing_dependency_is_rejected(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory) / "extension.pyd"
            root.touch()
            pefile = FakePeFile({str(root.resolve()): {"normal": ["missing.dll"]}})
            failures, inspected, _ = audit_pyav_lgpl.audit_dependency_graph(
                [root], Path(directory), pefile
            )

        self.assertEqual(len(inspected), 1)
        self.assertTrue(any("Missing or untrusted" in failure for failure in failures))

    def test_recursive_dependencies_are_traversed(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory) / "extension.pyd"
            child = Path(directory) / "child.dll"
            grandchild = Path(directory) / "grandchild.dll"
            for path in (root, child, grandchild):
                path.touch()
            pefile = FakePeFile({
                str(root.resolve()): {"normal": ["CHILD.DLL"]},
                str(child.resolve()): {"normal": ["grandchild.dll"]},
                str(grandchild.resolve()): {"normal": []},
            })
            failures, inspected, provenance = audit_pyav_lgpl.audit_dependency_graph(
                [root], Path(directory), pefile
            )

        self.assertFalse(failures)
        self.assertEqual(len(inspected), 3)
        self.assertTrue(any("grandchild.dll" in record for record in provenance))

    def test_circular_dependencies_are_inspected_once(self) -> None:
        with TemporaryDirectory() as directory:
            first = Path(directory) / "first.dll"
            second = Path(directory) / "second.dll"
            first.touch()
            second.touch()
            pefile = FakePeFile({
                str(first.resolve()): {"normal": ["second.dll"]},
                str(second.resolve()): {"normal": ["first.dll"]},
            })
            failures, inspected, _ = audit_pyav_lgpl.audit_dependency_graph(
                [first], Path(directory), pefile
            )

        self.assertFalse(failures)
        self.assertEqual(len(inspected), 2)

    def test_case_insensitive_dll_resolution(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory) / "extension.pyd"
            dependency = Path(directory) / "Runtime.DLL"
            root.touch()
            dependency.touch()
            pefile = FakePeFile({
                str(root.resolve()): {"normal": ["runtime.dll"]},
                str(dependency.resolve()): {"normal": []},
            })
            failures, _, _ = audit_pyav_lgpl.audit_dependency_graph(
                [root], Path(directory), pefile
            )

        self.assertFalse(failures)

    def test_multiple_explicit_trusted_directories(self) -> None:
        with TemporaryDirectory() as first, TemporaryDirectory() as second:
            root = Path(first) / "extension.pyd"
            dependency = Path(second) / "approved.dll"
            root.touch()
            dependency.touch()
            pefile = FakePeFile({
                str(root.resolve()): {"normal": ["approved.dll"]},
                str(dependency.resolve()): {"normal": []},
            })
            failures, _, provenance = audit_pyav_lgpl.audit_dependency_graph(
                [root], Path(first), pefile, [Path(second)]
            )
            expected_dependency = str(dependency.resolve())

        self.assertFalse(failures)
        self.assertTrue(any(expected_dependency in record for record in provenance))

    def test_arbitrary_path_dependency_is_rejected(self) -> None:
        with TemporaryDirectory() as dll_dir, TemporaryDirectory() as external:
            root = Path(dll_dir) / "extension.pyd"
            external_dependency = Path(external) / "external.dll"
            root.touch()
            external_dependency.touch()
            pefile = FakePeFile({
                str(root.resolve()): {"normal": ["external.dll"]},
                str(external_dependency.resolve()): {"normal": []},
            })
            with patch.dict(audit_pyav_lgpl.os.environ, {"PATH": external}):
                failures, _, _ = audit_pyav_lgpl.audit_dependency_graph(
                    [root], Path(dll_dir), pefile
                )

        self.assertTrue(any("untrusted" in failure for failure in failures))

    def test_api_set_import_does_not_require_a_dll_file(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory) / "extension.pyd"
            root.touch()
            pefile = FakePeFile({
                str(root.resolve()): {
                    "normal": ["api-ms-win-core-libraryloader-l1-1-0.dll"]
                },
            })
            failures, _, provenance = audit_pyav_lgpl.audit_dependency_graph(
                [root], Path(directory), pefile
            )

        self.assertFalse(failures)
        self.assertTrue(any("Windows API-set contract" in record for record in provenance))

    def test_delay_loaded_import_is_audited(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory) / "extension.pyd"
            root.touch()
            pefile = FakePeFile({
                str(root.resolve()): {"delay": ["missing-delay.dll"]},
            })
            failures, _, _ = audit_pyav_lgpl.audit_dependency_graph(
                [root], Path(directory), pefile
            )

        self.assertTrue(any("missing-delay.dll" in failure for failure in failures))

    def test_pyd_root_is_inspected(self) -> None:
        with TemporaryDirectory() as directory:
            pyd = Path(directory) / "_core.pyd"
            dependency = Path(directory) / "runtime.dll"
            pyd.touch()
            dependency.touch()
            pefile = FakePeFile({
                str(pyd.resolve()): {"normal": ["runtime.dll"]},
                str(dependency.resolve()): {"normal": []},
            })
            failures, inspected, _ = audit_pyav_lgpl.audit_dependency_graph(
                [pyd], Path(directory), pefile
            )

        self.assertFalse(failures)
        self.assertEqual(len(inspected), 2)

    def test_forbidden_dependency_is_rejected(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory) / "extension.pyd"
            forbidden = Path(directory) / "libx264-165.dll"
            root.touch()
            forbidden.touch()
            pefile = FakePeFile({
                str(root.resolve()): {"normal": ["libx264-165.dll"]},
                str(forbidden.resolve()): {"normal": []},
            })
            failures, _, _ = audit_pyav_lgpl.audit_dependency_graph(
                [root], Path(directory), pefile
            )

        self.assertTrue(any("Forbidden normal PE import" in failure for failure in failures))

    def test_registration_failure_is_fail_closed(self) -> None:
        with TemporaryDirectory() as directory:
            with patch.object(
                audit_pyav_lgpl.os,
                "add_dll_directory",
                side_effect=OSError("denied"),
            ):
                with self.assertRaisesRegex(RuntimeError, "Failed to register"):
                    audit_pyav_lgpl.register_dll_directory(Path(directory))

    def test_handle_cleanup_after_success_and_exception(self) -> None:
        handle = Mock()
        with TemporaryDirectory() as directory:
            with patch.object(
                audit_pyav_lgpl,
                "register_dll_directory",
                return_value=handle,
            ):
                with audit_pyav_lgpl.registered_dll_directory(Path(directory)):
                    pass
                handle.close.assert_called_once_with()

        handle.reset_mock()
        with TemporaryDirectory() as directory:
            with patch.object(
                audit_pyav_lgpl,
                "register_dll_directory",
                return_value=handle,
            ):
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    with audit_pyav_lgpl.registered_dll_directory(Path(directory)):
                        raise RuntimeError("boom")
                handle.close.assert_called_once_with()

    def test_multiple_dll_directory_handles_close_after_success_and_exception(self) -> None:
        first_handle = Mock()
        second_handle = Mock()
        with TemporaryDirectory() as first, TemporaryDirectory() as second:
            with patch.object(
                audit_pyav_lgpl,
                "register_dll_directory",
                side_effect=[first_handle, second_handle],
            ):
                with audit_pyav_lgpl.registered_dll_directories(
                    (Path(first), Path(second))
                ):
                    pass

        first_handle.close.assert_called_once_with()
        second_handle.close.assert_called_once_with()

        first_handle.reset_mock()
        second_handle.reset_mock()
        with TemporaryDirectory() as first, TemporaryDirectory() as second:
            with patch.object(
                audit_pyav_lgpl,
                "register_dll_directory",
                side_effect=[first_handle, second_handle],
            ):
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    with audit_pyav_lgpl.registered_dll_directories(
                        (Path(first), Path(second))
                    ):
                        raise RuntimeError("boom")

        first_handle.close.assert_called_once_with()
        second_handle.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
