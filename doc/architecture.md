# Architecture

## High-level components

```text
+-----------------------+
| gui_app.py            |
| CustomTkinter UI      |
| queue and settings    |
+-----------+-----------+
            |
            | calls after updater readiness
            v
+-----------------------+       +----------------------+
| downloader.py         |------>| updater.py           |
| yt-dlp + FFmpeg       |       | nightly/stable setup |
| HandBrake + history  |       +----------------------+
+-----------+-----------+
            |
            v
+-----------------------+       +----------------------+
| yt-dlp / yt-dlp-ejs  |       | HandBrakeCLI.exe     |
| Deno or Node.js       |       | assets/resolve_preset.json  |
+-----------------------+       +----------------------+
```

`logger.py` is used by all major components and writes diagnostics to `error.log`.

## Application startup

1. `gui_app.py` imports the lightweight updater, logger, and queue_store modules.
2. The main window and controls are created.
3. The download button starts disabled.
4. Saved `queue.json` items are restored into rows with their prior statuses (in-flight `processing` items become `pending`). Nothing starts downloading automatically.
5. A background updater thread checks yt-dlp.
6. The updater tries nightly first and verifies that the package is usable.
7. If nightly fails, source mode tries stable pip dependencies or frozen mode verifies/installs a stable zipapp.
8. The updater completion callback receives a success flag and optional error message.
9. Only after success does the GUI import `downloader.py` and enable the download button.

This order prevents the GUI from importing an absent or broken yt-dlp package.

## Queue lifecycle

Each queue item contains an ID, URL, identity, title, resolution, output directory, status, UI row, last error, and added time. `queue_store.py` persists URL, identity, title, resolution, output directory, status, last error, and added time to `queue.json`; UI handles are never persisted. Legacy entries without a title load with `title: null` and display their URL.

The normal state sequence is:

```text
pending -> processing -> done
                    -> error
                    -> cancelled
                    -> skipped
```

Important rules:

- Only one queue item is processed at a time.
- Queue mutations and status transitions trigger an atomic save to `queue.json`.
- Each row displays the persisted title when known, falling back to the URL, along with its own progress bar and `Downloading N%` / `Encoding N%` label. The header shows summary counts for total items plus pending, done, and failed counts.
- Restored `processing` items load as `pending`; the app never auto-starts restored items.
- **Continue** (queue header) starts or resumes pending items. It is enabled only when idle with at least one pending item.
- **Skip** abandons only the active item (orange `skipped` status) and the loop continues.
- **Cancel** stops the whole queue: the active item becomes `cancelled` and remaining pending items stay pending for Continue.
- A stall watchdog marks an item `error` if no progress callback fires within `stall_timeout_seconds` (default 120) and the loop moves on.
- Window close rewrites any in-flight `processing` item to `pending` before saving and aborting.
- The active item cannot be removed until it finishes or is skipped/cancelled.
- Any non-processing item can be removed individually. Done, failed, cancelled, and skipped items can be cleared together with **Clear**.
- **Undo** restores the most recent Clear at the original positions from an in-memory snapshot. The snapshot is available only until the next queue mutation (add, remove, retry, reorder, or another clear) or restart.
- `error`, `cancelled`, and `skipped` rows can be retried individually with the row's retry button. `Retry failed (N)` retries all and only `error` items. Retrying resets an item to `pending`, clears its `last_error`, and resumes processing when the queue is idle.
- `pending` rows can be reordered with ▲/▼. Reorder swaps adjacent entries in the queue array and is persisted to `queue.json`, so the new order survives restart.
- A warning button exposes the captured error for failed items.
- Restoring the queue does not re-run the download-history check.

## Threading model

Tkinter widgets must be changed on the Tk main thread. Long-running work must not block that thread.

The application uses:

- A worker thread for updater work.
- A worker thread for playlist expansion.
- A worker thread for sequential queue processing.
- A short-lived per-item stall watchdog thread.
- A `queue.Queue` event bridge for worker-to-UI callbacks.
- A queue lock protecting shared queue state.

Workers report status and progress by placing callbacks into the UI event queue. A periodic Tk callback drains that queue and updates widgets safely. During processing, `downloader.py` reports the video title once after metadata inspection, then the `download` and `encode` stages; these title and stage callbacks, along with progress updates, flow through the UI event queue to the active row. Title updates are also persisted to `queue.json`.

## Downloader boundaries

`downloader.py` deliberately separates yt-dlp and HandBrake:

1. yt-dlp extracts metadata and downloads/merges the media (with network socket/retry timeouts so silent stalls raise instead of hanging).
2. The yt-dlp context closes.
3. The final merged filepath is located.
4. HandBrakeCLI converts that file; its output is read through a reader thread with a timed queue loop so Cancel/Skip/stall aborts are honored within about a second.

Keeping HandBrake outside yt-dlp's context avoids mixing network cleanup, media post-processing, and a second subprocess in one yt-dlp operation.

## Filesystem conventions

In source mode, resources and runtime state resolve relative to the project file.

In frozen mode:

- Bundled read-only resources resolve through `sys._MEIPASS`.
- User-writable state resolves beside `sys.executable`.
- The active yt-dlp zipapp is beside the executable.

This distinction matters when diagnosing a package that appears to update in one folder while the application is running from another.

## Error flow

1. yt-dlp warnings and errors are collected by `_YtDlpLogger`.
2. Recoverable attempt diagnostics are kept out of the main error display.
3. The downloader classifies 403, unavailable-format, runtime, FFmpeg, and general failures.
4. The final actionable message is sent to the GUI callback.
5. The full technical context is written to `error.log`.
6. The queue item stores the last meaningful error and changes to `error`.

The log is append-only unless the user clears it from the Error Log window, so older failures may remain visible.
