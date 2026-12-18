"""Telemetry follows actual confirmation state and keeps bounded aggregates."""

import json
import unittest

from art_mirror.detection import PresenceObservation
from art_mirror.motion_diagnostics import MotionDiagnostics
from art_mirror.state_machine import Mode, Presence, StateMachine


class MotionDiagnosticsTests(unittest.TestCase):
    def test_interrupted_then_successful_confirmation_and_phase_costs(self):
        time = [0.0]
        diag = MotionDiagnostics(lambda: time[0], lambda: time[0] / 10)
        state = StateMachine(presence_seconds=0.5)
        diag.phase("gallery")
        observations = [
            (0.0, Presence.UNKNOWN, "calibrating"),
            (0.25, Presence.PRESENT, "foreground_accepted"),
            (0.5, Presence.ABSENT, "foreground_rejected"),
            (0.75, Presence.PRESENT, "foreground_accepted"),
            (1.5, Presence.PRESENT, "foreground_accepted"),  # stale confirmation
            (1.75, Presence.PRESENT, "foreground_accepted"),
            (2.0, Presence.PRESENT, "foreground_accepted"),
        ]
        with self.assertLogs("art_mirror.motion_diagnostics", level="INFO") as logs:
            for at, presence, reason in observations:
                time[0] = at + 0.01
                obs = PresenceObservation(presence, round(at * 1e9), reason)
                diag.frame(Mode.GALLERY, obs, 0.01)
                before = state.confirmation_started_at
                state.update(presence, camera_available=True, now=at)
                diag.entry_observation(obs, state, before)
            self.assertIs(state.mode, Mode.MIRROR)
            diag.phase("switch_to_mirror")
            time[0] = 2.81
            diag.presented()
            diag.phase("mirror")
            diag.frame(Mode.MIRROR, None, 0.0)
            time[0] = 4.81
            diag.finish()
        self.assertTrue(any("uninterrupted_ms=500.0" in line for line in logs.output))
        self.assertTrue(any("first_candidate_to_confirm_ms=1750.0" in line for line in logs.output))
        self.assertTrue(any("decision_to_present_ms=800.0" in line for line in logs.output))
        summary = json.loads(logs.output[-1].split("Motion diagnostics summary: ", 1)[1])
        self.assertEqual(summary["entries_confirmed"], 1)
        self.assertEqual(summary["entries_presented"], 1)
        self.assertEqual(summary["entry_interruptions"], {"foreground_rejected": 1, "observation_gap": 1})
        self.assertEqual(summary["observations"]["gallery"]["gaps_over_500ms"], 1)
        self.assertEqual(summary["observations"]["gallery"]["samples"], 7)
        self.assertAlmostEqual(summary["observations"]["gallery"]["mean_analysis_ms"], 10)
        self.assertEqual(summary["observations"]["mirror"]["skipped"], 1)
        self.assertAlmostEqual(summary["phases"]["mirror"]["cpu_percent_one_core"], 10)

    def test_fallback_does_not_claim_mirror_presented(self):
        time = [0.0]
        diag = MotionDiagnostics(lambda: time[0], lambda: 0.0)
        state = StateMachine(presence_seconds=0.5)
        diag.phase("gallery")
        with self.assertLogs("art_mirror.motion_diagnostics", level="INFO") as logs:
            for at in (0, 0.25, 0.5):
                time[0] = at
                obs = PresenceObservation(Presence.PRESENT, round(at * 1e9))
                before = state.confirmation_started_at
                state.update(obs.presence, camera_available=True, now=at)
                diag.entry_observation(obs, state, before)
            diag.phase("switch_to_mirror")
            time[0] = 1.0
            diag.fallback()
            diag.finish()
        summary = json.loads(logs.output[-1].split("Motion diagnostics summary: ", 1)[1])
        self.assertEqual(summary["entries_confirmed"], 1)
        self.assertEqual(summary["entries_presented"], 0)


if __name__ == "__main__":
    unittest.main()
