# ==============================================================================
# EDITORIAL WORKFLOW SUPPORT
# ==============================================================================
# Pure, Tk-free helpers for editorial settings, Windows-safe naming, HDR
# detection, audio layout policy, subtitle fetching, and provenance sidecars.
# Kept separate so downloader, queue_store, and GUI can share one contract.
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import logger

MAX_FILENAME_LENGTH = 120
RESERVED_WINDOWS_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}
TEMPLATE_TOKENS = ("title", "id", "channel", "upload_date", "resolution")

AUDIO_MODE_FIRST_STEREO = "first_stereo"
AUDIO_MODE_FIRST_PRESERVE = "first_preserve"
AUDIO_MODE_ALL_PRESERVE = "all_preserve"
AUDIO_MODES = (
    AUDIO_MODE_FIRST_STEREO,
    AUDIO_MODE_FIRST_PRESERVE,
    AUDIO_MODE_ALL_PRESERVE,
)
AUDIO_MODE_LABELS = {
    AUDIO_MODE_FIRST_STEREO: "First track, stereo",
    AUDIO_MODE_FIRST_PRESERVE: "First track, preserve channels",
    AUDIO_MODE_ALL_PRESERVE: "All tracks, preserve channels",
}
AUDIO_LABEL_TO_MODE = {label: mode for mode, label in AUDIO_MODE_LABELS.items()}

HDR_POLICY_PRESERVE = "preserve"
HDR_POLICY_TRANSCODE_WARN = "transcode_warn"
HDR_POLICIES = (HDR_POLICY_PRESERVE, HDR_POLICY_TRANSCODE_WARN)
HDR_POLICY_LABELS = {
    HDR_POLICY_PRESERVE: "Preserve original",
    HDR_POLICY_TRANSCODE_WARN: "Transcode with warning",
}
HDR_LABEL_TO_POLICY = {label: policy for policy, label in HDR_POLICY_LABELS.items()}


class AudioLayoutError(Exception):
    """Raised when a requested audio layout cannot be preserved."""


def default_editorial_settings():
    """Return a fresh copy of the default editorial settings."""
    return {
        "filename_template": "{title} [{id}]",
        "folder_template": "",
        "audio_mode": AUDIO_MODE_FIRST_STEREO,
        "download_subtitles": False,
        "subtitle_languages": ["en"],
        "include_auto_captions": False,
        "keep_original": False,
        "hdr_policy": HDR_POLICY_PRESERVE,
    }


def _clean_languages(value):
    if isinstance(value, str):
        parts = re.split(r"[\s,;]+", value.strip())
    elif isinstance(value, (list, tuple)):
        parts = [str(item) for item in value]
    else:
        parts = []
    languages = []
    for part in parts:
        language = part.strip().lower()
        if not language:
            continue
        if not re.match(r"^[a-z0-9_-]{1,32}$", language):
            continue
        if language not in languages:
            languages.append(language)
    return languages or ["en"]


def sanitize_editorial_settings(raw):
    """Coerce arbitrary loaded/queued values into a valid settings dict."""
    defaults = default_editorial_settings()
    if not isinstance(raw, dict):
        raw = {}

    filename = raw.get("filename_template", defaults["filename_template"])
    if not isinstance(filename, str) or not filename.strip() or filename_template_error(filename):
        filename = defaults["filename_template"]
    else:
        filename = filename.strip()

    folder = raw.get("folder_template", defaults["folder_template"])
    if not isinstance(folder, str) or folder_template_error(folder):
        folder = defaults["folder_template"]
    else:
        folder = folder.strip()

    audio_mode = raw.get("audio_mode", defaults["audio_mode"])
    if audio_mode not in AUDIO_MODES:
        audio_mode = defaults["audio_mode"]

    hdr_policy = raw.get("hdr_policy", defaults["hdr_policy"])
    if hdr_policy not in HDR_POLICIES:
        hdr_policy = defaults["hdr_policy"]

    return {
        "filename_template": filename,
        "folder_template": folder,
        "audio_mode": audio_mode,
        "download_subtitles": bool(raw.get("download_subtitles", defaults["download_subtitles"])),
        "subtitle_languages": _clean_languages(
            raw.get("subtitle_languages", defaults["subtitle_languages"])
        ),
        "include_auto_captions": bool(
            raw.get("include_auto_captions", defaults["include_auto_captions"])
        ),
        "keep_original": bool(raw.get("keep_original", defaults["keep_original"])),
        "hdr_policy": hdr_policy,
    }


