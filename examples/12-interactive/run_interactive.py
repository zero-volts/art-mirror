"""Validate gallery/mirror transitions with keyboard or timed presence."""

import argparse
import logging
import math
from pathlib import Path

from art_mirror.captures.profiles import CameraProfile
from art_mirror.captures.sdl3_capture import SDL3Capture
from art_mirror.catalog import CatalogError, discover_images
from art_mirror.config import ConfigError, load_config
from art_mirror.gallery import Gallery
from art_mirror.interactive import InteractiveApplication, InteractiveQuit
from art_mirror.renderer import RendererEvent
from art_mirror.renderers.sdl3_renderer import SDL3Renderer
from art_mirror.state_machine import Presence

LOG = logging.getLogger(__name__)


def positive_seconds(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("Time must be positive and finite")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.json"))
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--profile", choices=[p.value for p in CameraProfile], default="lightweight")
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--rotation", type=int, choices=(0, 90, 270), default=0)
    parser.add_argument("--duration", type=positive_seconds, default=30.0)
    parser.add_argument("--interval", type=positive_seconds, help="Override gallery interval for this run")
    parser.add_argument("--presence-window", type=float, nargs=2, metavar=("START", "END"),
                        action="append", help="Simulate presence from START to END seconds; repeatable")
    args = parser.parse_args(argv)
    if args.camera < 0:
        parser.error("Camera index must be nonnegative")
    if args.rotation and not args.fullscreen:
        parser.error("Rotation requires fullscreen")
    if args.duration > 300:
        parser.error("Duration must be at most 300 seconds")
    windows = sorted(args.presence_window or [])
    for start, end in windows:
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= args.duration):
            parser.error("Presence windows require 0 <= START < END <= duration")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    try:
        config = load_config(args.config)
    except ConfigError as error:
        LOG.error("%s", error)
        return 1
    try:
        paths = discover_images(config.images_directory)
    except CatalogError as error:
        LOG.warning("%s; starting with an empty gallery", error)
        paths = []
    interval = args.interval if args.interval is not None else config.interval_seconds
    renderer = SDL3Renderer(fullscreen=args.fullscreen, rotation=args.rotation,
                            fit=config.fit, auto_crop_limit_percent=config.auto_crop_limit_percent)
    simulated = False

    def set_presence(present):
        nonlocal simulated
        if simulated != present:
            LOG.info("Simulated presence: %s", present)
        simulated = present

    def observe(elapsed):
        # A timed run is authoritative; local M/G input is enabled in manual runs.
        present = any(start <= elapsed < end for start, end in windows) if windows else simulated
        return Presence.PRESENT if present else Presence.ABSENT

    def pump(camera_handler):
        simulation_handler = None if windows else set_presence
        if renderer.poll_events(camera_handler, simulation_handler=simulation_handler) is RendererEvent.QUIT:
            raise InteractiveQuit()

    capture = SDL3Capture(CameraProfile(args.profile), args.camera, event_pump=pump)

    def pump_session(active):
        pump(capture.handle_camera_event if active else lambda *_: None)

    LOG.info("Gallery: %s | %d candidates | interval=%g s | order=%s | fit=%s",
             config.images_directory, len(paths), interval, config.order, config.fit)
    if windows:
        LOG.info("Timed simulated presence windows: %s", windows)
    else:
        LOG.info("Press M for simulated presence, G for absence, Esc to quit")
    return InteractiveApplication(
        Gallery(paths, order=config.order), renderer, capture, interval,
        observe=observe, pump=pump_session,
    ).run(args.duration)


if __name__ == "__main__":
    raise SystemExit(main())
