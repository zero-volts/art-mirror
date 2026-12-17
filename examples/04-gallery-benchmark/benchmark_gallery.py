"""Measure the real Art Mirror process on Linux without changing production code."""

import argparse
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import tempfile
import time


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = PROJECT_ROOT / "src"
sys.path.insert(0, str(SOURCE_ROOT))

from art_mirror.config import ConfigError, load_config
from art_mirror.geometry import SUPPORTED_ROTATIONS


def positive_seconds(value):
    try:
        number = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected a positive finite number") from error
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Expected a positive finite number")
    return number


def nonnegative_integer(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected a non-negative integer") from error
    if number < 0:
        raise argparse.ArgumentTypeError("Expected a non-negative integer")
    return number


def proc_cpu_seconds(stat, clock_ticks):
    """Read utime/stime after the parenthesized process name in /proc/PID/stat."""
    fields = stat.rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / clock_ticks


def kib_fields(text):
    values = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        parts = value.split()
        if len(parts) == 2 and parts[1] == "kB":
            values[key] = int(parts[0])
    return values


@dataclass(frozen=True)
class SystemMemory:
    available_kib: int
    swap_used_kib: int


@dataclass(frozen=True)
class ProcessSample:
    elapsed: float
    cpu_seconds: float
    rss_kib: int
    peak_rss_kib: int
    memory: SystemMemory
    presentations: int


def read_system_memory(proc_root=Path("/proc")):
    values = kib_fields((proc_root / "meminfo").read_text())
    return SystemMemory(values["MemAvailable"], values["SwapTotal"] - values["SwapFree"])


def read_process_sample(pid, started, presentations, proc_root=Path("/proc")):
    directory = proc_root / str(pid)
    try:
        cpu = proc_cpu_seconds((directory / "stat").read_text(), os.sysconf("SC_CLK_TCK"))
        status = kib_fields((directory / "status").read_text())
        if "VmRSS" not in status or "VmHWM" not in status:
            return None  # The process may have exited and become a zombie.
        return ProcessSample(time.monotonic() - started, cpu, status["VmRSS"],
                             status["VmHWM"], read_system_memory(proc_root), presentations)
    except (FileNotFoundError, ProcessLookupError):
        return None


class GalleryLogs:
    """Count confirmed presentations from the production application's logs."""

    def __init__(self):
        self.presentations = 0
        self.changes = 0
        self.consecutive_repeats = 0
        self.invalid_images = 0
        self.errors = 0
        self.backend = None
        self._last_path = None
        self._partial = b""

    def drain(self, reader, *, final=False):
        data = self._partial + reader.read()
        lines = data.split(b"\n")
        self._partial = lines.pop()
        if final and self._partial:
            lines.append(self._partial)
            self._partial = b""
        for line in lines:
            message = line.decode("utf-8", errors="replace")
            print(message, flush=True)
            marker = " INFO art_mirror.app: Image presented: "
            if marker in message:
                path = message.split(marker, 1)[1]
                self.presentations += 1
                if self._last_path is not None:
                    if path == self._last_path:
                        self.consecutive_repeats += 1
                    else:
                        self.changes += 1
                self._last_path = path
            elif " WARNING art_mirror.app: Image skipped: " in message:
                self.invalid_images += 1
            elif " ERROR " in message or " CRITICAL " in message:
                self.errors += 1
            elif any(f" INFO art_mirror.renderers.{module}: video=" in message
                     for module in ("sdl_renderer", "sdl3_renderer")):
                self.backend = "video=" + message.split(": video=", 1)[1]


def mib(kib):
    return round(kib / 1024, 2)


def summarize_samples(samples):
    """Report sampled process memory and time-weighted CPU percentages."""
    groups = {"all": [0.0, 0.0, 0], "presentation": [0.0, 0.0, 0],
              "no_presentation": [0.0, 0.0, 0]}
    for previous, current in zip(samples, samples[1:]):
        wall = current.elapsed - previous.elapsed
        cpu = current.cpu_seconds - previous.cpu_seconds
        if wall <= 0 or cpu < 0:
            continue
        group = ("presentation" if current.presentations > previous.presentations
                 else "no_presentation")
        for key in ("all", group):
            groups[key][0] += cpu
            groups[key][1] += wall
            groups[key][2] += 1
    cpu = {
        key: {"mean_percent_one_core": round(100 * used / wall, 3) if wall else None,
              "sample_windows": count, "seconds": round(wall, 3)}
        for key, (used, wall, count) in groups.items()
    }
    # Samples before the first confirmed presentation are startup samples.
    steady = [sample for sample in samples if sample.presentations > 0]
    return {
        "samples": len(samples),
        "sampled_cpu": cpu,
        "rss_first_presentation_sample_mib": mib(steady[0].rss_kib) if steady else None,
        "rss_last_sample_mib": mib(samples[-1].rss_kib) if samples else None,
        "rss_min_mib": mib(min(s.rss_kib for s in steady)) if steady else None,
        "rss_max_mib": mib(max(s.rss_kib for s in steady)) if steady else None,
        "sampled_peak_rss_mib": mib(max(s.peak_rss_kib for s in samples)) if samples else None,
        "min_system_available_mib": mib(min(s.memory.available_kib for s in samples)) if samples else None,
        "max_system_swap_used_mib": mib(max(s.memory.swap_used_kib for s in samples)) if samples else None,
    }


def stop_child(child):
    """Request graceful SIGINT exit before escalating only if necessary."""
    if child.poll() is not None:
        return "already_exited"
    for signum, timeout, name in (
            (signal.SIGINT, 5, "sigint"), (signal.SIGTERM, 3, "sigterm"),
            (signal.SIGKILL, 3, "sigkill")):
        try:
            child.send_signal(signum)
            child.wait(timeout=timeout)
            return name
        except subprocess.TimeoutExpired:
            continue
        except ProcessLookupError:
            child.wait()
            return name
    raise RuntimeError("Gallery process did not exit after SIGKILL")


def run_benchmark(command, environment, duration, period, directory,
                  *, sample_process=read_process_sample, system_memory=read_system_memory):
    """Manage a child process, sample it periodically, and always attempt cleanup."""
    logs = GalleryLogs()
    samples = []
    reason = "child_exit"
    log_path = directory / "gallery.log"
    before = system_memory()
    with log_path.open("wb") as writer, log_path.open("rb") as reader:
        started = time.monotonic()
        child = subprocess.Popen(command, env=environment, stdout=writer,
                                 stderr=subprocess.STDOUT, cwd=PROJECT_ROOT)
        try:
            deadline = started + duration
            while True:
                logs.drain(reader)
                sample = sample_process(child.pid, started, logs.presentations)
                if sample is not None:
                    samples.append(sample)
                if child.poll() is not None:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    reason = "duration_reached"
                    break
                try:
                    child.wait(timeout=min(period, remaining))
                except subprocess.TimeoutExpired:
                    pass
        except KeyboardInterrupt:
            reason = "interrupted"
            # Terminal Ctrl+C also reaches the child in the same process group.
            # Allow it to finish handling that signal before sending another.
            try:
                child.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                pass
        finally:
            elapsed = time.monotonic() - started
            shutdown = stop_child(child)
            logs.drain(reader, final=True)
    after = system_memory()
    return {
        "reason": reason, "elapsed_seconds": round(elapsed, 3),
        "child_exit_code": child.returncode, "shutdown": shutdown,
        "backend": logs.backend, "presentations": logs.presentations,
        "image_changes": logs.changes, "consecutive_repeats": logs.consecutive_repeats,
        "invalid_images": logs.invalid_images, "error_logs": logs.errors,
        "system_available_before_mib": mib(before.available_kib),
        "system_available_after_mib": mib(after.available_kib),
        "system_swap_before_mib": mib(before.swap_used_kib),
        "system_swap_after_mib": mib(after.swap_used_kib),
        **summarize_samples(samples),
    }


def meets_run_criteria(report, minimum_changes):
    return (report["reason"] == "duration_reached"
            and report["shutdown"] == "sigint"
            and report["child_exit_code"] == 130
            and report["error_logs"] == 0
            and report["presentations"] > 0
            and report["image_changes"] >= minimum_changes
            and report["consecutive_repeats"] == 0
            and report["sampled_cpu"]["all"]["sample_windows"] > 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "config.json")
    parser.add_argument("--duration", type=positive_seconds, default=120.0)
    parser.add_argument("--interval", type=positive_seconds,
                        help="Temporary interval override; original configuration is untouched")
    parser.add_argument("--sample-period", type=positive_seconds, default=1.0)
    parser.add_argument("--min-changes", type=nonnegative_integer, default=0)
    parser.add_argument("--rotation", type=int, choices=SUPPORTED_ROTATIONS, default=0)
    parser.add_argument("--windowed", action="store_true")
    parser.add_argument("--renderer", choices=("sdl2", "sdl3"), default="sdl2")
    parser.add_argument("--report", type=Path, help="Optional new JSON summary file (no image paths)")
    args = parser.parse_args(argv)
    if sys.platform != "linux" or not Path("/proc/meminfo").is_file():
        parser.error("Linux with /proc is required for real resource measurements")
    if args.windowed and args.rotation:
        parser.error("--rotation requires fullscreen")
    if args.sample_period < 0.2 or args.sample_period >= args.duration:
        parser.error("--sample-period must be at least 0.2 seconds and shorter than --duration")
    if args.report and args.report.exists():
        parser.error("--report already exists; choose a new filename")
    try:
        config = load_config(args.config)
    except ConfigError as error:
        parser.error(str(error))
    effective = asdict(config)
    effective["images_directory"] = str(config.images_directory)
    if args.interval is not None:
        effective["interval_seconds"] = args.interval

    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(SOURCE_ROOT)
    try:
        with tempfile.TemporaryDirectory(prefix="art-mirror-benchmark-") as temporary:
            directory = Path(temporary)
            config_path = directory / "config.json"
            config_path.write_text(json.dumps(effective), encoding="utf-8")
            command = [sys.executable, "-m", "art_mirror", "--config", str(config_path),
                       "--rotation", str(args.rotation), "--renderer", args.renderer]
            if args.windowed:
                command.append("--windowed")
            print(f"Benchmark: duration={args.duration:g}s interval={effective['interval_seconds']:g}s "
                  f"sample={args.sample_period:g}s min_changes={args.min_changes}", flush=True)
            report = run_benchmark(command, environment, args.duration, args.sample_period, directory)
        report.update({
            "platform": platform.machine(), "kernel": platform.release(),
            "python": platform.python_version(), "requested_duration_seconds": args.duration,
            "sample_period_seconds": args.sample_period, "required_changes": args.min_changes,
            "configuration": {key: value for key, value in effective.items() if key != "images_directory"},
            "rotation": args.rotation, "windowed": args.windowed, "renderer": args.renderer,
            "run_criteria_met": meets_run_criteria(report, args.min_changes),
        })
        print("\n=== Benchmark summary ===\n" + json.dumps(report, indent=2, allow_nan=False))
        if args.report:
            with args.report.open("x", encoding="utf-8") as output:
                json.dump(report, output, indent=2, allow_nan=False)
                output.write("\n")
        return 130 if report["reason"] == "interrupted" else (0 if report["run_criteria_met"] else 1)
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print(f"Benchmark failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