# ==============================================================================
# TEMPLATES AND WINDOWS-SAFE NAMING
# ==============================================================================

def filename_template_error(template):
    """Return an error message when a filename template is unsafe, else None."""
    if not isinstance(template, str) or not template.strip():
        return "Filename template cannot be empty."
    if "/" in template or "\\" in template:
        return "Filename template cannot contain path separators."
    if any(ord(ch) < 32 for ch in template):
        return "Filename template contains control characters."
    return None


def folder_template_error(template):
    """Return an error message when a folder template is unsafe, else None."""
    if not isinstance(template, str):
        return "Folder template must be text."
    value = template.strip()
    if not value:
        return None
    if any(ord(ch) < 32 for ch in value):
        return "Folder template contains control characters."
    normalized = value.replace("\\", "/")
    if normalized.startswith("/"):
        return "Folder template must be a relative path."
    if normalized.startswith("//"):
        return "Folder template cannot be a UNC path."
    if re.match(r"^[A-Za-z]:", normalized):
        return "Folder template cannot contain a drive letter."
    raw_segments = normalized.split("/")
    for segment in raw_segments:
        if segment == "":
            return "Folder template cannot contain empty path segments."
        if segment in (".", ".."):
            return "Folder template cannot contain traversal segments."
        if re.search(r'[<>:"|?*]', segment):
            return "Folder template contains invalid Windows characters."
        if segment != segment.strip() or segment.endswith((".", " ")):
            return "Folder template segments cannot end with dots or spaces."
        base = segment.split(".", 1)[0].strip().upper()
        if base in RESERVED_WINDOWS_NAMES:
            return "Folder template contains a reserved Windows device name."
    return None


def _token_values(metadata):
    metadata = metadata or {}
    values = {}
    for token in TEMPLATE_TOKENS:
        value = metadata.get(token)
        if value is None and token == "channel":
            value = metadata.get("uploader")
        values[token] = "" if value is None else str(value)
    return values


def render_template(template, metadata):
    """Replace supported tokens in a template with metadata values."""
    values = _token_values(metadata)
    rendered = str(template or "")
    for token, value in values.items():
        rendered = rendered.replace("{" + token + "}", value)
    # Drop empty bracketed groups left by missing optional tokens.
    rendered = re.sub(r"\s*[\[\(]\s*[\]\)]", "", rendered)
    rendered = re.sub(r"\s+", " ", rendered).strip()
    return rendered


