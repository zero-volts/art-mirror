"""SDL3 adapter for still-image and mirrored video rendering."""
import ctypes as C
import logging
import os
from pathlib import Path
from typing import Optional

from ..capture import VideoFrame
from ..geometry import (
    DEFAULT_AUTO_CROP_LIMIT_PERCENT, SUPPORTED_FITS, SUPPORTED_ROTATIONS,
    adaptive_fit, bounded_texture_size, contain_rect, cover_rect,
    destination_rect, logical_size, validate_auto_crop_limit_percent,
)
from ..renderer import InvalidImageError, RendererError, RendererEvent
from .image_errors import _is_file_error
from . import sdl3_native as native


logger = logging.getLogger(__name__)


class SDL3Renderer:
    """Own one native window, renderer and current texture; no camera access."""

    def __init__(self, *, fullscreen: bool = True, rotation: int = 0, fit: str = "cover",
                 auto_crop_limit_percent: float = DEFAULT_AUTO_CROP_LIMIT_PERCENT) -> None:
        if type(rotation) is not int or rotation not in SUPPORTED_ROTATIONS:
            raise ValueError("Rotation must be 0, 90 or 270 degrees")
        if not fullscreen and rotation:
            raise ValueError("Rotation is only supported in fullscreen")
        if fit not in SUPPORTED_FITS:
            raise ValueError("Fit must be 'cover', 'contain' or 'auto'")
        self._fullscreen, self._rotation, self._fit = fullscreen, rotation, fit
        self._auto_crop_limit_percent = validate_auto_crop_limit_percent(auto_crop_limit_percent)
        self._sdl = self._img = None
        self._video_initialized = self._ready = False
        self._window = self._renderer = self._texture = None
        self._current_path: Optional[Path] = None
        self._video_size = None
        self._previous_cursor: Optional[bool] = None
        self._max_texture_size = 0
        self._kms_mode = None
        self._kms_output_logged = False

    def initialize(self) -> None:
        if self._video_initialized:
            raise RendererError("SDL3Renderer already initialized; call shutdown first")
        self._sdl, self._img = native.load_libraries()
        sdl = self._sdl
        self._check(sdl.SDL_InitSubSystem(native.SDL_INIT_VIDEO), "SDL_InitSubSystem")
        self._video_initialized = True
        self._create_window()
        self._renderer = self._check(sdl.SDL_CreateRenderer(self._window, None),
                                     "SDL_CreateRenderer")
        output_w, output_h = self._output_size()
        if self._fullscreen:
            self._previous_cursor = bool(sdl.SDL_CursorVisible())
            self._check(sdl.SDL_HideCursor(), "SDL_HideCursor")
        props = self._check(sdl.SDL_GetRendererProperties(self._renderer), "SDL_GetRendererProperties")
        self._max_texture_size = max(0, sdl.SDL_GetNumberProperty(
            props, native.MAX_TEXTURE_SIZE_PROPERTY, 0))
        logger.info("video=%s renderer=%s output=%dx%d rotation=%d fit=%s "
                    "auto_crop_limit_percent=%g max_texture=%dx%d SDL=%s SDL_image=%s",
                    native.decode(sdl.SDL_GetCurrentVideoDriver()),
                    native.decode(sdl.SDL_GetRendererName(self._renderer)), output_w, output_h,
                    self._rotation, self._fit, self._auto_crop_limit_percent,
                    self._max_texture_size, self._max_texture_size,
                    native.version(sdl.SDL_GetVersion()), native.version(self._img.IMG_Version()))
        self._ready = True

    def _create_window(self) -> None:
        sdl = self._sdl
        driver = native.decode(sdl.SDL_GetCurrentVideoDriver()).lower()
        if self._fullscreen and driver == "kmsdrm":
            display_id = self._check(sdl.SDL_GetPrimaryDisplay(), "SDL_GetPrimaryDisplay")
            current = self._check(sdl.SDL_GetCurrentDisplayMode(display_id),
                                  "SDL_GetCurrentDisplayMode").contents
            width, height, refresh = current.w, current.h, current.refresh_rate
            if min(width, height) <= 0:
                raise RendererError("Invalid current KMSDRM display mode")
            mode = native.DisplayMode()
            self._check(sdl.SDL_GetClosestFullscreenDisplayMode(
                display_id, width, height, refresh, False, C.byref(mode)),
                "SDL_GetClosestFullscreenDisplayMode")
            if (mode.w, mode.h) != (width, height):
                raise RendererError(f"KMSDRM original resolution {width}x{height} unavailable; "
                                    f"closest mode {mode.w}x{mode.h}")
            # SDL 3.2 KMSDRM may otherwise change the desktop fullscreen resolution.
            self._window = self._check(sdl.SDL_CreateWindow(b"Art Mirror", width, height, 0),
                                       "SDL_CreateWindow")
            self._check(sdl.SDL_SetWindowFullscreenMode(self._window, C.byref(mode)),
                        "SDL_SetWindowFullscreenMode")
            self._check(sdl.SDL_SetWindowFullscreen(self._window, True), "SDL_SetWindowFullscreen")
            self._check(sdl.SDL_SyncWindow(self._window), "SDL_SyncWindow")
            self._kms_mode = display_id, width, height
            logger.info("KMSDRM original_mode=%dx%d refresh=%g Hz requested_mode=%dx%d refresh=%g Hz",
                        width, height, refresh, mode.w, mode.h, mode.refresh_rate)
        else:
            flags = native.SDL_WINDOW_FULLSCREEN if self._fullscreen else native.SDL_WINDOW_RESIZABLE
            width, height = 450, 800
            if self._fullscreen and driver == "wayland":
                # Wayland can configure fullscreen asynchronously. Request the
                # display's logical size at creation instead of the dev window.
                display_id = self._check(sdl.SDL_GetPrimaryDisplay(), "SDL_GetPrimaryDisplay")
                bounds = native.Rect()
                self._check(sdl.SDL_GetDisplayBounds(display_id, C.byref(bounds)),
                            "SDL_GetDisplayBounds")
                width, height = bounds.w, bounds.h
                if min(width, height) <= 0:
                    raise RendererError(f"Invalid Wayland display bounds: {width}x{height}")
                logger.info("Wayland fullscreen requested_window=%dx%d (desktop bounds)",
                            width, height)
            self._window = self._check(sdl.SDL_CreateWindow(b"Art Mirror", width, height, flags),
                                       "SDL_CreateWindow")
            if self._fullscreen:
                self._check(sdl.SDL_SyncWindow(self._window), "SDL_SyncWindow")

    def present_image(self, path: Path) -> None:
        self._require_ready()
        sdl = self._sdl
        sdl.SDL_ClearError()
        surface = self._img.IMG_Load(os.fsencode(path))
        if not surface:
            message = native.decode(sdl.SDL_GetError())
            error_type = InvalidImageError if _is_file_error(path, message) else RendererError
            raise error_type(f"IMG_Load({path}): {message}")

        try:
            scaled = self._scale_surface_if_needed(surface, path)
            if scaled != surface:
                sdl.SDL_DestroySurface(surface)
                surface = scaled
            texture = self._check(sdl.SDL_CreateTextureFromSurface(self._renderer, surface),
                                  "SDL_CreateTextureFromSurface", path)
        finally:
            sdl.SDL_DestroySurface(surface)

        try:
            self._check(sdl.SDL_SetTextureScaleMode(texture, native.SDL_SCALEMODE_LINEAR),
                        "SDL_SetTextureScaleMode", path)
            self._draw(texture, path, log_fit=True)
        except BaseException:
            sdl.SDL_DestroyTexture(texture)
            raise

        old_texture = self._texture
        self._texture, self._current_path = texture, path
        self._video_size = None
        if old_texture:
            sdl.SDL_DestroyTexture(old_texture)

    def present_frame(self, frame: VideoFrame) -> None:
        """Upload an owned RGBA32 frame and draw it as a logical mirror."""
        self._require_ready()
        size = frame.width, frame.height
        if self._max_texture_size and max(size) > self._max_texture_size:
            raise RendererError("Camera frame exceeds the renderer texture limit")
        sdl = self._sdl
        reuse = self._video_size == size and self._texture is not None
        texture = self._texture if reuse else self._check(
            sdl.SDL_CreateTexture(self._renderer, native.SDL_PIXELFORMAT_RGBA32,
                                  native.SDL_TEXTUREACCESS_STREAMING, *size),
            "SDL_CreateTexture(video)")
        try:
            if not reuse:
                self._check(sdl.SDL_SetTextureScaleMode(texture, native.SDL_SCALEMODE_LINEAR),
                            "SDL_SetTextureScaleMode(video)")
                self._check(sdl.SDL_SetTextureBlendMode(texture, native.SDL_BLENDMODE_NONE),
                            "SDL_SetTextureBlendMode(video)")
            # ctypes borrows the immutable bytes for this synchronous upload.
            pixels = C.cast(C.c_char_p(frame.pixels), C.c_void_p)
            self._check(sdl.SDL_UpdateTexture(texture, None, pixels, frame.pitch),
                        "SDL_UpdateTexture(video)")
            self._draw(texture, mirror=True)
        except BaseException:
            if not reuse:
                sdl.SDL_DestroyTexture(texture)
            raise
        if not reuse:
            old_texture = self._texture
            self._texture, self._current_path, self._video_size = texture, None, size
            if old_texture:
                sdl.SDL_DestroyTexture(old_texture)

    def _scale_surface_if_needed(self, surface, path: Path):
        sdl = self._sdl
        info = C.cast(surface, C.POINTER(native.Surface)).contents
        width, height = info.w, info.h
        if min(width, height) <= 0:
            raise RendererError(f"Invalid surface dimensions ({path})")
        new_w, new_h = bounded_texture_size(width, height, self._max_texture_size,
                                            self._max_texture_size)
        if (width, height) == (new_w, new_h):
            return surface
        source, scaled = surface, None
        try:
            # Preserve indexed transparency as alpha before interpolation.
            if sdl.SDL_GetSurfacePalette(surface) or sdl.SDL_SurfaceHasColorKey(surface):
                source = self._check(sdl.SDL_ConvertSurface(surface, native.SDL_PIXELFORMAT_RGBA32),
                                     "SDL_ConvertSurface", path)
            blend = C.c_uint32()
            self._check(sdl.SDL_GetSurfaceBlendMode(source, C.byref(blend)),
                        "SDL_GetSurfaceBlendMode", path)
            self._check(sdl.SDL_SetSurfaceBlendMode(source, native.SDL_BLENDMODE_NONE),
                        "SDL_SetSurfaceBlendMode", path)
            scaled = self._check(sdl.SDL_ScaleSurface(source, new_w, new_h,
                                                     native.SDL_SCALEMODE_LINEAR),
                                 "SDL_ScaleSurface", path)
            self._check(sdl.SDL_SetSurfaceBlendMode(scaled, blend.value),
                        "SDL_SetSurfaceBlendMode", path)
        except BaseException:
            if scaled:
                sdl.SDL_DestroySurface(scaled)
            raise
        finally:
            if source != surface:
                sdl.SDL_DestroySurface(source)
        logger.info("Image resized for texture limit: %s | %dx%d -> %dx%d",
                    path, width, height, new_w, new_h)
        return scaled

    def present_black(self) -> None:
        self._require_ready()
        self._draw(None)
        self._release_texture()

    def wait_event(self, timeout_ms: int) -> RendererEvent:
        self._require_ready()
        sdl = self._sdl
        event = native.Event()
        sdl.SDL_ClearError()
        if not sdl.SDL_WaitEventTimeout(C.byref(event), timeout_ms):
            if sdl.SDL_GetError():
                raise self._error("SDL_WaitEventTimeout")
            return RendererEvent.NONE
        return self._handle_event(event)

    def poll_events(self, camera_handler, *, simulation_handler=None) -> RendererEvent:
        """Single event consumer; optionally route simulated presence keys."""
        self._require_ready()
        sdl = self._sdl
        event = native.Event()
        while sdl.SDL_PollEvent(C.byref(event)):
            if native.SDL_EVENT_CAMERA_DEVICE_ADDED <= event.type <= native.SDL_EVENT_CAMERA_DEVICE_DENIED:
                camera_handler(event.type, event.camera.which)
            elif (simulation_handler is not None and event.type == native.SDL_EVENT_KEY_DOWN
                  and event.key.scancode in (native.SDL_SCANCODE_M, native.SDL_SCANCODE_G)):
                simulation_handler(event.key.scancode == native.SDL_SCANCODE_M)
            elif self._handle_event(event) is RendererEvent.QUIT:
                return RendererEvent.QUIT
        return RendererEvent.NONE

    def _handle_event(self, event) -> RendererEvent:
        if event.type in (native.SDL_EVENT_QUIT, native.SDL_EVENT_WINDOW_CLOSE_REQUESTED) or (
            event.type == native.SDL_EVENT_KEY_DOWN and event.key.scancode == native.SDL_SCANCODE_ESCAPE
        ):
            return RendererEvent.QUIT
        if event.type in (native.SDL_EVENT_RENDER_DEVICE_RESET, native.SDL_EVENT_RENDER_DEVICE_LOST):
            raise RendererError("SDL render device reset or lost")
        if event.type in native.REDRAW_EVENTS:
            self._draw(self._texture, self._current_path, mirror=self._video_size is not None)
        return RendererEvent.NONE

    def _output_size(self, path: Optional[Path] = None) -> tuple[int, int]:
        sdl = self._sdl
        width, height = C.c_int(), C.c_int()
        self._check(sdl.SDL_GetRenderOutputSize(self._renderer, C.byref(width), C.byref(height)),
                    "SDL_GetRenderOutputSize", path)
        w, h = width.value, height.value
        if min(w, h) <= 0:
            raise RendererError(f"Invalid output dimensions: {w}x{h}")
        if self._kms_mode is not None:
            display_id, expected_w, expected_h = self._kms_mode
            mode = self._check(sdl.SDL_GetCurrentDisplayMode(display_id),
                               "SDL_GetCurrentDisplayMode", path).contents
            if (w, h) != (expected_w, expected_h) or (mode.w, mode.h) != (expected_w, expected_h):
                raise RendererError(f"KMSDRM output changed: expected {expected_w}x{expected_h}; "
                                    f"mode={mode.w}x{mode.h}, renderer={w}x{h}")
        if self._fullscreen:
            if w == h:
                raise RendererError(f"Output {w}x{h} cannot provide a portrait orientation")
            if w > h and not self._rotation:
                raise RendererError(f"Landscape output {w}x{h}; specify --rotation 90 or --rotation 270")
            if w < h and self._rotation:
                raise RendererError(f"Portrait output {w}x{h}; use --rotation 0")
        return w, h

    def _draw(self, texture, path: Optional[Path] = None, *, log_fit: bool = False, mirror: bool = False) -> None:
        sdl = self._sdl
        ow, oh = self._output_size(path)
        crop_percent = None
        selected_fit = self._fit
        crop = destination = None
        if texture:
            iw, ih = C.c_float(), C.c_float()
            self._check(sdl.SDL_GetTextureSize(texture, C.byref(iw), C.byref(ih)),
                        "SDL_GetTextureSize", path)
            width, height = int(iw.value), int(ih.value)
            if min(width, height) <= 0:
                raise RendererError(f"Invalid texture dimensions ({path})")
            lw, lh = logical_size(ow, oh, self._rotation)
            if selected_fit == "auto":
                selected_fit, crop_percent = adaptive_fit(width, height, lw, lh,
                                                           self._auto_crop_limit_percent)
            if selected_fit == "contain":
                destination = native.FRect(*contain_rect(width, height, ow, oh, self._rotation))
            else:
                crop = native.FRect(*cover_rect(width, height, lw, lh))
                destination = native.FRect(*destination_rect(ow, oh, self._rotation))
        self._check(sdl.SDL_SetRenderDrawColor(self._renderer, 0, 0, 0, 255), "SDL_SetRenderDrawColor", path)
        self._check(sdl.SDL_RenderClear(self._renderer), "SDL_RenderClear", path)
        if texture:
            source = C.byref(crop) if crop is not None else None
            target = C.byref(destination)
            if self._rotation or mirror:
                self._check(sdl.SDL_RenderTextureRotated(self._renderer, texture, source, target,
                                                         self._rotation, None, native.SDL_FLIP_HORIZONTAL if mirror else native.SDL_FLIP_NONE),
                            "SDL_RenderTextureRotated", path)
            else:
                self._check(sdl.SDL_RenderTexture(self._renderer, texture, source, target),
                            "SDL_RenderTexture", path)
        self._check(sdl.SDL_RenderPresent(self._renderer), "SDL_RenderPresent", path)
        if self._kms_mode is not None:
            w, h = self._output_size(path)
            if not self._kms_output_logged:
                logger.info("KMSDRM renderer_output=%dx%d native_output_match=true", w, h)
                self._kms_output_logged = True
        if log_fit and crop_percent is not None:
            logger.info("Auto fit: %s | cover_crop=%.1f%% | limit=%g%% | selected=%s",
                        path, crop_percent, self._auto_crop_limit_percent, selected_fit)

    def _release_texture(self) -> None:
        if self._texture:
            self._sdl.SDL_DestroyTexture(self._texture)
            self._texture = None
        self._current_path = None
        self._video_size = None

    def shutdown(self) -> None:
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
                restore = sdl.SDL_ShowCursor if self._previous_cursor else sdl.SDL_HideCursor
                self._check(restore(), "Restore cursor")
            except RendererError as error:
                cursor_error = error
            self._previous_cursor = None
        if self._window:
            sdl.SDL_DestroyWindow(self._window)
            self._window = None
        if self._video_initialized:
            sdl.SDL_QuitSubSystem(native.SDL_INIT_VIDEO)
            self._video_initialized = False
        self._kms_mode = None
        self._kms_output_logged = False
        if cursor_error:
            raise cursor_error

    def _require_ready(self) -> None:
        if not self._ready:
            raise RendererError("SDL3Renderer is not initialized")

    def _error(self, operation: str, path: Optional[Path] = None) -> RendererError:
        context = f"({path})" if path is not None else ""
        return RendererError(f"{operation}{context}: {native.decode(self._sdl.SDL_GetError())}")

    def _check(self, value, operation: str, path: Optional[Path] = None):
        if not value:
            raise self._error(operation, path)
        return value
