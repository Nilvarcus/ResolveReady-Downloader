"""Pure visual tokens and shared widget helpers for the Teleprompter theme.

Importing this module has no Tk, widget, or filesystem side effects.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FontSpec:
    """Immutable logical font role."""

    family: str
    size: int
    weight: str


class Theme:
    # Surfaces and rules
    BG_WINDOW = "#000000"
    BG_SURFACE = "#000000"
    BG_PANEL_RAISED = "#0A0A0A"
    BG_ENTRY = "#000000"
    BG_HOVER = "#141414"
    DIVIDER = "#262626"
    BORDER_STRONG = "#999999"

    # Text
    TEXT_BRIGHT = "#FFFFFF"
    TEXT_SECONDARY = "#B8B8B8"
    TEXT_DIM = "#949494"
    TEXT_DISABLED = "#5C5C5C"

    # Accent, focus and selection
    ACCENT = "#FF2D2D"
    ACCENT_HOVER = "#FF5A5A"
    ACCENT_TINT = "#260707"
    ON_ACCENT = "#000000"
    FOCUS = "#FF2D2D"

    # Semantic indicators
    GREEN = "#6EE787"
    AMBER = "#FFB000"
    RED = "#FF2D2D"

    # Geometry
    RADIUS_PANEL = 0
    RADIUS_CONTROL = 0

    # Typography family keys
    FAMILY_INTER = "inter"
    FAMILY_MONO = "mono"


# Typography roles: logical family key, Tk point size, weight.
FONT_TITLE = FontSpec("inter", 22, "bold")
FONT_EYEBROW = FontSpec("mono", 10, "bold")
FONT_SECTION = FontSpec("mono", 11, "bold")
FONT_DIALOG_TITLE = FontSpec("inter", 16, "bold")
FONT_FIELD = FontSpec("mono", 10, "normal")
FONT_BODY = FontSpec("inter", 12, "normal")
FONT_BUTTON = FontSpec("mono", 11, "bold")
FONT_BUTTON_SMALL = FontSpec("mono", 10, "bold")
FONT_INPUT = FontSpec("mono", 12, "normal")
FONT_ROW = FontSpec("mono", 11, "normal")
FONT_STATUS = FontSpec("mono", 11, "normal")
FONT_LOG = FontSpec("mono", 11, "normal")


def make_font(spec, families):
    """Construct a CTkFont for a FontSpec using resolved family names."""
    import customtkinter as ctk

    return ctk.CTkFont(
        family=families[spec.family],
        size=spec.size,
        weight=spec.weight,
    )


_FOCUS_CHILD_ATTRS = ("_entry", "_textbox", "_canvas")


def _resolve_focus_target(widget):
    for attr in _FOCUS_CHILD_ATTRS:
        try:
            child = getattr(widget, attr, None)
        except Exception:
            child = None
        if child is not None:
            return child
    return widget


def _is_enabled(button):
    try:
        state = button.cget("state")
    except Exception:
        state = getattr(button, "_state", "normal")
    return str(state).lower() != "disabled"


def apply_focus(widget, surround=Theme.BG_WINDOW):
    """Add a 2px focus outline that is visible only while focused.

    At rest the ring is disabled (highlightthickness 0) so Tk does not
    paint the highlightbackground surround around unfocused widgets.
    FocusIn enables a 2px red outline; FocusOut restores the resting
    state. Uses the native Tk child when a CTk wrapper exposes one,
    leaves ``takefocus`` untouched, and ignores unsupported internals.
    """
    target = _resolve_focus_target(widget)
    try:
        target.configure(
            highlightthickness=0,
            highlightcolor=Theme.FOCUS,
            highlightbackground=surround,
        )
    except Exception:
        try:
            widget.configure(
                highlightthickness=0,
                highlightcolor=Theme.FOCUS,
                highlightbackground=surround,
            )
        except Exception:
            return widget
        target = widget

    def _on_focus_in(_event=None):
        try:
            target.configure(
                highlightthickness=2,
                highlightcolor=Theme.FOCUS,
                highlightbackground=Theme.FOCUS,
            )
        except Exception:
            pass

    def _on_focus_out(_event=None):
        try:
            target.configure(
                highlightthickness=0,
                highlightbackground=surround,
            )
        except Exception:
            pass

    for sequence, handler in (
        ("<FocusIn>", _on_focus_in),
        ("<FocusOut>", _on_focus_out),
    ):
        try:
            target.bind(sequence, handler, add="+")
        except Exception:
            pass

    return widget


def use_red_hover_label(button, idle=Theme.RED):
    """Swap the button label to ON_ACCENT on hover while enabled.

    Bindings are added without replacing existing command or state bindings.
    """

    def _on_enter(_event=None):
        if not _is_enabled(button):
            return
        try:
            button.configure(text_color=Theme.ON_ACCENT)
        except Exception:
            pass

    def _on_leave(_event=None):
        if not _is_enabled(button):
            return
        try:
            button.configure(text_color=idle)
        except Exception:
            pass

    for sequence, handler in (
        ("<Enter>", _on_enter),
        ("<Leave>", _on_leave),
    ):
        try:
            button.bind(sequence, handler, add="+")
        except Exception:
            pass

    return button
