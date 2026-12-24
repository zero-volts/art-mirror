"""Command-line entry point and composition root for Art Mirror."""

import argparse
import logging
import math
from pathlib import Path
from typing import Optional, Sequence

from .app import Application
from .catalog import CatalogError, discover_images
from .config import ConfigError, load_config
from .gallery import Gallery
from .captures.profiles import CameraProfile, select_detection_mode
from .captures.sdl3_capture import SDL3Capture
from .detection import DetectorError
from .interactive import InteractiveQuit
from .motion_application import MotionApplication
from .opencv_detector import (BACKGROUND_STARTUP_TIMEOUT_SECONDS, DEFAULT_DETECTOR,
                             DEFAULT_FOREGROUND_PERCENT, OPENCV_DETECTORS, OpenCVBackgroundDetector)
from .renderer import RendererEvent
from .state_machine import Mode
from .geometry import SUPPORTED_ROTATIONS
from .renderers.sdl_renderer import SDLRenderer
from .renderers.sdl3_renderer import SDL3Renderer


logger = logging.getLogger(__name__)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Art Mirror — local portrait gallery")
    parser.add_argument("--config", type=Path, default=Path("config.json"),
                        help="Configuration JSON (default: config.json in working directory)")
    parser.add_argument("--windowed", action="store_true",
                        help="Development window (450x800); fullscreen by default")
    parser.add_argument("--rotation", type=int, choices=SUPPORTED_ROTATIONS, default=0,
                        help="Clockwise image rotation in fullscreen (default: 0)")
    parser.add_argument("--renderer", choices=("sdl2", "sdl3"), default="sdl2",
                        help="Rendering backend (SDL2 baseline by default)")
    parser.add_argument("--motion", action="store_true",
                        help="Enable experimental camera-driven gallery/mirror mode (SDL3)")
    parser.add_argument("--detector", choices=OPENCV_DETECTORS, default=None,
                        help="Motion detector (default: opencv-absdiff; foreground models require an empty startup scene)")
    parser.add_argument("--foreground-percent", type=float,
                        help=f"Minimum connected foreground area (default: {DEFAULT_FOREGROUND_PERCENT:g})")
    parser.add_argument("--motion-diagnostics", action="store_true",
                        help="Log entry confirmation timing and per-mode CPU/analysis summaries")
    parser.add_argument("--camera", type=int, default=0, help="Camera index for motion mode")
    parser.add_argument("--camera-profile", choices=("auto", "lightweight"), default="auto",
                        help="Mirror capture profile (default: HD-first auto)")
    parser.add_argument("--duration", type=float, help="Optional motion session duration in seconds")
    args = parser.parse_args(argv)
    if args.motion and args.renderer != "sdl3":
        parser.error("--motion requires --renderer sdl3")
    if args.detector is not None and not args.motion:
        parser.error("--detector requires --motion")
    if args.detector is None:
        args.detector = DEFAULT_DETECTOR
    if args.foreground_percent is not None and (
            not args.motion or not math.isfinite(args.foreground_percent)
            or not 0.01 <= args.foreground_percent <= 100):
        parser.error("--foreground-percent requires --motion and a finite value from 0.01 to 100")
    if args.motion_diagnostics and not args.motion:
        parser.error("--motion-diagnostics requires --motion")
    if args.camera < 0:
        parser.error("--camera must be nonnegative")
    if args.duration is not None and (not args.motion or not math.isfinite(args.duration) or args.duration <= 0):
        parser.error("--duration requires --motion and a positive finite number")
    if args.windowed and args.rotation != 0:
        parser.error("--rotation 90/270 requires fullscreen (omit --windowed)")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    try:
        config = load_config(args.config)
        if config.mat.enabled and args.renderer != "sdl3":
            raise ConfigError("Digital mat requires --renderer sdl3")
        try:
            paths = discover_images(config.images_directory)
        except CatalogError as error:
            logger.warning("%s; starting with an empty gallery", error)
            paths = []

        logger.info("Gallery: %s | %d candidates | interval=%g s | order=%s | fit=%s | auto_crop_limit_percent=%g",
                    config.images_directory, len(paths), config.interval_seconds, config.order, config.fit,
                    config.auto_crop_limit_percent)
        gallery = Gallery(paths, order=config.order)
        renderer_class = SDL3Renderer if args.renderer == "sdl3" else SDLRenderer
        renderer_options = {"mat": config.mat} if args.renderer == "sdl3" else {}
        renderer = renderer_class(fullscreen=not args.windowed, rotation=args.rotation,
                                  fit=config.fit, auto_crop_limit_percent=config.auto_crop_limit_percent,
                                  **renderer_options)
        if args.motion:
            try:
                minimum = (DEFAULT_FOREGROUND_PERCENT if args.foreground_percent is None
                           else args.foreground_percent)
                detector = OpenCVBackgroundDetector(backend=args.detector, foreground_percent=minimum)
            except DetectorError as error:
                logger.warning("Motion unavailable; continuing gallery: %s", error)
                # Preserve the bounded diagnostic even without OpenCV or NumPy.
                detector = None

            def pump_events(handler):
                if renderer.poll_events(handler) is RendererEvent.QUIT:
                    raise InteractiveQuit()

            def capture_factory(mode):
                return SDL3Capture(
                    CameraProfile(args.camera_profile), args.camera, event_pump=pump_events,
                    mode_selector=select_detection_mode if mode is Mode.GALLERY else None,
                )

            def pump(capture):
                pump_events(capture.handle_camera_event if capture is not None else lambda *_: None)

            return MotionApplication(
                gallery, renderer, capture_factory, detector, config.interval_seconds, pump=pump,
                initial_detector_timeout_seconds=BACKGROUND_STARTUP_TIMEOUT_SECONDS,
                diagnostics=args.motion_diagnostics,
            ).run(args.duration)

        return Application(gallery, renderer, config.interval_seconds).run()
    except ConfigError as error:
        logger.error("%s", error)
        return 1
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
