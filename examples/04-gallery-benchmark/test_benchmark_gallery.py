"""Tests for benchmark parsing, summary and process control without Linux /proc."""

import contextlib
import io
from pathlib import Path
import sys
import tempfile
import time
import unittest

from benchmark_gallery import (
    GalleryLogs, ProcessSample, SystemMemory, kib_fields, meets_run_criteria,
    proc_cpu_seconds, read_process_sample, read_system_memory, run_benchmark,
    summarize_samples,
)


class ProcParsingTests(unittest.TestCase):
    def test_stat_name_may_contain_spaces_and_parentheses(self):
        fields = ["S"] + ["0"] * 20
        fields[11], fields[12] = "120", "30"
        stat = "123 (gallery name (test)) " + " ".join(fields)
        self.assertEqual(proc_cpu_seconds(stat, 100), 1.5)

    def test_kib_values_ignore_count_fields(self):
        self.assertEqual(kib_fields("Name:\tpython3\nVmRSS: 1024 kB\nThreads: 2\n"),
                         {"VmRSS": 1024})

    def test_system_memory_available_and_swap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "meminfo").write_text(
                "MemAvailable: 4096 kB\nSwapTotal: 2048 kB\nSwapFree: 1024 kB\n")
            self.assertEqual(read_system_memory(root), SystemMemory(4096, 1024))

    def test_disappearing_process_has_no_sample(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(read_process_sample(123, time.monotonic(), 0, Path(directory)))


class LogTests(unittest.TestCase):
    def test_partial_lines_and_no_paths_in_summary_fields(self):
        logs = GalleryLogs()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            logs.drain(io.BytesIO(b"2026 INFO art_mirror.app: Image pres"))
            self.assertEqual(logs.presentations, 0)
            logs.drain(io.BytesIO(
                b"ented: /private/a.jpg\n"
                b"2026 INFO art_mirror.app: Image presented: /private/b.jpg\n"
                b"2026 INFO art_mirror.app: Image presented: /private/b.jpg\n"
                b"2026 WARNING art_mirror.app: Image skipped: /private/broken.jpg\n"
                b"2026 INFO art_mirror.renderers.sdl_renderer: video=wayland renderer=opengl\n"
                b"2026 ERROR art_mirror.app: Renderer failure: test"), final=True)
        self.assertEqual(logs.presentations, 3)
        self.assertEqual(logs.changes, 1)
        self.assertEqual(logs.consecutive_repeats, 1)
        self.assertEqual(logs.invalid_images, 1)
        self.assertEqual(logs.errors, 1)
        self.assertEqual(logs.backend, "video=wayland renderer=opengl")


    def test_sdl3_backend_detection(self):
        logs = GalleryLogs()
        with contextlib.redirect_stdout(io.StringIO()):
            logs.drain(io.BytesIO(b"2026 INFO art_mirror.renderers.sdl3_renderer: video=kmsdrm renderer=opengl SDL=3.2.10\n"))
        self.assertEqual(logs.backend, "video=kmsdrm renderer=opengl SDL=3.2.10")


class SummaryTests(unittest.TestCase):
    def test_time_weighted_cpu_and_memory(self):
        memory = SystemMemory(512 * 1024, 0)
        samples = [
            ProcessSample(0, 0, 50 * 1024, 50 * 1024, memory, 0),
            ProcessSample(1, 0.2, 100 * 1024, 110 * 1024, memory, 1),
            ProcessSample(3, 0.3, 98 * 1024, 110 * 1024, memory, 1),
            ProcessSample(4, 0.5, 99 * 1024, 112 * 1024, memory, 2),
        ]
        result = summarize_samples(samples)
        self.assertEqual(result["sampled_cpu"]["all"]["mean_percent_one_core"], 12.5)
        self.assertEqual(result["sampled_cpu"]["presentation"]["mean_percent_one_core"], 20)
        self.assertEqual(result["sampled_cpu"]["no_presentation"]["mean_percent_one_core"], 5)
        self.assertEqual(result["rss_first_presentation_sample_mib"], 100)
        self.assertEqual(result["rss_min_mib"], 98)
        self.assertEqual(result["sampled_peak_rss_mib"], 112)

    def test_empty_samples_do_not_claim_zero_cpu(self):
        result = summarize_samples([])
        self.assertEqual(result["samples"], 0)
        self.assertIsNone(result["sampled_cpu"]["all"]["mean_percent_one_core"])
        self.assertIsNone(result["sampled_peak_rss_mib"])

    def test_run_criteria_reject_incomplete_failed_or_repeated_playback(self):
        report = {
            "reason": "duration_reached", "shutdown": "sigint", "child_exit_code": 130,
            "presentations": 51, "image_changes": 50, "error_logs": 0,
            "consecutive_repeats": 0, "sampled_cpu": {"all": {"sample_windows": 2}},
        }
        self.assertTrue(meets_run_criteria(report, 50))
        for key, value in (("reason", "child_exit"), ("shutdown", "sigkill"),
                           ("child_exit_code", 1), ("image_changes", 49),
                           ("consecutive_repeats", 1), ("error_logs", 1)):
            with self.subTest(key=key):
                self.assertFalse(meets_run_criteria(dict(report, **{key: value}), 50))


class ProcessControlTests(unittest.TestCase):
    @staticmethod
    def sample(pid, started, count):
        elapsed = time.monotonic() - started
        return ProcessSample(elapsed, elapsed * 0.05, 1024, 2048,
                             SystemMemory(8192, 0), count)

    @staticmethod
    def memory():
        return SystemMemory(8192, 0)

    def test_real_child_is_stopped_and_logs_counted(self):
        code = """
import signal, sys, time
signal.signal(signal.SIGINT, lambda *_: sys.exit(130))
for path in ('a', 'b', 'c'):
    print('2026 INFO art_mirror.app: Image presented: ' + path, flush=True)
time.sleep(30)
"""
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            report = run_benchmark(
                [sys.executable, "-c", code], None, 0.8, 0.1, Path(directory),
                sample_process=self.sample, system_memory=self.memory)
        self.assertEqual(report["image_changes"], 2)
        self.assertEqual(report["child_exit_code"], 130)
        self.assertTrue(meets_run_criteria(report, 2))

    def test_early_child_failure_is_not_a_completed_benchmark(self):
        code = "print('2026 ERROR art_mirror.app: Renderer failure: test'); raise SystemExit(1)"
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            report = run_benchmark(
                [sys.executable, "-c", code], None, 2, 0.1, Path(directory),
                sample_process=self.sample, system_memory=self.memory)
        self.assertEqual(report["reason"], "child_exit")
        self.assertEqual(report["child_exit_code"], 1)
        self.assertEqual(report["error_logs"], 1)
        self.assertFalse(meets_run_criteria(report, 0))


if __name__ == "__main__":
    unittest.main()
