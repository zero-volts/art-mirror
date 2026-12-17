"""Validate the frame contract and illustrate its use without a camera."""

from dataclasses import FrozenInstanceError, replace
import unittest

from art_mirror.capture import Capture, CaptureError, PixelFormat, VideoFrame


def make_frame() -> VideoFrame:
    return VideoFrame(
        width=2,
        height=2,
        pixel_format=PixelFormat.RGBA32,
        pitch=8,
        pixels=bytes(range(16)),
        received_at_ns=123,
    )


class VideoFrameTests(unittest.TestCase):

    def test_tightly_packed_frame(self):
        frame = make_frame()
        self.assertEqual((frame.width, frame.height, frame.pitch), (2, 2, 8))
        self.assertIs(frame.pixel_format, PixelFormat.RGBA32)
        self.assertEqual(frame.pixels, bytes(range(16)))
        self.assertEqual(frame.received_at_ns, 123)

    def test_padded_rows_are_supported(self):
        frame = replace(make_frame(), pitch=12, pixels=bytes(range(24)))
        self.assertEqual(frame.pitch, 12)
        self.assertEqual(len(frame.pixels), 24)

    def test_nonpositive_and_noninteger_dimensions_are_rejected(self):
        for name in ("width", "height"):
            for value in (0, -1, True, False, 2.0, "2", None):
                with self.subTest(name=name, value=value):
                    with self.assertRaisesRegex(ValueError, name):
                        replace(make_frame(), **{name: value})

    def test_invalid_pixel_formats_are_rejected(self):
        for value in ("rgba32", "RGB24", None, 0, True):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "format"):
                    replace(make_frame(), pixel_format=value)

    def test_short_or_invalid_pitch_is_rejected(self):
        for value in (0, -1, 7, True, 8.0, "8", None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "pitch"):
                    replace(make_frame(), pitch=value)

    def test_short_and_excess_pixel_buffers_are_rejected(self):
        for length in (0, 15, 17):
            with self.subTest(length=length):
                with self.assertRaisesRegex(ValueError, "length"):
                    replace(make_frame(), pixels=bytes(length))

    def test_padded_buffer_must_include_all_row_padding(self):
        with self.assertRaisesRegex(ValueError, "length"):
            replace(make_frame(), pitch=12, pixels=bytes(20))

    def test_mutable_or_borrowed_pixels_are_rejected(self):
        for value in (bytearray(16), memoryview(bytes(16)), [0] * 16, None):
            with self.subTest(value=type(value).__name__):
                with self.assertRaisesRegex(ValueError, "immutable bytes"):
                    replace(make_frame(), pixels=value)

    def test_invalid_acquisition_timestamp_is_rejected(self):
        for value in (-1, True, False, 1.0, "1", None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "timestamp"):
                    replace(make_frame(), received_at_ns=value)

    def test_zero_timestamp_is_valid(self):
        self.assertEqual(replace(make_frame(), received_at_ns=0).received_at_ns, 0)

    def test_frame_is_immutable(self):
        frame = make_frame()
        with self.assertRaises(FrozenInstanceError):
            frame.width = 1
        with self.assertRaises(TypeError):
            frame.pixels[0] = 0

    def test_owned_snapshot_survives_source_mutation(self):
        source = bytearray(range(16))
        pixels = bytes(source)
        frame = replace(make_frame(), pixels=pixels)
        source[:] = bytes(16)
        self.assertEqual(frame.pixels, bytes(range(16)))
        self.assertIs(frame.pixels, pixels)  # No second copy of already owned bytes.

    def test_frame_repr_omits_pixel_data(self):
        frame = make_frame()
        self.assertIn("width=2", repr(frame))
        self.assertNotIn("pixels=", repr(frame))

    def test_black_opaque_scene_is_a_valid_frame(self):
        frame = replace(make_frame(), pixels=bytes((0, 0, 0, 255)) * 4)
        self.assertEqual(len(frame.pixels), 16)


class FakeCapture:
    """Test double illustrating the lifecycle contract, not a native adapter."""

    def __init__(self) -> None:
        self.active = False
        self.owns_resource = False
        self.fail_initialize = False
        self.fail_read = False
        self.next_frame = None

    def initialize(self) -> None:
        if self.active or self.owns_resource:
            raise CaptureError("Capture already initialized")
        self.owns_resource = True
        if self.fail_initialize:
            raise CaptureError("Device initialization failed")
        self.active = True

    def read_frame(self):
        if not self.active:
            raise CaptureError("Capture not initialized")
        if self.fail_read:
            raise CaptureError("Device disconnected")
        frame, self.next_frame = self.next_frame, None
        return frame

    def shutdown(self) -> None:
        self.active = False
        self.owns_resource = False
        self.next_frame = None


class CaptureContractTests(unittest.TestCase):

    def setUp(self):
        self.fake = FakeCapture()
        self.capture: Capture = self.fake
        self.addCleanup(self.capture.shutdown)

    def test_no_frame_is_normal_and_frame_is_delivered_once(self):
        self.capture.initialize()
        self.assertIsNone(self.capture.read_frame())
        frame = make_frame()
        self.fake.next_frame = frame
        self.assertIs(self.capture.read_frame(), frame)
        self.assertIsNone(self.capture.read_frame())

    def test_inactive_capture_reports_error(self):
        with self.assertRaises(CaptureError):
            self.capture.read_frame()
        self.capture.initialize()
        self.capture.shutdown()
        with self.assertRaises(CaptureError):
            self.capture.read_frame()

    def test_double_initialization_is_rejected(self):
        self.capture.initialize()
        with self.assertRaises(CaptureError):
            self.capture.initialize()

    def test_read_failure_is_distinct_from_no_frame(self):
        self.capture.initialize()
        self.fake.fail_read = True
        with self.assertRaisesRegex(CaptureError, "disconnected"):
            self.capture.read_frame()
        self.capture.shutdown()
        self.assertFalse(self.fake.owns_resource)

    def test_partial_initialization_can_be_cleaned_up_and_retried(self):
        self.fake.fail_initialize = True
        with self.assertRaises(CaptureError):
            self.capture.initialize()
        self.assertTrue(self.fake.owns_resource)
        self.capture.shutdown()
        self.capture.shutdown()
        self.assertFalse(self.fake.owns_resource)
        self.fake.fail_initialize = False
        self.capture.initialize()
        self.assertIsNone(self.capture.read_frame())

    def test_shutdown_is_idempotent_and_issued_frames_survive(self):
        self.capture.shutdown()
        self.capture.initialize()
        frame = make_frame()
        self.fake.next_frame = frame
        issued = self.capture.read_frame()
        self.capture.shutdown()
        self.capture.shutdown()
        self.assertEqual(issued.pixels, bytes(range(16)))
        self.assertFalse(self.fake.owns_resource)


if __name__ == "__main__":
    unittest.main()
