import customtkinter as ctk
import tkinter.filedialog as fd
import threading
import queue
import os
import sys
import json
import re
import time
import ctypes

import updater
import logger
import queue_store
import editorial
import ui_fonts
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
    Theme,
    apply_focus,
    make_font,
    use_red_hover_label,
)

# ==============================================================================
# THEME & APPEARANCE
# ==============================================================================
# We use the built-in dark-blue theme as a base and override colours on each
# widget explicitly. This avoids the fragility of a custom theme JSON file
# (which must list every property CustomTkinter expects or it raises KeyError).
ctk.set_default_color_theme("dark-blue")
ctk.set_appearance_mode("Dark")

# ==============================================================================
# FONTS
# ==============================================================================
_font_families = None


def _load_font_families():
    """Resolve bundled font families once before any widget is constructed."""
    global _font_families
    if _font_families is None:
        _font_families = ui_fonts.register_bundled_fonts()
    return _font_families


def _release_font_families():
    """Best-effort release of process-private bundled fonts on shutdown."""
    global _font_families
    _font_families = None
    try:
        ui_fonts.release_bundled_fonts()
    except Exception:
        pass


def _font(role):
    """Shared font factory backed by the startup-resolved family mapping."""
    families = _font_families
    if families is None:
        families = _load_font_families()
    return make_font(role, families)


APP_VERSION = "1.0.5"

# ==============================================================================
# SETTINGS PERSISTENCE
# ==============================================================================
if getattr(sys, 'frozen', False):
    STATE_DIR = os.path.dirname(sys.executable)
else:
    STATE_DIR = os.path.dirname(os.path.abspath(__file__))

SETTINGS_FILE = os.path.join(STATE_DIR, "settings.json")


