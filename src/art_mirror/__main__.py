"""Command-line entry point and composition root for Art Mirror."""

import argparse
import logging
from pathlib import Path
from typing import Optional, Sequence

from .app import Application
from .catalog import CatalogError, discover_images
from .config import ConfigError, load_config
from .gallery import Gallery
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
    args = parser.parse_args(argv)
    if args.windowed and args.rotation != 0:
        parser.error("--rotation 90/270 requires fullscreen (omit --windowed)")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    try:
        config = load_config(args.config)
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
        renderer = renderer_class(fullscreen=not args.windowed, rotation=args.rotation,
                                  fit=config.fit, auto_crop_limit_percent=config.auto_crop_limit_percent)
        return Application(gallery, renderer, config.interval_seconds).run()
    except ConfigError as error:
        logger.error("%s", error)
        return 1
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