def sanitize_filename_component(name, fallback="video"):
    """Sanitize one Windows filename component (without extension)."""
    text = str(name or "")
    text = "".join("_" if ord(ch) < 32 else ch for ch in text)
    text = re.sub(r'[<>:"/\\|?*]+', "_", text)
    text = re.sub(r"_+", "_", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.rstrip(". ")
    if not text:
        text = str(fallback or "video")
        text = re.sub(r'[<>:"/\\|?*]', "_", text).strip().rstrip(". ") or "video"
    base = text.split(".", 1)[0].strip().upper()
    if base in RESERVED_WINDOWS_NAMES:
        text = "_" + text
    return text


def _truncate_preserving_id(name, metadata):
    if len(name) <= MAX_FILENAME_LENGTH:
        return name
    id_value = str((metadata or {}).get("id") or "")
    if id_value and id_value in name:
        bracketed = "[" + id_value + "]"
        marker = name.find(bracketed)
        if marker >= 0:
            suffix = bracketed
            prefix = name[:marker]
        else:
            marker = name.rfind(id_value)
            suffix_start = marker
            if marker > 0 and name[marker - 1] in "_ -([":
                suffix_start = marker - 1
            suffix = name[suffix_start:marker + len(id_value)]
            prefix = name[:suffix_start]
        stripped = prefix.rstrip(" -_.")
        separator = prefix[len(stripped):] or " "
        allowed = MAX_FILENAME_LENGTH - len(suffix) - len(separator)
        if allowed >= 1:
            shortened = stripped[:allowed].rstrip(" .-_") or "video"
            return shortened + separator + suffix
    shortened = name[:MAX_FILENAME_LENGTH].rstrip(" .-_")
    return shortened or "video"


def render_base_name(template, metadata):
    """Render and sanitize the final filename stem for one download."""
    rendered = render_template(template, metadata)
    fallback = str((metadata or {}).get("id") or "video")
    name = sanitize_filename_component(rendered, fallback=fallback)
    name = _truncate_preserving_id(name, metadata)
    return sanitize_filename_component(name, fallback=fallback)


def render_folder(template, metadata):
    """Render and sanitize a relative folder path, rejecting unsafe results.

    Returns a normalized relative path using forward slashes, or "" for flat.
    Template path separators define segments; metadata values are sanitized
    inside their segment so a title containing "/" cannot create extra nesting.
    """
    if folder_template_error(template):
        return ""
    normalized_template = str(template or "").strip().replace("\\", "/")
    if not normalized_template:
        return ""
    segments = []
    for template_segment in normalized_template.split("/"):
        if template_segment in ("", ".", ".."):
            continue
        rendered_segment = render_template(template_segment, metadata)
        if not rendered_segment:
            continue
        cleaned = sanitize_filename_component(rendered_segment, fallback="folder")
        if cleaned and cleaned not in (".", ".."):
            segments.append(cleaned)
    if any(segment == ".." for segment in segments):
        raise ValueError("Rendered folder path contains traversal segments")
    return "/".join(segments)


def resolution_token(resolution, selected_height=None):
    """Normalize a resolution setting into a filename-friendly token."""
    try:
        height = int(selected_height or 0)
    except (TypeError, ValueError):
        height = 0
    if height > 0:
        return f"{height}p"
    text = str(resolution or "1080p").strip()
    match = re.match(r"(\d+)p", text)
    if match:
        return match.group(1) + "p"
    return sanitize_filename_component(text, fallback="resolution")


def metadata_for_template(info, url, resolution, selected_height=None):
    """Build the token metadata dict used for naming and sidecars."""
    info = info or {}
    return {
        "title": info.get("title") or "",
        "id": info.get("id") or "",
        "channel": info.get("uploader") or info.get("channel") or "",
        "upload_date": info.get("upload_date") or "",
        "resolution": resolution_token(resolution, selected_height),
    }


# ==============================================================================
# COLLISION-SAFE PATHS
# ==============================================================================

def reserve_unique_path(directory, desired_name, check_sidecars=False):
    """Return a non-existing path by adding _1, _2... before the extension."""
    os.makedirs(directory, exist_ok=True)
    stem, ext = os.path.splitext(desired_name)
    counter = 0
    while True:
        candidate_stem = stem if counter == 0 else f"{stem}_{counter}"
        candidate = os.path.join(directory, candidate_stem + ext)
        conflict = os.path.exists(candidate)
        if not conflict and check_sidecars:
            conflict = (
                os.path.exists(os.path.join(directory, candidate_stem + ".json"))
                or os.path.exists(os.path.join(directory, candidate_stem + ".txt"))
            )
        if not conflict:
            return candidate
        counter += 1


def reserve_working_source_path(directory, base_name, extension):
    """Return a unique working-source path ``<base>_source.<ext>``."""
    os.makedirs(directory, exist_ok=True)
    extension = extension if extension.startswith(".") else "." + extension
    stem = f"{base_name}_source"
    counter = 1
    while True:
        candidate_stem = stem if counter == 1 else f"{stem}_{counter}"
        candidate = os.path.join(directory, candidate_stem + extension)
        if not os.path.exists(candidate):
            return candidate
        counter += 1


# ==============================================================================
# HDR / 10-BIT DETECTION AND AUDIO PROBING
# ==============================================================================

def _value_indicates_hdr(key, value):
    if isinstance(value, dict):
        return any(_value_indicates_hdr(k, v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_value_indicates_hdr(key, item) for item in value)
    if value is None:
        return False
    text = str(value).strip().lower()
    if not text:
        return False
    key = (key or "").lower()
    if key in ("pix_fmt", "pixel_format", "pixelformat"):
        return bool(re.search(r"(?:p(?:010|016)|10le|10be|12le|12be|16le|16be|yuv\w*p(?:10|12|16))", text))
    if key in ("vcodec", "codec", "codec_name"):
        return bool(re.search(r"(?:vp09\.02|av01\..*\.10(?:\b|\.))", text))
    if key in ("dynamic_range", "color_transfer", "color_primaries",
               "color_space", "color_matrix", "color_info", "hdr",
               "format_note", "format"):
        return bool(re.search(
            r"(?:hdr10\+?|hdr|hlg|pq|smpte\s*2084|arib[-_ ]?std[-_ ]?b67|"
            r"bt\.?2020|dolby\s*vision|10[-\s]?bit)",
            text,
        ))
    return False


def metadata_hdr_risk(info, selected_format_id=None):
    """Detect risky HDR/10-bit metadata from yt-dlp info, before download."""
    if not isinstance(info, dict):
        return False
    for key in ("dynamic_range", "color_transfer", "color_primaries",
                "color_space", "color_matrix", "pix_fmt", "color_info",
                "hdr", "format_note"):
        if key in info and _value_indicates_hdr(key, info.get(key)):
            return True

    formats = [item for item in (info.get("formats") or []) if isinstance(item, dict)]
    if selected_format_id:
        candidates = [
            item for item in formats
            if str(item.get("format_id")) == str(selected_format_id)
        ] or formats
    else:
        candidates = formats
    for fmt in candidates:
        if fmt.get("vcodec") in (None, "none") and selected_format_id:
            continue
        for key in ("dynamic_range", "color_transfer", "color_primaries",
                    "color_space", "color_matrix", "pix_fmt", "color_info",
                    "hdr", "format_note", "vcodec", "format"):
            if key in fmt and _value_indicates_hdr(key, fmt.get(key)):
                return True
    return False


def _probe_video_line_hdr(line):
    lowered = line.lower()
    if re.search(
        r"(?:p0(?:10|16)|10le|10be|12le|12be|16le|16be|"
        r"yuv\w*p(?:10|12|16)|gbrp(?:10|12|16))",
        lowered,
    ):
        return True
    if re.search(r"(?:smpte\s*2084|arib[-_ ]?std[-_ ]?b67|\bpq\b|\bhlg\b)", lowered):
        return True
    if re.search(r"(?:bt\.?2020|hdr10\+?|dolby\s*vision|\bhdr\b)", lowered):
        return True
    return False


def _parse_audio_layout(line):
    lowered = line.lower()
    if "7.1" in lowered or "8 channels" in lowered:
        return "7.1"
    if "5.1" in lowered or "6 channels" in lowered:
        return "5.1"
    if "stereo" in lowered or "2 channels" in lowered or "2.0" in lowered:
        return "stereo"
    if "mono" in lowered or "1 channels" in lowered or "1.0" in lowered:
        return "mono"
    return "unknown"


def probe_media(filepath, ffmpeg_path):
    """Inspect a downloaded media file with bundled FFmpeg.

    Returns a dict with:
      - hdr_risk: True, False, or None when inconclusive
      - audio_layouts: list of canonical layout tokens or "unknown"
    """
    result = {"hdr_risk": None, "audio_layouts": []}
    if not ffmpeg_path or not os.path.isfile(ffmpeg_path):
        return result
    try:
        process = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-i", filepath],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (OSError, subprocess.SubprocessError):
        return result
    output = (process.stderr or "") + "\n" + (process.stdout or "")
    video_lines = []
    audio_lines = []
    for line in output.splitlines():
        if re.search(r"\bVideo:", line):
            video_lines.append(line)
        elif re.search(r"\bAudio:", line):
            audio_lines.append(line)
    if video_lines:
        result["hdr_risk"] = any(_probe_video_line_hdr(line) for line in video_lines)
    result["audio_layouts"] = [_parse_audio_layout(line) for line in audio_lines]
    return result


def combine_hdr_risk(metadata_risk, probe_risk):
    """Combine pre-download metadata and post-download probe signals."""
    if metadata_risk:
        return True
    if probe_risk is True:
        return True
    # False or inconclusive probe falls back to the metadata result (False here).
    return False


# ==============================================================================
# AUDIO ARGUMENT POLICY
# ==============================================================================

_LAYOUT_TO_MIXDOWN = {
    "mono": "mono",
    "stereo": "stereo",
    "5.1": "5point1",
    "7.1": "7point1",
}


def _layout_mixdown(layout, track_number):
    token = str(layout or "").lower()
    mixdown = _LAYOUT_TO_MIXDOWN.get(token)
    if not mixdown:
        raise AudioLayoutError(
            f"Audio track {track_number} has a channel layout ({token or 'unknown'}) "
            "that HandBrake cannot preserve. Choose 'First track, stereo' or "
            "change the source audio layout."
        )
    return mixdown


def build_handbrake_audio_args(audio_mode, layouts=None):
    """Build explicit HandBrake audio arguments for the selected policy."""
    mode = audio_mode if audio_mode in AUDIO_MODES else AUDIO_MODE_FIRST_STEREO
    layouts = list(layouts or [])
    if mode == AUDIO_MODE_FIRST_STEREO:
        return [
            "--audio", "1",
            "--aencoder", "av_aac",
            "--mixdown", "stereo",
            "--ab", "320",
        ]
    if mode == AUDIO_MODE_FIRST_PRESERVE:
        if not layouts:
            raise AudioLayoutError(
                "Could not determine the first audio track's layout. Choose "
                "'First track, stereo' or retry with a source that has a "
                "recognizable audio stream."
            )
        mixdown = _layout_mixdown(layouts[0], 1)
        return [
            "--audio", "1",
            "--aencoder", "av_aac",
            "--mixdown", mixdown,
            "--ab", "320",
        ]
    # All tracks, preserve channels
    if not layouts:
        raise AudioLayoutError(
            "Could not determine source audio layouts. Choose 'First track, "
            "stereo' or retry with a source that has recognizable audio streams."
        )
    mixdowns = [_layout_mixdown(layout, index + 1) for index, layout in enumerate(layouts)]
    track_list = ",".join(str(index + 1) for index in range(len(layouts)))
    encoder_list = ",".join("av_aac" for _ in layouts)
    bitrate_list = ",".join("320" for _ in layouts)
    return [
        "--audio", track_list,
        "--aencoder", encoder_list,
        "--mixdown", ",".join(mixdowns),
        "--ab", bitrate_list,
    ]


# ==============================================================================
# SUBTITLES
# ==============================================================================

def _default_http_get(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Resolve-Ready Downloader)"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def _is_rate_limit_error(exc):
    return getattr(exc, "code", None) == 429 or "429" in str(exc).lower()


def _get_with_rate_limit_retries(url, get_fn, sleep_fn):
    retries = 0
    while True:
        try:
            return get_fn(url)
        except Exception as exc:
            if _is_rate_limit_error(exc) and retries < 2:
                retries += 1
                sleep_fn(min(retries, 4))
                continue
            raise


def _srt_time_from_ms(milliseconds):
    milliseconds = max(0, int(milliseconds))
    hours, remainder = divmod(milliseconds, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _srt_time_from_vtt(value):
    value = value.strip().replace(",", ".")
    match = re.match(r"^(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:\.(\d+))?$", value)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis_text = (match.group(4) or "0")[:3].ljust(3, "0")
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{int(millis_text):03d}"


def _clean_cue_text(text):
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def _vtt_to_srt(raw_bytes):
    text = raw_bytes.decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
    lines = text.split("\n")
    cues = []
    index = 0
    counter = 1
    while index < len(lines):
        line = lines[index]
        if "-->" in line:
            left, right = line.split("-->", 1)
            start = _srt_time_from_vtt(left.strip().split()[0])
            end = _srt_time_from_vtt(right.strip().split()[0])
            index += 1
            cue_lines = []
            while index < len(lines) and lines[index].strip() != "":
                cue_lines.append(lines[index].strip())
                index += 1
            cue_text = _clean_cue_text("\n".join(cue_lines))
            if start and end and cue_text:
                cues.append(f"{counter}\n{start} --> {end}\n{cue_text}\n")
                counter += 1
        else:
            index += 1
    return "\n".join(cues)


def _json3_to_srt(raw_bytes):
    data = json.loads(raw_bytes.decode("utf-8-sig", errors="replace"))
    events = data.get("events") or []
    cues = []
    counter = 1
    for position, event in enumerate(events):
        segments = event.get("segs") or []
        if not segments:
            continue
        cue_text = _clean_cue_text("".join(str(seg.get("utf8", "")) for seg in segments))
        if not cue_text:
            continue
        start_ms = int(event.get("tStartMs") or 0)
        duration_ms = int(event.get("dDurationMs") or 0)
        if duration_ms <= 0:
            next_start = None
            for later in events[position + 1:]:
                if int(later.get("tStartMs") or 0) > start_ms:
                    next_start = int(later.get("tStartMs") or 0)
                    break
            duration_ms = (next_start - start_ms) if next_start else 2000
        end_ms = start_ms + max(duration_ms, 1)
        cue_text = cue_text.replace("\r\n", "\n").replace("\n", "\n")
        cues.append(
            f"{counter}\n{_srt_time_from_ms(start_ms)} --> "
            f"{_srt_time_from_ms(end_ms)}\n{cue_text}\n"
        )
        counter += 1
    return "\n".join(cues)


def _convert_subtitle_to_srt(raw_bytes, extension):
    extension = str(extension or "").lower().lstrip(".")
    if extension == "srt":
        return raw_bytes.decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
    if extension == "vtt":
        return _vtt_to_srt(raw_bytes)
    if extension == "json3":
        return _json3_to_srt(raw_bytes)
    raise ValueError(f"Unsupported subtitle format: {extension}")


def _choose_subtitle_format(entries):
    if not isinstance(entries, list):
        return None
    by_extension = {}
    for entry in entries:
        if isinstance(entry, dict) and entry.get("url"):
            ext = str(entry.get("ext") or "").lower().lstrip(".")
            by_extension.setdefault(ext, entry)
    for preferred in ("srt", "vtt", "json3"):
        if preferred in by_extension:
            return by_extension[preferred]
    return None


def _atomic_write_text(path, text):
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".tmp",
            prefix=".editorial-", dir=directory, delete=False,
        ) as temporary_file:
            temporary_path = temporary_file.name
            temporary_file.write(text)
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path:
            try:
                if os.path.exists(temporary_path):
                    os.remove(temporary_path)
            except OSError:
                pass


def download_subtitles(info, output_stem, settings, http_get=None, sleep_fn=None):
    """Fetch opted-in subtitle tracks and write SRT files next to the video.

    Returns (subtitle_files, warnings). Never raises for network/format issues.
    """
    settings = sanitize_editorial_settings(settings)
    if not settings.get("download_subtitles"):
        return [], []
    info = info or {}
    get_fn = http_get or _default_http_get
    sleep_fn = sleep_fn or time.sleep
    languages = list(settings.get("subtitle_languages") or ["en"])
    subtitles = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}
    subtitle_files = []
    warnings = []

    def _fetch_track(kind, language, entries, suffix):
        entry = _choose_subtitle_format(entries)
        if entry is None:
            warnings.append(
                f"Subtitle track unavailable ({kind}, {language}): no supported format offered."
            )
            return
        extension = str(entry.get("ext") or "").lower().lstrip(".")
        destination = f"{output_stem}.{language}{suffix}.srt"
        if os.path.exists(destination):
            warnings.append(
                f"Subtitle file already exists and was not overwritten: {os.path.basename(destination)}"
            )
            return
        try:
            raw = _get_with_rate_limit_retries(entry["url"], get_fn, sleep_fn)
            srt_text = _convert_subtitle_to_srt(raw, extension)
        except Exception as exc:
            label = "rate-limited" if _is_rate_limit_error(exc) else "failed"
            warnings.append(
                f"Subtitle track {label} ({kind}, {language}): {exc}"
            )
            logger.log(f"Subtitle fetch {label} for {kind}/{language}: {exc}")
            return
        try:
            _atomic_write_text(destination, srt_text)
            subtitle_files.append(destination)
        except Exception as exc:
            warnings.append(
                f"Could not write subtitle file for {kind}/{language}: {exc}"
            )
            logger.log_exception(f"Failed to write subtitle file '{destination}'")

    for language in languages:
        entries = subtitles.get(language)
        if not entries:
            warnings.append(
                f"Subtitle track unavailable (manual, {language}): not offered by the source."
            )
        else:
            _fetch_track("manual", language, entries, "")
        if settings.get("include_auto_captions"):
            auto_entries = automatic.get(language)
            if not auto_entries:
                warnings.append(
                    f"Subtitle track unavailable (auto, {language}): not offered by the source."
                )
            else:
                _fetch_track("auto", language, auto_entries, ".auto")
    return subtitle_files, warnings


# ==============================================================================
# PROVENANCE SIDECARS
# ==============================================================================

def _format_duration(seconds):
    try:
        total = int(float(seconds))
    except (TypeError, ValueError):
        return "unknown"
    if total < 0:
        total = 0
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _source_card_text(data):
    subtitle_lines = data.get("subtitle_files") or []
    warnings = data.get("warnings") or []
    lines = [
        "Resolve-Ready Downloader Source Card",
        f"Title: {data.get('title') or 'Unknown Title'}",
        f"Channel: {data.get('channel') or 'Unknown Channel'}",
        f"Date: {data.get('upload_date') or 'unknown'}",
        f"Duration: {_format_duration(data.get('duration'))}",
        f"URL: {data.get('source_url') or ''}",
        f"Output: {data.get('final_output_path') or ''}",
        f"Retained source: {data.get('retained_original_path') or 'none'}",
        f"Mode: {data.get('mode') or 'transcoded'}",
        f"Subtitles: {', '.join(subtitle_lines) if subtitle_lines else 'none'}",
        "Warnings: " + ("; ".join(warnings) if warnings else "none"),
    ]
    return "\n".join(lines) + "\n"


def write_sidecars(output_path, record):
    """Atomically write JSON and TXT sidecars beside a final output.

    Returns (json_path, txt_path, warnings). Never overwrites an existing file.
    Failures become warnings and are logged; they never fail the download.
    """
    stem = os.path.splitext(output_path)[0]
    json_path = stem + ".json"
    txt_path = stem + ".txt"
    warnings = []
    written_json = None
    written_txt = None

    if os.path.exists(json_path):
        warnings.append("JSON sidecar already exists and was not overwritten.")
        logger.log(f"Sidecar already exists; not overwriting: {json_path}")
    else:
        try:
            payload = dict(record)
            payload["schema_version"] = 1
            _atomic_write_text(
                json_path,
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            )
            written_json = json_path
        except Exception as exc:
            warnings.append(f"Could not write JSON sidecar: {exc}")
            logger.log_exception(f"Failed to write JSON sidecar '{json_path}'")

    if os.path.exists(txt_path):
        warnings.append("TXT sidecar already exists and was not overwritten.")
        logger.log(f"Sidecar already exists; not overwriting: {txt_path}")
    else:
        try:
            _atomic_write_text(txt_path, _source_card_text(record))
            written_txt = txt_path
        except Exception as exc:
            warnings.append(f"Could not write TXT sidecar: {exc}")
            logger.log_exception(f"Failed to write TXT sidecar '{txt_path}'")

    return written_json, written_txt, warnings
