"""SDL2 adapter for still-image presentation on the main thread."""

import ctypes
import logging
import os
from pathlib import Path
from typing import Optional

from ..geometry import (DEFAULT_AUTO_CROP_LIMIT_PERCENT, SUPPORTED_FITS, SUPPORTED_ROTATIONS,
                        adaptive_fit, bounded_texture_size, contain_rect, cover_rect,
                        destination_rect, logical_size, validate_auto_crop_limit_percent)
from ..renderer import InvalidImageError, RendererError, RendererEvent


logger = logging.getLogger(__name__)

# SDL_image exposes text, not a structured error category. Only recognize
# explicit file/format diagnostics; unknown and resource errors are fatal.
INVALID_FORMAT_ERRORS = frozenset({
    "unsupported image format",
    "corrupt png",
    "corrupt jpeg",
    "not a png file",
    "not a jpeg file",
    "invalid png",
    "invalid jpeg",
})


def _load_libraries():
    # Keep the adapter importable and unit-testable without SDL installed.
    try:
        import sdl2
        import sdl2.sdlimage
    except (ImportError, OSError, RuntimeError) as error:
        raise RendererError(f"Cannot load SDL2/SDL2_image: {error}") from error
    return sdl2, sdl2.sdlimage


def _is_file_error(path: Path, message: str) -> bool:
    diagnostic = message.strip().lower()
    if diagnostic in INVALID_FORMAT_ERRORS or diagnostic.startswith("not a jpeg file:"):
        return True
    if diagnostic.startswith("couldn't open "):
        # Confirm file access failure where possible. EMFILE, ENOMEM, etc.
        # are system failures, not reasons to discard an image.
        try:
            with path.open("rb"):
                pass
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError, PermissionError):
            return True
        except OSError:
            return False
    return False


