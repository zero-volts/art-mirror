"""Run the integrated session with a native dummy renderer and synthetic video."""

import os
from pathlib import Path

from art_mirror.capture import CaptureError, PixelFormat, VideoFrame
from art_mirror.gallery import Gallery
from art_mirror.interactive import InteractiveApplication, InteractiveQuit
from art_mirror.renderer import RendererEvent
from art_mirror.renderers.sdl3_renderer import SDL3Renderer
from art_mirror.state_machine import Presence


class SyntheticClock:
    now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, delay):
        self.now += delay


class SyntheticCapture:
    def __init__(self, clock, fail):
        self.clock, self.fail = clock, fail
        self.active = False
        self.frame = VideoFrame(4, 2, PixelFormat.RGBA32, 16,
                                bytes((255, 0, 0, 255, 0, 255, 0, 255) * 4), 0)

    def initialize(self):
        self.active = True

    def read_frame(self):
        self.clock.sleep(0.095)
        if self.fail and self.clock() >= 5:
            raise CaptureError("Synthetic disconnection")
        return self.frame

    def shutdown(self):
        self.active = False


class RecordingRenderer(SDL3Renderer):
    def __init__(self, clock):
        super().__init__(fullscreen=False)
        self.clock = clock
        self.artwork = []
        self.frames = 0

    def present_image(self, path):
        super().present_image(path)
        self.artwork.append((path, self.clock()))

    def present_frame(self, frame):
        super().present_frame(frame)
        self.frames += 1


def verify(fail):
    fixtures = Path(__file__).resolve().parents[1] / "01-pysdl2" / "fixtures"
    first, second = fixtures / "landscape.jpg", fixtures / "portrait.png"
    clock = SyntheticClock()
    renderer = RecordingRenderer(clock)
    capture = SyntheticCapture(clock, fail)

    def pump(active):
        if renderer.poll_events(lambda *_: None) is RendererEvent.QUIT:
            raise InteractiveQuit()

    app = InteractiveApplication(
        Gallery([first, second], order="sequential"), renderer, capture, 5,
        observe=lambda elapsed: Presence.PRESENT if 2 <= elapsed < 7 else Presence.ABSENT,
        pump=pump, clock=clock, sleep=clock.sleep,
    )
    result = app.run(12 if fail else 19)
    if (result != 0 or capture.active or renderer.frames == 0
            or renderer._window is not None
            or [p for p, _ in renderer.artwork] != [first, first, second]):
        raise RuntimeError("Integrated native transition check failed")
    restored, following = renderer.artwork[1][1], renderer.artwork[2][1]
    if not 5 <= following - restored <= 5.11:
        raise RuntimeError("Gallery interval was not restarted")
    print(f"Native SDL3 {'failure' if fail else 'normal'} transition passed: "
          f"{renderer.frames} synthetic frames; same artwork restored; next artwork after full interval.")


if __name__ == "__main__":
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_RENDER_DRIVER"] = "software"
    verify(False)
    verify(True)
