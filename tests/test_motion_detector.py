"""Detector contracts and real spatial backend behavior without camera/rendering."""

import importlib.util
import unittest
from unittest.mock import patch

from art_mirror.capture import PixelFormat, VideoFrame
from art_mirror.detection import DetectorError, PresenceObservation
from art_mirror.motion_detector import MotionDetector
from art_mirror.state_machine import Mode, Presence, StateMachine

HAS_NUMPY = importlib.util.find_spec("numpy") is not None


def frame(ms, *, motion=False, light=80, width=160, height=120):
    pixels = bytearray(bytes((light, light, light, 255)) * width * height)
    if motion:
        # A textured foreground-size patch inside Entry's central ROI.
        for y in range(height // 3, height // 3 + height // 4):
            for x in range(width // 4, width // 4 + width // 2):
                i = (y * width + x) * 4
                pixels[i:i+3] = bytes((min(light + 70, 255),) * 3)
    return VideoFrame(width, height, PixelFormat.RGBA32, width * 4,
                      bytes(pixels), ms * 1_000_000)


class ObservationTests(unittest.TestCase):
    def test_timestamp_and_presence(self):
        result = PresenceObservation(Presence.UNKNOWN, 500_000_000)
        self.assertEqual(result.observed_at_seconds, 0.5)
        for presence, timestamp in [(None, 0), (Presence.PRESENT, -1),
                                    (Presence.PRESENT, True), (Presence.PRESENT, 1.5)]:
            with self.assertRaises(ValueError):
                PresenceObservation(presence, timestamp)

    def test_configuration_validation_without_dependency(self):
        for kwargs in ({"entry_motion_percent": 0}, {"entry_motion_percent": True},
                       {"maintenance_motion_percent": float("nan")}, {"analysis_fps": 0},
                       {"analysis_fps": 1}, {"pixel_threshold": 256},
                       {"max_observation_gap_seconds": .1}, {"compensate_brightness": 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                MotionDetector(**kwargs)

    def test_optional_dependency_failure_is_explicit(self):
        with patch.dict("sys.modules", {"art_mirror.motion_spatial": None}):
            with self.assertRaises(DetectorError):
                MotionDetector()


@unittest.skipUnless(HAS_NUMPY, "Optional NumPy unavailable")
class MotionDetectorTests(unittest.TestCase):
    def setUp(self):
        self.detector = MotionDetector()

    def observe(self, ms, mode=Mode.GALLERY, **kwargs):
        return self.detector.observe(frame(ms, **kwargs), mode=mode)

    def test_first_frame_unknown_then_present_then_absent(self):
        self.assertIs(self.observe(0).presence, Presence.UNKNOWN)
        result = self.observe(250, motion=True)
        self.assertIs(result.presence, Presence.PRESENT)
        self.assertEqual(result.observed_at_ns, 250_000_000)
        self.assertIs(self.observe(500, motion=True).presence, Presence.ABSENT)

    def test_uniform_lighting_compensated(self):
        self.observe(0)
        self.assertIs(self.observe(250, light=120).presence, Presence.ABSENT)

    def test_cadence_at_five_fps_and_duplicates(self):
        observed = []
        for ms in range(0, 1100, 200):
            result = self.observe(ms)
            if result is not None:
                observed.append(result.observed_at_ns // 1_000_000)
            self.assertIsNone(self.observe(ms))
        self.assertEqual(observed, [0, 400, 600, 800, 1000])
        self.assertIsNone(self.observe(800, motion=True))

    def test_mode_changes_seed_new_baseline(self):
        self.observe(0)
        self.assertIs(self.observe(250, motion=True).presence, Presence.PRESENT)
        self.assertIs(self.observe(300, Mode.MIRROR, motion=True).presence, Presence.UNKNOWN)
        self.assertIs(self.observe(550, Mode.MIRROR, motion=True).presence, Presence.ABSENT)
        self.assertIs(self.observe(600, Mode.GALLERY, motion=True).presence, Presence.UNKNOWN)

    def test_geometry_changes_seed_new_baseline(self):
        self.observe(0)
        self.assertIs(self.observe(250, width=320, height=240, motion=True).presence, Presence.UNKNOWN)
        self.assertIs(self.observe(500, width=320, height=240, motion=True).presence, Presence.ABSENT)

    def test_stale_gap_returns_unknown_instead_of_replaying_motion(self):
        self.observe(0)
        self.assertIs(self.observe(250, motion=True).presence, Presence.PRESENT)
        self.assertIs(self.observe(800).presence, Presence.UNKNOWN)
        self.assertIs(self.observe(1050).presence, Presence.ABSENT)

    def test_at_gap_boundary_can_compare(self):
        self.observe(0)
        self.assertIs(self.observe(500, motion=True).presence, Presence.PRESENT)

    def test_reset_accepts_new_stream_and_discards_baseline(self):
        self.observe(1000)
        self.detector.reset()
        self.assertIs(self.observe(0, motion=True).presence, Presence.UNKNOWN)

    def test_too_small_frame_unknown_until_supported(self):
        self.assertIs(self.observe(0, width=40, height=40).presence, Presence.UNKNOWN)
        self.assertIs(self.observe(250, width=40, height=40).presence, Presence.UNKNOWN)
        self.assertIs(self.observe(500).presence, Presence.UNKNOWN)
        self.assertIs(self.observe(750).presence, Presence.ABSENT)

    def test_processing_error_requires_new_baseline(self):
        self.observe(0)
        with patch.object(self.detector, "_compare_regions", side_effect=ValueError("test")):
            with self.assertRaises(DetectorError):
                self.observe(250, motion=True)
        self.assertIs(self.observe(500, motion=True).presence, Presence.UNKNOWN)

    def test_profile_choice_uses_accepted_thresholds_and_independent_geometry(self):
        from art_mirror.motion_spatial import SpatialMotion, TileMotion
        positive = TileMotion(19.0, 4, 4, True)
        negative = TileMotion(19.0, 4, 4, False)
        self.observe(0)
        with patch.object(self.detector, "_compare_regions",
                          return_value=SpatialMotion(0, negative, positive)) as compare:
            self.assertIs(self.observe(250, motion=True).presence, Presence.PRESENT)
            profile = compare.call_args.args[2]
            self.assertEqual((profile.changed_percent, profile.width, profile.height), (18, 60, 40))
            self.observe(300, Mode.MIRROR)
            self.observe(550, Mode.MIRROR, motion=True)
            profile = compare.call_args.args[2]
            self.assertEqual((profile.changed_percent, profile.width, profile.height), (5, 160, 120))

    def test_optional_raw_mode_can_retain_uniform_light_detection(self):
        self.detector = MotionDetector(compensate_brightness=False)
        self.observe(0)
        self.assertIs(self.observe(250, light=120).presence, Presence.PRESENT)

    def test_state_machine_uses_fresh_observations_only(self):
        state = StateMachine(presence_seconds=.5)
        for ms, moving in [(0, False), (250, True), (300, True), (500, False), (750, True)]:
            observation = self.observe(ms, mode=state.mode, motion=moving)
            if observation is not None:
                state.update(observation.presence, camera_available=True,
                             now=observation.observed_at_seconds)
        self.assertIs(state.mode, Mode.MIRROR)
        # Resetting to the wider profile provides UNKNOWN, not false absence.
        obs = self.observe(1000, mode=state.mode, motion=True)
        self.assertIs(obs.presence, Presence.UNKNOWN)
        self.assertIs(state.update(obs.presence, camera_available=True,
                                   now=obs.observed_at_seconds), Mode.MIRROR)
        for ms in range(1250, 5251, 250):
            obs = self.observe(ms, mode=state.mode, motion=True)
            self.assertIsNotNone(obs)
            state.update(obs.presence, camera_available=True, now=obs.observed_at_seconds)
        self.assertIs(state.mode, Mode.GALLERY)
