"""Run the manual mirror composition with the production SDL3 adapters."""

import argparse
from dataclasses import asdict
import json
import logging
import math
import resource
import sys

from art_mirror.capture import CaptureError
from art_mirror.captures.profiles import CameraProfile
from art_mirror.captures.sdl3_capture import SDL3Capture
from art_mirror.mirror import MirrorApplication, MirrorQuit
from art_mirror.renderer import RendererError, RendererEvent
from art_mirror.renderers.sdl3_renderer import SDL3Renderer


def seconds(value):
    duration = float(value)
    if not math.isfinite(duration) or not 0 < duration <= 300:
        raise argparse.ArgumentTypeError("Duration must be greater than 0 and at most 300 seconds")
    return duration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--profile", choices=[p.value for p in CameraProfile], default="auto")
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--rotation", type=int, choices=(0, 90, 270), default=0)
    parser.add_argument("--fit", choices=("cover", "contain"), default="cover")
    parser.add_argument("--duration", type=seconds, default=30.0)
    args = parser.parse_args()
    if args.camera < 0:
        parser.error("Camera index must be nonnegative")
    if args.rotation and not args.fullscreen:
        parser.error("Rotation is only supported in fullscreen")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    renderer = SDL3Renderer(fullscreen=args.fullscreen, rotation=args.rotation, fit=args.fit)

    def pump(camera_handler):
        if renderer.poll_events(camera_handler) is RendererEvent.QUIT:
            raise MirrorQuit()

    capture = SDL3Capture(CameraProfile(args.profile), args.camera, event_pump=pump)
    try:
        report = MirrorApplication(capture, renderer,
                                   camera_timestamp=lambda: capture.last_camera_timestamp_ns).run(args.duration)
        result = asdict(report)
        result["profile"] = args.profile
        result["effective_mode"] = asdict(capture.effective_mode) if capture.effective_mode else None
        result["process_peak_RSS_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
            1024 ** 2 if sys.platform == "darwin" else 1024)
        print("\n=== Integrated mirror summary ===")
        print(json.dumps(result, indent=2), flush=True)
        print("Capture and renderer shutdown completed; no frames saved or transmitted.")
        return 130 if report.reason == "interrupted" else 0
    except (CaptureError, RendererError, ValueError, OSError) as error:
        print(f"Mirror failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
