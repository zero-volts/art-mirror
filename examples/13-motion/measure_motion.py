"""Compare gallery-only, capture-only-in-gallery and low-rate motion workloads."""

import argparse
from dataclasses import asdict
import json
import logging
import math
from pathlib import Path
import resource
import statistics
import sys
import time

from art_mirror.app import GalleryPlayback
from art_mirror.capture import CaptureError
from art_mirror.captures.profiles import CameraProfile
from art_mirror.captures.sdl3_capture import SDL3Capture
from art_mirror.catalog import discover_images, CatalogError
from art_mirror.config import load_config, ConfigError
from art_mirror.gallery import Gallery
from art_mirror.interactive import InteractiveQuit
from art_mirror.motion import load_backend
from art_mirror.renderer import RendererError, RendererEvent
from art_mirror.renderers.sdl3_renderer import SDL3Renderer
from art_mirror.state_machine import Mode, Presence, StateMachine


def low_mode(modes):
    """Try exactly native 320x240 at 5 FPS, raw first; never silently substitute."""
    eligible = [m for m in modes if (m.width, m.height, m.fps) == (320, 240, 5)
                and m.encoding in ("YUY2", "MJPG")]
    if not eligible:
        raise CaptureError("Camera does not advertise 320x240 at 5 FPS (YUY2/MJPG)")
    return min(eligible, key=lambda m: (m.encoding != "YUY2", m.colorspace))


