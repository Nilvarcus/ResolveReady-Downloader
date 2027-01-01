import os
import subprocess
import sys
import types
import unittest

import ui_theme
from ui_theme import (
    FONT_BODY,
    FONT_BUTTON,
    FONT_BUTTON_SMALL,
    FONT_DIALOG_TITLE,
    FONT_EYEBROW,
    FONT_FIELD,
    FONT_INPUT,
    FONT_LOG,
    FONT_ROW,
    FONT_SECTION,
    FONT_STATUS,
    FONT_TITLE,
    FontSpec,
    Theme,
    apply_focus,
    make_font,
    use_red_hover_label,
)


class FakeWidget:
    def __init__(self, **attrs):
        self.attrs = dict(attrs)
        self.bindings = []
        self.children = {}
        for key in ("_entry", "_textbox", "_canvas"):
            if key in attrs:
                setattr(self, key, attrs[key])

    def configure(self, **kwargs):
        if self.attrs.get("_raise_configure"):
            raise RuntimeError("unsupported")
        self.attrs.update(kwargs)

    def cget(self, key):
        if key not in self.attrs:
            raise KeyError(key)
        return self.attrs[key]

    def bind(self, sequence, handler, add=None):
        self.bindings.append((sequence, handler, add))


class BrokenChildWidget(FakeWidget):
    def __init__(self, **attrs):
        super().__init__(**attrs)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise RuntimeError("broken internals")
        raise AttributeError(name)


