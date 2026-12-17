"""Manual mirror session using the independent capture and video-renderer ports."""

from dataclasses import dataclass
import logging
import math
import time
from typing import Optional, Callable

from .capture import Capture, CaptureError
from .renderer import VideoRenderer

LOG = logging.getLogger(__name__)


class MirrorQuit(Exception):
    """A window-close or Escape request delivered by the composition."""


@dataclass(frozen=True)
class MirrorReport:
    reason: str
    elapsed_seconds: float
    frames: int
    mean_fps: float
    first_presented_delay_ms: float
    mean_capture_ms: float
    mean_render_ms: float
    mean_host_to_present_ms: float
    cpu_percent_one_core: float
    relative_capture_delay_ms: Optional[float]
    max_relative_capture_delay_ms: Optional[float]


class MirrorApplication:
    """Present at most one owned frame per iteration, without a frame queue."""

    def __init__(self, capture: Capture, renderer: VideoRenderer, *,
                 camera_timestamp: Optional[Callable[[], int]] = None):
        self.capture = capture
        self.renderer = renderer
        self.camera_timestamp = camera_timestamp

    def run(self, duration: float) -> MirrorReport:
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Duration must be positive and finite")
        frames = 0
        first_delay = capture_total = render_total = host_total = 0.0
        start = cpu_start = None
        reason = "duration_reached"
        elapsed = cpu = 0.0
        first_camera = last_camera = first_host = None
        relative_delay = max_relative_delay = None
        timeline_valid = self.camera_timestamp is not None
        try:
            self.renderer.initialize()
            self.capture.initialize()
            start, cpu_start = time.monotonic(), time.process_time()
            last = start
            next_progress = start + 5
            while time.monotonic() - start < duration:
                before = time.perf_counter()
                frame = self.capture.read_frame()
                ready = time.perf_counter()
                now = time.monotonic()
                if frame is None:
                    if now - last >= 3:
                        raise CaptureError("No frame received for three seconds")
                    time.sleep(0.005)
                    continue

                if timeline_valid:
                    camera_ns = self.camera_timestamp()
                    if camera_ns <= 0 or (last_camera is not None and camera_ns < last_camera):
                        timeline_valid = False
                        relative_delay = max_relative_delay = None
                    else:
                        if first_camera is None:
                            first_camera, first_host = camera_ns, frame.received_at_ns
                        last_camera = camera_ns
                        relative_delay = ((frame.received_at_ns - first_host)
                                          - (camera_ns - first_camera)) / 1e6
                        max_relative_delay = max(max_relative_delay or 0.0, relative_delay)

                self.renderer.present_frame(frame)
                presented = time.perf_counter()
                host_ms = (time.monotonic_ns() - frame.received_at_ns) / 1e6
                now = time.monotonic()
                capture_total += (ready - before) * 1000
                render_total += (presented - ready) * 1000
                host_total += host_ms
                frames += 1
                last = now
                if frames == 1:
                    first_delay = (now - start) * 1000
                    LOG.info("First frame presented: %dx%d %s", frame.width, frame.height,
                             frame.pixel_format.value)
                del frame
                if now >= next_progress:
                    LOG.info("Progress: elapsed=%.1fs frames=%d mean_fps=%.2f mean_render_ms=%.2f",
                             now - start, frames, frames / (now - start), render_total / frames)
                    next_progress = now + 5
            if not frames:
                raise CaptureError("No frame presented during measurement")
        except MirrorQuit:
            reason = "window_closed"
        except KeyboardInterrupt:
            reason = "interrupted"
        finally:
            if start is not None:
                elapsed = time.monotonic() - start
                cpu = time.process_time() - cpu_start
            try:
                self.capture.shutdown()
            finally:
                self.renderer.shutdown()
        divisor = frames or 1
        return MirrorReport(reason, elapsed, frames, frames / elapsed if elapsed else 0.0,
                            first_delay, capture_total / divisor, render_total / divisor,
                            host_total / divisor, 100 * cpu / elapsed if elapsed else 0.0,
                            relative_delay if frames > 1 else None,
                            max_relative_delay if frames > 1 else None)