class SDLRenderer:
    """Own a single SDL window, renderer and current image texture."""

    def __init__(self, *, fullscreen: bool = True, rotation: int = 0, fit: str = "cover",
                 auto_crop_limit_percent: float = DEFAULT_AUTO_CROP_LIMIT_PERCENT) -> None:
        if type(rotation) is not int or rotation not in SUPPORTED_ROTATIONS:
            raise ValueError("Rotation must be 0, 90 or 270 degrees")
        if not fullscreen and rotation != 0:
            raise ValueError("Rotation is only supported in fullscreen")
        if fit not in SUPPORTED_FITS:
            raise ValueError("Fit must be 'cover', 'contain' or 'auto'")
        self._fit = fit
        self._auto_crop_limit_percent = validate_auto_crop_limit_percent(auto_crop_limit_percent)
        self._max_texture_width = self._max_texture_height = 0
        self._fullscreen = fullscreen
        self._rotation = rotation
        self._sdl = None
        self._img = None
        self._video_initialized = False
        self._image_initialized = False
        self._ready = False
        self._window = None
        self._renderer = None
        self._texture = None
        self._current_path: Optional[Path] = None
        self._previous_cursor: Optional[int] = None

    def initialize(self) -> None:
        if self._video_initialized:
            raise RendererError("SDLRenderer already initialized; call shutdown first")

        self._sdl, self._img = _load_libraries()
        sdl, img = self._sdl, self._img

        self._check(sdl.SDL_InitSubSystem(sdl.SDL_INIT_VIDEO), "SDL_InitSubSystem")
        self._video_initialized = True

        formats = img.IMG_INIT_JPG | img.IMG_INIT_PNG
        # IMG_Init can initialize only some codecs; always balance the attempt.
        self._image_initialized = True
        sdl.SDL_ClearError()
        if img.IMG_Init(formats) & formats != formats:
            raise self._error("IMG_Init (JPEG/PNG codecs required)")

        flags = (sdl.SDL_WINDOW_FULLSCREEN_DESKTOP if self._fullscreen
                 else sdl.SDL_WINDOW_RESIZABLE)
        self._window = self._require_pointer(sdl.SDL_CreateWindow(
            b"Art Mirror", sdl.SDL_WINDOWPOS_CENTERED, sdl.SDL_WINDOWPOS_CENTERED,
            450, 800, flags), "SDL_CreateWindow")
        # Same driver selection as the T02 spike, including software fallback.
        sdl.SDL_SetHint(sdl.SDL_HINT_RENDER_SCALE_QUALITY, b"linear")
        self._renderer = self._require_pointer(
            sdl.SDL_CreateRenderer(self._window, -1, 0), "SDL_CreateRenderer")

        output_width, output_height = self._output_size()
        if self._fullscreen:
            self._previous_cursor = self._check(
                sdl.SDL_ShowCursor(sdl.SDL_QUERY), "SDL_ShowCursor(query)")
            self._check(sdl.SDL_ShowCursor(sdl.SDL_DISABLE), "SDL_ShowCursor(hide)")

        info = sdl.SDL_RendererInfo()
        self._check(sdl.SDL_GetRendererInfo(self._renderer, ctypes.byref(info)),
                    "SDL_GetRendererInfo")
        self._max_texture_width = info.max_texture_width
        self._max_texture_height = info.max_texture_height
        logger.info("video=%s renderer=%s accelerated=%s output=%dx%d rotation=%d fit=%s auto_crop_limit_percent=%g max_texture=%dx%d",
                    self._decode(sdl.SDL_GetCurrentVideoDriver()),
                    self._decode(info.name),
                    bool(info.flags & sdl.SDL_RENDERER_ACCELERATED),
                    output_width, output_height, self._rotation, self._fit,
                    self._auto_crop_limit_percent, self._max_texture_width, self._max_texture_height)
        self._ready = True

    def present_image(self, path: Path) -> None:
        self._require_ready()
        sdl, img = self._sdl, self._img

        sdl.SDL_ClearError()
        surface = img.IMG_Load(os.fsencode(path))
        if not surface:
            message = self._native_error()
            error_type = InvalidImageError if _is_file_error(path, message) else RendererError
            raise error_type(f"IMG_Load({path}): {message}")

        try:
            scaled = self._scale_surface_if_needed(surface, path)
            if scaled is not surface:
                sdl.SDL_FreeSurface(surface)
                surface = scaled
            sdl.SDL_ClearError()
            texture = self._require_pointer(
                sdl.SDL_CreateTextureFromSurface(self._renderer, surface),
                "SDL_CreateTextureFromSurface", path)
        finally:
            sdl.SDL_FreeSurface(surface)

        # Only replace the current texture after the new image has been drawn.
        try:
            self._draw(texture, path, log_fit=True)
        except BaseException:
            sdl.SDL_DestroyTexture(texture)
            raise

        old_texture = self._texture
        self._texture, self._current_path = texture, path
        if old_texture:
            sdl.SDL_DestroyTexture(old_texture)

    def _scale_surface_if_needed(self, surface, path: Path):
        """Return the original surface or a new bounded surface owned by the caller."""
        sdl = self._sdl
        width, height = surface.contents.w, surface.contents.h
        if min(width, height) <= 0:
            raise RendererError(f"Invalid surface dimensions ({path})")
        new_width, new_height = bounded_texture_size(
            width, height, self._max_texture_width, self._max_texture_height)
        if (new_width, new_height) == (width, height):
            return surface

        # Convert indexed/color-key images to explicit alpha before scaling.
        # Regular RGB/RGBA surfaces retain their native format.
        source = surface
        scaled = None
        fmt = surface.contents.format.contents
        try:
            if fmt.palette or fmt.BitsPerPixel < 16 or sdl.SDL_HasColorKey(surface):
                source = self._require_pointer(
                    sdl.SDL_ConvertSurfaceFormat(surface, sdl.SDL_PIXELFORMAT_RGBA32, 0),
                    "SDL_ConvertSurfaceFormat", path)
                fmt = source.contents.format.contents
            scaled = self._require_pointer(
                sdl.SDL_CreateRGBSurfaceWithFormat(0, new_width, new_height,
                                                   fmt.BitsPerPixel, fmt.format),
                "SDL_CreateRGBSurfaceWithFormat", path)
            # Copy alpha instead of blending the source into an empty surface.
            self._check(sdl.SDL_SetSurfaceBlendMode(source, sdl.SDL_BLENDMODE_NONE),
                        "SDL_SetSurfaceBlendMode", path)
            self._check(sdl.SDL_BlitScaled(source, None, scaled, None),
                        "SDL_BlitScaled", path)
            if fmt.Amask:
                self._check(sdl.SDL_SetSurfaceBlendMode(scaled, sdl.SDL_BLENDMODE_BLEND),
                            "SDL_SetSurfaceBlendMode", path)
        except BaseException:
            if scaled:
                sdl.SDL_FreeSurface(scaled)
            raise
        finally:
            if source is not surface:
                sdl.SDL_FreeSurface(source)
        logger.info("Image resized for texture limit: %s | %dx%d -> %dx%d",
                    path, width, height, new_width, new_height)
        return scaled

    def present_black(self) -> None:
        self._require_ready()
        self._draw(None)
        self._release_texture()

    def wait_event(self, timeout_ms: int) -> RendererEvent:
        self._require_ready()
        sdl = self._sdl
        event = sdl.SDL_Event()
        # SDL reports both timeout and failure with 0. Clear stale errors first.
        sdl.SDL_ClearError()
        if not sdl.SDL_WaitEventTimeout(ctypes.byref(event), timeout_ms):
            message = sdl.SDL_GetError()
            if message:
                raise RendererError(f"SDL_WaitEventTimeout: {self._decode(message)}")
            return RendererEvent.NONE

        if event.type == sdl.SDL_QUIT or (
            event.type == sdl.SDL_KEYDOWN and event.key.keysym.sym == sdl.SDLK_ESCAPE
        ):
            return RendererEvent.QUIT

        if event.type == sdl.SDL_RENDER_DEVICE_RESET:
            raise RendererError("SDL_RENDER_DEVICE_RESET: graphics device lost")

        if event.type == sdl.SDL_WINDOWEVENT:
            if event.window.event == sdl.SDL_WINDOWEVENT_CLOSE:
                return RendererEvent.QUIT
            if event.window.event in (
                sdl.SDL_WINDOWEVENT_EXPOSED, sdl.SDL_WINDOWEVENT_SIZE_CHANGED,
                sdl.SDL_WINDOWEVENT_RESTORED,
            ):
                self._draw(self._texture, self._current_path)
        elif event.type == sdl.SDL_RENDER_TARGETS_RESET:
            self._draw(self._texture, self._current_path)

        return RendererEvent.NONE

    def shutdown(self) -> None:
        """Release only owned resources; also safe after a partial initialize."""
        self._ready = False
        if self._sdl is None:
            return
        sdl = self._sdl
        cursor_error = None
        self._release_texture()
        if self._renderer:
            sdl.SDL_DestroyRenderer(self._renderer)
            self._renderer = None
        if self._previous_cursor is not None:
            try:
                self._check(sdl.SDL_ShowCursor(self._previous_cursor),
                            "SDL_ShowCursor(restore)")
            except RendererError as error:
                cursor_error = error
            self._previous_cursor = None
        if self._window:
            sdl.SDL_DestroyWindow(self._window)
            self._window = None
        if self._image_initialized:
            self._img.IMG_Quit()
            self._image_initialized = False
        if self._video_initialized:
            sdl.SDL_QuitSubSystem(sdl.SDL_INIT_VIDEO)
            self._video_initialized = False
        if cursor_error:
            raise cursor_error

    def _output_size(self, path: Optional[Path] = None) -> tuple[int, int]:
        width, height = ctypes.c_int(), ctypes.c_int()
        self._check(self._sdl.SDL_GetRendererOutputSize(
            self._renderer, ctypes.byref(width), ctypes.byref(height)),
            "SDL_GetRendererOutputSize", path)
        w, h = width.value, height.value
        if min(w, h) <= 0:
            raise RendererError(f"Invalid output dimensions: {w}x{h}")
        if self._fullscreen:
            if w == h:
                raise RendererError(f"Output {w}x{h} cannot provide a portrait orientation")
            if w > h and self._rotation == 0:
                raise RendererError(
                    f"Landscape output {w}x{h}; specify --rotation 90 or --rotation 270")
            if w < h and self._rotation != 0:
                raise RendererError(f"Portrait output {w}x{h}; use --rotation 0")
        return w, h

    def _draw(self, texture, path: Optional[Path] = None, *, log_fit: bool = False) -> None:
        sdl = self._sdl
        crop = destination = None
        crop_percent = None
        selected_fit = self._fit
        if texture:
            iw, ih = ctypes.c_int(), ctypes.c_int()
            self._check(sdl.SDL_QueryTexture(texture, None, None,
                                            ctypes.byref(iw), ctypes.byref(ih)),
                        "SDL_QueryTexture", path)
            ow, oh = self._output_size(path)
            if min(iw.value, ih.value) <= 0:
                raise RendererError(f"Invalid texture dimensions ({path})")
            logical_width, logical_height = logical_size(ow, oh, self._rotation)
            if selected_fit == "auto":
                selected_fit, crop_percent = adaptive_fit(
                    iw.value, ih.value, logical_width, logical_height,
                    self._auto_crop_limit_percent)
            if selected_fit == "contain":
                crop = sdl.SDL_Rect(0, 0, iw.value, ih.value)
                rect = contain_rect(iw.value, ih.value, ow, oh, self._rotation)
                destination = (sdl.SDL_FRect(*rect) if self._rotation
                               else sdl.SDL_Rect(int(rect.x), int(rect.y), rect.width, rect.height))
            else:
                crop = sdl.SDL_Rect(*cover_rect(iw.value, ih.value, logical_width, logical_height))
                if self._rotation:
                    destination = sdl.SDL_FRect(*destination_rect(ow, oh, self._rotation))

        self._check(sdl.SDL_SetRenderDrawColor(self._renderer, 0, 0, 0, 255),
                    "SDL_SetRenderDrawColor", path)
        self._check(sdl.SDL_RenderClear(self._renderer), "SDL_RenderClear", path)
        if texture:
            if not self._rotation:
                self._check(sdl.SDL_RenderCopy(
                    self._renderer, texture, ctypes.byref(crop),
                    ctypes.byref(destination) if destination is not None else None),
                    "SDL_RenderCopy", path)
            else:
                self._check(sdl.SDL_RenderCopyExF(
                    self._renderer, texture, ctypes.byref(crop), ctypes.byref(destination),
                    self._rotation, None, sdl.SDL_FLIP_NONE), "SDL_RenderCopyExF", path)
        # SDL2 returns void: no direct status or physical display confirmation.
        sdl.SDL_RenderPresent(self._renderer)
        if log_fit and crop_percent is not None:
            logger.info("Auto fit: %s | cover_crop=%.1f%% | limit=%g%% | selected=%s",
                        path, crop_percent, self._auto_crop_limit_percent, selected_fit)

    def _release_texture(self) -> None:
        if self._texture:
            self._sdl.SDL_DestroyTexture(self._texture)
            self._texture = None
        self._current_path = None

    def _require_ready(self) -> None:
        if not self._ready:
            raise RendererError("SDLRenderer is not initialized")

    @staticmethod
    def _decode(message) -> str:
        return message.decode(errors="replace") if message else "(unavailable)"

    def _native_error(self) -> str:
        return self._decode(self._sdl.SDL_GetError())

    def _error(self, operation: str, path: Optional[Path] = None) -> RendererError:
        message = self._native_error()
        context = f"({path})" if path is not None else ""
        return RendererError(f"{operation}{context}: {message}")

    def _check(self, result: int, operation: str, path: Optional[Path] = None) -> int:
        if result < 0:
            raise self._error(operation, path)
        return result

    def _require_pointer(self, pointer, operation: str, path: Optional[Path] = None):
        if not pointer:
            raise self._error(operation, path)
        return pointer