def _valid_stall_timeout(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    return int(number) if number.is_integer() else number


def load_settings():
    """Load persisted settings from settings.json."""
    defaults = {
        "output_dir": STATE_DIR,
        "resolution": "1080p",
        "stall_timeout_seconds": 120,
        "editorial_settings": editorial.default_editorial_settings(),
    }
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                defaults["output_dir"] = data.get("output_dir", defaults["output_dir"])
                defaults["resolution"] = data.get("resolution", defaults["resolution"])
                stall = _valid_stall_timeout(data.get("stall_timeout_seconds"))
                if stall is not None:
                    defaults["stall_timeout_seconds"] = stall
                defaults["editorial_settings"] = editorial.sanitize_editorial_settings(
                    data.get("editorial_settings")
                )
    except Exception:
        pass
    return defaults


def save_settings(output_dir, resolution, stall_timeout_seconds=None,
                  editorial_settings=None):
    """Persist settings to settings.json so they survive app restarts."""
    existing = {}
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                existing = json.load(f)
    except Exception:
        existing = {}

    if stall_timeout_seconds is None:
        stall = _valid_stall_timeout(existing.get("stall_timeout_seconds"))
        stall_timeout_seconds = stall if stall is not None else 120
    if editorial_settings is None:
        editorial_settings = editorial.sanitize_editorial_settings(
            existing.get("editorial_settings")
        )
    else:
        editorial_settings = editorial.sanitize_editorial_settings(editorial_settings)
    try:
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump({
                "output_dir": output_dir,
                "resolution": resolution,
                "stall_timeout_seconds": stall_timeout_seconds,
                "editorial_settings": editorial_settings,
            }, f, indent=4)
    except Exception as e:
        logger.log(f"Failed to save settings: {e}")


# ==============================================================================
# CUSTOM WIDGETS
# ==============================================================================

class StatusMarker(ctk.CTkFrame):
    """A small square status marker that changes color with state."""

    def __init__(self, master, color=Theme.TEXT_DIM, size=10, **kwargs):
        self._size = size
        self._color = color
        kwargs.setdefault("corner_radius", Theme.RADIUS_PANEL)
        kwargs.setdefault("border_width", 0)
        super().__init__(
            master, width=size, height=size, fg_color=color, **kwargs
        )
        try:
            self.pack_propagate(False)
            self.grid_propagate(False)
        except Exception:
            pass
        self._update_appearance()

    def _update_appearance(self):
        """Render the square marker with the current color."""
        self.configure(fg_color=self._color)

    def set_color(self, color):
        self._color = color
        self._update_appearance()


class CardFrame(ctk.CTkFrame):
    """A square panel container with a 1px divider border."""

    def __init__(self, master, title=None, **kwargs):
        super().__init__(
            master,
            fg_color=Theme.BG_SURFACE,
            corner_radius=Theme.RADIUS_PANEL,
            border_width=1,
            border_color=Theme.DIVIDER,
            **kwargs
        )
        if title:
            self._top_rule = ctk.CTkFrame(
                self, fg_color=Theme.TEXT_BRIGHT, height=2,
                corner_radius=Theme.RADIUS_PANEL
            )
            self._top_rule.pack(fill="x", side="top")
            self._title_label = ctk.CTkLabel(
                self, text=title,
                font=_font(FONT_SECTION),
                text_color=Theme.TEXT_BRIGHT,
                anchor="w"
            )
            self._title_label.pack(anchor="w", padx=18, pady=(14, 8))


def _truncate_middle(text, max_len=48):
    """Truncate long text with an ellipsis in the middle."""
    text = str(text or "")
    if len(text) <= max_len:
        return text
    half = max_len // 2 - 2
    return text[:half] + "..." + text[-half:]


class QueueRow(ctk.CTkFrame):
    """A single queue row: status marker, label, progress bar, and action buttons."""

    def __init__(self, master, url, item_id, on_remove, on_show_error=None,
                 on_retry=None, on_move_up=None, on_move_down=None,
                 title=None, on_show_warnings=None, warnings=None, **kwargs):
        super().__init__(
            master,
            fg_color=Theme.BG_PANEL_RAISED,
            corner_radius=Theme.RADIUS_PANEL,
            border_width=0,
            **kwargs
        )

        self.item_id = item_id
        self._url = url
        self._title = title or None
        self._status_text = "pending"
        self._status_color = Theme.TEXT_DIM
        self._stage_text = None
        self._on_show_error = on_show_error
        self._on_show_warnings = on_show_warnings
        self._warnings = list(warnings or [])

        # Leading accent strip for the row currently processing
        self.leading_strip = ctk.CTkFrame(
            self, fg_color=Theme.ACCENT, width=2, height=1,
            corner_radius=Theme.RADIUS_PANEL
        )

        # Status marker
        self.marker = StatusMarker(self, color=Theme.TEXT_DIM, size=6)
        self.marker.pack(side="left", padx=(10, 8), pady=8)

        # Main label
        self.label = ctk.CTkLabel(
            self, text="",
            font=_font(FONT_ROW),
            text_color=Theme.TEXT_SECONDARY,
            anchor="w"
        )
        self.label.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=(8, 2))

        # Thin per-row progress bar
        self.progress_bar = ctk.CTkProgressBar(
            self, height=4, corner_radius=Theme.RADIUS_CONTROL,
            fg_color=Theme.BG_ENTRY, border_width=1, border_color=Theme.DIVIDER,
            progress_color=Theme.ACCENT
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(side="bottom", fill="x", padx=(10, 10), pady=(0, 6))

        def _btn(text, command, color):
            button = ctk.CTkButton(
                self, text=text, width=28, height=24,
                fg_color="transparent", hover_color=Theme.BG_HOVER,
                text_color=color, text_color_disabled=Theme.TEXT_DISABLED,
                font=_font(FONT_BUTTON_SMALL),
                corner_radius=Theme.RADIUS_CONTROL,
                command=command
            )
            apply_focus(button)
            return button

        self.remove_btn = _btn(
            "\u2715", lambda: on_remove(item_id), Theme.TEXT_DIM
        )
        self.error_btn = _btn(
            "\u26A0",
            lambda: on_show_error(item_id) if on_show_error else None,
            Theme.RED
        )
        self.warn_btn = _btn(
            "\u26A0",
            lambda: on_show_warnings(item_id) if on_show_warnings else None,
            Theme.AMBER
        )
        self.retry_btn = _btn(
            "\u21BB",
            lambda: on_retry(item_id) if on_retry else None,
            Theme.RED
        )
        self.up_btn = _btn(
            "\u25B2",
            lambda: on_move_up(item_id) if on_move_up else None,
            Theme.TEXT_SECONDARY
        )
        self.down_btn = _btn(
            "\u25BC",
            lambda: on_move_down(item_id) if on_move_down else None,
            Theme.TEXT_SECONDARY
        )

        self._refresh_label()
        self._sync_buttons()

    @property
    def display_name(self):
        return _truncate_middle(self._title or self._url)

    def _refresh_label(self):
        prefix = self._stage_text
        if not prefix:
            prefix = self._status_text.capitalize() if self._status_text else ""
        label_color = (
            Theme.TEXT_BRIGHT
            if self._status_text in ("processing", "error")
            else Theme.TEXT_SECONDARY
        )
        self.label.configure(
            text=f"{prefix}  \u00B7  {self.display_name}",
            text_color=label_color
        )

    def _set_processing_style(self, processing):
        if processing:
            self.configure(fg_color=Theme.ACCENT_TINT)
            if not self.leading_strip.winfo_manager():
                self.leading_strip.pack(
                    side="left", fill="y", before=self.marker
                )
        else:
            self.configure(fg_color=Theme.BG_PANEL_RAISED)
            self.leading_strip.pack_forget()

    def _sync_buttons(self):
        for button in (self.remove_btn, self.error_btn, self.warn_btn,
                       self.retry_btn, self.up_btn, self.down_btn):
            button.pack_forget()
        status = self._status_text
        # Pack right-to-left (first packed sits furthest right).
        self.remove_btn.pack(side="right", padx=(0, 8), pady=8)
        if status == "error":
            self.error_btn.pack(side="right", padx=(0, 4), pady=8)
        if status == "done" and self._warnings:
            self.warn_btn.pack(side="right", padx=(0, 4), pady=8)
        if status in ("error", "cancelled", "skipped"):
            self.retry_btn.pack(side="right", padx=(0, 4), pady=8)
        if status == "pending":
            self.down_btn.pack(side="right", padx=(0, 2), pady=8)
            self.up_btn.pack(side="right", padx=(0, 2), pady=8)

    def set_warnings(self, warnings):
        """Store warnings and refresh the amber warning-button visibility."""
        self._warnings = list(warnings or [])
        self._sync_buttons()

    def set_title(self, title):
        if title:
            self._title = str(title)
            self._refresh_label()

    def set_status(self, status_text, color):
        """Update the row's status while preserving its display name."""
        self._status_text = status_text
        self._status_color = color
        self._stage_text = None
        self.marker.set_color(color)
        if status_text == "done":
            self.progress_bar.configure(progress_color=Theme.GREEN)
            self.progress_bar.set(1.0)
        else:
            self.progress_bar.configure(progress_color=Theme.ACCENT)
            self.progress_bar.set(0.0)
        self._set_processing_style(status_text == "processing")
        self._refresh_label()
        self._sync_buttons()

    def set_stage(self, stage):
        """Show a stage label while processing (e.g. 'Downloading')."""
        if stage == "download":
            self._stage_text = "Downloading"
            self._status_color = Theme.AMBER
        elif stage == "encode":
            self._stage_text = "Encoding"
            self._status_color = Theme.AMBER
        else:
            self._stage_text = None
        self.marker.set_color(self._status_color)
        self._set_processing_style(self._status_text == "processing")
        self._refresh_label()

    def set_progress(self, value, stage=None, percent=None):
        try:
            value = max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            value = 0.0
        self.progress_bar.configure(progress_color=Theme.ACCENT)
        self.progress_bar.set(value)
        if stage == "download":
            label = "Downloading"
        elif stage == "encode":
            label = "Encoding"
        else:
            label = "Processing"
        if percent is not None:
            label = f"{label} {percent}%"
        self._stage_text = label
        self._status_color = Theme.AMBER
        self.marker.set_color(Theme.AMBER)
        self._set_processing_style(self._status_text == "processing")
        self._refresh_label()

    def set_move_enabled(self, can_up, can_down):
        self.up_btn.configure(state="normal" if can_up else "disabled")
        self.down_btn.configure(state="normal" if can_down else "disabled")

# ==============================================================================
# MAIN APPLICATION
# ==============================================================================

class YoutubeDownloaderApp(ctk.CTk):
    def __init__(self):
        _load_font_families()
        super().__init__()

        # ── Window setup ─────────────────────────────────────────────────────
        self.title(f"Resolve-Ready Downloader v{APP_VERSION}")
        self.geometry("620x810")
        self.resizable(False, False)
        self.configure(fg_color=Theme.BG_WINDOW)

        # Set AppUserModelID for Windows Taskbar Icon
        try:
            myappid = 'nilvarcus.resolveready.downloader.1.3'
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
        except Exception:
            pass

        # Window Icon
        icon_file = "Nilvarcus-Resolve-Downloader-icon.ico"
        if getattr(sys, 'frozen', False):
            icon_path = os.path.join(sys._MEIPASS, icon_file)
        else:
            icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), icon_file)

        try:
            self.iconbitmap(icon_path)
        except Exception as e:
            logger.log(f"Could not load icon: {e}")

        # ── State ────────────────────────────────────────────────────────────
        logger.log(
            f"Starting Resolve-Ready Downloader v{APP_VERSION}; "
            f"frozen={getattr(sys, 'frozen', False)}; "
            f"executable={sys.executable}; "
            f"bundle={getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))}; "
            f"updater_version={APP_VERSION}",
            level="INFO",
        )
        self.download_queue = []
        self._queue_lock = threading.RLock()
        self._ui_events = queue.Queue()
        self.is_processing = False
        self.current_cancel_event = None
        self._current_abort_kind = None
        self._queue_stop_requested = False
        self._queue_counter = 0
        self._undo_clear = None
        self.backend = None
        self.after(50, self._drain_ui_events)

        settings = load_settings()
        self.selected_output_dir = settings["output_dir"]
        self._saved_resolution = settings["resolution"]
        self.stall_timeout_seconds = settings["stall_timeout_seconds"]
        self.editorial_settings = settings["editorial_settings"]

        # ── Build UI ─────────────────────────────────────────────────────────
        self._build_header()
        self._build_input_section()
        self._build_output_section()
        self._build_actions()
        self._build_status_bar()
        self._build_queue_section()
        self._restore_queue()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Start the updater thread
        threading.Thread(
            target=updater.check_and_update_ytdlp,
            kwargs={'status_callback': self.update_status, 'finish_callback': self._on_updater_finished},
            daemon=True
        ).start()

    # ──────────────────────────────────────────────────────────────────────────
    # UI CONSTRUCTION
    # ──────────────────────────────────────────────────────────────────────────

    def _build_header(self):
        """Top header section with a 1px bottom divider."""
        # Header area
        header_frame = ctk.CTkFrame(self, fg_color=Theme.BG_SURFACE, corner_radius=Theme.RADIUS_PANEL)
        header_frame.pack(fill="x", padx=0, pady=0)

        # App title
        self.title_label = ctk.CTkLabel(
            header_frame,
            text="RESOLVE-READY DOWNLOADER",
            font=_font(FONT_TITLE),
            text_color=Theme.TEXT_BRIGHT
        )
        self.title_label.pack(pady=(22, 2))

        # Subtitle
        self.subtitle_label = ctk.CTkLabel(
            header_frame,
            text="Download \u00B7 Transcode \u00B7 Edit without barriers",
            font=_font(FONT_EYEBROW),
            text_color=Theme.ACCENT
        )
        self.subtitle_label.pack(pady=(0, 16))

        # Bottom divider
        header_divider = ctk.CTkFrame(
            self, fg_color=Theme.DIVIDER, height=1,
            corner_radius=Theme.RADIUS_PANEL
        )
        header_divider.pack(fill="x", side="top")

    def _build_input_section(self):
        """URL input and resolution selection card."""
        card = CardFrame(self, title="SOURCE")
        card.pack(fill="x", padx=24, pady=(0, 12))

        # Inner padding frame
        inner = ctk.CTkFrame(card, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        inner.pack(fill="x", padx=14, pady=(0, 14))

        # URL entry row
        url_row = ctk.CTkFrame(inner, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        url_row.pack(fill="x", pady=(0, 10))
        url_row.grid_columnconfigure(0, weight=1)

        self.url_entry = ctk.CTkEntry(
            url_row,
            placeholder_text="Paste link(s) \u2014 separate multiple with commas or spaces...",
            placeholder_text_color=Theme.TEXT_DIM,
            font=_font(FONT_INPUT),
            fg_color=Theme.BG_ENTRY,
            border_color=Theme.DIVIDER,
            border_width=1,
            corner_radius=Theme.RADIUS_CONTROL,
            height=38,
            text_color=Theme.TEXT_BRIGHT
        )
        self.url_entry.grid(row=0, column=0, sticky="ew")
        apply_focus(self.url_entry)

        self.paste_btn = ctk.CTkButton(
            url_row, text="Paste", width=60, height=38,
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.BORDER_STRONG,
            command=self.paste_from_clipboard
        )
        self.paste_btn.grid(row=0, column=1, padx=(8, 0))
        apply_focus(self.paste_btn)

        # Resolution dropdown
        res_row = ctk.CTkFrame(inner, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        res_row.pack(fill="x")

        res_label = ctk.CTkLabel(
            res_row, text="Quality",
            font=_font(FONT_FIELD),
            text_color=Theme.TEXT_SECONDARY
        )
        res_label.pack(side="left", padx=(2, 0))

        self.res_optionmenu = ctk.CTkOptionMenu(
            res_row,
            values=["1080p", "1440p (2K)", "2160p (4K)"],
            command=self._on_resolution_changed,
            fg_color=Theme.BG_ENTRY,
            button_color=Theme.BG_PANEL_RAISED,
            button_hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT,
            dropdown_fg_color=Theme.BG_WINDOW,
            dropdown_hover_color=Theme.BG_HOVER,
            dropdown_text_color=Theme.TEXT_BRIGHT,
            font=_font(FONT_INPUT),
            dropdown_font=_font(FONT_INPUT),
            width=140, height=34,
            corner_radius=Theme.RADIUS_CONTROL
        )
        self.res_optionmenu.set(self._saved_resolution)
        self.res_optionmenu.pack(side="right", padx=(0, 2))
        apply_focus(self.res_optionmenu)

    def _build_output_section(self):
        """Output folder selection card."""
        card = CardFrame(self, title="DESTINATION")
        card.pack(fill="x", padx=24, pady=(0, 12))

        inner = ctk.CTkFrame(card, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        inner.pack(fill="x", padx=14, pady=(0, 14))

        # Folder button + path display
        row = ctk.CTkFrame(inner, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        row.pack(fill="x")
        row.grid_columnconfigure(1, weight=1)

        self.folder_btn = ctk.CTkButton(
            row, text="Browse", width=90, height=34,
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.BORDER_STRONG,
            command=self.pick_folder
        )
        self.folder_btn.grid(row=0, column=0, padx=(2, 10), pady=(0, 4))
        apply_focus(self.folder_btn)

        # Truncated path display
        display_path = self._truncate_path(self.selected_output_dir, 45)
        self.active_path_label = ctk.CTkLabel(
            row, text=display_path,
            font=_font(FONT_STATUS),
            text_color=Theme.TEXT_DIM,
            anchor="w"
        )
        self.active_path_label.grid(row=0, column=1, padx=(0, 2), pady=(0, 4), sticky="w")

        self.editorial_btn = ctk.CTkButton(
            row, text="Editorial\u2026", width=88, height=34,
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.BORDER_STRONG,
            command=self._open_editorial_settings
        )
        self.editorial_btn.grid(row=0, column=2, padx=(8, 2), pady=(0, 4))
        apply_focus(self.editorial_btn)

    def _build_actions(self):
        """Add to Queue + Skip + Cancel button row."""
        action_frame = ctk.CTkFrame(self, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        action_frame.pack(fill="x", padx=24, pady=(2, 8))
        action_frame.grid_columnconfigure(0, weight=3)
        action_frame.grid_columnconfigure(1, weight=1)
        action_frame.grid_columnconfigure(2, weight=1)

        # Add to Queue — primary white button
        self.download_btn = ctk.CTkButton(
            action_frame,
            text="\u25B6  ADD TO QUEUE",
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.ON_ACCENT, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            height=44, state="disabled",
            border_width=1, border_color=Theme.DIVIDER,
            command=self.add_to_queue
        )
        self.download_btn.grid(row=0, column=0, padx=(0, 8), sticky="we")
        apply_focus(self.download_btn)

        # Skip — abandon only the current item and continue
        self.skip_btn = ctk.CTkButton(
            action_frame,
            text="\u23ED  SKIP",
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            height=44, state="disabled",
            border_width=1, border_color=Theme.DIVIDER,
            command=self.skip_current
        )
        self.skip_btn.grid(row=0, column=1, padx=(0, 8), sticky="we")
        apply_focus(self.skip_btn)

        # Cancel — stops the queue and keeps pending items for later
        self.cancel_btn = ctk.CTkButton(
            action_frame,
            text="\u2715  CANCEL",
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.RED, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            height=44, state="disabled",
            border_width=1, border_color=Theme.DIVIDER,
            command=self.cancel_current
        )
        self.cancel_btn.grid(row=0, column=2, sticky="we")
        apply_focus(self.cancel_btn)
        use_red_hover_label(self.cancel_btn, idle=Theme.RED)

    def _build_status_bar(self):
        """Status label + progress bar strip."""
        status_frame = ctk.CTkFrame(self, fg_color=Theme.BG_SURFACE, corner_radius=Theme.RADIUS_PANEL,
                                    border_width=1, border_color=Theme.DIVIDER)
        status_frame.pack(fill="x", padx=24, pady=(0, 12))

        self.status_rule = ctk.CTkFrame(
            status_frame, fg_color=Theme.TEXT_DIM, width=2, height=1,
            corner_radius=Theme.RADIUS_PANEL
        )
        self.status_rule.pack(side="left", fill="y")

        inner = ctk.CTkFrame(status_frame, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        inner.pack(side="left", fill="both", expand=True, padx=16, pady=12)

        # Status marker + label
        status_row = ctk.CTkFrame(inner, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        status_row.pack(fill="x", pady=(0, 8))

        self.status_marker = StatusMarker(status_row, color=Theme.TEXT_DIM, size=8)
        self.status_marker.pack(side="left", padx=(0, 8))

        self.status_label = ctk.CTkLabel(
            status_row, text="Initializing updater...",
            font=_font(FONT_STATUS),
            text_color=Theme.TEXT_SECONDARY, anchor="w"
        )
        self.status_label.pack(side="left", fill="x", expand=True)

        # Progress bar
        self.progress_bar = ctk.CTkProgressBar(
            inner, height=6, corner_radius=Theme.RADIUS_CONTROL,
            fg_color=Theme.BG_ENTRY, border_width=1, border_color=Theme.DIVIDER,
            progress_color=Theme.ACCENT
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x")

    def _build_queue_section(self):
        """Download queue display card."""
        # Queue header: title + actions on the first row, summary beneath
        queue_header = ctk.CTkFrame(self, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        queue_header.pack(fill="x", padx=24, pady=(2, 8))

        queue_header_row = ctk.CTkFrame(
            queue_header, fg_color="transparent", corner_radius=0
        )
        queue_header_row.pack(fill="x")

        self.queue_label = ctk.CTkLabel(
            queue_header_row, text="QUEUE",
            font=_font(FONT_SECTION),
            text_color=Theme.TEXT_BRIGHT
        )
        self.queue_label.pack(side="left")

        self.retry_failed_btn = ctk.CTkButton(
            queue_header_row, text="Retry failed (0)", width=112, height=24,
            font=_font(FONT_BUTTON_SMALL),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.RED, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.RED,
            command=self.retry_failed_items
        )
        apply_focus(self.retry_failed_btn)
        use_red_hover_label(self.retry_failed_btn, idle=Theme.RED)
        # Packed dynamically only while error items exist

        self.clear_btn = ctk.CTkButton(
            queue_header_row, text="Clear", width=80, height=24,
            font=_font(FONT_BUTTON_SMALL),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.DIVIDER,
            state="disabled",
            command=self.clear_completed
        )
        apply_focus(self.clear_btn)

        self.undo_btn = ctk.CTkButton(
            queue_header_row, text="Undo", width=80, height=24,
            font=_font(FONT_BUTTON_SMALL),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.BORDER_STRONG,
            command=self.undo_clear
        )
        apply_focus(self.undo_btn)

        self.continue_btn = ctk.CTkButton(
            queue_header_row, text="\u25B6 Continue", width=90, height=24,
            font=_font(FONT_BUTTON_SMALL),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.TEXT_DISABLED, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.DIVIDER,
            state="disabled",
            command=self._continue_queue
        )
        apply_focus(self.continue_btn)

        # Error Log button — opens a popup showing the full error.log
        self.log_btn = ctk.CTkButton(
            queue_header_row, text="\u26A0  Error Log", width=100, height=24,
            font=_font(FONT_BUTTON_SMALL),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT, text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.BORDER_STRONG,
            command=self._show_error_log
        )
        apply_focus(self.log_btn)
        self._sync_header_buttons()

        self.queue_count_label = ctk.CTkLabel(
            queue_header, text="0 items",
            font=_font(FONT_BUTTON_SMALL),
            text_color=Theme.TEXT_DIM
        )
        self.queue_count_label.pack(side="left", anchor="w", pady=(4, 0))

        # Scrollable queue frame
        self.queue_frame = ctk.CTkScrollableFrame(
            self, width=560, height=180,
            fg_color=Theme.BG_SURFACE, corner_radius=Theme.RADIUS_PANEL,
            border_width=1, border_color=Theme.DIVIDER,
            label_fg_color=Theme.BG_SURFACE,
            scrollbar_fg_color=Theme.BG_WINDOW,
            scrollbar_button_color=Theme.DIVIDER,
            scrollbar_button_hover_color=Theme.BORDER_STRONG
        )
        self.queue_frame.pack(padx=24, pady=(0, 16), fill="both", expand=True)

    # ──────────────────────────────────────────────────────────────────────────
    # HELPERS
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _truncate_path(path, max_len):
        """Truncate long paths with an ellipsis in the middle."""
        return _truncate_middle(path, max_len)

    def _sync_header_buttons(self):
        """Place Clear or Undo in the same header slot, then Continue and Log."""
        for button in (self.clear_btn, self.undo_btn,
                       self.continue_btn, self.log_btn):
            button.pack_forget()
        if self._undo_clear is not None:
            self.undo_btn.pack(side="right")
        else:
            self.clear_btn.pack(side="right")
        self.continue_btn.pack(side="right", padx=(0, 8))
        self.log_btn.pack(side="right", padx=(0, 8))

    def _update_queue_count(self):
        """Refresh the queue summary label (e.g. '7 items · 3 done · 1 failed')."""
        with self._queue_lock:
            items = list(self.download_queue)
        count = len(items)
        parts = [f"{count} item{'s' if count != 1 else ''}"]
        done = sum(1 for item in items if item.get('status') == 'done')
        failed = sum(1 for item in items if item.get('status') == 'error')
        pending = sum(1 for item in items if item.get('status') == 'pending')
        if pending:
            parts.append(f"{pending} pending")
        if done:
            parts.append(f"{done} done")
        if failed:
            parts.append(f"{failed} failed")
        self.queue_count_label.configure(text=" \u00B7 ".join(parts))

    def _refresh_retry_failed_button(self):
        with self._queue_lock:
            failed = sum(1 for item in self.download_queue
                         if item.get('status') == 'error')
        if failed:
            self.retry_failed_btn.configure(text=f"Retry failed ({failed})")
            if not self.retry_failed_btn.winfo_manager():
                self.retry_failed_btn.pack(side="left", padx=(8, 0))
        else:
            self.retry_failed_btn.pack_forget()

    def _refresh_reorder_buttons(self):
        """Enable/disable up/down arrows based on list position and status."""
        with self._queue_lock:
            items = list(self.download_queue)
        total = len(items)
        for index, item in enumerate(items):
            row = item.get('row')
            if row is None:
                continue
            row.set_move_enabled(
                item.get('status') == 'pending' and index > 0,
                item.get('status') == 'pending' and index < total - 1,
            )

    def _repack_queue_rows(self):
        """Pack rows in download_queue order."""
        with self._queue_lock:
            items = list(self.download_queue)
        for item in items:
            row = item.get('row')
            if row is not None:
                try:
                    row.pack_forget()
                except Exception:
                    pass
        for item in items:
            row = item.get('row')
            if row is not None:
                row.pack(fill="x", pady=3, padx=4)
        self._refresh_reorder_buttons()

    def _drop_undo_snapshot(self):
        if self._undo_clear is not None:
            self._undo_clear = None
            self._sync_header_buttons()

    def _make_queue_row(self, item):
        """Create and configure the QueueRow for a queue item dict."""
        row = QueueRow(
            self.queue_frame,
            url=item['url'],
            item_id=item['id'],
            on_remove=self.remove_queue_item,
            on_show_error=self._show_error_details_for_item,
            on_show_warnings=self._show_warnings_for_item,
            on_retry=self.retry_queue_item,
            on_move_up=lambda item_id: self.move_queue_item(item_id, -1),
            on_move_down=lambda item_id: self.move_queue_item(item_id, 1),
            title=item.get('title'),
            warnings=item.get('warnings'),
        )
        item['row'] = row
        status = item.get('status', 'pending')
        color = self._status_color(status)
        if status == 'done' and item.get('warnings'):
            color = Theme.AMBER
        row.set_warnings(item.get('warnings'))
        row.set_status(status, color)
        return row

    def _save_queue_state(self):
        """Persist the current queue snapshot; safe from worker threads."""
        with self._queue_lock:
            snapshot = [dict(item) for item in self.download_queue]
        queue_store.save_queue(snapshot)

    @staticmethod
    def _status_color(status):
        return {
            "pending": Theme.TEXT_DIM,
            "processing": Theme.AMBER,
            "done": Theme.GREEN,
            "error": Theme.RED,
            "cancelled": Theme.TEXT_DIM,
            "skipped": Theme.AMBER,
        }.get(status, Theme.TEXT_DIM)

    def _restore_queue(self):
        """Rebuild saved queue rows on startup without starting downloads."""
        restored = queue_store.load_queue(self._saved_resolution, self.selected_output_dir)
        for entry in restored:
            with self._queue_lock:
                self._queue_counter += 1
                item_id = f"item_{self._queue_counter}"
            status = entry.get('status', 'pending')
            item = {
                'id': item_id,
                'url': entry['url'],
                'identity': entry['identity'],
                'title': entry.get('title'),
                'resolution': entry['resolution'],
                'output_dir': entry['output_dir'],
                'status': status,
                'row': None,
                'last_error': entry.get('last_error'),
                'added_at': entry.get('added_at'),
                'editorial_options': entry.get('editorial_options'),
                'warnings': entry.get('warnings') or [],
                'output_path': entry.get('output_path'),
                'sidecar_json': entry.get('sidecar_json'),
                'sidecar_txt': entry.get('sidecar_txt'),
                'mode': entry.get('mode'),
                'original_path': entry.get('original_path'),
                'subtitle_files': entry.get('subtitle_files') or [],
                'hdr_risk': entry.get('hdr_risk', False),
            }
            self._make_queue_row(item).pack(fill="x", pady=3, padx=4)
            with self._queue_lock:
                self.download_queue.append(item)
        self._update_queue_count()
        self._refresh_reorder_buttons()
        self._refresh_continue_button()
        self._maybe_enable_clear()
        self._refresh_retry_failed_button()
        if restored:
            # Persist adopted editorial defaults/migrated queue version on startup.
            self._save_queue_state()

    def _refresh_continue_button(self):
        """Enable Continue only when idle and pending items exist (UI thread)."""
        with self._queue_lock:
            can_continue = (
                not self.is_processing
                and any(item.get('status') == 'pending' for item in self.download_queue)
            )
        if can_continue:
            self.continue_btn.configure(
                state="normal",
                fg_color=Theme.TEXT_BRIGHT,
                border_color=Theme.TEXT_BRIGHT,
                text_color=Theme.ON_ACCENT,
            )
        else:
            self.continue_btn.configure(
                state="disabled",
                fg_color=Theme.BG_WINDOW,
                border_color=Theme.DIVIDER,
                text_color=Theme.TEXT_DISABLED,
            )

    def _continue_queue(self):
        """Start/resume processing pending items."""
        self._start_processing_if_idle()

    def _on_close(self):
        """Persist the queue with in-flight items pending, then abort work."""
        with self._queue_lock:
            for item in self.download_queue:
                if item.get('status') == 'processing':
                    item['status'] = 'pending'
            cancel_event = self.current_cancel_event
            self._queue_stop_requested = True
        self._save_queue_state()
        if cancel_event:
            cancel_event.set()
        try:
            self.destroy()
        except Exception:
            pass
        _release_font_families()

    # ──────────────────────────────────────────────────────────────────────────
    # UPDATER COMPLETION
    # ──────────────────────────────────────────────────────────────────────────

    def _on_updater_finished(self, success=True, error_message=None):
        """Load the backend only after the updater has verified dependencies."""
        if not success:
            message = error_message or "yt-dlp could not be prepared."
            logger.log(f"Updater did not make the backend ready: {message}")
            self._run_on_ui(lambda: self._show_backend_error(message))
            return

        try:
            import downloader as backend
            self.backend = backend
            self._run_on_ui(self._enable_downloads)
        except Exception as exc:
            err_msg = str(exc)
            logger.log_exception("Failed to load backend after updater finished")
            self._run_on_ui(lambda: self._show_backend_error(
                f"Backend could not be loaded: {err_msg}"
            ))

    def _enable_downloads(self):
        self.download_btn.configure(
            state="normal",
            fg_color=Theme.TEXT_BRIGHT,
            border_color=Theme.TEXT_BRIGHT,
        )
        self._apply_status(f"Ready. v{APP_VERSION}", Theme.GREEN)

    def _show_backend_error(self, message):
        self.download_btn.configure(
            state="disabled",
            fg_color=Theme.BG_WINDOW,
            border_color=Theme.DIVIDER,
        )
        self._apply_status(message, Theme.RED)

    # ──────────────────────────────────────────────────────────────────────────
    # SETTINGS
    # ──────────────────────────────────────────────────────────────────────────

    def _on_resolution_changed(self, value):
        save_settings(
            self.selected_output_dir, value, self.stall_timeout_seconds,
            editorial_settings=self.editorial_settings,
        )

    def _open_editorial_settings(self):
        """Open the Editorial Settings modal."""
        current = editorial.sanitize_editorial_settings(self.editorial_settings)
        popup = ctk.CTkToplevel(self)
        popup.title("Editorial Settings")
        popup.geometry("560x600")
        popup.resizable(False, False)
        popup.configure(fg_color=Theme.BG_WINDOW)
        popup.attributes("-topmost", True)
        popup.grab_set()

        top_rule = ctk.CTkFrame(
            popup, fg_color=Theme.TEXT_BRIGHT, height=2,
            corner_radius=Theme.RADIUS_PANEL
        )
        top_rule.pack(fill="x", side="top")

        header = ctk.CTkLabel(
            popup, text="\u2699  Editorial Settings",
            font=_font(FONT_DIALOG_TITLE),
            text_color=Theme.TEXT_BRIGHT
        )
        header.pack(anchor="w", padx=20, pady=(16, 4))

        hint = ctk.CTkLabel(
            popup,
            text="Applies to newly added queue items only.",
            font=_font(FONT_BODY),
            text_color=Theme.TEXT_DIM, anchor="w"
        )
        hint.pack(anchor="w", padx=20, pady=(0, 12))

        form = ctk.CTkScrollableFrame(
            popup, fg_color=Theme.BG_SURFACE, corner_radius=Theme.RADIUS_PANEL,
            border_width=1, border_color=Theme.DIVIDER,
            width=510, height=430,
            scrollbar_fg_color=Theme.BG_WINDOW,
            scrollbar_button_color=Theme.DIVIDER,
            scrollbar_button_hover_color=Theme.BORDER_STRONG,
        )
        form.pack(fill="both", expand=True, padx=20, pady=(0, 12))

        def _label(text):
            ctk.CTkLabel(
                form, text=text.upper(),
                font=_font(FONT_FIELD),
                text_color=Theme.TEXT_DIM, anchor="w"
            ).pack(anchor="w", padx=14, pady=(10, 2))

        def _entry(value, placeholder=""):
            entry = ctk.CTkEntry(
                form,
                font=_font(FONT_INPUT),
                fg_color=Theme.BG_ENTRY,
                border_color=Theme.DIVIDER,
                border_width=1,
                corner_radius=Theme.RADIUS_CONTROL,
                height=32,
                text_color=Theme.TEXT_BRIGHT,
                placeholder_text=placeholder,
                placeholder_text_color=Theme.TEXT_DIM,
            )
            entry.pack(fill="x", padx=14, pady=(0, 2))
            entry.insert(0, value)
            apply_focus(entry)
            return entry

        def _option_menu(values):
            menu = ctk.CTkOptionMenu(
                form,
                values=values,
                fg_color=Theme.BG_ENTRY,
                button_color=Theme.BG_PANEL_RAISED,
                button_hover_color=Theme.BG_HOVER,
                text_color=Theme.TEXT_BRIGHT,
                dropdown_fg_color=Theme.BG_WINDOW,
                dropdown_hover_color=Theme.BG_HOVER,
                dropdown_text_color=Theme.TEXT_BRIGHT,
                font=_font(FONT_INPUT),
                dropdown_font=_font(FONT_INPUT),
                corner_radius=Theme.RADIUS_CONTROL,
                height=32,
            )
            apply_focus(menu)
            return menu

        def _switch(text, selected):
            switch = ctk.CTkSwitch(
                form, text=text,
                font=_font(FONT_BODY),
                text_color=Theme.TEXT_BRIGHT if selected else Theme.TEXT_SECONDARY,
                fg_color=Theme.BG_WINDOW,
                border_width=1,
                border_color=Theme.BORDER_STRONG,
                progress_color=Theme.ACCENT,
                button_color=Theme.TEXT_BRIGHT,
                button_hover_color=Theme.TEXT_BRIGHT,
                corner_radius=Theme.RADIUS_CONTROL,
            )
            switch.configure(command=lambda: switch.configure(
                text_color=(
                    Theme.TEXT_BRIGHT if switch.get() else Theme.TEXT_SECONDARY
                )
            ))
            if selected:
                switch.select()
            apply_focus(switch)
            return switch

        _label("Filename template  ({title}, {id}, {channel}, {upload_date}, {resolution})")
        filename_entry = _entry(current["filename_template"])

        _label("Folder template (relative, optional; e.g. {channel}/{upload_date})")
        folder_entry = _entry(current["folder_template"])

        _label("Audio mode")
        audio_menu = _option_menu(
            [editorial.AUDIO_MODE_LABELS[mode] for mode in editorial.AUDIO_MODES]
        )
        audio_menu.set(editorial.AUDIO_MODE_LABELS.get(
            current["audio_mode"], editorial.AUDIO_MODE_LABELS[editorial.AUDIO_MODE_FIRST_STEREO]
        ))
        audio_menu.pack(fill="x", padx=14, pady=(0, 2))

        subtitles_switch = _switch(
            "Download subtitles", bool(current["download_subtitles"])
        )
        subtitles_switch.pack(anchor="w", padx=14, pady=(12, 2))

        _label("Subtitle languages (comma-separated, e.g. en, fi)")
        languages_entry = _entry(", ".join(current["subtitle_languages"]))

        auto_switch = _switch(
            "Include auto-generated captions",
            bool(current["include_auto_captions"]),
        )
        auto_switch.pack(anchor="w", padx=14, pady=(8, 2))

        keep_switch = _switch(
            "Keep original download (save as _original)", bool(current["keep_original"])
        )
        keep_switch.pack(anchor="w", padx=14, pady=(8, 2))

        _label("HDR / 10-bit policy")
        hdr_menu = _option_menu(
            [editorial.HDR_POLICY_LABELS[policy] for policy in editorial.HDR_POLICIES]
        )
        hdr_menu.set(editorial.HDR_POLICY_LABELS.get(
            current["hdr_policy"], editorial.HDR_POLICY_LABELS[editorial.HDR_POLICY_PRESERVE]
        ))
        hdr_menu.pack(fill="x", padx=14, pady=(0, 12))

        def _save_modal():
            filename = filename_entry.get().strip()
            error = editorial.filename_template_error(filename)
            if error:
                self.update_status(f"Editorial settings: {error}", Theme.RED)
                return
            folder = folder_entry.get().strip()
            error = editorial.folder_template_error(folder)
            if error:
                self.update_status(f"Editorial settings: {error}", Theme.RED)
                return
            updated = editorial.sanitize_editorial_settings({
                "filename_template": filename,
                "folder_template": folder,
                "audio_mode": editorial.AUDIO_LABEL_TO_MODE.get(
                    audio_menu.get(), editorial.AUDIO_MODE_FIRST_STEREO
                ),
                "download_subtitles": bool(subtitles_switch.get()),
                "subtitle_languages": languages_entry.get(),
                "include_auto_captions": bool(auto_switch.get()),
                "keep_original": bool(keep_switch.get()),
                "hdr_policy": editorial.HDR_LABEL_TO_POLICY.get(
                    hdr_menu.get(), editorial.HDR_POLICY_PRESERVE
                ),
            })
            self.editorial_settings = updated
            save_settings(
                self.selected_output_dir,
                self.res_optionmenu.get(),
                self.stall_timeout_seconds,
                editorial_settings=updated,
            )
            popup.destroy()
            self.update_status("Editorial settings saved.", Theme.GREEN)

        btn_row = ctk.CTkFrame(popup, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        btn_row.pack(fill="x", padx=20, pady=(0, 16))
        cancel_btn = ctk.CTkButton(
            btn_row, text="Cancel", width=110, height=34,
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.BORDER_STRONG,
            command=popup.destroy
        )
        cancel_btn.pack(side="right", padx=(8, 0))
        apply_focus(cancel_btn)
        save_btn = ctk.CTkButton(
            btn_row, text="Save", width=110, height=34,
            font=_font(FONT_BUTTON),
            fg_color=Theme.TEXT_BRIGHT, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.ON_ACCENT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.TEXT_BRIGHT,
            command=_save_modal
        )
        save_btn.pack(side="right")
        apply_focus(save_btn)

    # ──────────────────────────────────────────────────────────────────────────
    # CLIPBOARD
    # ──────────────────────────────────────────────────────────────────────────

    def paste_from_clipboard(self):
        """Paste clipboard contents into the URL entry field."""
        try:
            clip = self.clipboard_get()
            if clip:
                self.url_entry.delete(0, 'end')
                self.url_entry.insert(0, clip.strip())
        except Exception:
            self.update_status("Clipboard is empty or unavailable.", Theme.AMBER)

    # ──────────────────────────────────────────────────────────────────────────
    # FOLDER PICKER
    # ──────────────────────────────────────────────────────────────────────────

    def pick_folder(self):
        folder_selected = fd.askdirectory(initialdir=self.selected_output_dir)
        if folder_selected:
            self.selected_output_dir = folder_selected
            self.active_path_label.configure(text=self._truncate_path(folder_selected, 45))
            save_settings(
                folder_selected, self.res_optionmenu.get(),
                self.stall_timeout_seconds,
                editorial_settings=self.editorial_settings,
            )

    # ──────────────────────────────────────────────────────────────────────────
    # THREAD-SAFE UI UPDATES
    # ──────────────────────────────────────────────────────────────────────────

    def _run_on_ui(self, callback):
        """Queue a callback for execution by Tk's main thread."""
        self._ui_events.put(callback)

    def _drain_ui_events(self):
        """Run worker callbacks from the Tk main thread only."""
        try:
            while True:
                callback = self._ui_events.get_nowait()
                try:
                    callback()
                except Exception:
                    logger.log_exception("UI event callback failed")
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(50, self._drain_ui_events)

    def _apply_status(self, message, color=None):
        """Apply a status message, marker, leading rule and message color."""
        semantic = color if color else Theme.TEXT_DIM
        message_color = color if color else Theme.TEXT_SECONDARY
        self.status_label.configure(text=message, text_color=message_color)
        self.status_marker.set_color(semantic)
        self.status_rule.configure(fg_color=semantic)

    def update_status(self, message, color=None):
        """Queue a thread-safe status update without calling Tk from workers."""
        def _update():
            self._apply_status(message, color)
        self._run_on_ui(_update)

    def _apply_progress(self, value):
        try:
            complete = float(value) >= 1.0
        except (TypeError, ValueError):
            complete = False
        self.progress_bar.configure(
            progress_color=Theme.GREEN if complete else Theme.ACCENT
        )
        self.progress_bar.set(value)

    def update_progress(self, value):
        """Queue a thread-safe progress-bar update."""
        self._run_on_ui(lambda: self._apply_progress(value))

    def _set_queue_item_status(self, item_id, status, color):
        """Queue a queue-row state update for the Tk main thread."""
        def _update():
            item = self._find_queue_item(item_id)
            if item and item.get('row'):
                with self._queue_lock:
                    item['status'] = status
                item['row'].set_warnings(item.get('warnings'))
                item['row'].set_status(status, color)
                self._save_queue_state()
                self._update_queue_count()
                self._refresh_continue_button()
                self._refresh_retry_failed_button()
                self._refresh_reorder_buttons()
        self._run_on_ui(_update)

    def _set_queue_item_title(self, item_id, title):
        """Queue a title update for the current row and persist it."""
        def _update():
            item = self._find_queue_item(item_id)
            if not item or not title:
                return
            with self._queue_lock:
                item['title'] = str(title)
            if item.get('row'):
                item['row'].set_title(title)
            self._save_queue_state()
        self._run_on_ui(_update)

    def _set_queue_item_stage(self, item_id, stage):
        """Queue a download/encode stage label update for a row."""
        def _update():
            item = self._find_queue_item(item_id)
            if item and item.get('row'):
                item['row'].set_stage(stage)
        self._run_on_ui(_update)

    def _set_queue_item_progress(self, item_id, value, stage, percent):
        """Queue a per-row progress bar and percent label update."""
        def _update():
            item = self._find_queue_item(item_id)
            if item and item.get('row'):
                item['row'].set_progress(value, stage, percent)
        self._run_on_ui(_update)

    def _find_queue_item(self, item_id):
        with self._queue_lock:
            for item in self.download_queue:
                if item['id'] == item_id:
                    return item
        return None

    # ──────────────────────────────────────────────────────────────────────────
    # CANCEL
    # ──────────────────────────────────────────────────────────────────────────

    def cancel_current(self):
        """Stop the queue: cancel current item and keep pending items for later."""
        with self._queue_lock:
            if not self.is_processing:
                return
            self._queue_stop_requested = True
            self._current_abort_kind = "cancel"
            cancel_event = self.current_cancel_event
        if cancel_event:
            cancel_event.set()
            self.update_status("Stopping queue — pending items will be kept...", Theme.AMBER)

    def skip_current(self):
        """Abandon only the current item and continue with the next pending one."""
        with self._queue_lock:
            if not self.is_processing:
                return
            self._current_abort_kind = "skip"
            cancel_event = self.current_cancel_event
        if cancel_event:
            cancel_event.set()
            self.update_status("Skipping current item...", Theme.AMBER)

    # ──────────────────────────────────────────────────────────────────────────
    # QUEUE MANAGEMENT
    # ──────────────────────────────────────────────────────────────────────────

    def _remove_queue_item_ui(self, item_id):
        """Remove a queue item's UI row from the scrollable frame."""
        item = self._find_queue_item(item_id)
        if item and item.get('row'):
            try:
                item['row'].destroy()
            except Exception:
                pass

    def remove_queue_item(self, item_id):
        """Removes an item from the queue, unless it is currently processing.

        Any item that is pending, done, error, or cancelled can be removed via
        the X button. Only the currently-active download ('processing') cannot
        be removed here — that must be cancelled first via the Cancel button.
        """
        item = self._find_queue_item(item_id)
        if not item:
            return
        if item.get('status') == 'processing':
            return  # Can't remove an in-progress download; cancel it first.
        # IMPORTANT: destroy the UI row BEFORE removing from the list,
        # because _remove_queue_item_ui looks up the item in
        # download_queue to get the row reference.
        with self._queue_lock:
            if item.get('status') == 'processing':
                return
            self._remove_queue_item_ui(item_id)
            if item in self.download_queue:
                self.download_queue.remove(item)
        self._drop_undo_snapshot()
        self._update_queue_count()
        self._save_queue_state()
        self._refresh_continue_button()
        self._refresh_retry_failed_button()
        self._refresh_reorder_buttons()
        self.update_status("Removed from queue.", Theme.TEXT_SECONDARY)

    def clear_completed(self):
        """Remove done/error/cancelled/skipped items, keeping an Undo snapshot."""
        snapshot = []
        with self._queue_lock:
            to_remove = []
            for index, item in enumerate(self.download_queue):
                if item.get('status') in ('done', 'error', 'cancelled', 'skipped'):
                    saved = dict(item)
                    saved.pop('row', None)
                    snapshot.append((index, saved))
                    to_remove.append(item)
            for item in to_remove:
                self._remove_queue_item_ui(item['id'])
                if item in self.download_queue:
                    self.download_queue.remove(item)
            has_clearable = any(
                item.get('status') in ('done', 'error', 'cancelled', 'skipped')
                for item in self.download_queue
            )
        if snapshot:
            self._undo_clear = snapshot
            self._sync_header_buttons()
        else:
            self._drop_undo_snapshot()
        if not has_clearable:
            self.clear_btn.configure(
                state="disabled", border_color=Theme.DIVIDER
            )
        self._update_queue_count()
        self._save_queue_state()
        self._refresh_continue_button()
        self._refresh_retry_failed_button()
        self._refresh_reorder_buttons()
        self.update_status("Cleared completed items." if to_remove else "Nothing to clear.", Theme.TEXT_SECONDARY)

    def undo_clear(self):
        """Re-insert the last cleared items at their original positions."""
        snapshot = self._undo_clear
        if not snapshot:
            return
        self._undo_clear = None
        for index, saved in sorted(snapshot, key=lambda pair: pair[0]):
            item = dict(saved)
            item.pop('row', None)
            position = max(0, min(index, len(self.download_queue)))
            with self._queue_lock:
                self.download_queue.insert(position, item)
            self._make_queue_row(item)
        self._sync_header_buttons()
        self._repack_queue_rows()
        self._update_queue_count()
        self._save_queue_state()
        self._refresh_continue_button()
        self._refresh_retry_failed_button()
        self._maybe_enable_clear()
        self.update_status("Restored cleared items.", Theme.TEXT_SECONDARY)

    def retry_queue_item(self, item_id):
        """Reset one failed/cancelled/skipped item to pending and resume."""
        item = self._find_queue_item(item_id)
        if not item:
            return
        if item.get('status') not in ('error', 'cancelled', 'skipped'):
            return
        with self._queue_lock:
            item['status'] = 'pending'
            item['last_error'] = None
            item['warnings'] = []
            item['output_path'] = None
            item['sidecar_json'] = None
            item['sidecar_txt'] = None
            item['mode'] = None
            item['original_path'] = None
            item['subtitle_files'] = []
            item['hdr_risk'] = False
        row = item.get('row')
        if row is not None:
            row.set_warnings([])
            row.set_status('pending', Theme.TEXT_DIM)
        self._drop_undo_snapshot()
        self._update_queue_count()
        self._save_queue_state()
        self._refresh_continue_button()
        self._refresh_retry_failed_button()
        self._refresh_reorder_buttons()
        self._start_processing_if_idle()

    def retry_failed_items(self):
        """Reset all error items to pending and resume when idle."""
        with self._queue_lock:
            failed = [item for item in self.download_queue
                      if item.get('status') == 'error']
            for item in failed:
                item['status'] = 'pending'
                item['last_error'] = None
                item['warnings'] = []
                item['output_path'] = None
                item['sidecar_json'] = None
                item['sidecar_txt'] = None
                item['mode'] = None
                item['original_path'] = None
                item['subtitle_files'] = []
                item['hdr_risk'] = False
        if not failed:
            return
        for item in failed:
            row = item.get('row')
            if row is not None:
                row.set_warnings([])
                row.set_status('pending', Theme.TEXT_DIM)
        self._drop_undo_snapshot()
        self._update_queue_count()
        self._save_queue_state()
        self._refresh_continue_button()
        self._refresh_retry_failed_button()
        self._refresh_reorder_buttons()
        self._start_processing_if_idle()

    def move_queue_item(self, item_id, delta):
        """Swap a pending item one slot up (-1) or down (+1)."""
        with self._queue_lock:
            try:
                index = next(i for i, item in enumerate(self.download_queue)
                             if item['id'] == item_id)
            except StopIteration:
                return
            item = self.download_queue[index]
            if item.get('status') != 'pending':
                return
            target = index + delta
            if target < 0 or target >= len(self.download_queue):
                return
            self.download_queue[index], self.download_queue[target] = (
                self.download_queue[target], self.download_queue[index]
            )
        self._drop_undo_snapshot()
        self._repack_queue_rows()
        self._save_queue_state()

    # ──────────────────────────────────────────────────────────────────────────
    # ERROR VIEWER POPUPS
    # ──────────────────────────────────────────────────────────────────────────

    def _show_warnings_for_item(self, item_id):
        """Show warnings (and retained source path) for a completed row."""
        item = self._find_queue_item(item_id)
        if not item:
            return
        warnings = item.get('warnings') or []
        url = item.get('url', 'Unknown')
        popup = ctk.CTkToplevel(self)
        popup.title("Warnings")
        popup.geometry("560x300")
        popup.resizable(False, False)
        popup.configure(fg_color=Theme.BG_WINDOW)
        popup.attributes("-topmost", True)
        popup.grab_set()

        top_rule = ctk.CTkFrame(
            popup, fg_color=Theme.AMBER, height=2,
            corner_radius=Theme.RADIUS_PANEL
        )
        top_rule.pack(fill="x", side="top")

        header = ctk.CTkLabel(
            popup, text="\u26A0  Completed with Warnings",
            font=_font(FONT_DIALOG_TITLE),
            text_color=Theme.TEXT_BRIGHT
        )
        header.pack(anchor="w", padx=20, pady=(16, 4))

        url_label = ctk.CTkLabel(
            popup, text=f"URL: {url}",
            font=_font(FONT_STATUS),
            text_color=Theme.TEXT_DIM, anchor="w"
        )
        url_label.pack(anchor="w", padx=20, pady=(0, 10))

        textbox = ctk.CTkTextbox(
            popup, font=_font(FONT_LOG),
            fg_color=Theme.BG_ENTRY, border_width=1, border_color=Theme.DIVIDER,
            corner_radius=Theme.RADIUS_CONTROL, text_color=Theme.TEXT_BRIGHT,
            scrollbar_button_color=Theme.DIVIDER,
            scrollbar_button_hover_color=Theme.BORDER_STRONG,
            wrap="word"
        )
        close_btn = ctk.CTkButton(
            popup, text="Close", width=100, height=32,
            font=_font(FONT_BUTTON),
            fg_color=Theme.TEXT_BRIGHT, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.ON_ACCENT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.TEXT_BRIGHT,
            command=popup.destroy
        )
        close_btn.pack(side="bottom", pady=(0, 16))
        apply_focus(close_btn)

        apply_focus(textbox)
        textbox.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        lines = []
        for warning in warnings:
            lines.append(f"\u2022 {warning}")
        if item.get('original_path'):
            lines.append(f"\u2022 Retained source: {item.get('original_path')}")
        if item.get('output_path'):
            lines.append(f"\u2022 Output: {item.get('output_path')}")
        textbox.insert("1.0", "\n".join(lines) if lines else "No warnings recorded.")
        textbox.configure(state="disabled")

    def _show_error_details_for_item(self, item_id):
        """Shows a popup with the captured error message for a specific queue item."""
        item = self._find_queue_item(item_id)
        if not item:
            return

        url = item.get('url', 'Unknown')
        error_msg = item.get('last_error') or "No detailed error was captured for this item.\n\nCheck the Error Log for the full traceback."

        popup = ctk.CTkToplevel(self)
        popup.title("Error Details")
        popup.geometry("560x300")
        popup.resizable(False, False)
        popup.configure(fg_color=Theme.BG_WINDOW)
        popup.attributes("-topmost", True)
        popup.grab_set()

        top_rule = ctk.CTkFrame(
            popup, fg_color=Theme.RED, height=2,
            corner_radius=Theme.RADIUS_PANEL
        )
        top_rule.pack(fill="x", side="top")

        # Header
        header = ctk.CTkLabel(
            popup, text="\u26A0  Download Error",
            font=_font(FONT_DIALOG_TITLE),
            text_color=Theme.TEXT_BRIGHT
        )
        header.pack(anchor="w", padx=20, pady=(16, 4))

        # URL label
        url_label = ctk.CTkLabel(
            popup, text=f"URL: {url}",
            font=_font(FONT_STATUS),
            text_color=Theme.TEXT_DIM, anchor="w"
        )
        url_label.pack(anchor="w", padx=20, pady=(0, 10))

        # Error text box
        textbox = ctk.CTkTextbox(
            popup, font=_font(FONT_LOG),
            fg_color=Theme.BG_ENTRY, border_width=1, border_color=Theme.DIVIDER,
            corner_radius=Theme.RADIUS_CONTROL, text_color=Theme.TEXT_BRIGHT,
            scrollbar_button_color=Theme.DIVIDER,
            scrollbar_button_hover_color=Theme.BORDER_STRONG,
            wrap="word"
        )
        # Close button
        close_btn = ctk.CTkButton(
            popup, text="Close", width=100, height=32,
            font=_font(FONT_BUTTON),
            fg_color=Theme.TEXT_BRIGHT, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.ON_ACCENT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.TEXT_BRIGHT,
            command=popup.destroy
        )
        close_btn.pack(side="bottom", pady=(0, 16))
        apply_focus(close_btn)

        apply_focus(textbox)
        textbox.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        textbox.insert("1.0", error_msg)
        textbox.configure(state="disabled")

    def _show_error_log(self):
        """Opens a popup showing the full contents of error.log with Refresh/Clear buttons."""
        popup = ctk.CTkToplevel(self)
        popup.title("Error Log")
        popup.geometry("620x460")
        popup.resizable(False, False)
        popup.configure(fg_color=Theme.BG_WINDOW)
        popup.attributes("-topmost", True)
        popup.grab_set()

        top_rule = ctk.CTkFrame(
            popup, fg_color=Theme.RED, height=2,
            corner_radius=Theme.RADIUS_PANEL
        )
        top_rule.pack(fill="x", side="top")

        # Header
        header = ctk.CTkLabel(
            popup, text="\u26A0  Error Log",
            font=_font(FONT_DIALOG_TITLE),
            text_color=Theme.TEXT_BRIGHT
        )
        header.pack(anchor="w", padx=20, pady=(16, 4))

        sub_label = ctk.CTkLabel(
            popup, text=f"{logger.LOG_FILE}",
            font=_font(FONT_STATUS),
            text_color=Theme.TEXT_DIM, anchor="w"
        )
        sub_label.pack(anchor="w", padx=20, pady=(0, 10))

        # Log text box
        textbox = ctk.CTkTextbox(
            popup, font=_font(FONT_LOG),
            fg_color=Theme.BG_ENTRY, border_width=1, border_color=Theme.DIVIDER,
            corner_radius=Theme.RADIUS_CONTROL, text_color=Theme.TEXT_BRIGHT,
            scrollbar_button_color=Theme.DIVIDER,
            scrollbar_button_hover_color=Theme.BORDER_STRONG,
            wrap="none"
        )
        apply_focus(textbox)
        textbox.pack(fill="both", expand=True, padx=20, pady=(0, 12))

        def _refresh_log():
            textbox.configure(state="normal")
            textbox.delete("1.0", "end")
            content = logger.read_log()
            textbox.insert("1.0", content if content else "(log is empty)")
            textbox.configure(state="disabled")
            textbox.see("end")

        def _clear_log():
            logger.clear_log()
            _refresh_log()

        # Button row
        btn_frame = ctk.CTkFrame(popup, fg_color="transparent", corner_radius=Theme.RADIUS_PANEL)
        btn_frame.pack(fill="x", padx=20, pady=(0, 16))

        refresh_btn = ctk.CTkButton(
            btn_frame, text="\u21BB  Refresh", width=100, height=32,
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.BG_HOVER,
            text_color=Theme.TEXT_BRIGHT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.BORDER_STRONG,
            command=_refresh_log
        )
        refresh_btn.pack(side="left", padx=(0, 8))
        apply_focus(refresh_btn)

        clear_log_btn = ctk.CTkButton(
            btn_frame, text="Clear Log", width=100, height=32,
            font=_font(FONT_BUTTON),
            fg_color=Theme.BG_WINDOW, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.RED,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.RED,
            command=_clear_log
        )
        clear_log_btn.pack(side="left", padx=(0, 8))
        use_red_hover_label(clear_log_btn, idle=Theme.RED)
        apply_focus(clear_log_btn)

        close_btn = ctk.CTkButton(
            btn_frame, text="Close", width=100, height=32,
            font=_font(FONT_BUTTON),
            fg_color=Theme.TEXT_BRIGHT, hover_color=Theme.ACCENT_HOVER,
            text_color=Theme.ON_ACCENT,
            text_color_disabled=Theme.TEXT_DISABLED,
            corner_radius=Theme.RADIUS_CONTROL,
            border_width=1, border_color=Theme.TEXT_BRIGHT,
            command=popup.destroy
        )
        close_btn.pack(side="right")
        apply_focus(close_btn)

        # Load initial content
        _refresh_log()

    # ──────────────────────────────────────────────────────────────────────────
    # QUEUE PROCESSING
    # ──────────────────────────────────────────────────────────────────────────

    def process_queue(self):
        """Background thread target that processes the queue sequentially."""
        def _enable_controls():
            self.cancel_btn.configure(
                state="normal", text_color=Theme.RED,
                border_color=Theme.RED,
            )
            self.skip_btn.configure(
                state="normal", text_color=Theme.TEXT_BRIGHT,
                border_color=Theme.BORDER_STRONG,
            )
            self._refresh_continue_button()
        self._run_on_ui(_enable_controls)
        self.update_status("Processing queue...", Theme.ACCENT)
        last_warning_message = None

        while True:
            with self._queue_lock:
                if self._queue_stop_requested:
                    break
                current = next(
                    (item for item in self.download_queue
                     if item.get('status') == 'pending'),
                    None,
                )
                if current is None:
                    break
                current['status'] = 'processing'
                cancel_event = threading.Event()
                self.current_cancel_event = cancel_event
                self._current_abort_kind = None

            item_id = current['id']
            url = current['url']
            output_dir = current['output_dir']
            resolution = current['resolution']
            self._set_queue_item_status(item_id, "processing", Theme.AMBER)
            self._save_queue_state()

            last_progress = [time.monotonic()]
            item_done = threading.Event()
            stall_message = [None]
            timeout = self.stall_timeout_seconds

            def _watchdog(_event=item_done, _cancel=cancel_event,
                          _item=current, _last=last_progress,
                          _stall=stall_message, _timeout=timeout):
                while not _event.wait(5):
                    if _cancel.is_set():
                        return
                    with self._queue_lock:
                        if (
                            self._current_abort_kind is None
                            and self.current_cancel_event is _cancel
                            and time.monotonic() - _last[0] >= _timeout
                        ):
                            self._current_abort_kind = "stall"
                            message = (
                                f"Stalled \u2014 no progress for {_timeout:g}s "
                                "(auto-skipped)."
                            )
                            _stall[0] = message
                            _item['last_error'] = message
                            _cancel.set()
                            return

            threading.Thread(target=_watchdog, daemon=True).start()

            # Capture only final/actionable errors for the queue row. Intermediate
            # yt-dlp retry diagnostics remain in error.log.
            def _capture_callback(message, color=None, _item=current,
                                  _last=last_progress):
                _last[0] = time.monotonic()
                self.update_status(message, color)
                if (
                    color == Theme.RED
                    or message.startswith((
                        "ERROR", "Encoding failed", "WARNING: Failed",
                    ))
                ):
                    with self._queue_lock:
                        _item['last_error'] = message

            current_stage = ['processing']
            last_percent = [-1]

            def _title_update(title, _item_id=item_id):
                self._set_queue_item_title(_item_id, title)

            def _stage_update(stage, _item_id=item_id, _stage=current_stage,
                              _percent=last_percent):
                _stage[0] = stage
                _percent[0] = -1
                self._set_queue_item_stage(_item_id, stage)

            def _progress_update(value, _last=last_progress, _item_id=item_id,
                                 _stage=current_stage, _percent=last_percent):
                _last[0] = time.monotonic()
                self.update_progress(value)
                try:
                    percent = int(float(value) * 100)
                except (TypeError, ValueError):
                    return
                if percent != _percent[0]:
                    _percent[0] = percent
                    self._set_queue_item_progress(_item_id, value, _stage[0], percent)

            success = False
            outcome_data = {}

            def _outcome_update(data, _store=outcome_data):
                _store.clear()
                _store.update(data)

            try:
                success = self.backend.download_youtube_video(
                    url=url,
                    output_dir=output_dir,
                    resolution=resolution,
                    progress_callback=_capture_callback,
                    progress_bar_callback=_progress_update,
                    cancel_event=cancel_event,
                    title_callback=_title_update,
                    stage_callback=_stage_update,
                    editorial_options=current.get('editorial_options'),
                    outcome_callback=_outcome_update,
                )
            except Exception as exc:
                err_msg = str(exc)
                self.update_status(f"Error processing {url}: {err_msg}", Theme.RED)
                with self._queue_lock:
                    current['last_error'] = f"Exception: {err_msg}"
                logger.log_exception(f"process_queue error for {url}")
            finally:
                item_done.set()

            with self._queue_lock:
                abort_kind = self._current_abort_kind
                if cancel_event.is_set() or abort_kind:
                    if abort_kind == "skip":
                        final_status, final_color = "skipped", Theme.AMBER
                    elif abort_kind == "stall":
                        if stall_message[0] and not current.get('last_error'):
                            current['last_error'] = stall_message[0]
                        final_status, final_color = "error", Theme.RED
                    else:
                        final_status, final_color = "cancelled", Theme.TEXT_DIM
                elif success:
                    warnings = list(outcome_data.get('warnings') or [])
                    final_status = "done"
                    final_color = Theme.AMBER if warnings else Theme.GREEN
                    current['warnings'] = warnings
                    current['output_path'] = outcome_data.get('output_path')
                    current['original_path'] = outcome_data.get('original_path')
                    current['sidecar_json'] = outcome_data.get('sidecar_json')
                    current['sidecar_txt'] = outcome_data.get('sidecar_txt')
                    current['mode'] = outcome_data.get('mode')
                    current['subtitle_files'] = list(outcome_data.get('subtitle_files') or [])
                    current['hdr_risk'] = bool(outcome_data.get('hdr_risk'))
                else:
                    if not current.get('last_error'):
                        current['last_error'] = (
                            "Download failed with no specific error message captured.\n\n"
                            "Check the Error Log for the full traceback."
                        )
                    final_status, final_color = "error", Theme.RED
                    if outcome_data.get('original_path'):
                        current['original_path'] = outcome_data.get('original_path')
                current['status'] = final_status
                self.current_cancel_event = None
                self._current_abort_kind = None
                stop_requested = self._queue_stop_requested

            self._set_queue_item_status(item_id, final_status, final_color)

            if final_status == "done":
                if outcome_data.get('mode') == "hdr_preserved":
                    last_warning_message = "HDR/10-bit source preserved \u2014 conversion skipped"
                elif (outcome_data.get('hdr_risk')
                      and outcome_data.get('mode') == "transcoded"):
                    last_warning_message = "HDR source converted with warning"
                elif outcome_data.get('subtitle_unavailable'):
                    last_warning_message = "Subtitles unavailable \u2014 see warnings"
                else:
                    last_warning_message = None
                if last_warning_message:
                    self.update_status(last_warning_message, Theme.AMBER)
            self._save_queue_state()
            self.update_progress(0)
            self._run_on_ui(self._maybe_enable_clear)
            self._run_on_ui(self._update_queue_count)
            if stop_requested:
                break

        with self._queue_lock:
            self.is_processing = False
            has_errors = any(
                item.get('status') == 'error' for item in self.download_queue
            )
            pending_count = sum(
                1 for item in self.download_queue
                if item.get('status') == 'pending'
            )
            stop_requested = self._queue_stop_requested
        self._save_queue_state()

        def _finish_ui():
            self.cancel_btn.configure(
                state="disabled", text_color=Theme.RED,
                border_color=Theme.DIVIDER,
            )
            self.skip_btn.configure(
                state="disabled", text_color=Theme.TEXT_BRIGHT,
                border_color=Theme.DIVIDER,
            )
            self._refresh_continue_button()
            self._maybe_enable_clear()
            self._update_queue_count()
            self._refresh_retry_failed_button()
            self._refresh_reorder_buttons()
        self._run_on_ui(_finish_ui)

        if stop_requested:
            if pending_count:
                noun = "item" if pending_count == 1 else "items"
                message = (
                    f"Queue stopped \u2014 {pending_count} pending {noun} remain. "
                    "Press Continue to resume."
                )
            else:
                message = "Queue stopped."
            self.update_status(message, Theme.AMBER)
        else:
            if has_errors:
                self.update_status("Queue finished with errors.", Theme.RED)
            elif last_warning_message:
                self.update_status(last_warning_message, Theme.AMBER)
            else:
                self.update_status("Queue finished.", Theme.GREEN)
        self.update_progress(0)

    def _maybe_enable_clear(self):
        with self._queue_lock:
            has_clearable = any(
                item.get('status') in ('done', 'error', 'cancelled', 'skipped')
                for item in self.download_queue
            )
        if has_clearable:
            self.clear_btn.configure(
                state="normal",
                text_color=Theme.TEXT_BRIGHT,
                border_color=Theme.BORDER_STRONG,
            )

    # ──────────────────────────────────────────────────────────────────────────
    # ADD TO QUEUE
    # ──────────────────────────────────────────────────────────────────────────

    def add_to_queue(self):
        raw_input = self.url_entry.get().strip()

        if not raw_input:
            self.update_status("Error: Please enter at least one valid URL.", Theme.RED)
            return

        urls = self._split_urls(raw_input)

        if not urls:
            self.update_status("Error: No valid URLs found.", Theme.RED)
            return

        resolution = self.res_optionmenu.get()
        output_dir = self.selected_output_dir

        added_count = 0
        needs_playlist_expansion = []

        for url in urls:
            url = url.strip()
            if not url:
                continue

            identity = self.backend.get_download_identity(url)
            with self._queue_lock:
                already_queued = any(
                    item.get('identity') == identity or item['url'] == url
                    for item in self.download_queue
                )
            if already_queued:
                self.update_status(f"Already in queue: {url}", Theme.AMBER)
                continue

            needs_playlist_expansion.append(url)
            added_count += 1

        if added_count == 0:
            return

        self.url_entry.delete(0, 'end')
        self.update_status(f"Added {added_count} item(s) to queue...", Theme.ACCENT)

        threading.Thread(
            target=self._expand_and_add,
            args=(needs_playlist_expansion, resolution, output_dir),
            daemon=True
        ).start()

    def _split_urls(self, raw):
        """Split a raw text blob into individual URL strings."""
        parts = re.split(r'[\n,\s]+', raw)
        return [p.strip() for p in parts if p.strip()]

    def _expand_and_add(self, urls, resolution, output_dir):
        """
        Runs in a background thread. For each URL, checks if it's a playlist
        and expands it into individual video URLs, then adds each to the queue.
        """
        all_urls = []
        for url in urls:
            try:
                entries = self.backend.extract_playlist_entries(url)
                if len(entries) > 1:
                    self.update_status(f"Found playlist with {len(entries)} videos", Theme.ACCENT)
                all_urls.extend(entries)
            except Exception as exc:
                self.update_status(
                    f"WARNING: Could not expand playlist; treating it as one URL ({exc})",
                    Theme.AMBER,
                )
                logger.log_exception(f"Playlist expansion failed for {url}")
                all_urls.append(url)

        for url in all_urls:
            url = url.strip()
            if not url:
                continue
            self._run_on_ui(
                lambda u=url: self._add_queue_item(u, resolution, output_dir)
            )

        self._run_on_ui(self._start_processing_if_idle)

    def _add_queue_item(self, url, resolution, output_dir):
        """Adds a new, not-yet-downloaded item to the queue state."""
        identity = self.backend.get_download_identity(url)
        with self._queue_lock:
            if any(
                item.get('identity') == identity or item['url'] == url
                for item in self.download_queue
            ):
                self.update_status(f"Already in queue: {url}", Theme.AMBER)
                return

        history_record = self.backend.get_download_history_record(url, output_dir)
        if history_record:
            title = history_record.get('title') or url
            self.update_status(f"Already downloaded: {title}", Theme.AMBER)
            return

        with self._queue_lock:
            self._queue_counter += 1
            item_id = f"item_{self._queue_counter}"

        editorial_snapshot = editorial.sanitize_editorial_settings(self.editorial_settings)
        item = {
            'id': item_id,
            'url': url,
            'identity': identity,
            'title': None,
            'resolution': resolution,
            'output_dir': output_dir,
            'status': 'pending',
            'row': None,
            'last_error': None,
            'added_at': None,
            'editorial_options': editorial_snapshot,
            'warnings': [],
            'output_path': None,
            'sidecar_json': None,
            'sidecar_txt': None,
            'mode': None,
            'original_path': None,
            'subtitle_files': [],
            'hdr_risk': False,
        }
        self._make_queue_row(item).pack(fill="x", pady=3, padx=4)
        with self._queue_lock:
            self.download_queue.append(item)
        self._drop_undo_snapshot()
        self._update_queue_count()
        self._save_queue_state()
        self._refresh_continue_button()
        self._refresh_retry_failed_button()
        self._refresh_reorder_buttons()

    def _start_processing_if_idle(self):
        """Start the queue processor if nothing is currently running."""
        if self.backend is None:
            self.update_status("Backend is not ready yet.", Theme.AMBER)
            return
        with self._queue_lock:
            has_pending = any(
                item.get('status') == 'pending'
                for item in self.download_queue
            )
            if not self.is_processing and has_pending:
                self.is_processing = True
                self._queue_stop_requested = False
                self._current_abort_kind = None
                should_start = True
            else:
                should_start = False
        if should_start:
            self._refresh_continue_button()
            threading.Thread(target=self.process_queue, daemon=True).start()


if __name__ == "__main__":
    app = YoutubeDownloaderApp()
    app.mainloop()
