"""OpenCV foreground entry and frame-difference maintenance detector."""

import logging
import math

from .detection import CAMERA_ENTRY_ALLOWED_MISSES, DetectorError, PresenceObservation
from .state_machine import Mode, Presence

LOG = logging.getLogger(__name__)
OPENCV_DETECTORS = ("opencv-absdiff", "opencv-mog2", "opencv-knn")
DEFAULT_DETECTOR = "opencv-absdiff"
DEFAULT_FOREGROUND_PERCENT = 63.0
BACKGROUND_STARTUP_TIMEOUT_SECONDS = 12.0
ADAPTIVE_LEARNING_RATE = 0.001
SECOND = 1_000_000_000
PERIOD = SECOND // 4
MAX_GAP = SECOND // 2
ENTRY_HYSTERESIS_PERCENT = 5.0
REENTRY_MOTION_PERCENT = 8.0


class OpenCVBackgroundDetector:
    """Own image analysis in both modes; keep the empty reference across reopens.

    NumPy supplies array views and medians; OpenCV performs image processing.
    Capture and mode transitions remain outside the detector.
    """

    def __init__(self, *, backend=DEFAULT_DETECTOR, foreground_percent=DEFAULT_FOREGROUND_PERCENT):
        if backend not in OPENCV_DETECTORS:
            raise ValueError("Unknown OpenCV detector")
        if (isinstance(foreground_percent, bool)
                or not isinstance(foreground_percent, (int, float))
                or not math.isfinite(foreground_percent)
                or not 0.01 <= foreground_percent <= 100):
            raise ValueError("Foreground percent must be a finite number from 0.01 to 100")
        try:
            import cv2
            import numpy as np
        except (ImportError, OSError) as error:
            raise DetectorError("OpenCV detector unavailable") from error
        self._cv2, self._np = cv2, np
        self._backend_name = backend
        self._adaptive = backend != "opencv-absdiff"
        self._minimum = float(foreground_percent)
        self._background = None
        self._geometry = None
        self._armed = True
        try:
            cv2.setNumThreads(0)
            cv2.ocl.setUseOpenCL(False)
            self._kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        except cv2.error as error:
            raise DetectorError("OpenCV runtime configuration failed") from error
        self.reset()
        LOG.info("OpenCV detector: %s | OpenCV=%s threads=%d OpenCL=%s learning_rate=%s",
                 backend, cv2.__version__, cv2.getNumThreads(), cv2.ocl.useOpenCL(),
                 ADAPTIVE_LEARNING_RATE if self._adaptive else "fixed")

    def reset(self):
        """Discard temporal evidence, not the reference or entry latch."""
        self._context = None
        self._last_frame_ns = None
        self._last_sample_ns = None
        self._next_sample_ns = None
        self._previous = None
        self._seed = []
        self._seed_started = None
        self._clear_started = None
        self._reset_entry_candidate()
        self._last_gate = None
        self._last_gate_log_ns = None

    def _reset_entry_candidate(self):
        self._entry_candidate = False
        self._entry_misses = 0

    def _sample(self, frame, size):
        cv2, np = self._cv2, self._np
        rgba = np.ndarray((frame.height, frame.width, 4), dtype=np.uint8,
                          buffer=frame.pixels, strides=(frame.pitch, 4, 1))
        reduced = cv2.resize(rgba, size, interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(reduced, cv2.COLOR_RGBA2GRAY)

    def _difference(self, current, reference, *, border=False):
        cv2, np = self._cv2, self._np
        signed = cv2.subtract(current, reference, dtype=cv2.CV_16S)
        # Estimate exposure from the perimeter for foreground comparison, so
        # a large central subject does not dominate the brightness estimate.
        values = (np.concatenate((signed[0], signed[-1], signed[1:-1, 0],
                                  signed[1:-1, -1])) if border else signed)
        offset = int(np.median(values))
        corrected = cv2.absdiff(signed, offset)
        return cv2.compare(corrected, 20, cv2.CMP_GE)

    def _region_percent(self, mask):
        cv2 = self._cv2
        # Close small gaps before identifying connected foreground regions.
        closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._kernel)
        count, _, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
        area = int(stats[1:, cv2.CC_STAT_AREA].max()) if count > 1 else 0
        return 100.0 * area / mask.size

    def _learn_background(self, samples):
        if not self._adaptive:
            return self._np.median(self._np.stack(samples), axis=0).astype(self._np.uint8)
        cv2 = self._cv2
        model = (cv2.createBackgroundSubtractorMOG2(detectShadows=False)
                 if self._backend_name == "opencv-mog2"
                 else cv2.createBackgroundSubtractorKNN(detectShadows=False))
        for _ in range(8):
            for image in samples:
                model.apply(image)
        return model

    def _adaptive_mask(self, current):
        return self._background.apply(current, learningRate=ADAPTIVE_LEARNING_RATE)

    def _measure_foreground(self, current):
        cv2 = self._cv2
        if self._adaptive:
            return self._region_percent(self._adaptive_mask(current)), None
        raw = cv2.compare(cv2.absdiff(current, self._background), 20, cv2.CMP_GE)
        corrected = self._difference(current, self._background, border=True)
        return self._region_percent(corrected), self._region_percent(raw)

    def _motion_percent(self, current, previous):
        mask = self._difference(current, previous)
        return 100.0 * self._cv2.countNonZero(mask) / mask.size

    def _gallery(self, image, previous, geometry, now, stale):
        if self._background is None:
            if self._seed_started is None or geometry != self._geometry:
                self._geometry = geometry
                self._seed_started = now
                self._seed.clear()
                LOG.info("Background calibration: keep camera view empty for about 7 seconds")
            if stale:
                self._seed.clear()
            elif now - self._seed_started >= 5 * SECOND:
                self._seed.append(image)
                if len(self._seed) == 8:
                    self._background = self._learn_background(self._seed)
                    self._seed.clear()
                    LOG.info("Background reference ready | foreground_limit=%.1f%%", self._minimum)
            return PresenceObservation(Presence.UNKNOWN, now, "calibrating")
        if previous is None:
            return PresenceObservation(Presence.UNKNOWN, now, "motion_baseline")

        percent, raw_percent = self._measure_foreground(image)
        motion = None
        if not self._armed:
            # Clear the latch only after a sustained retreat. Deliberate motion
            # can start a new candidate without requiring an empty scene.
            if percent < self._minimum * 0.75:
                if self._clear_started is None:
                    self._clear_started = now
                elif now - self._clear_started >= MAX_GAP:
                    self._armed = True
                    LOG.info("Entry rearmed: foreground cleared | region=%.1f%%", percent)
            else:
                self._clear_started = None

        # A candidate must start at the full threshold. Once started, allow
        # a smaller region and one missed sample, matching the entry policy.
        limit = max(self._minimum - ENTRY_HYSTERESIS_PERCENT, self._minimum * 0.75)
        if self._entry_candidate:
            accepted = percent >= limit
            if not accepted:
                self._entry_misses += 1
                if self._entry_misses > CAMERA_ENTRY_ALLOWED_MISSES:
                    self._reset_entry_candidate()
        else:
            accepted = percent >= self._minimum
            if accepted and not self._armed:
                motion = self._motion_percent(image[10:50, 10:70],
                                              previous[10:50, 10:70])
                accepted = motion >= REENTRY_MOTION_PERCENT
                if accepted:
                    LOG.info("Entry reactivation candidate: region=%.1f%% motion=%.1f%%",
                             percent, motion)
            if accepted:
                self._entry_candidate = True

        reason = ("foreground_accepted" if accepted else
                  "foreground_latched" if percent >= self._minimum else "foreground_rejected")
        if (reason != self._last_gate or self._last_gate_log_ns is None
                or now - self._last_gate_log_ns >= 2 * SECOND):
            raw = "" if raw_percent is None else f" raw={raw_percent:.1f}%"
            movement = "" if motion is None else f" motion={motion:.1f}%"
            LOG.info("Foreground gate: region=%.1f%%%s limit=%.1f%% hold=%.1f%% result=%s "
                     "armed=%s candidate=%s misses=%d%s backend=%s",
                     percent, raw, self._minimum, limit, reason, self._armed,
                     self._entry_candidate, self._entry_misses, movement, self._backend_name)
            self._last_gate, self._last_gate_log_ns = reason, now
        return PresenceObservation(Presence.PRESENT if accepted else Presence.ABSENT, now, reason)

    def observe(self, frame, *, mode):
        if not isinstance(mode, Mode):
            raise ValueError("Expected a presentation Mode")
        now = frame.received_at_ns
        if self._last_frame_ns is not None and now <= self._last_frame_ns:
            return None
        self._last_frame_ns = now
        geometry = (frame.width, frame.height, frame.pixel_format)
        context = (mode, geometry)
        if context != self._context:
            self._context = context
            self._previous = None
            self._last_sample_ns = None
            self._next_sample_ns = now
            self._clear_started = None
            self._reset_entry_candidate()
            if mode is Mode.MIRROR:
                self._armed = False
        if now < self._next_sample_ns:
            return None
        missed = (now - self._next_sample_ns) // PERIOD
        self._next_sample_ns += (missed + 1) * PERIOD
        stale = self._last_sample_ns is not None and now - self._last_sample_ns > MAX_GAP
        if stale:
            self._previous = None
            self._clear_started = None
            self._reset_entry_candidate()
        self._last_sample_ns = now
        size = (80, 60) if mode is Mode.GALLERY else (160, 120)
        if mode is Mode.GALLERY and self._background is not None and geometry != self._geometry:
            raise DetectorError("Gallery camera geometry changed; restart with an empty scene")
        if frame.width < size[0] or frame.height < size[1]:
            self._previous = None
            self._reset_entry_candidate()
            return PresenceObservation(Presence.UNKNOWN, now, "unsupported_geometry")

        try:
            image = self._sample(frame, size)
            previous, self._previous = self._previous, image
            if mode is Mode.GALLERY:
                return self._gallery(image, previous, geometry, now, stale)
            if previous is None:
                return PresenceObservation(Presence.UNKNOWN, now, "motion_baseline")
            moving = self._motion_percent(image, previous) >= 5
            return PresenceObservation(Presence.PRESENT if moving else Presence.ABSENT, now,
                                       "motion_positive" if moving else "motion_negative")
        except (self._cv2.error, ValueError, RuntimeError) as error:
            self._previous = None
            raise DetectorError("OpenCV image analysis failed") from error
