"""Mode transition tests with explicit monotonic timestamps and no hardware."""

import unittest

from art_mirror.state_machine import Mode, Presence, StateMachine


class StateMachineTests(unittest.TestCase):
    def setUp(self):
        self.machine = StateMachine()

    def update(self, presence, now, camera_available=True):
        mode = self.machine.update(
            presence, now=now, camera_available=camera_available
        )
        self.assertIs(mode, self.machine.mode)
        return mode

    def enter_mirror(self, start=0):
        for offset in (0, 0.25, 0.5, 0.75):
            self.assertIs(self.update(Presence.PRESENT, start + offset), Mode.GALLERY)
        self.assertIs(self.update(Presence.PRESENT, start + 1), Mode.MIRROR)

    def test_starts_in_gallery(self):
        self.assertIs(self.machine.mode, Mode.GALLERY)

    def test_presence_confirmed_at_one_second(self):
        self.enter_mirror()

    def test_entry_can_tolerate_one_absent_sample_but_end_positive(self):
        self.machine = StateMachine(entry_allowed_misses=1)
        for now, presence in ((0, Presence.PRESENT), (0.25, Presence.PRESENT),
                              (0.5, Presence.ABSENT), (0.75, Presence.PRESENT)):
            self.assertIs(self.update(presence, now), Mode.GALLERY)
        self.assertIs(self.update(Presence.PRESENT, 1.0), Mode.MIRROR)

    def test_absent_at_confirmation_boundary_cannot_enter(self):
        self.machine = StateMachine(entry_allowed_misses=1)
        for now in (0, 0.25, 0.5, 0.75):
            self.update(Presence.PRESENT, now)
        self.assertIs(self.update(Presence.ABSENT, 1), Mode.GALLERY)
        self.assertIs(self.update(Presence.PRESENT, 1.25), Mode.MIRROR)

    def test_second_miss_resets_even_when_not_consecutive(self):
        self.machine = StateMachine(entry_allowed_misses=1)
        for now, presence in ((0, Presence.PRESENT), (0.25, Presence.ABSENT),
                              (0.5, Presence.PRESENT), (0.75, Presence.ABSENT)):
            self.assertIs(self.update(presence, now), Mode.GALLERY)
        self.assertIsNone(self.machine.confirmation_started_at)
        self.enter_mirror(1)

    def test_entry_tolerance_does_not_allow_unknown_gap_or_camera_loss(self):
        for presence, now, camera_available in ((Presence.UNKNOWN, 0.5, True),
                                                (Presence.ABSENT, 1.0, True),
                                                (Presence.PRESENT, 0.5, False)):
            with self.subTest(presence=presence, now=now, camera_available=camera_available):
                self.machine = StateMachine(entry_allowed_misses=1)
                self.update(Presence.PRESENT, 0)
                self.update(Presence.ABSENT, 0.25)
                self.assertIs(self.update(presence, now, camera_available), Mode.GALLERY)
                self.assertIsNone(self.machine.confirmation_started_at)
                self.enter_mirror(now + 0.25)

    def test_entry_tolerance_never_changes_mirror_exit_policy(self):
        self.machine = StateMachine(entry_allowed_misses=1)
        self.enter_mirror()
        for i in range(7):
            self.update(Presence.ABSENT, 1.5+i*0.5)
        self.update(Presence.PRESENT, 5)
        for i in range(8):
            self.assertIs(self.update(Presence.ABSENT, 5.25+i*0.5), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 9.25), Mode.GALLERY)

    def test_invalid_entry_miss_budget(self):
        for value in (-1, True, 1.5, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                StateMachine(entry_allowed_misses=value)

    def test_absence_in_gallery_does_not_switch(self):
        for now in range(10):
            self.assertIs(self.update(Presence.ABSENT, now), Mode.GALLERY)

    def test_absence_cancels_pending_entry(self):
        self.update(Presence.PRESENT, 0)
        self.update(Presence.PRESENT, 0.5)
        self.update(Presence.ABSENT, 0.75)
        self.enter_mirror(1)

    def test_sustained_absence_returns_to_gallery_at_four_seconds(self):
        self.enter_mirror()
        for step in range(8):
            self.assertIs(self.update(Presence.ABSENT, 2 + step * 0.5), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 6), Mode.GALLERY)

    def test_present_cancels_pending_exit(self):
        self.enter_mirror()
        for step in range(7):
            self.update(Presence.ABSENT, 2 + step * 0.5)
        self.update(Presence.PRESENT, 5.25)
        for step in range(8):
            self.assertIs(self.update(Presence.ABSENT, 5.5 + step * 0.5), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 9.5), Mode.GALLERY)

    def test_camera_unavailable_prevents_entry_despite_presence(self):
        for step in range(12):
            self.assertIs(self.update(Presence.PRESENT, step * 0.25, False), Mode.GALLERY)

    def test_camera_failure_has_priority_over_presence_in_mirror(self):
        self.enter_mirror()
        self.assertIs(self.update(Presence.PRESENT, 1.25, False), Mode.GALLERY)

    def test_camera_failure_cancels_pending_exit_immediately(self):
        self.enter_mirror()
        self.update(Presence.ABSENT, 1.25)
        self.assertIs(self.update(Presence.ABSENT, 1.5, False), Mode.GALLERY)

    def test_camera_lost_at_confirmation_boundary_blocks_entry(self):
        self.update(Presence.PRESENT, 0)
        self.update(Presence.PRESENT, 0.5)
        self.assertIs(self.update(Presence.PRESENT, 1, False), Mode.GALLERY)
        self.enter_mirror(1.25)

    def test_camera_recovery_requires_new_confirmation(self):
        self.enter_mirror()
        self.update(Presence.UNKNOWN, 1.25, False)
        self.enter_mirror(2)

    def test_unknown_interrupts_entry_confirmation(self):
        self.update(Presence.PRESENT, 0)
        self.update(Presence.PRESENT, 0.5)
        self.update(Presence.UNKNOWN, 0.75)
        self.enter_mirror(1)

    def test_unknown_does_not_confirm_absence(self):
        self.enter_mirror()
        self.update(Presence.ABSENT, 1.5)
        for now in range(2, 12):
            self.assertIs(self.update(Presence.UNKNOWN, now), Mode.MIRROR)
        for step in range(8):
            self.assertIs(self.update(Presence.ABSENT, 12 + step * 0.5), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 16), Mode.GALLERY)

    def test_unknown_then_camera_failure_returns_to_gallery(self):
        self.enter_mirror()
        self.update(Presence.UNKNOWN, 1.25)
        self.assertIs(self.update(Presence.UNKNOWN, 1.5, False), Mode.GALLERY)

    def test_silence_does_not_count_toward_entry(self):
        self.update(Presence.PRESENT, 0)
        self.enter_mirror(10)

    def test_silence_does_not_count_toward_exit(self):
        self.enter_mirror()
        self.update(Presence.ABSENT, 2)
        for step in range(8):
            self.assertIs(self.update(Presence.ABSENT, 10 + step * 0.5), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 14), Mode.GALLERY)

    def test_gap_at_limit_is_accepted_but_larger_gap_resets(self):
        self.update(Presence.PRESENT, 0)
        self.assertIs(self.update(Presence.PRESENT, 0.5), Mode.GALLERY)
        self.enter_mirror(1.25)

    def test_repeated_timestamp_does_not_advance_confirmation(self):
        for _ in range(20):
            self.assertIs(self.update(Presence.PRESENT, 0), Mode.GALLERY)
        self.assertIs(self.update(Presence.PRESENT, 0.5), Mode.GALLERY)
        self.assertIs(self.update(Presence.PRESENT, 1), Mode.MIRROR)

    def test_configurable_confirmation_and_sample_gap(self):
        self.machine = StateMachine(
            presence_seconds=0.25, absence_seconds=0.5, max_observation_gap_seconds=0.25
        )
        self.assertIs(self.update(Presence.PRESENT, 10), Mode.GALLERY)
        self.assertIs(self.update(Presence.PRESENT, 10.25), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 10.5), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 10.75), Mode.MIRROR)
        self.assertIs(self.update(Presence.ABSENT, 11), Mode.GALLERY)

    def test_multiple_cycles_require_fresh_confirmation(self):
        self.enter_mirror()
        for step in range(9):
            self.update(Presence.ABSENT, 2 + step * 0.5)
        self.assertIs(self.machine.mode, Mode.GALLERY)
        self.enter_mirror(6.25)

    def test_independent_instances_consume_equivalent_normalized_signals(self):
        other = StateMachine()
        # The controller receives observations, not camera or sensor identities.
        for step in range(5):
            now = step * 0.25
            expected = self.update(Presence.PRESENT, now)
            self.assertIs(other.update(Presence.PRESENT, now=now, camera_available=True), expected)

    def test_invalid_durations_are_rejected(self):
        for name in ("presence_seconds", "absence_seconds", "max_observation_gap_seconds"):
            for value in (0, -1, float("nan"), float("inf"), True, "1", None):
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        StateMachine(**{name: value})

    def test_invalid_timestamps_are_rejected(self):
        for now in (-1, float("nan"), float("inf"), True, "1", None):
            with self.subTest(now=now):
                with self.assertRaises(ValueError):
                    self.update(Presence.PRESENT, now)
        self.enter_mirror()

    def test_clock_regression_does_not_mutate_confirmation(self):
        self.update(Presence.PRESENT, 5)
        self.update(Presence.PRESENT, 5.5)
        with self.assertRaises(ValueError):
            self.update(Presence.ABSENT, 5.25)
        self.assertIs(self.update(Presence.PRESENT, 6), Mode.MIRROR)

    def test_invalid_observation_or_availability_is_rejected(self):
        for presence, available in (("present", True), (None, True), (Presence.PRESENT, 1)):
            with self.subTest(presence=presence, available=available):
                with self.assertRaises(ValueError):
                    self.update(presence, 10, available)
        self.enter_mirror()


if __name__ == "__main__":
    unittest.main()
