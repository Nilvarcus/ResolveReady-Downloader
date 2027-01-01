"""Bundled font resolution, process-private registration and fallback."""
import ctypes
import os
import sys

import logger

FONT_FILES = {
    "inter": ("Inter-Regular.ttf", "Inter-Bold.ttf"),
    "mono": ("DMMono-Regular.ttf", "DMMono-Medium.ttf"),
}

FAMILIES = {
    "inter": "Inter",
    "mono": "DM Mono",
}

FALLBACKS = {
    "inter": "Segoe UI",
    "mono": "Consolas",
}

FR_PRIVATE = 0x10

_cached_families = None
_registered_paths = []


def resolve_fonts_dir():
    """Return the bundled assets/fonts directory for source or frozen runs."""
    if getattr(sys, "frozen", False):
        base_dir = getattr(
            sys,
            "_MEIPASS",
            os.path.dirname(os.path.abspath(__file__)),
        )
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, "assets", "fonts")


def _get_gdi32():
    return ctypes.windll.gdi32


def register_bundled_fonts():
    """Register bundled fonts privately once; return family name mapping."""
    global _cached_families

    if _cached_families is not None:
        return dict(_cached_families)

    families = {}
    try:
        fonts_dir = resolve_fonts_dir()
    except Exception as exc:
        try:
            logger.log(f"Font directory resolution failed: {exc}", level="ERROR")
        except Exception:
            pass
        families = dict(FALLBACKS)
        _cached_families = families
        return dict(families)

    try:
        gdi32 = _get_gdi32()
    except Exception as exc:
        try:
            logger.log(f"Win32 font API unavailable: {exc}", level="WARNING")
        except Exception:
            pass
        gdi32 = None

    for logical_key, family_name in FAMILIES.items():
        filenames = FONT_FILES[logical_key]
        paths = [os.path.join(fonts_dir, name) for name in filenames]

        try:
            all_present = all(os.path.isfile(path) for path in paths)
        except Exception:
            all_present = False

        if not all_present:
            try:
                logger.log(
                    f"Bundled {family_name} font files missing in {fonts_dir}",
                    level="WARNING",
                )
            except Exception:
                pass
            families[logical_key] = FALLBACKS[logical_key]
            continue

        accepted_paths = []
        registered = False
        if gdi32 is not None:
            try:
                for path in paths:
                    result = gdi32.AddFontResourceExW(path, FR_PRIVATE, 0)
                    if not result:
                        raise RuntimeError(f"AddFontResourceExW returned {result!r}")
                    accepted_paths.append(path)
                registered = True
            except Exception as exc:
                try:
                    logger.log(
                        f"Failed to register bundled {family_name} font: {exc}",
                        level="ERROR",
                    )
                except Exception:
                    pass
                for path in accepted_paths:
                    try:
                        gdi32.RemoveFontResourceExW(path, FR_PRIVATE, 0)
                    except Exception:
                        pass
                accepted_paths = []
        else:
            try:
                logger.log(
                    f"Cannot register bundled {family_name} font without Win32 API",
                    level="WARNING",
                )
            except Exception:
                pass

        if registered:
            _registered_paths.extend(accepted_paths)
            families[logical_key] = family_name
        else:
            families[logical_key] = FALLBACKS[logical_key]

    _cached_families = families
    return dict(_cached_families)


def release_bundled_fonts():
    """Best-effort release of privately registered fonts and clear cache."""
    global _cached_families

    paths = list(_registered_paths)
    _registered_paths.clear()
    _cached_families = None

    if not paths:
        return

    try:
        gdi32 = _get_gdi32()
    except Exception as exc:
        try:
            logger.log(f"Win32 font API unavailable for release: {exc}", level="WARNING")
        except Exception:
            pass
        return

    for path in paths:
        try:
            gdi32.RemoveFontResourceExW(path, FR_PRIVATE, 0)
        except Exception as exc:
            try:
                logger.log(
                    f"Failed to release bundled font {path}: {exc}",
                    level="WARNING",
                )
            except Exception:
                pass