def positive(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("Expected a positive finite number")
    return result


def temperature():
    try:
        return float(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
    except (OSError, ValueError):
        return None


# The operator labels each scene; these are not frame-level ground truth.
CALIBRATION_STAGES = (
    ("empty", "Keep the camera view empty and lighting stable."),
    ("far_motion", "Stand about 120 cm from the screen; move gently side to side."),
    ("near_motion", "Stand about 60 cm away; repeat the same movement."),
    ("near_still", "Remain at 60 cm and stand as still as possible."),
    ("near_small_motion", "At 60 cm, make small natural head or hand movements."),
    ("close_motion", "Stand about 30 cm away; move gently."),
    ("background_motion", "Move in the background or at the edge of the view."),
    ("lighting", "Keep the view empty; change room lighting during measurement."),
    ("empty_again", "Keep the camera view empty and lighting stable again."),
)
SPATIAL_STAGES = CALIBRATION_STAGES[:-1] + (
    ("lateral_near", "At about 60 cm, approach repeatedly from the left or right, including the edge."),
) + CALIBRATION_STAGES[-1:]
ENTRY_SWEEP_STAGES = SPATIAL_STAGES[:-1] + (
    ("approach_front_1", "Start at 120 cm. At MEASURE NOW approach 60 cm, then move naturally."),
    ("approach_front_2", "Return to 120 cm. At MEASURE NOW approach 60 cm again."),
) + SPATIAL_STAGES[-1:]
STAGE_SECONDS = 15
SETTLE_SECONDS = 5
MAX_OBSERVATION_GAP_SECONDS = 0.5


class Calibration:
    """Collect bounded, numeric-only per-stage observations, never image data."""

    def __init__(self, stages=CALIBRATION_STAGES):
        self.instructions = stages
        self.stages = [dict(name=name, comparisons=[], gaps_skipped=0)
                       for name, _ in stages]
        self.stage_index = None
        self.measuring = False

    def update(self, elapsed):
        index = min(int(elapsed / STAGE_SECONDS), len(self.stages) - 1)
        measuring = elapsed - index * STAGE_SECONDS >= SETTLE_SECONDS
        changed = (index, measuring) != (self.stage_index, self.measuring)
        if index != self.stage_index:
            name, instruction = self.instructions[index]
            print(f"\nCALIBRATION {index + 1}/{len(self.stages)}: {name} | "
                  f"{instruction} Prepare for {SETTLE_SECONDS}s.", flush=True)
        if measuring and changed:
            print(f"MEASURE NOW ({STAGE_SECONDS - SETTLE_SECONDS}s).", flush=True)
        self.stage_index, self.measuring = index, measuring
        return changed

    def skip_gap(self):
        if self.measuring:
            self.stages[self.stage_index]["gaps_skipped"] += 1

    def record(self, sample, width, height, analysis_ms, *, now):
        if not self.measuring:
            return
        box = sample.bounds
        box_percent = (100 * (box[2] - box[0] + 1) * (box[3] - box[1] + 1)
                       / (width * height)) if box else 0.0
        # Near-uniform signed change is a lighting clue, not a classification.
        coherence = (abs(sample.mean_brightness_shift) / sample.mean_difference
                     if sample.mean_difference else 0.0)
        self.stages[self.stage_index]["comparisons"].append(
            (sample.changed_percent, box_percent, coherence,
             sample.mean_brightness_shift, analysis_ms,
             (box[0] + box[2] + 1) * 50 / width if box else None,
             (box[1] + box[3] + 1) * 50 / height if box else None, now))

    def summary(self, threshold):
        result = []
        for stage in self.stages:
            samples = stage["comparisons"]
            n = len(samples)
            def distribution(column):
                values = sorted(row[column] for row in samples if row[column] is not None)
                if not values:
                    return None
                return {"min": values[0], "median": statistics.median(values),
                        "p90": values[math.ceil(0.9 * len(values)) - 1], "max": values[-1]}
            def longest_run(positive):
                longest = 0.0
                started = previous_time = None
                for row in samples:
                    now = row[7]
                    if (row[0] >= threshold) != positive:
                        started = previous_time = None
                        continue
                    if previous_time is None or now > previous_time + MAX_OBSERVATION_GAP_SECONDS:
                        started = now
                    longest = max(longest, now - started)
                    previous_time = now
                return longest if samples else None
            result.append({
                "stage": stage["name"], "comparisons": n,
                "gaps_skipped": stage["gaps_skipped"],
                "changed_percent": distribution(0),
                "bounds_area_percent": distribution(1),
                "brightness_coherence": distribution(2),
                "signed_brightness_shift": distribution(3),
                "analysis_ms": distribution(4),
                "bounds_center_x_percent": distribution(5),
                "bounds_center_y_percent": distribution(6),
                "positive_count": sum(row[0] >= threshold for row in samples),
                "longest_positive_run_seconds": longest_run(True),
                "longest_negative_run_seconds": longest_run(False),
                "threshold_sweep_positive_counts": {
                    str(t): sum(row[0] >= t for row in samples)
                    for t in (2, 5, 10, 15, 20)
                },
            })
        return result


def entry_sweep(rows, profile):
    """Replay only scored numeric observations into independent entry policies.

    Each policy begins in gallery for each labeled stage; stop at its first
    hypothetical entry. No renderer or capture operation is driven by replay.
    """
    result = {}
    for threshold in (15, 18, 20):
        machines = {str(ms): StateMachine(presence_seconds=ms / 1000,
                                         max_observation_gap_seconds=MAX_OBSERVATION_GAP_SECONDS)
                    for ms in (500, 1000)}
        first_confirmed = {ms: None for ms in machines}
        first_time = rows[0][0] if rows else None
        started = previous = None
        positives = 0
        longest = 0.0
        for now, motion in rows:
            sample = motion.compensated
            positive = (sample.changed_percent >= threshold
                        and sample.connected_tiles >= profile.min_connected_tiles)
            if previous is not None and now > previous + MAX_OBSERVATION_GAP_SECONDS:
                started = None
            previous = now
            if positive:
                positives += 1
                if started is None:
                    started = now
                longest = max(longest, now - started)
            else:
                started = None
            for ms, machine in machines.items():
                if first_confirmed[ms] is not None:
                    continue
                if machine.update(Presence.PRESENT if positive else Presence.ABSENT,
                                  camera_available=True, now=now) is Mode.MIRROR:
                    first_confirmed[ms] = {
                        "from_first_observation_seconds": now - first_time,
                        "positive_run_seconds": now - started,
                    }
        result[str(threshold)] = {
            "positive_count": positives,
            "longest_positive_run_seconds": longest if rows else None,
            "first_confirmation": first_confirmed,
        }
    return result


class SpatialExperiment:
    """Compare candidate policies on fresh, identical camera frame pairs."""

    def __init__(self, mode, stages):
        from art_mirror.motion_spatial import PROFILES, sample_region, compare_regions
        self.sample_region, self.compare_regions = sample_region, compare_regions
        self.mode = mode
        self.profiles = {name: PROFILES[name] for name in
                         (PROFILES if mode == "compare" else ("entry" if mode == "entry-sweep" else mode,))}
        self.records = {name: {stage: [] for stage in stages} for name in self.profiles}
        self.sampling = {name: [] for name in self.profiles}
        self.comparing = {name: [] for name in self.profiles}

    def sample(self, frame):
        result = {}
        for name, profile in self.profiles.items():
            started = time.perf_counter()
            result[name] = self.sample_region(frame, profile)
            self.sampling[name].append((time.perf_counter() - started) * 1000)
        return result

    def compare(self, previous, current, threshold, *, stage, now):
        results = {}
        for name, profile in self.profiles.items():
            started = time.perf_counter()
            report = self.compare_regions(previous[name], current[name], profile,
                                          threshold=threshold)
            self.comparing[name].append((time.perf_counter() - started) * 1000)
            results[name] = report
            if stage is not None:
                self.records[name][stage].append((now, report))
        return results

    def sweep_summary(self):
        return {stage: {"comparisons": len(rows), "thresholds": entry_sweep(rows, self.profiles["entry"])}
                for stage, rows in self.records["entry"].items()}

    def summary(self):
        def distribution(values):
            if not values:
                return None
            return {"median": statistics.median(values), "max": max(values)}
        def observations(rows, corrected):
            longest = last = start = None
            values = [row[1].compensated if corrected else row[1].raw for row in rows]
            for (now, _), sample in zip(rows, values):
                if not sample.positive:
                    last = start = None
                    continue
                if last is None or now > last + MAX_OBSERVATION_GAP_SECONDS:
                    start = now
                longest = max(longest or 0.0, now - start)
                last = now
            # Negative runs need the same freshness semantics as positive runs.
            negative = last = start = None
            for (now, _), sample in zip(rows, values):
                if sample.positive:
                    last = start = None
                    continue
                if last is None or now > last + MAX_OBSERVATION_GAP_SECONDS:
                    start = now
                negative = max(negative or 0.0, now - start)
                last = now
            return {
                "positive_count": sum(v.positive for v in values),
                "changed_percent": distribution([v.changed_percent for v in values]),
                "active_tiles": distribution([v.active_tiles for v in values]),
                "connected_tiles": distribution([v.connected_tiles for v in values]),
                "longest_positive_run_seconds": (longest or 0.0) if rows else None,
                "longest_negative_run_seconds": (negative or 0.0) if rows else None,
            }
        return {name: {
            "profile": asdict(profile),
            "sampled_pixels": profile.width * profile.height,
            "sample_count": len(self.sampling[name]),
            "comparison_count": len(self.comparing[name]),
            "mean_sampling_ms": statistics.mean(self.sampling[name]) if self.sampling[name] else None,
            "mean_comparison_ms": statistics.mean(self.comparing[name]) if self.comparing[name] else None,
            "stages": {stage: {
                "comparisons": len(rows),
                "brightness_offset": distribution([r.brightness_offset for _, r in rows]),
                "raw": observations(rows, False),
                "compensated": observations(rows, True),
            } for stage, rows in self.records[name].items()},
        } for name, profile in self.profiles.items()}


def run(args, config):
    analyzing = args.case in ("motion", "low")
    spatial_mode = getattr(args, "spatial", None)
    stages = (ENTRY_SWEEP_STAGES if spatial_mode == "entry-sweep" else
              SPATIAL_STAGES if spatial_mode == "compare" else CALIBRATION_STAGES)
    calibration = Calibration(stages) if getattr(args, "calibrate", False) else None
    selected_profile = "entry" if spatial_mode == "entry-sweep" else spatial_mode
    reference = spatial_mode is None or spatial_mode == "compare"
    width, height = (int(part) for part in args.analysis_size.split("x"))
    sample, compare, backend_version = load_backend(args.backend) if analyzing else (None, None, None)
    spatial = SpatialExperiment(spatial_mode, [x["name"] for x in calibration.stages]
                                if calibration else ["all"]) if spatial_mode else None
    renderer = SDL3Renderer(fullscreen=args.fullscreen, rotation=args.rotation,
                            fit=config.fit, auto_crop_limit_percent=config.auto_crop_limit_percent)
    def pump(handler):
        if renderer.poll_events(handler) is RendererEvent.QUIT:
            raise InteractiveQuit()

    capture = None
    if args.case != "gallery":
        capture = SDL3Capture(CameraProfile.LIGHTWEIGHT, args.camera, event_pump=pump,
                              mode_selector=low_mode if args.case == "low" else None)
    gallery = Gallery(discover_images(config.images_directory), order=config.order)
    playback = GalleryPlayback(gallery, renderer, args.interval, time.monotonic)
    frames = samples = comparisons = motion_count = artwork_count = 0
    analysis_sum = analysis_max = conversion_sum = copy_sum = 0.0
    sampling_sum = comparison_sum = 0.0
    previous_sample_time = None
    max_sample_gap_ms = None
    gap_count = gallery_gap_count = 0
    gallery_times = []
    gallery_since_sample = False
    previous = None
    latest = None
    latest_percent = 0.0
    spatial_previous = None
    try:
        renderer.initialize()
        if capture:
            capture.initialize()
            if analyzing and (width > capture.effective_mode.width or height > capture.effective_mode.height):
                raise ValueError("Analysis size exceeds negotiated camera dimensions")
        temp_before = temperature()
        started, cpu_started = time.monotonic(), time.process_time()
        def show_artwork():
            before = time.monotonic()
            result = playback.show_next()
            gallery_times.append((time.monotonic() - before) * 1000)
            return result

        deadline = None if args.preview else show_artwork()
        if gallery.current is not None:
            artwork_count += 1
        next_sample = next_progress = started
        last_frame = started
        while time.monotonic() - started < args.duration:
            if capture:
                # read_frame routes native events through the shared renderer pump.
                frame = capture.read_frame()
            else:
                pump(lambda *_: None)
                frame = None
            now = time.monotonic()
            if calibration and now - started >= args.duration:
                break
            if calibration and calibration.update(now - started):
                previous = None  # Do not compare across preparation/measurement or stages.
                latest = None
                latest_percent = 0.0
                spatial_previous = None
            if capture and frame is None and now - last_frame >= 3:
                raise CaptureError("No camera frame received for three seconds")
            if frame is not None:
                last_frame = now
                frames += 1
                conversion_sum += capture.last_conversion_ms
                copy_sum += capture.last_copy_ms
                if analyzing and now >= next_sample:
                    # Use a fixed cadence; skip missed slots rather than replay frames.
                    step = 1 / args.analysis_fps
                    next_sample += (int((now - next_sample) / step) + 1) * step
                    before = time.perf_counter()
                    current = sample(frame, width, height) if reference else None
                    reference_ms = (time.perf_counter() - before) * 1000 if spatial and reference else None
                    spatial_current = spatial.sample(frame) if spatial else None
                    sampled_at = time.perf_counter()
                    sampling_sum += (sampled_at - before) * 1000
                    samples += 1
                    if previous_sample_time is not None:
                        gap_ms = (now - previous_sample_time) * 1000
                        max_sample_gap_ms = max(max_sample_gap_ms or 0.0, gap_ms)
                        if now > previous_sample_time + MAX_OBSERVATION_GAP_SECONDS:
                            gap_count += 1
                            gallery_gap_count += gallery_since_sample
                            if calibration:
                                calibration.skip_gap()
                                previous = None  # Seed a fresh baseline after a stale interval.
                                latest = None
                            if spatial:
                                spatial_previous = None
                                latest_percent = 0.0
                    gallery_since_sample = False
                    previous_sample_time = now
                    if previous is not None or spatial_previous is not None:
                        compare_started = time.perf_counter()
                        if previous is not None:
                            latest = compare(previous, current, width, height,
                                             threshold=args.pixel_threshold)
                            if reference_ms is not None:
                                reference_ms += (time.perf_counter() - compare_started) * 1000
                            latest_percent = latest.changed_percent
                            detected = latest_percent >= args.motion_percent
                        if spatial_previous is not None:
                            stage = ("all" if not calibration else
                                     calibration.stages[calibration.stage_index]["name"]
                                     if calibration.measuring else None)
                            outcomes = spatial.compare(spatial_previous, spatial_current,
                                                       args.pixel_threshold, stage=stage, now=now)
                            if not reference:
                                selected = outcomes[selected_profile].compensated
                                latest_percent, detected = selected.changed_percent, selected.positive
                        comparison_sum += (time.perf_counter() - compare_started) * 1000
                        comparisons += 1
                        motion_count += detected
                    analysis_ms = (time.perf_counter() - before) * 1000
                    analysis_sum += analysis_ms
                    analysis_max = max(analysis_max, analysis_ms)
                    if calibration and previous is not None:
                        calibration.record(latest, width, height,
                                           reference_ms if reference_ms is not None else analysis_ms, now=now)
                    previous = current
                    spatial_previous = spatial_current
                    if args.verbose and latest is not None:
                        print(f"t={now-started:.2f}s changed={latest.changed_percent:.2f}% "
                              f"mean_delta={latest.mean_difference:.2f} "
                              f"brightness_shift={latest.mean_brightness_shift:+.2f} "
                              f"bounds={latest.bounds} motion={detected}", flush=True)
                    elif args.verbose and spatial and spatial_previous is not None and not reference:
                        print(f"t={now-started:.2f}s spatial={spatial_mode} changed={latest_percent:.2f}%", flush=True)
                if args.preview:
                    renderer.present_frame(frame)
                del frame
            if deadline is not None and now >= deadline:
                prior = gallery.current
                deadline = show_artwork()
                gallery_since_sample = True
                artwork_count += gallery.current is not None and gallery.current != prior
            if now >= next_progress:
                print(f"Progress: t={now-started:.1f}s frames={frames} samples={samples} "
                      f"changed={latest_percent:.2f}%", flush=True)
                next_progress = now + 5
            if capture:
                time.sleep(0.005)
            else:
                time.sleep(0.1)
        elapsed, cpu = time.monotonic() - started, time.process_time() - cpu_started
        if capture and not frames:
            raise CaptureError("No camera frames acquired")
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024)
        print("\n=== Motion workload summary ===")
        print(json.dumps({
            "case": args.case, "preview": args.preview, "elapsed_seconds": elapsed,
            "camera_mode": asdict(capture.effective_mode) if capture else None,
            "artwork_presentations": artwork_count, "capture_frames": frames,
            "capture_fps": frames / elapsed, "analysis_samples": samples,
            "comparison_count": comparisons, "motion_positive_count": motion_count,
            "analysis_fps": samples / elapsed, "analysis_size": [width, height] if reference else None,
            "backend": args.backend if analyzing else None,
            "backend_version": backend_version,
            **({"spatial_mode": spatial_mode, "reference_enabled": reference,
                "spatial_profiles": spatial.summary()} if spatial and spatial_mode != "entry-sweep" else {}),
            **({"spatial_mode": spatial_mode, "reference_enabled": reference,
                "entry_profile": asdict(spatial.profiles["entry"]),
                "sampled_pixels": spatial.profiles["entry"].width * spatial.profiles["entry"].height}
               if spatial_mode == "entry-sweep" else {}),
            "max_analysis_gap_ms": max_sample_gap_ms,
            "analysis_gaps_over_500ms": gap_count,
            "gaps_over_500ms_with_gallery_work": gallery_gap_count,
            "gallery_work_mean_ms": statistics.mean(gallery_times) if gallery_times else None,
            "gallery_work_max_ms": max(gallery_times) if gallery_times else None,
            "mean_sampling_ms": sampling_sum / samples if samples else None,
            "mean_comparison_ms": comparison_sum / comparisons if comparisons else None,
            "pixel_threshold": args.pixel_threshold,
            "motion_percent_threshold": args.motion_percent if reference else spatial.profiles[selected_profile].changed_percent,
            "mean_analysis_ms": analysis_sum / samples if samples else None,
            "max_analysis_ms": analysis_max if samples else None,
            "mean_conversion_ms": conversion_sum / frames if frames else None,
            "mean_copy_ms": copy_sum / frames if frames else None,
            "cpu_percent_one_core": 100 * cpu / elapsed, "peak_rss_mib": peak,
            "temperature_before_c": temp_before, "temperature_after_c": temperature(),
            **({"calibration": calibration.summary(args.motion_percent)} if calibration and reference else {}),
            **({"stage_seconds": STAGE_SECONDS, "settle_seconds": SETTLE_SECONDS}
               if calibration else {}),
            **({"entry_sweep": spatial.sweep_summary(),
                "stage_gaps_skipped": {stage["name"]: stage["gaps_skipped"] for stage in calibration.stages}}
               if spatial_mode == "entry-sweep" else {}),
        }, indent=2), flush=True)
        return 0
    finally:
        try:
            if capture:
                capture.shutdown()
        finally:
            renderer.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("gallery", "capture", "motion", "low"), default="motion")
    parser.add_argument("--config", type=Path, default=Path("config.json"))
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--duration", type=positive, default=None)
    parser.add_argument("--calibrate", action="store_true",
                        help="Run labeled 15-second stages; keep gallery visible (135s, compare 150s, entry-sweep 180s)")
    parser.add_argument("--spatial", choices=("compare", "entry", "maintenance", "entry-sweep"),
                        help="Compare spatial profiles, measure one alone, or sweep Entry confirmation")
    parser.add_argument("--interval", type=positive, default=10)
    parser.add_argument("--analysis-fps", type=positive, default=4)
    parser.add_argument("--analysis-size", choices=("80x60", "160x120"), default="160x120")
    parser.add_argument("--backend", choices=("python", "numpy"), default="python")
    parser.add_argument("--pixel-threshold", type=int, default=20)
    parser.add_argument("--motion-percent", type=positive, default=5)
    parser.add_argument("--preview", action="store_true", help="Show live video for calibration, not comparable to gallery workloads")
    parser.add_argument("--verbose", action="store_true", help="Print each comparison (extra logging cost)")
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--rotation", type=int, choices=(0, 90, 270), default=0)
    args = parser.parse_args()
    if args.calibrate:
        if args.case not in ("motion", "low") or args.preview or args.duration is not None:
            parser.error("--calibrate requires motion/low without preview or explicit duration")
        args.duration = len(ENTRY_SWEEP_STAGES if args.spatial == "entry-sweep" else
                            SPATIAL_STAGES if args.spatial == "compare" else CALIBRATION_STAGES) * STAGE_SECONDS
    elif args.duration is None:
        args.duration = 60
    if args.spatial and (args.backend != "numpy" or args.case != "low" or args.preview
                         or args.analysis_size != "160x120"
                         or (args.spatial in ("compare", "entry-sweep")) != args.calibrate):
        parser.error("--spatial requires low/NumPy/160x120 without preview; compare and entry-sweep require --calibrate, single profiles must run without it")
    if (args.camera < 0 or args.duration > 300 or args.analysis_fps > 5
            or args.motion_percent > 100 or not 1 <= args.pixel_threshold <= 255
            or (args.rotation and not args.fullscreen)
            or (args.preview and args.case not in ("motion", "low"))):
        parser.error("Invalid camera, duration (max 300), analysis rate (max 5), thresholds or display options")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    try:
        return run(args, load_config(args.config))
    except InteractiveQuit:
        print("Quit requested; run incomplete.")
        return 0
    except KeyboardInterrupt:
        print("Interrupted; run incomplete.")
        return 130
    except (CaptureError, RendererError, CatalogError, ConfigError, ValueError) as error:
        print(f"Motion diagnostic failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
