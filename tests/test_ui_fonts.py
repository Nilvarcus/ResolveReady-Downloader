import importlib
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import ui_fonts


class FakeGdi32:
    def __init__(self, add_results=None, remove_error=None):
        self.add_results = list(add_results) if add_results is not None else None
        self.remove_error = remove_error
        self.added = []
        self.removed = []
        self.add_calls = []
        self.remove_calls = []

    def AddFontResourceExW(self, path, flags, reserved):
        self.add_calls.append((path, flags, reserved))
        if self.add_results is not None and self.add_results:
            result = self.add_results.pop(0)
        else:
            result = 1
        if result:
            self.added.append(path)
        return result

    def RemoveFontResourceExW(self, path, flags, reserved):
        self.remove_calls.append((path, flags, reserved))
        if self.remove_error is not None:
            raise self.remove_error
        self.removed.append(path)
        return 1


class UiFontsTests(unittest.TestCase):
    def setUp(self):
        ui_fonts._cached_families = None
        ui_fonts._registered_paths.clear()

    def tearDown(self):
        ui_fonts._cached_families = None
        ui_fonts._registered_paths.clear()

    def _present(self, present_paths):
        present = set(present_paths)
        return mock.patch.object(
            ui_fonts.os.path,
            "isfile",
            side_effect=lambda path: path in present,
        )

    def _register(self, gdi, fonts_dir="C:/fonts"):
        with mock.patch.object(ui_fonts, "resolve_fonts_dir", return_value=fonts_dir), \
                mock.patch.object(ui_fonts, "_get_gdi32", return_value=gdi), \
                mock.patch.object(ui_fonts.logger, "log") as log_mock:
            result = ui_fonts.register_bundled_fonts()
        return result, log_mock

    def test_mappings_and_constants(self):
        self.assertEqual(ui_fonts.FONT_FILES["inter"], ("Inter-Regular.ttf", "Inter-Bold.ttf"))
        self.assertEqual(ui_fonts.FONT_FILES["mono"], ("DMMono-Regular.ttf", "DMMono-Medium.ttf"))
        self.assertEqual(ui_fonts.FAMILIES, {"inter": "Inter", "mono": "DM Mono"})
        self.assertEqual(ui_fonts.FALLBACKS, {"inter": "Segoe UI", "mono": "Consolas"})
        self.assertEqual(ui_fonts.FR_PRIVATE, 0x10)

    def test_no_registration_on_import(self):
        fake = FakeGdi32()
        with mock.patch.object(
            ui_fonts.ctypes, "windll", SimpleNamespace(gdi32=fake), create=True
        ), mock.patch.object(ui_fonts.logger, "log") as log_mock:
            reloaded = importlib.reload(ui_fonts)
            try:
                self.assertEqual(fake.add_calls, [])
                self.assertEqual(fake.remove_calls, [])
                log_mock.assert_not_called()
                self.assertIsNone(reloaded._cached_families)
                self.assertEqual(reloaded._registered_paths, [])
            finally:
                importlib.reload(ui_fonts)
                ui_fonts._cached_families = None
                ui_fonts._registered_paths.clear()

    def test_resolve_fonts_dir_source_and_frozen(self):
        module_dir = os.path.dirname(os.path.abspath(ui_fonts.__file__))
        with mock.patch.object(ui_fonts.sys, "frozen", False, create=True):
            self.assertEqual(
                ui_fonts.resolve_fonts_dir(),
                os.path.join(module_dir, "assets", "fonts"),
            )
        with mock.patch.object(ui_fonts.sys, "frozen", True, create=True), \
                mock.patch.object(ui_fonts.sys, "_MEIPASS", "Z:/bundle", create=True):
            self.assertEqual(
                ui_fonts.resolve_fonts_dir(),
                os.path.join("Z:/bundle", "assets", "fonts"),
            )

    def test_successful_registration(self):
        fake = FakeGdi32()
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, name)
            for names in ui_fonts.FONT_FILES.values()
            for name in names
        ]
        with self._present(present):
            result, log_mock = self._register(fake, fonts_dir)
        self.assertEqual(result, {"inter": "Inter", "mono": "DM Mono"})
        self.assertEqual(len(fake.add_calls), 4)
        for path, flags, reserved in fake.add_calls:
            self.assertEqual(flags, 0x10)
            self.assertEqual(reserved, 0)
        self.assertEqual(
            {path for path, _, _ in fake.add_calls},
            set(present),
        )
        log_mock.assert_not_called()
        self.assertEqual(len(ui_fonts._registered_paths), 4)

    def test_missing_file_falls_back_and_logs(self):
        fake = FakeGdi32()
        fonts_dir = "C:/fonts"
        inter_paths = [
            os.path.join(fonts_dir, name) for name in ui_fonts.FONT_FILES["inter"]
        ]
        with self._present(inter_paths):
            result, log_mock = self._register(fake, fonts_dir)
        self.assertEqual(result, {"inter": "Inter", "mono": "Consolas"})
        self.assertEqual(len(fake.add_calls), 2)
        self.assertTrue(
            all("DMMono" not in path for path, _, _ in fake.add_calls)
        )
        log_mock.assert_called()

    def test_one_of_pair_missing_does_not_register_other(self):
        fake = FakeGdi32()
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, "Inter-Regular.ttf"),
            os.path.join(fonts_dir, "Inter-Bold.ttf"),
        ]
        with self._present(present):
            result, log_mock = self._register(fake, fonts_dir)
        self.assertEqual(result, {"inter": "Inter", "mono": "Consolas"})
        self.assertEqual(len(fake.add_calls), 2)
        log_mock.assert_called()

    def test_failed_call_falls_back_and_rolls_back_partial_family(self):
        fake = FakeGdi32(add_results=[1, 0, 1, 1])
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, name)
            for names in ui_fonts.FONT_FILES.values()
            for name in names
        ]
        with self._present(present):
            result, log_mock = self._register(fake, fonts_dir)
        self.assertEqual(result, {"inter": "Segoe UI", "mono": "DM Mono"})
        self.assertEqual(len(fake.add_calls), 4)
        self.assertEqual(len(fake.removed), 1)
        self.assertEqual(fake.removed[0], os.path.join(fonts_dir, "Inter-Regular.ttf"))
        self.assertEqual(fake.removed[0] in ui_fonts._registered_paths, False)
        log_mock.assert_called()

    def test_exception_from_add_falls_back_without_raising(self):
        class RaisingGdi32(FakeGdi32):
            def AddFontResourceExW(self, path, flags, reserved):
                raise OSError("boom")

        fake = RaisingGdi32()
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, name)
            for names in ui_fonts.FONT_FILES.values()
            for name in names
        ]
        with self._present(present):
            result, log_mock = self._register(fake, fonts_dir)
        self.assertEqual(result, {"inter": "Segoe UI", "mono": "Consolas"})
        log_mock.assert_called()

    def test_missing_gdi_falls_back_without_raising(self):
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, name)
            for names in ui_fonts.FONT_FILES.values()
            for name in names
        ]
        with mock.patch.object(ui_fonts, "resolve_fonts_dir", return_value=fonts_dir), \
                mock.patch.object(ui_fonts, "_get_gdi32", side_effect=AttributeError("no windll")), \
                mock.patch.object(ui_fonts.logger, "log") as log_mock, \
                self._present(present):
            result = ui_fonts.register_bundled_fonts()
        self.assertEqual(result, {"inter": "Segoe UI", "mono": "Consolas"})
        log_mock.assert_called()
        self.assertEqual(ui_fonts._registered_paths, [])

    def test_result_is_cached(self):
        fake = FakeGdi32()
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, name)
            for names in ui_fonts.FONT_FILES.values()
            for name in names
        ]
        with self._present(present):
            first, _ = self._register(fake, fonts_dir)
            with mock.patch.object(ui_fonts, "resolve_fonts_dir") as resolve_mock, \
                    mock.patch.object(ui_fonts, "_get_gdi32") as gdi_mock, \
                    mock.patch.object(ui_fonts.logger, "log"):
                second = ui_fonts.register_bundled_fonts()
        self.assertEqual(first, second)
        self.assertEqual(len(fake.add_calls), 4)
        resolve_mock.assert_not_called()
        gdi_mock.assert_not_called()
        self.assertIsNot(first, second)

    def test_fallback_result_is_cached(self):
        fake = FakeGdi32()
        with self._present([]):
            first, log_mock = self._register(fake)
            with mock.patch.object(ui_fonts, "resolve_fonts_dir") as resolve_mock, \
                    mock.patch.object(ui_fonts, "_get_gdi32") as gdi_mock, \
                    mock.patch.object(ui_fonts.logger, "log") as second_log:
                second = ui_fonts.register_bundled_fonts()
        self.assertEqual(first, {"inter": "Segoe UI", "mono": "Consolas"})
        self.assertEqual(second, first)
        log_mock.assert_called()
        second_log.assert_not_called()
        resolve_mock.assert_not_called()
        gdi_mock.assert_not_called()

    def test_release_removes_registered_fonts_and_allows_reregistration(self):
        fake = FakeGdi32()
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, name)
            for names in ui_fonts.FONT_FILES.values()
            for name in names
        ]
        with self._present(present):
            result, _ = self._register(fake, fonts_dir)
            self.assertEqual(result, {"inter": "Inter", "mono": "DM Mono"})
            with mock.patch.object(ui_fonts, "_get_gdi32", return_value=fake):
                ui_fonts.release_bundled_fonts()
        self.assertEqual(len(fake.remove_calls), 4)
        for path, flags, reserved in fake.remove_calls:
            self.assertEqual(flags, 0x10)
            self.assertEqual(reserved, 0)
            self.assertIn(path, present)
        self.assertIsNone(ui_fonts._cached_families)
        self.assertEqual(ui_fonts._registered_paths, [])
        with self._present(present):
            result_again, _ = self._register(fake, fonts_dir)
        self.assertEqual(result_again, {"inter": "Inter", "mono": "DM Mono"})
        self.assertEqual(len(fake.add_calls), 8)

    def test_release_before_registration_is_noop(self):
        fake = FakeGdi32()
        with mock.patch.object(ui_fonts, "_get_gdi32", return_value=fake):
            ui_fonts.release_bundled_fonts()
        self.assertEqual(fake.remove_calls, [])
        self.assertIsNone(ui_fonts._cached_families)

    def test_release_swallows_remove_failure_and_clears_bookkeeping(self):
        fake = FakeGdi32()
        fonts_dir = "C:/fonts"
        present = [
            os.path.join(fonts_dir, name)
            for names in ui_fonts.FONT_FILES.values()
            for name in names
        ]
        with self._present(present):
            self._register(fake, fonts_dir)
            bad_fake = FakeGdi32(remove_error=OSError("remove failed"))
            with mock.patch.object(ui_fonts, "_get_gdi32", return_value=bad_fake), \
                    mock.patch.object(ui_fonts.logger, "log") as log_mock:
                ui_fonts.release_bundled_fonts()
        self.assertEqual(len(bad_fake.remove_calls), 4)
        log_mock.assert_called()
        self.assertIsNone(ui_fonts._cached_families)
        self.assertEqual(ui_fonts._registered_paths, [])


if __name__ == "__main__":
    unittest.main()