class ThemeTokenTests(unittest.TestCase):
    def test_color_tokens(self):
        expected = {
            "BG_WINDOW": "#000000",
            "BG_SURFACE": "#000000",
            "BG_PANEL_RAISED": "#0A0A0A",
            "BG_ENTRY": "#000000",
            "BG_HOVER": "#141414",
            "DIVIDER": "#262626",
            "BORDER_STRONG": "#999999",
            "TEXT_BRIGHT": "#FFFFFF",
            "TEXT_SECONDARY": "#B8B8B8",
            "TEXT_DIM": "#949494",
            "TEXT_DISABLED": "#5C5C5C",
            "ACCENT": "#FF2D2D",
            "ACCENT_HOVER": "#FF5A5A",
            "ACCENT_TINT": "#260707",
            "ON_ACCENT": "#000000",
            "FOCUS": "#FF2D2D",
            "GREEN": "#6EE787",
            "AMBER": "#FFB000",
            "RED": "#FF2D2D",
        }
        for name, value in expected.items():
            with self.subTest(token=name):
                self.assertEqual(getattr(Theme, name), value)

    def test_radii_are_zero(self):
        self.assertEqual(Theme.RADIUS_PANEL, 0)
        self.assertEqual(Theme.RADIUS_CONTROL, 0)

    def test_import_has_no_tk_side_effects(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        code = (
            "import sys, ui_theme; "
            "assert 'tkinter' not in sys.modules; "
            "assert 'customtkinter' not in sys.modules; "
            "assert ui_theme.Theme.BG_WINDOW == '#000000'"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=project_root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class ContrastTests(unittest.TestCase):
    @staticmethod
    def _channel(value):
        c = value / 255.0
        if c <= 0.03928:
            return c / 12.92
        return ((c + 0.055) / 1.055) ** 2.4

    @classmethod
    def _relative_luminance(cls, hex_color):
        value = hex_color.lstrip("#")
        r = int(value[0:2], 16)
        g = int(value[2:4], 16)
        b = int(value[4:6], 16)
        return (
            0.2126 * cls._channel(r)
            + 0.7152 * cls._channel(g)
            + 0.0722 * cls._channel(b)
        )

    @classmethod
    def _contrast_ratio(cls, first, second):
        l1 = cls._relative_luminance(first)
        l2 = cls._relative_luminance(second)
        lighter, darker = max(l1, l2), min(l1, l2)
        return (lighter + 0.05) / (darker + 0.05)

    def test_normal_text_contrast_pairs(self):
        pairs = []
        for foreground in (
            Theme.TEXT_BRIGHT,
            Theme.TEXT_SECONDARY,
            Theme.TEXT_DIM,
            Theme.RED,
        ):
            for background in (Theme.BG_WINDOW, Theme.BG_SURFACE):
                pairs.append((foreground, background))
        for background in (
            Theme.ACCENT,
            Theme.ACCENT_HOVER,
            Theme.TEXT_BRIGHT,
        ):
            pairs.append((Theme.ON_ACCENT, background))

        for foreground, background in pairs:
            with self.subTest(foreground=foreground, background=background):
                ratio = self._contrast_ratio(foreground, background)
                self.assertGreaterEqual(
                    ratio,
                    4.5,
                    f"{foreground} on {background} has contrast {ratio:.2f}:1",
                )


class FontSpecTests(unittest.TestCase):
    def test_specs_are_immutable(self):
        spec = FONT_TITLE
        with self.assertRaises(Exception):
            spec.size = 99

    def test_role_values(self):
        expected = {
            "FONT_TITLE": ("inter", 22, "bold"),
            "FONT_EYEBROW": ("mono", 10, "bold"),
            "FONT_SECTION": ("mono", 11, "bold"),
            "FONT_DIALOG_TITLE": ("inter", 16, "bold"),
            "FONT_FIELD": ("mono", 10, "normal"),
            "FONT_BODY": ("inter", 12, "normal"),
            "FONT_BUTTON": ("mono", 11, "bold"),
            "FONT_BUTTON_SMALL": ("mono", 10, "bold"),
            "FONT_INPUT": ("mono", 12, "normal"),
            "FONT_ROW": ("mono", 11, "normal"),
            "FONT_STATUS": ("mono", 11, "normal"),
            "FONT_LOG": ("mono", 11, "normal"),
        }
        specs = {
            "FONT_TITLE": FONT_TITLE,
            "FONT_EYEBROW": FONT_EYEBROW,
            "FONT_SECTION": FONT_SECTION,
            "FONT_DIALOG_TITLE": FONT_DIALOG_TITLE,
            "FONT_FIELD": FONT_FIELD,
            "FONT_BODY": FONT_BODY,
            "FONT_BUTTON": FONT_BUTTON,
            "FONT_BUTTON_SMALL": FONT_BUTTON_SMALL,
            "FONT_INPUT": FONT_INPUT,
            "FONT_ROW": FONT_ROW,
            "FONT_STATUS": FONT_STATUS,
            "FONT_LOG": FONT_LOG,
        }
        for name, values in expected.items():
            with self.subTest(role=name):
                spec = specs[name]
                self.assertIsInstance(spec, FontSpec)
                self.assertEqual((spec.family, spec.size, spec.weight), values)

    def test_make_font_uses_families_and_lazy_ctk(self):
        created = {}

        class FakeCTkFont:
            def __init__(self, **kwargs):
                created.update(kwargs)

        fake_module = types.ModuleType("customtkinter")
        fake_module.CTkFont = FakeCTkFont
        old = sys.modules.get("customtkinter")
        sys.modules["customtkinter"] = fake_module
        try:
            result = make_font(FONT_TITLE, {"inter": "Inter", "mono": "DM Mono"})
        finally:
            if old is None:
                sys.modules.pop("customtkinter", None)
            else:
                sys.modules["customtkinter"] = old
        self.assertIsInstance(result, FakeCTkFont)
        self.assertEqual(
            created,
            {"family": "Inter", "size": 22, "weight": "bold"},
        )


class FocusHelperTests(unittest.TestCase):
    def test_applies_to_inner_entry_and_adds_bindings(self):
        entry = FakeWidget()
        wrapper = FakeWidget(_entry=entry, takefocus=1, border_width=3)
        apply_focus(wrapper)

        self.assertEqual(entry.attrs["highlightthickness"], 0)
        self.assertEqual(entry.attrs["highlightcolor"], Theme.FOCUS)
        self.assertEqual(entry.attrs["highlightbackground"], Theme.BG_WINDOW)
        self.assertEqual(
            [binding[0] for binding in entry.bindings],
            ["<FocusIn>", "<FocusOut>"],
        )
        self.assertTrue(all(binding[2] == "+" for binding in entry.bindings))
        self.assertEqual(wrapper.attrs.get("takefocus"), 1)
        self.assertEqual(wrapper.attrs.get("border_width"), 3)

    def test_focus_callbacks_toggle_outline_and_background(self):
        entry = FakeWidget(highlightthickness=0)
        wrapper = FakeWidget(_entry=entry)
        apply_focus(wrapper, surround="#111111")
        self.assertEqual(entry.attrs["highlightthickness"], 0)
        handlers = dict((seq, fn) for seq, fn, _ in entry.bindings)
        handlers["<FocusIn>"]()
        self.assertEqual(entry.attrs["highlightthickness"], 2)
        self.assertEqual(entry.attrs["highlightcolor"], Theme.FOCUS)
        self.assertEqual(entry.attrs["highlightbackground"], Theme.FOCUS)
        handlers["<FocusOut>"]()
        self.assertEqual(entry.attrs["highlightthickness"], 0)
        self.assertEqual(entry.attrs["highlightbackground"], "#111111")
        self.assertEqual(entry.attrs["highlightcolor"], Theme.FOCUS)

    def test_bindings_are_additive_to_existing_bindings(self):
        entry = FakeWidget()
        wrapper = FakeWidget(_entry=entry)
        apply_focus(wrapper)
        entry.bind("<FocusIn>", lambda _e=None: None, add="+")
        entry.bind("<Return>", lambda _e=None: None, add="+")
        focus_in = [b for b in entry.bindings if b[0] == "<FocusIn>"]
        self.assertEqual(len(focus_in), 2)
        self.assertTrue(all(b[2] == "+" for b in entry.bindings))

    def test_textbox_and_canvas_children(self):
        for attr in ("_textbox", "_canvas"):
            with self.subTest(attr=attr):
                child = FakeWidget()
                wrapper = FakeWidget(**{attr: child})
                apply_focus(wrapper)
                self.assertEqual(child.attrs["highlightthickness"], 0)
                self.assertEqual(
                    [binding[0] for binding in child.bindings],
                    ["<FocusIn>", "<FocusOut>"],
                )
                handlers = dict((seq, fn) for seq, fn, _ in child.bindings)
                handlers["<FocusIn>"]()
                self.assertEqual(child.attrs["highlightthickness"], 2)
                handlers["<FocusOut>"]()
                self.assertEqual(child.attrs["highlightthickness"], 0)

    def test_broken_internals_do_not_raise(self):
        widget = BrokenChildWidget()
        result = apply_focus(widget)
        self.assertIs(result, widget)

    def test_configure_failure_does_not_raise(self):
        widget = FakeWidget(_raise_configure=True)
        result = apply_focus(widget)
        self.assertIs(result, widget)


class HoverLabelTests(unittest.TestCase):
    def test_hover_swaps_text_color_when_enabled(self):
        button = FakeWidget(state="normal", text_color=Theme.RED)
        use_red_hover_label(button)
        handlers = dict((seq, fn) for seq, fn, _ in button.bindings)
        self.assertEqual(set(handlers), {"<Enter>", "<Leave>"})

        handlers["<Enter>"]()
        self.assertEqual(button.attrs["text_color"], Theme.ON_ACCENT)
        handlers["<Leave>"]()
        self.assertEqual(button.attrs["text_color"], Theme.RED)

    def test_custom_idle_color_is_restored(self):
        button = FakeWidget(state="normal")
        use_red_hover_label(button, idle="#ABCDEF")
        handlers = dict((seq, fn) for seq, fn, _ in button.bindings)
        handlers["<Enter>"]()
        handlers["<Leave>"]()
        self.assertEqual(button.attrs["text_color"], "#ABCDEF")

    def test_disabled_button_is_not_recolored(self):
        button = FakeWidget(state="disabled", text_color=Theme.TEXT_DISABLED)
        use_red_hover_label(button)
        handlers = dict((seq, fn) for seq, fn, _ in button.bindings)
        handlers["<Enter>"]()
        self.assertEqual(button.attrs["text_color"], Theme.TEXT_DISABLED)
        handlers["<Leave>"]()
        self.assertEqual(button.attrs["text_color"], Theme.TEXT_DISABLED)

    def test_bindings_are_additive(self):
        button = FakeWidget(state="normal")
        use_red_hover_label(button)
        self.assertTrue(button.bindings)
        self.assertTrue(all(binding[2] == "+" for binding in button.bindings))


if __name__ == "__main__":
    unittest.main()
