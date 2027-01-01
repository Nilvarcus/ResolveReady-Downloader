import io
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from unittest import mock

import downloader
import editorial
import gui_app
import queue_store
import updater


class FormatSelectionTests(unittest.TestCase):
    def test_prefers_highest_video_at_or_below_target(self):
        info = {
            "formats": [
                {"format_id": "137", "height": 1080, "vcodec": "avc1", "acodec": "none", "tbr": 5000},
                {"format_id": "299", "height": 1080, "vcodec": "avc1", "acodec": "none", "fps": 60, "tbr": 4500},
                {"format_id": "315", "height": 2160, "vcodec": "av01", "acodec": "none", "tbr": 9000},
                {"format_id": "251", "height": None, "vcodec": "none", "acodec": "opus", "abr": 160},
            ]
        }
        selector, height = downloader._select_format(info, 1080)
        self.assertEqual(selector, "299+251")
        self.assertEqual(height, 1080)

    def test_falls_back_to_highest_available_video(self):
        info = {
            "formats": [
                {"format_id": "22", "height": 720, "vcodec": "avc1", "acodec": "mp4a", "tbr": 2000},
                {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a", "tbr": 800},
            ]
        }
        selector, height = downloader._select_format(info, 1080)
        self.assertEqual(selector, "22")
        self.assertEqual(height, 720)

    def test_prefers_combined_format_for_fallback_clients(self):
        info = {
            "formats": [
                {"format_id": "136", "height": 720, "vcodec": "avc1", "acodec": "none", "tbr": 1800},
                {"format_id": "140", "height": None, "vcodec": "none", "acodec": "mp4a", "abr": 130},
                {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a", "tbr": 600},
            ]
        }
        selector, height = downloader._select_format(info, 1080, prefer_combined=True)
        self.assertEqual(selector, "18")
        self.assertEqual(height, 360)

    def test_raises_when_no_media_format_exists(self):
        with self.assertRaisesRegex(ValueError, "No compatible"):
            downloader._select_format({"formats": [{"format_id": "251", "vcodec": "none", "acodec": "opus"}]}, 1080)

    def test_image_only_diagnostic_is_a_format_failure(self):
        self.assertTrue(downloader._is_format_error("Only images are available for download"))


class RuntimeDiscoveryTests(unittest.TestCase):
    def test_configured_runtime_directory_is_supported(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            runtime = os.path.join(temp_dir, "deno.exe")
            open(runtime, "wb").close()
            with mock.patch.dict(os.environ, {"YTDLP_JS_RUNTIME": temp_dir}, clear=False):
                self.assertEqual(downloader._find_js_runtime(), runtime)


class UpdaterTests(unittest.TestCase):
    def test_nightly_repository_uses_expected_download_endpoint(self):
        self.assertEqual(
            updater._repository_download_url(updater.NIGHTLY_REPOSITORY),
            "https://github.com/yt-dlp/yt-dlp-nightly-builds/releases/latest/download/yt-dlp",
        )

    def test_source_update_uses_pre_release_flag_for_nightly(self):
        completed = mock.Mock(stdout="nightly installed", stderr="")
        with mock.patch.object(updater.subprocess, "run", return_value=completed) as run, \
             mock.patch.object(updater, "_source_dependencies_ready", return_value=True):
            success, details = updater._run_source_pip_update(pre_release=True)

        self.assertTrue(success)
        self.assertIn("nightly installed", details)
        command = run.call_args.args[0]
        self.assertIn("--pre", command)
        self.assertEqual(command[-1], "yt-dlp[default]")

    def test_valid_zipapp_is_detected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "yt-dlp.zip")
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("yt_dlp/version.py", "__version__ = '2026.01.01'\n")
            self.assertTrue(updater._valid_zipapp(path))
            self.assertEqual(updater._read_zipapp_version(path), "2026.01.01")

    def test_corrupt_zipapp_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "yt-dlp.zip")
            with open(path, "wb") as file:
                file.write(b"not a zipapp")
            self.assertFalse(updater._valid_zipapp(path))


class HistoryTests(unittest.TestCase):
    def test_youtube_aliases_share_one_identity(self):
        urls = [
            "https://www.youtube.com/watch?v=abc123",
            "https://youtu.be/abc123?si=tracking",
            "https://www.youtube.com/shorts/abc123?list=playlist",
            "https://www.youtube.com/embed/abc123",
        ]
        identities = {downloader.get_download_identity(url) for url in urls}
        self.assertEqual(identities, {"youtube:abc123"})

    def test_history_matches_legacy_url_records(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            history_path = os.path.join(temp_dir, "download_history.json")
            with open(history_path, "w", encoding="utf-8") as file:
                file.write('[{"title": "Legacy", "url": "https://youtu.be/abc123"}]')
            record = downloader.get_download_history_record(
                "https://www.youtube.com/watch?v=abc123",
                temp_dir,
            )
            self.assertEqual(record["title"], "Legacy")

    def test_completed_history_is_atomic_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            info = {
                "id": "abc123",
                "extractor_key": "Youtube",
                "webpage_url": "https://www.youtube.com/watch?v=abc123",
                "title": "Example",
                "uploader": "Tester",
            }
            self.assertTrue(downloader.record_completed_download("ignored", temp_dir, info))
            self.assertFalse(downloader.record_completed_download("ignored", temp_dir, info))
            with open(os.path.join(temp_dir, "download_history.json"), encoding="utf-8") as file:
                records = json.load(file)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["status"], "completed")

    def test_corrupt_history_is_preserved_and_does_not_block_lookup(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            history_path = os.path.join(temp_dir, "download_history.json")
            with open(history_path, "w", encoding="utf-8") as file:
                file.write("not json")
            self.assertIsNone(
                downloader.get_download_history_record(
                    "https://example.com/video",
                    temp_dir,
                )
            )
            self.assertTrue(os.path.exists(history_path + ".invalid"))


class DownloaderFlowTests(unittest.TestCase):
    def test_download_inspects_formats_before_download_and_uses_final_filepath(self):
        class FakeYoutubeDL:
            calls = []

            def __init__(self, options):
                self.options = options
                FakeYoutubeDL.calls.append(options)

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def extract_info(self, url, download=False):
                if not download:
                    return {
                        "title": "Example",
                        "uploader": "Tester",
                        "webpage_url": url,
                        "formats": [
                            {"format_id": "137", "height": 1080, "vcodec": "avc1", "acodec": "none"},
                            {"format_id": "251", "height": None, "vcodec": "none", "acodec": "opus", "abr": 160},
                        ],
                    }
                filepath = self.options["test_filepath"]
                with open(filepath, "wb") as file:
                    file.write(b"merged")
                return {
                    "title": "Example",
                    "uploader": "Tester",
                    "webpage_url": url,
                    "filepath": filepath,
                }

        with tempfile.TemporaryDirectory() as temp_dir:
            ffmpeg = os.path.join(temp_dir, "ffmpeg.exe")
            open(ffmpeg, "wb").close()
            final_file = os.path.join(temp_dir, "merged.mp4")
            with mock.patch.object(downloader, "FFMPEG_PATH", ffmpeg), \
                 mock.patch.object(downloader.yt_dlp, "YoutubeDL", FakeYoutubeDL), \
                 mock.patch.object(downloader, "run_handbrake_conversion", return_value=True):
                original_init = FakeYoutubeDL.__init__

                def init_with_test_filepath(self, options):
                    options = dict(options)
                    options["test_filepath"] = final_file
                    original_init(self, options)

                with mock.patch.object(FakeYoutubeDL, "__init__", init_with_test_filepath):
                    result = downloader.download_youtube_video(
                        "https://example.com/video",
                        temp_dir,
                        resolution="1080p",
                    )

            self.assertTrue(result)
            self.assertTrue(any(call.get("format") == "137+251" for call in FakeYoutubeDL.calls))
            self.assertTrue(os.path.exists(os.path.join(temp_dir, "download_history.json")))

    def test_title_and_stage_callbacks_fire_in_expected_order(self):
        class FakeYoutubeDL:
            def __init__(self, options):
                self.options = options

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def extract_info(self, url, download=False):
                if not download:
                    return {
                        "title": "Example",
                        "uploader": "Tester",
                        "webpage_url": url,
                        "formats": [
                            {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a"},
                        ],
                    }
                filepath = self.options["test_filepath"]
                with open(filepath, "wb") as file:
                    file.write(b"merged")
                return {"title": "Example", "uploader": "Tester", "webpage_url": url, "filepath": filepath}

        with tempfile.TemporaryDirectory() as temp_dir:
            ffmpeg = os.path.join(temp_dir, "ffmpeg.exe")
            open(ffmpeg, "wb").close()
            final_file = os.path.join(temp_dir, "merged.mp4")
            titles = []
            stages = []
            original_init = FakeYoutubeDL.__init__

            def init_with_test_filepath(self, options):
                options = dict(options)
                options["test_filepath"] = final_file
                original_init(self, options)

            with mock.patch.object(downloader, "FFMPEG_PATH", ffmpeg), \
                 mock.patch.object(downloader.yt_dlp, "YoutubeDL", FakeYoutubeDL), \
                 mock.patch.object(FakeYoutubeDL, "__init__", init_with_test_filepath), \
                 mock.patch.object(downloader, "run_handbrake_conversion", return_value=True):
                result = downloader.download_youtube_video(
                    "https://example.com/video",
                    temp_dir,
                    title_callback=titles.append,
                    stage_callback=stages.append,
                )

            self.assertTrue(result)
            self.assertEqual(titles, ["Example"])
            self.assertEqual(stages, ["download", "encode"])


class ConversionHistoryTests(unittest.TestCase):
    def test_failed_conversion_does_not_create_history(self):
        class FakeYoutubeDL:
            def __init__(self, options):
                self.options = options

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def extract_info(self, url, download=False):
                if not download:
                    return {
                        "title": "Example",
                        "uploader": "Tester",
                        "webpage_url": url,
                        "formats": [
                            {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a"},
                        ],
                    }
                filepath = self.options["test_filepath"]
                with open(filepath, "wb") as file:
                    file.write(b"merged")
                return {"title": "Example", "uploader": "Tester", "webpage_url": url, "filepath": filepath}

        with tempfile.TemporaryDirectory() as temp_dir:
            ffmpeg = os.path.join(temp_dir, "ffmpeg.exe")
            open(ffmpeg, "wb").close()
            final_file = os.path.join(temp_dir, "merged.mp4")
            original_init = FakeYoutubeDL.__init__

            def init_with_test_filepath(self, options):
                options = dict(options)
                options["test_filepath"] = final_file
                original_init(self, options)

            with mock.patch.object(downloader, "FFMPEG_PATH", ffmpeg), \
                 mock.patch.object(downloader.yt_dlp, "YoutubeDL", FakeYoutubeDL), \
                 mock.patch.object(FakeYoutubeDL, "__init__", init_with_test_filepath), \
                 mock.patch.object(downloader, "run_handbrake_conversion", return_value=False):
                result = downloader.download_youtube_video("https://example.com/video", temp_dir)

            self.assertFalse(result)
            self.assertFalse(os.path.exists(os.path.join(temp_dir, "download_history.json")))


class QueueStoreTests(unittest.TestCase):
    def test_round_trip_save_and_load(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_path = os.path.join(temp_dir, "queue.json")
            items = [{
                "id": "item_1",
                "row": object(),
                "url": "https://example.com/video",
                "identity": "example:1",
                "resolution": "1080p",
                "output_dir": temp_dir,
                "status": "pending",
                "last_error": None,
                "added_at": "2026-01-01T00:00:00+00:00",
            }]
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                queue_store.save_queue(items)
                restored = queue_store.load_queue("1080p", temp_dir)
                self.assertEqual(len(restored), 1)
                self.assertEqual(restored[0]["url"], "https://example.com/video")
                self.assertNotIn("id", restored[0])
                self.assertNotIn("row", restored[0])
                leftovers = [n for n in os.listdir(temp_dir) if n.endswith(".tmp")]
                self.assertEqual(leftovers, [])

    def test_title_round_trips_and_legacy_entries_load_none(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_path = os.path.join(temp_dir, "queue.json")
            items = [{
                "url": "https://example.com/video",
                "identity": "example:1",
                "title": "Saved Title",
                "resolution": "1080p",
                "output_dir": temp_dir,
                "status": "done",
                "last_error": None,
                "added_at": "2026-01-01T00:00:00+00:00",
            }]
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                queue_store.save_queue(items)
                restored = queue_store.load_queue("1080p", temp_dir)
            self.assertEqual(restored[0]["title"], "Saved Title")

            legacy = {
                "version": 1,
                "items": [{"url": "https://example.com/old", "identity": "old", "status": "pending"}],
            }
            with open(queue_path, "w", encoding="utf-8") as file:
                json.dump(legacy, file)
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                restored = queue_store.load_queue("1080p", temp_dir)
            self.assertIsNone(restored[0]["title"])

    def test_processing_and_unknown_statuses_load_as_pending(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_path = os.path.join(temp_dir, "queue.json")
            payload = {
                "version": 1,
                "items": [
                    {"url": "https://example.com/a", "identity": "a", "status": "processing"},
                    {"url": "https://example.com/b", "identity": "b", "status": "bogus"},
                    {"url": "https://example.com/c", "identity": "c"},
                ],
            }
            with open(queue_path, "w", encoding="utf-8") as file:
                json.dump(payload, file)
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                restored = queue_store.load_queue("1080p", temp_dir)
            self.assertEqual([item["status"] for item in restored], ["pending"] * 3)
            self.assertTrue(all(item["resolution"] == "1080p" for item in restored))
            self.assertTrue(all(item["output_dir"] == temp_dir for item in restored))

    def test_duplicates_and_incomplete_entries_are_dropped(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_path = os.path.join(temp_dir, "queue.json")
            payload = {
                "version": 1,
                "items": [
                    {"url": "https://example.com/a", "identity": "a", "status": "done"},
                    {"url": "https://example.com/a-alias", "identity": "a", "status": "pending"},
                    {"url": "https://example.com/a", "identity": "a2", "status": "pending"},
                    {"url": "", "identity": "missing-url"},
                    {"url": "https://example.com/no-id"},
                ],
            }
            with open(queue_path, "w", encoding="utf-8") as file:
                json.dump(payload, file)
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                restored = queue_store.load_queue("1080p", temp_dir)
            self.assertEqual(len(restored), 1)
            self.assertEqual(restored[0]["identity"], "a")
            self.assertEqual(restored[0]["status"], "done")

    def test_corrupt_file_is_backed_up_and_returns_empty(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_path = os.path.join(temp_dir, "queue.json")
            with open(queue_path, "w", encoding="utf-8") as file:
                file.write("not json")
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                restored = queue_store.load_queue("1080p", temp_dir)
            self.assertEqual(restored, [])
            self.assertFalse(os.path.exists(queue_path))
            self.assertTrue(os.path.exists(queue_path + ".invalid"))


class HandBrakeTests(unittest.TestCase):
    def test_cancel_interrupts_silent_handbrake_and_removes_partial_output(self):
        class BlockingStdout:
            def __init__(self):
                self.closed = False

            def readline(self):
                while not self.closed:
                    time.sleep(0.05)
                return ""

            def close(self):
                self.closed = True

        class SilentProcess:
            def __init__(self, command, **kwargs):
                self.command = command
                self.stdout = BlockingStdout()
                self.terminated = False
                output_path = command[command.index("-o") + 1]
                with open(output_path, "wb") as output:
                    output.write(b"partial")

            def wait(self, timeout=None):
                return -1 if self.terminated else 0

            def terminate(self):
                self.terminated = True

            def kill(self):
                self.terminated = True

        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "source.webm")
            with open(source, "wb") as file:
                file.write(b"source")
            preset = os.path.join(temp_dir, "resolve_preset.json")
            handbrake = os.path.join(temp_dir, "HandBrakeCLI.exe")
            with open(preset, "w", encoding="utf-8") as file:
                file.write("{}")
            with open(handbrake, "wb") as file:
                file.write(b"binary")

            cancel_event = threading.Event()
            result = {}

            def run():
                result["value"] = downloader.run_handbrake_conversion(
                    source, temp_dir, cancel_event=cancel_event, use_nvenc=False
                )

            with mock.patch.object(downloader, "HANDBRAKE_CLI_PATH", handbrake), \
                 mock.patch.object(downloader, "HANDBRAKE_PRESET_FILE", preset), \
                 mock.patch.object(downloader.subprocess, "Popen", SilentProcess):
                worker = threading.Thread(target=run)
                worker.start()
                time.sleep(0.3)
                started = time.monotonic()
                cancel_event.set()
                worker.join(timeout=4)
                elapsed = time.monotonic() - started

            self.assertFalse(worker.is_alive())
            self.assertLess(elapsed, 2.5)
            self.assertFalse(result.get("value"))
            self.assertFalse(os.path.exists(os.path.join(temp_dir, "source_Handbraked.mp4")))

    def test_handbrake_output_is_decoded_and_source_removed(self):
        class FakeProcess:
            def __init__(self, command, **kwargs):
                self.command = command
                self.stdout = io.StringIO("Encoding: task 100.00 %\n")

            def wait(self, timeout=None):
                output_path = self.command[self.command.index("-o") + 1]
                with open(output_path, "wb") as output:
                    output.write(b"converted")
                return 0

            def terminate(self):
                return None

            def kill(self):
                return None

        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "source.webm")
            with open(source, "wb") as file:
                file.write(b"source")
            preset = os.path.join(temp_dir, "resolve_preset.json")
            handbrake = os.path.join(temp_dir, "HandBrakeCLI.exe")
            with open(preset, "w", encoding="utf-8") as file:
                file.write("{}")
            with open(handbrake, "wb") as file:
                file.write(b"binary")

            with mock.patch.object(downloader, "HANDBRAKE_CLI_PATH", handbrake), \
                 mock.patch.object(downloader, "HANDBRAKE_PRESET_FILE", preset), \
                 mock.patch.object(downloader.subprocess, "Popen", FakeProcess):
                result = downloader.run_handbrake_conversion(source, temp_dir, use_nvenc=False)

            self.assertTrue(result)
            self.assertFalse(os.path.exists(source))
            self.assertTrue(os.path.exists(os.path.join(temp_dir, "source_Handbraked.mp4")))


class EditorialTemplateTests(unittest.TestCase):
    def test_default_template_renders_title_and_id(self):
        meta = editorial.metadata_for_template(
            {"title": "My Clip", "id": "abc123", "uploader": "Chan"},
            "https://example.com/v",
            "1080p",
            1080,
        )
        self.assertEqual(
            editorial.render_base_name("{title} [{id}]", meta),
            "My Clip [abc123]",
        )

    def test_all_tokens_render_and_unknown_text_survives(self):
        meta = {
            "title": "Clip",
            "id": "id1",
            "channel": "Creator",
            "upload_date": "20260102",
            "resolution": "1080p",
        }
        rendered = editorial.render_template(
            "{title}_{id}_{channel}_{upload_date}_{resolution}",
            meta,
        )
        self.assertEqual(rendered, "Clip_id1_Creator_20260102_1080p")

    def test_sanitization_removes_invalid_chars_reserved_names_and_trailing_dots(self):
        self.assertEqual(
            editorial.sanitize_filename_component('Bad<>:"/\\|?*Name... '),
            "Bad_Name",
        )
        self.assertEqual(editorial.sanitize_filename_component("CON"), "_CON")
        self.assertEqual(editorial.sanitize_filename_component("nul.txt"), "_nul.txt")

    def test_long_title_truncates_but_retains_id(self):
        meta = {"title": "A" * 300, "id": "vid999"}
        name = editorial.render_base_name("{title} [{id}]", meta)
        self.assertLessEqual(len(name), editorial.MAX_FILENAME_LENGTH)
        self.assertIn("[vid999]", name)

    def test_filename_template_rejects_path_separators(self):
        self.assertIsNotNone(editorial.filename_template_error("{title}/{id}"))
        self.assertIsNotNone(editorial.filename_template_error("{title}\\{id}"))
        self.assertIsNone(editorial.filename_template_error("{title} [{id}]"))

    def test_folder_template_rejects_traversal_drive_unc_and_invalid_segments(self):
        for bad in ("..", "../x", "C:/Videos", "\\\\server\\share", "bad:name", "CON"):
            self.assertIsNotNone(editorial.folder_template_error(bad), bad)
        self.assertIsNone(editorial.folder_template_error("{channel}/{upload_date}"))

    def test_folder_render_sanitizes_metadata_segments(self):
        meta = {"title": "T", "id": "i", "channel": "A/B:C", "upload_date": "20260101", "resolution": "1080p"}
        self.assertEqual(editorial.render_folder("{channel}/{upload_date}", meta), "A_B_C/20260101")

    def test_collision_suffixes_avoid_existing_output_and_sidecars(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            first = editorial.reserve_unique_path(temp_dir, "Clip [id]_Handbraked.mp4", check_sidecars=True)
            open(first, "wb").close()
            open(os.path.join(temp_dir, "Clip [id]_Handbraked.txt"), "w").close()
            second = editorial.reserve_unique_path(temp_dir, "Clip [id]_Handbraked.mp4", check_sidecars=True)
            self.assertEqual(os.path.basename(first), "Clip [id]_Handbraked.mp4")
            self.assertEqual(os.path.basename(second), "Clip [id]_Handbraked_1.mp4")

    def test_same_title_different_id_produces_distinct_names(self):
        first = editorial.render_base_name(
            "{title} [{id}]", {"title": "Same", "id": "one"}
        )
        second = editorial.render_base_name(
            "{title} [{id}]", {"title": "Same", "id": "two"}
        )
        self.assertNotEqual(first, second)


class FakeYoutubeDLFactory:
    @staticmethod
    def build(info):
        class FakeYoutubeDL:
            calls = []

            def __init__(self, options):
                self.options = options
                FakeYoutubeDL.calls.append(options)

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def extract_info(self, url, download=False):
                if not download:
                    return dict(info)
                filepath = self.options["outtmpl"].replace("%(ext)s", "mp4")
                os.makedirs(os.path.dirname(filepath), exist_ok=True)
                with open(filepath, "wb") as file:
                    file.write(b"source-bytes")
                result = dict(info)
                result["filepath"] = filepath
                return result
        return FakeYoutubeDL


def _default_info(**overrides):
    info = {
        "id": "vid1",
        "extractor_key": "Generic",
        "webpage_url": "https://example.com/video",
        "title": "Example",
        "uploader": "Tester",
        "upload_date": "20260101",
        "duration": 65,
        "description": "Desc",
        "chapters": [],
        "thumbnail": "https://example.com/thumb.jpg",
        "formats": [
            {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a", "tbr": 600},
        ],
    }
    info.update(overrides)
    return info


def _fake_conversion(source, output_dir, *args, **kwargs):
    details = kwargs["details"]
    base = kwargs["output_base"]
    output = editorial.reserve_unique_path(
        output_dir, f"{base}_Handbraked.mp4", check_sidecars=True
    )
    with open(output, "wb") as file:
        file.write(b"converted")
    details.update(output_path=output, encoder="x264", error=None, cancelled=False)
    return True


def _run_flow(temp_dir, info, settings=None, probe_result=None,
              convert=None, cancel_event=None):
    FakeYoutubeDL = FakeYoutubeDLFactory.build(info)
    ffmpeg = os.path.join(temp_dir, "ffmpeg.exe")
    open(ffmpeg, "wb").close()
    outcome = {}
    convert_fn = convert or _fake_conversion
    probe = probe_result if probe_result is not None else {
        "hdr_risk": None, "audio_layouts": ["stereo"]
    }
    with mock.patch.object(downloader, "FFMPEG_PATH", ffmpeg), \
         mock.patch.object(downloader.yt_dlp, "YoutubeDL", FakeYoutubeDL), \
         mock.patch.object(editorial, "probe_media", return_value=probe), \
         mock.patch.object(downloader, "run_handbrake_conversion", side_effect=convert_fn) as hb:
        result = downloader.download_youtube_video(
            "https://example.com/video",
            temp_dir,
            resolution="1080p",
            editorial_options=settings,
            outcome_callback=lambda data: outcome.update(data),
            cancel_event=cancel_event,
        )
    return result, outcome, hb


class HdrDetectionTests(unittest.TestCase):
    def test_metadata_only_detection(self):
        info = _default_info()
        info["formats"][0]["dynamic_range"] = "HDR10"
        self.assertTrue(editorial.metadata_hdr_risk(info, "18"))
        self.assertFalse(editorial.metadata_hdr_risk(_default_info(), "18"))

    def test_probe_parses_ffmpeg_video_and_audio_lines(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ffmpeg = os.path.join(temp_dir, "ffmpeg.exe")
            open(ffmpeg, "wb").close()
            completed = mock.Mock(
                returncode=1,
                stdout="",
                stderr=(
                    "Stream #0:0: Video: hevc, yuv420p10le, bt2020nc, 3840x2160, smpte2084\n"
                    "Stream #0:1: Audio: aac, 48000 Hz, 5.1(side), fltp\n"
                ),
            )
            with mock.patch.object(editorial.subprocess, "run", return_value=completed):
                result = editorial.probe_media("input.mkv", ffmpeg)
            self.assertTrue(result["hdr_risk"])
            self.assertEqual(result["audio_layouts"], ["5.1"])

            completed_sdr = mock.Mock(
                returncode=1, stdout="",
                stderr="Stream #0:0: Video: h264, yuv420p, 1920x1080\n"
                       "Stream #0:1: Audio: aac, 48000 Hz, stereo\n",
            )
            with mock.patch.object(editorial.subprocess, "run", return_value=completed_sdr):
                result_sdr = editorial.probe_media("input.mp4", ffmpeg)
            self.assertFalse(result_sdr["hdr_risk"])

    def test_preserve_policy_skips_handbrake_and_records_hdr_preserved(self):
        info = _default_info()
        info["formats"][0]["dynamic_range"] = "HDR10"
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(temp_dir, info)
            self.assertTrue(result)
            self.assertEqual(outcome["mode"], "hdr_preserved")
            hb.assert_not_called()
            output = outcome["output_path"]
            self.assertTrue(os.path.exists(output))
            self.assertTrue(output.endswith(".mp4"))
            self.assertNotIn("_Handbraked", os.path.basename(output))
            self.assertTrue(outcome["warnings"])
            self.assertTrue(os.path.exists(outcome["sidecar_json"]))
            with open(os.path.join(temp_dir, "download_history.json"), encoding="utf-8") as file:
                history = json.load(file)
            self.assertEqual(history[0]["mode"], "hdr_preserved")
            self.assertTrue(history[0]["hdr_risk"])

    def test_transcode_policy_warns_but_succeeds(self):
        info = _default_info()
        settings = editorial.default_editorial_settings()
        settings["hdr_policy"] = editorial.HDR_POLICY_TRANSCODE_WARN
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(
                temp_dir, info, settings,
                probe_result={"hdr_risk": True, "audio_layouts": ["stereo"]},
            )
            self.assertTrue(result)
            hb.assert_called_once()
            self.assertEqual(outcome["mode"], "transcoded")
            self.assertTrue(outcome["hdr_risk"])
            self.assertTrue(any("HDR" in warning for warning in outcome["warnings"]))
            self.assertEqual(outcome["success"], True)

    def test_inconclusive_detection_converts_normally(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(
                temp_dir, _default_info(),
                probe_result={"hdr_risk": None, "audio_layouts": ["stereo"]},
            )
            self.assertTrue(result)
            hb.assert_called_once()
            self.assertFalse(outcome["hdr_risk"])
            self.assertEqual(outcome["mode"], "transcoded")


class SourceHandlingTests(unittest.TestCase):
    def test_keep_original_retains_original_and_removes_source(self):
        settings = editorial.default_editorial_settings()
        settings["keep_original"] = True
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(temp_dir, _default_info(), settings)
            self.assertTrue(result)
            original = outcome["original_path"]
            self.assertTrue(os.path.exists(original))
            self.assertIn("_original", os.path.basename(original))
            names = os.listdir(temp_dir)
            self.assertFalse(any("_source" in name for name in names), names)

    def test_keep_original_off_deletes_working_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(temp_dir, _default_info())
            self.assertTrue(result)
            names = os.listdir(temp_dir)
            self.assertFalse(any("_source" in name for name in names), names)
            self.assertIsNone(outcome["original_path"])

    def test_failed_conversion_retains_source_and_reports_path(self):
        def fail(source, output_dir, *args, **kwargs):
            kwargs["details"].update(error="boom", cancelled=False)
            return False
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(
                temp_dir, _default_info(), convert=fail
            )
            self.assertFalse(result)
            self.assertEqual(outcome["success"], False)
            original = outcome["original_path"]
            self.assertTrue(os.path.exists(original))
            self.assertIn("_original", os.path.basename(original))
            self.assertIn(original, outcome["error"])

    def test_cancelled_conversion_retains_source(self):
        def cancelled(source, output_dir, *args, **kwargs):
            kwargs["details"].update(error=None, cancelled=True)
            return False
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(
                temp_dir, _default_info(), convert=cancelled
            )
            self.assertFalse(result)
            self.assertTrue(os.path.exists(outcome["original_path"]))


class AudioPolicyTests(unittest.TestCase):
    def test_first_track_stereo_args(self):
        args = editorial.build_handbrake_audio_args(editorial.AUDIO_MODE_FIRST_STEREO)
        self.assertEqual(args[:6], ["--audio", "1", "--aencoder", "av_aac", "--mixdown", "stereo"])
        self.assertIn("320", args)

    def test_preserve_first_track_uses_source_layout(self):
        args = editorial.build_handbrake_audio_args(
            editorial.AUDIO_MODE_FIRST_PRESERVE, ["5.1"]
        )
        self.assertEqual(args[args.index("--mixdown") + 1], "5point1")

    def test_all_tracks_preserve_channels(self):
        args = editorial.build_handbrake_audio_args(
            editorial.AUDIO_MODE_ALL_PRESERVE, ["stereo", "5.1"]
        )
        self.assertEqual(args[args.index("--audio") + 1], "1,2")
        self.assertEqual(args[args.index("--mixdown") + 1], "stereo,5point1")

    def test_unsupported_preserve_layout_raises_actionable_error(self):
        with self.assertRaisesRegex(editorial.AudioLayoutError, "cannot preserve"):
            editorial.build_handbrake_audio_args(
                editorial.AUDIO_MODE_FIRST_PRESERVE, ["unknown"]
            )
        with self.assertRaisesRegex(editorial.AudioLayoutError, "Could not determine"):
            editorial.build_handbrake_audio_args(editorial.AUDIO_MODE_ALL_PRESERVE, [])

    def test_default_mode_passes_explicit_args_to_handbrake(self):
        class FakeProcess:
            def __init__(self, command, **kwargs):
                self.command = command
                self.stdout = io.StringIO("Encoding: task 100.00 %\n")

            def wait(self, timeout=None):
                output_path = self.command[self.command.index("-o") + 1]
                with open(output_path, "wb") as output:
                    output.write(b"converted")
                return 0

            def terminate(self):
                return None

            def kill(self):
                return None

        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "source.webm")
            open(source, "wb").close()
            preset = os.path.join(temp_dir, "resolve_preset.json")
            open(preset, "w", encoding="utf-8").write("{}")
            handbrake = os.path.join(temp_dir, "HandBrakeCLI.exe")
            open(handbrake, "wb").close()
            captured = {}

            def fake_popen(command, **kwargs):
                captured["command"] = command
                return FakeProcess(command, **kwargs)

            with mock.patch.object(downloader, "HANDBRAKE_CLI_PATH", handbrake), \
                 mock.patch.object(downloader, "HANDBRAKE_PRESET_FILE", preset), \
                 mock.patch.object(downloader.subprocess, "Popen", fake_popen):
                self.assertTrue(downloader.run_handbrake_conversion(
                    source, temp_dir, use_nvenc=False
                ))
            command = captured["command"]
            self.assertIn("--audio", command)
            self.assertEqual(command[command.index("--audio") + 1], "1")
            self.assertEqual(command[command.index("--mixdown") + 1], "stereo")

    def test_unsupported_audio_policy_fails_and_retains_source(self):
        settings = editorial.default_editorial_settings()
        settings["audio_mode"] = editorial.AUDIO_MODE_FIRST_PRESERVE
        with tempfile.TemporaryDirectory() as temp_dir:
            result, outcome, hb = _run_flow(
                temp_dir, _default_info(), settings,
                probe_result={"hdr_risk": None, "audio_layouts": ["unknown"]},
            )
            self.assertFalse(result)
            hb.assert_not_called()
            self.assertIn("cannot preserve", outcome["error"])
            self.assertTrue(os.path.exists(outcome["original_path"]))


class SubtitlePolicyTests(unittest.TestCase):
    def test_disabled_mode_makes_no_requests(self):
        get_fn = mock.Mock()
        info = {"subtitles": {"en": [{"ext": "vtt", "url": "http://x"}]}}
        files, warnings = editorial.download_subtitles(
            info, "/tmp/clip", {"download_subtitles": False}, http_get=get_fn
        )
        self.assertEqual((files, warnings), ([], []))
        get_fn.assert_not_called()

    def test_manual_and_auto_tracks_write_correct_srt_names(self):
        info = {
            "subtitles": {"en": [{"ext": "vtt", "url": "manual"}]},
            "automatic_captions": {"en": [{"ext": "json3", "url": "auto"}]},
        }
        vtt = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.500\nHello\n"
        json3 = json.dumps({
            "events": [{"tStartMs": 1000, "dDurationMs": 1000,
                        "segs": [{"utf8": "Auto"}]}]
        }).encode()
        def get_fn(url):
            return vtt if url == "manual" else json3
        with tempfile.TemporaryDirectory() as temp_dir:
            stem = os.path.join(temp_dir, "clip")
            settings = {
                "download_subtitles": True,
                "subtitle_languages": ["en"],
                "include_auto_captions": True,
            }
            files, warnings = editorial.download_subtitles(
                info, stem, settings, http_get=get_fn, sleep_fn=lambda _: None
            )
            self.assertEqual(warnings, [])
            self.assertEqual(
                [os.path.basename(path) for path in files],
                ["clip.en.srt", "clip.en.auto.srt"],
            )
            with open(files[0], encoding="utf-8") as file:
                self.assertIn("00:00:01,000 --> 00:00:02,500", file.read())
            with open(files[1], encoding="utf-8") as file:
                self.assertIn("00:00:01,000 --> 00:00:02,000", file.read())

    def test_429_retries_twice_then_only_warns(self):
        class RateLimited(Exception):
            code = 429
        get_fn = mock.Mock(side_effect=RateLimited("HTTP Error 429"))
        sleeps = []
        info = {"subtitles": {"en": [{"ext": "vtt", "url": "u"}]}}
        settings = {"download_subtitles": True, "subtitle_languages": ["en"]}
        with tempfile.TemporaryDirectory() as temp_dir:
            files, warnings = editorial.download_subtitles(
                info, os.path.join(temp_dir, "clip"), settings,
                http_get=get_fn, sleep_fn=sleeps.append,
            )
            self.assertEqual(get_fn.call_count, 3)
            self.assertEqual(sleeps, [1, 2])
            self.assertEqual(files, [])
            self.assertTrue(any("rate-limited" in warning for warning in warnings))

    def test_partial_subtitle_failure_warns_but_video_still_succeeds(self):
        info = _default_info()
        settings = editorial.default_editorial_settings()
        settings["download_subtitles"] = True
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(
                editorial, "download_subtitles",
                return_value=([], ["Subtitle track unavailable (manual, en)"]),
            ):
                result, outcome, hb = _run_flow(temp_dir, info, settings)
            self.assertTrue(result)
            self.assertEqual(outcome["success"], True)
            self.assertTrue(outcome["subtitle_unavailable"])
            self.assertTrue(any("Subtitle" in warning for warning in outcome["warnings"]))
            self.assertTrue(os.path.exists(outcome["output_path"]))


class SidecarHistoryTests(unittest.TestCase):
    def _record(self, output_path):
        return {
            "identity": "example:1",
            "source_url": "https://example.com/video",
            "title": "Example",
            "channel": "Tester",
            "upload_date": "20260101",
            "duration": 65,
            "selected_resolution": "1080p",
            "source_format": "18",
            "description": "Desc",
            "chapters": [],
            "thumbnail_url": "https://example.com/thumb.jpg",
            "final_output_path": output_path,
            "retained_original_path": None,
            "mode": "transcoded",
            "encoder": "x264",
            "audio_mode": "first_stereo",
            "subtitle_files": [],
            "warnings": [],
            "completion_timestamp": "2026-01-01T00:00:00+00:00",
            "hdr_risk": False,
        }

    def test_json_and_txt_sidecars_written_atomically_with_expected_fields(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = os.path.join(temp_dir, "Clip [id]_Handbraked.mp4")
            open(output, "wb").close()
            json_path, txt_path, warnings = editorial.write_sidecars(
                output, self._record(output)
            )
            self.assertEqual(warnings, [])
            self.assertTrue(os.path.exists(json_path))
            self.assertTrue(os.path.exists(txt_path))
            self.assertFalse([n for n in os.listdir(temp_dir) if n.endswith(".tmp")])
            with open(json_path, encoding="utf-8") as file:
                data = json.load(file)
            self.assertEqual(data["schema_version"], 1)
            for key in ("identity", "source_url", "title", "channel", "upload_date",
                        "duration", "selected_resolution", "source_format",
                        "description", "chapters", "thumbnail_url",
                        "final_output_path", "retained_original_path", "mode",
                        "encoder", "audio_mode", "subtitle_files", "warnings",
                        "completion_timestamp"):
                self.assertIn(key, data)
            with open(txt_path, encoding="utf-8") as file:
                text = file.read()
            self.assertIn("Title: Example", text)
            self.assertIn("Mode: transcoded", text)

    def test_sidecar_write_failure_adds_warning_without_failing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = os.path.join(temp_dir, "clip.mp4")
            open(output, "wb").close()
            original_write = editorial._atomic_write_text

            def fail_json(path, text):
                if path.endswith(".json"):
                    raise OSError("disk full")
                return original_write(path, text)

            with mock.patch.object(editorial, "_atomic_write_text", side_effect=fail_json):
                json_path, txt_path, warnings = editorial.write_sidecars(
                    output, self._record(output)
                )
            self.assertIsNone(json_path)
            self.assertTrue(os.path.exists(txt_path))
            self.assertTrue(any("JSON sidecar" in warning for warning in warnings))

    def test_legacy_history_loads_and_new_fields_deduplicate_by_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            history_path = os.path.join(temp_dir, "download_history.json")
            with open(history_path, "w", encoding="utf-8") as file:
                json.dump([{"title": "Legacy", "url": "https://example.com/legacy"}], file)
            self.assertEqual(
                downloader.get_download_history_record(
                    "https://example.com/legacy", temp_dir
                )["title"],
                "Legacy",
            )
            info = _default_info()
            details = {
                "output_path": os.path.join(temp_dir, "Example [vid1]_Handbraked.mp4"),
                "sidecar_json": os.path.join(temp_dir, "Example [vid1]_Handbraked.json"),
                "sidecar_txt": os.path.join(temp_dir, "Example [vid1]_Handbraked.txt"),
                "mode": "transcoded",
                "warnings": [],
                "subtitle_files": [],
                "original_path": None,
                "hdr_risk": False,
            }
            self.assertTrue(downloader.record_completed_download(
                "https://example.com/video", temp_dir, info, details=details
            ))
            self.assertFalse(downloader.record_completed_download(
                "https://example.com/video", temp_dir, info, details=details
            ))
            with open(history_path, encoding="utf-8") as file:
                records = json.load(file)
            matching = [r for r in records if r.get("identity") == "generic:vid1"]
            self.assertEqual(len(matching), 1)
            self.assertEqual(matching[0]["output_path"], details["output_path"])
            self.assertEqual(matching[0]["mode"], "transcoded")


class QueueSettingsEditorialTests(unittest.TestCase):
    def test_settings_defaults_and_invalid_values_sanitize(self):
        defaults = editorial.sanitize_editorial_settings({})
        self.assertEqual(defaults["filename_template"], "{title} [{id}]")
        self.assertEqual(defaults["folder_template"], "")
        self.assertEqual(defaults["audio_mode"], "first_stereo")
        self.assertFalse(defaults["download_subtitles"])
        self.assertEqual(defaults["subtitle_languages"], ["en"])
        self.assertFalse(defaults["include_auto_captions"])
        self.assertFalse(defaults["keep_original"])
        self.assertEqual(defaults["hdr_policy"], "preserve")

        sanitized = editorial.sanitize_editorial_settings({
            "filename_template": "bad/name",
            "folder_template": "../escape",
            "audio_mode": "bogus",
            "hdr_policy": "bogus",
            "subtitle_languages": "EN, fi, bad:lang",
        })
        self.assertEqual(sanitized["filename_template"], "{title} [{id}]")
        self.assertEqual(sanitized["folder_template"], "")
        self.assertEqual(sanitized["audio_mode"], "first_stereo")
        self.assertEqual(sanitized["hdr_policy"], "preserve")
        self.assertEqual(sanitized["subtitle_languages"], ["en", "fi"])

    def test_settings_persistence_round_trip(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings_path = os.path.join(temp_dir, "settings.json")
            with mock.patch.object(gui_app, "SETTINGS_FILE", settings_path):
                gui_app.save_settings(
                    temp_dir, "1080p", 90,
                    editorial_settings={
                        "filename_template": "{id} {title}",
                        "folder_template": "{channel}",
                        "audio_mode": "all_preserve",
                        "download_subtitles": True,
                        "subtitle_languages": ["en", "fi"],
                        "include_auto_captions": True,
                        "keep_original": True,
                        "hdr_policy": "transcode_warn",
                    },
                )
                loaded = gui_app.load_settings()
            self.assertEqual(loaded["editorial_settings"]["filename_template"], "{id} {title}")
            self.assertEqual(loaded["editorial_settings"]["folder_template"], "{channel}")
            self.assertEqual(loaded["editorial_settings"]["audio_mode"], "all_preserve")
            self.assertEqual(loaded["editorial_settings"]["subtitle_languages"], ["en", "fi"])
            self.assertTrue(loaded["editorial_settings"]["keep_original"])
            self.assertEqual(loaded["editorial_settings"]["hdr_policy"], "transcode_warn")
            self.assertEqual(loaded["stall_timeout_seconds"], 90)

    def test_per_item_snapshots_are_isolated_and_warnings_persist(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_path = os.path.join(temp_dir, "queue.json")
            first_options = editorial.default_editorial_settings()
            first_options["keep_original"] = True
            second_options = editorial.default_editorial_settings()
            second_options["hdr_policy"] = "transcode_warn"
            items = [
                {
                    "url": "https://example.com/a", "identity": "a",
                    "resolution": "1080p", "output_dir": temp_dir,
                    "status": "done", "warnings": ["Subtitle track unavailable"],
                    "output_path": os.path.join(temp_dir, "A [a]_Handbraked.mp4"),
                    "mode": "transcoded", "editorial_options": first_options,
                },
                {
                    "url": "https://example.com/b", "identity": "b",
                    "resolution": "1080p", "output_dir": temp_dir,
                    "status": "pending", "editorial_options": second_options,
                },
            ]
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                queue_store.save_queue(items)
                with open(queue_path, encoding="utf-8") as file:
                    payload = json.load(file)
                restored = queue_store.load_queue("1080p", temp_dir)
            self.assertEqual(payload["version"], 2)
            self.assertEqual(restored[0]["editorial_options"]["keep_original"], True)
            self.assertEqual(restored[1]["editorial_options"]["hdr_policy"], "transcode_warn")
            self.assertEqual(restored[0]["warnings"], ["Subtitle track unavailable"])
            self.assertEqual(restored[0]["output_path"], items[0]["output_path"])
            self.assertEqual(restored[0]["status"], "done")
            self.assertEqual(restored[1]["status"], "pending")

    def test_queue_version_1_migrates_to_default_editorial_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_path = os.path.join(temp_dir, "queue.json")
            legacy = {
                "version": 1,
                "items": [{
                    "url": "https://example.com/old",
                    "identity": "old",
                    "status": "pending",
                    "title": "Legacy",
                }],
            }
            with open(queue_path, "w", encoding="utf-8") as file:
                json.dump(legacy, file)
            with mock.patch.object(queue_store, "QUEUE_FILE", queue_path):
                restored = queue_store.load_queue("1080p", temp_dir)
                queue_store.save_queue(restored)
                with open(queue_path, encoding="utf-8") as file:
                    saved = json.load(file)
            self.assertEqual(saved["version"], 2)
            self.assertEqual(
                restored[0]["editorial_options"],
                editorial.default_editorial_settings(),
            )
            self.assertEqual(restored[0]["warnings"], [])
            self.assertFalse(restored[0]["hdr_risk"])

if __name__ == "__main__":
    unittest.main()
