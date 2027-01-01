# ==============================================================================
# PERSISTENT QUEUE STORE
# ==============================================================================
# Headless persistence for the download queue (no Tk imports, unit-testable).
# Every item added to the queue is written to STATE_DIR/queue.json immediately
# so closing, crashing, or killing the app mid-download restores the queue.
import copy
import datetime
import json
import os
import shutil
import sys
import tempfile
import threading

import editorial
import logger

if getattr(sys, 'frozen', False):
    STATE_DIR = os.path.dirname(sys.executable)
else:
    STATE_DIR = os.path.dirname(os.path.abspath(__file__))

QUEUE_FILE = os.path.join(STATE_DIR, "queue.json")

QUEUE_VERSION = 2
VALID_STATUSES = ("pending", "done", "error", "cancelled", "skipped")
PERSISTED_FIELDS = (
    "url",
    "identity",
    "title",
    "resolution",
    "output_dir",
    "status",
    "last_error",
    "added_at",
    # Editorial workflow additions (queue format version 2).
    "editorial_options",
    "warnings",
    "output_path",
    "sidecar_json",
    "sidecar_txt",
    "mode",
    "original_path",
    "subtitle_files",
    "hdr_risk",
)

_QUEUE_LOCK = threading.RLock()


def _backup_invalid_queue(queue_path):
    """Move a malformed queue file aside so the app can start empty."""
    if not os.path.exists(queue_path):
        return
    backup_path = f"{queue_path}.invalid"
    counter = 1
    while os.path.exists(backup_path):
        backup_path = f"{queue_path}.invalid_{counter}"
        counter += 1
    try:
        shutil.move(queue_path, backup_path)
    except OSError as exc:
        logger.log(f"Could not preserve invalid queue file '{queue_path}': {exc}")
        try:
            os.remove(queue_path)
        except OSError:
            pass


def _clean_string_list(value):
    if not isinstance(value, list):
        return []
    cleaned = []
    for item in value:
        if item is None:
            continue
        text = str(item).strip()
        if text:
            cleaned.append(text)
    return cleaned


def _sanitize_item_fields(source):
    """Extract and sanitize all persisted fields from a raw item dict."""
    entry = {}
    for field in PERSISTED_FIELDS:
        if field == "status":
            status = source.get("status") or "pending"
            if status == "processing":
                status = "pending"
            if status not in VALID_STATUSES:
                status = "pending"
            entry[field] = status
        elif field == "last_error":
            value = source.get("last_error")
            entry[field] = str(value) if value is not None else None
        elif field == "title":
            value = source.get("title")
            entry[field] = str(value) if value else None
        elif field == "editorial_options":
            entry[field] = editorial.sanitize_editorial_settings(source.get(field))
        elif field == "warnings":
            entry[field] = _clean_string_list(source.get(field))
        elif field == "subtitle_files":
            entry[field] = _clean_string_list(source.get(field))
        elif field == "hdr_risk":
            entry[field] = bool(source.get(field))
        elif field in ("output_path", "sidecar_json", "sidecar_txt",
                       "mode", "original_path"):
            value = source.get(field)
            entry[field] = str(value) if value else None
        else:
            value = source.get(field)
            entry[field] = value if value is not None else ""
    return entry


def save_queue(items):
    """Atomically persist the queue items to queue.json.

    Safe to call from worker threads. UI handles (row/id) are never persisted.
    """
    queue_path = QUEUE_FILE
    state_dir = os.path.dirname(queue_path) or "."
    saved_items = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        entry = _sanitize_item_fields(item)
        if not entry.get("url") or not entry.get("identity"):
            continue
        if not entry.get("added_at"):
            entry["added_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        saved_items.append(entry)

    payload = {
        "version": QUEUE_VERSION,
        "saved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "items": saved_items,
    }

    with _QUEUE_LOCK:
        temporary_path = None
        try:
            os.makedirs(state_dir, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode='w', encoding='utf-8', suffix='.tmp',
                prefix='.queue-', dir=state_dir, delete=False,
            ) as temporary_file:
                temporary_path = temporary_file.name
                json.dump(payload, temporary_file, indent=4, ensure_ascii=False)
                temporary_file.write("\n")
            os.replace(temporary_path, queue_path)
            temporary_path = None
        except Exception as exc:
            logger.log(f"Failed to save queue '{queue_path}': {exc}")
        finally:
            if temporary_path:
                try:
                    if os.path.exists(temporary_path):
                        os.remove(temporary_path)
                except OSError:
                    pass


def load_queue(default_resolution, default_output_dir):
    """Load sanitized queue items, or [] when the file is missing/invalid.

    Queue version 1 files are accepted; entries missing editorial fields adopt
    the current defaults and persist those snapshots the next time the queue is
    saved.
    """
    queue_path = QUEUE_FILE
    with _QUEUE_LOCK:
        if not os.path.exists(queue_path):
            return []
        try:
            with open(queue_path, 'r', encoding='utf-8') as queue_file:
                data = json.load(queue_file)
            if not isinstance(data, dict):
                raise ValueError("queue file must contain a JSON object")
            raw_items = data.get("items")
            if not isinstance(raw_items, list):
                raise ValueError("queue items must be a JSON array")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            _backup_invalid_queue(queue_path)
            logger.log(f"Could not read queue file '{queue_path}': {exc}")
            return []

    restored = []
    seen_identities = set()
    seen_urls = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        url = raw.get("url")
        identity = raw.get("identity")
        if not isinstance(url, str) or not url.strip():
            continue
        if not isinstance(identity, str) or not identity.strip():
            continue
        url = url.strip()
        identity = identity.strip()
        if identity in seen_identities or url in seen_urls:
            continue

        status = raw.get("status")
        if not isinstance(status, str) or status not in VALID_STATUSES:
            status = "pending"
        if status == "processing":
            status = "pending"

        resolution = raw.get("resolution")
        if not isinstance(resolution, str) or not resolution.strip():
            resolution = default_resolution
        output_dir = raw.get("output_dir")
        if not isinstance(output_dir, str) or not output_dir.strip():
            output_dir = default_output_dir

        title = raw.get("title")
        if title is not None:
            title = str(title).strip() or None

        added_at = raw.get("added_at")
        if not isinstance(added_at, str) or not added_at.strip():
            added_at = None

        entry = _sanitize_item_fields({
            "url": url,
            "identity": identity,
            "title": title,
            "resolution": resolution,
            "output_dir": output_dir,
            "status": status,
            "last_error": raw.get("last_error"),
            "added_at": added_at,
            "editorial_options": raw.get("editorial_options"),
            "warnings": raw.get("warnings"),
            "output_path": raw.get("output_path"),
            "sidecar_json": raw.get("sidecar_json"),
            "sidecar_txt": raw.get("sidecar_txt"),
            "mode": raw.get("mode"),
            "original_path": raw.get("original_path"),
            "subtitle_files": raw.get("subtitle_files"),
            "hdr_risk": raw.get("hdr_risk"),
        })
        # Keep a deep copy so callers cannot mutate shared default structures.
        entry["editorial_options"] = copy.deepcopy(entry["editorial_options"])
        seen_identities.add(identity)
        seen_urls.add(url)
        restored.append(entry)
    return restored
