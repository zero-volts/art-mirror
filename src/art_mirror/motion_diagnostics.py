"""Opt-in, bounded telemetry for live motion confirmation and mode costs."""

from collections import Counter
import json
import logging
import resource
import sys

from .state_machine import Mode, Presence

LOG = logging.getLogger(__name__)


class MotionDiagnostics:
    """Observe decisions without changing the state machine or keeping frames."""

    def __init__(self, clock, cpu_clock):
        self._clock, self._cpu_clock = clock, cpu_clock
        self._phase = None
        self._phase_started = self._phase_cpu = None
        self._phases = {}
        self._observations = {}
        self._last_observed = None
        self._first_candidate = None
        self._attempt = None
        self._confirmed = None
        self._interruptions = Counter()
        self._entries_confirmed = self._entries_presented = 0
        self._tolerated_samples = 0

    def phase(self, name):
        now, cpu = self._clock(), self._cpu_clock()
        if self._phase == name:
            return
        if self._phase is not None:
            item = self._phases.setdefault(self._phase, {"wall_seconds": 0.0, "cpu_seconds": 0.0})
            item["wall_seconds"] += now - self._phase_started
            item["cpu_seconds"] += cpu - self._phase_cpu
        self._phase = name
        self._phase_started, self._phase_cpu = now, cpu
        self._last_observed = None
        if name == "gallery":
            self._first_candidate = self._attempt = None

    def frame(self, mode, observation, analysis_seconds):
        item = self._observations.setdefault(mode.value, {
            "frames": 0, "samples": 0, "skipped": 0, "total_analysis_ms": 0.0,
            "max_analysis_ms": 0.0, "max_gap_ms": 0.0,
            "gaps_over_500ms": 0, "reasons": Counter(),
        })
        item["frames"] += 1
        if observation is None:
            item["skipped"] += 1
            return
        item["samples"] += 1
        ms = analysis_seconds * 1000
        item["total_analysis_ms"] += ms
        item["max_analysis_ms"] = max(item["max_analysis_ms"], ms)
        item["reasons"][observation.reason or observation.presence.value] += 1
        at = observation.observed_at_seconds
        if self._last_observed is not None:
            gap = (at - self._last_observed) * 1000
            item["max_gap_ms"] = max(item["max_gap_ms"], gap)
            if at > self._last_observed + 0.5:
                item["gaps_over_500ms"] += 1
        self._last_observed = at

    def entry_observation(self, observation, state, previous_start):
        """Read the actual confirmation result, never replay or infer it."""
        at = observation.observed_at_seconds
        if observation.presence is Presence.PRESENT and self._first_candidate is None:
            self._first_candidate = at
        reset = state.last_confirmation_reset_reason
        if reset is not None and previous_start is not None:
            reason = reset if reset == "observation_gap" else (observation.reason or reset)
            self.interrupt(reason, at)
        started = state.confirmation_started_at
        if (observation.presence is Presence.ABSENT and previous_start is not None
                and started == previous_start and reset is None):
            self._tolerated_samples += 1
            LOG.info("Entry diagnostic: tolerated sample | reason=%s elapsed_ms=%.1f",
                     observation.reason, (at - started) * 1000)
        if state.mode is Mode.MIRROR:
            self._entries_confirmed += 1
            self._confirmed = (self._first_candidate, at, self._clock())
            self._attempt = None
            LOG.info("Entry diagnostic: confirmed | confirmation_ms=%.1f first_candidate_to_confirm_ms=%.1f",
                     (at - previous_start) * 1000, (at - self._first_candidate) * 1000)
        elif started is not None and self._attempt != started:
            self._attempt = started
            LOG.info("Entry diagnostic: candidate started | observation_monotonic_ms=%.1f", at * 1000)

    def interrupt(self, reason, at=None):
        if self._attempt is not None:
            elapsed = (self._clock() if at is None else at) - self._attempt
            self._interruptions[reason] += 1
            LOG.info("Entry diagnostic: interrupted | reason=%s elapsed_ms=%.1f", reason, elapsed * 1000)
            self._attempt = None

    def presented(self):
        if self._confirmed is not None:
            first, confirmed, decision = self._confirmed
            now = self._clock()
            self._entries_presented += 1
            LOG.info("Entry diagnostic: presented | confirm_to_present_ms=%.1f "
                     "first_candidate_to_present_ms=%.1f decision_to_present_ms=%.1f",
                     (now - confirmed) * 1000, (now - first) * 1000, (now - decision) * 1000)
            self._confirmed = None

    def fallback(self):
        self.interrupt("camera_unavailable")
        self._confirmed = None
        self.phase("gallery")

    def finish(self):
        self.interrupt("session_end")
        self.phase(None)
        phases = self._phases
        for item in phases.values():
            wall = item["wall_seconds"]
            item["cpu_percent_one_core"] = 100 * item["cpu_seconds"] / wall if wall else None
        for item in self._observations.values():
            item["mean_analysis_ms"] = item["total_analysis_ms"] / max(item["samples"], 1)
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        summary = {
            "entries_confirmed": self._entries_confirmed,
            "entries_presented": self._entries_presented,
            "entry_interruptions": dict(self._interruptions),
            "entry_tolerated_samples": self._tolerated_samples,
            "phases": phases,
            "observations": self._observations,
            "process_peak_rss_mib": rss / (1024 ** 2 if sys.platform == "darwin" else 1024),
        }
        LOG.info("Motion diagnostics summary: %s", json.dumps(summary, sort_keys=True))
