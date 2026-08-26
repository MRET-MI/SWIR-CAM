"""High-level control of the ARTCAM-991SWIR camera.

Wraps the low-level ctypes DLL (artcam.py) into a small stateful object:
open -> start -> grab (repeatedly) -> stop -> close.

Live frames are pulled with ArtCam_SnapShot into a byte buffer, then converted
to an 8-bit grayscale numpy image. SWIR frames are typically 16-bit, so we
auto-scale (1st..99th percentile) into 0..255 so the image is visible without
manual level tuning.
"""

from __future__ import annotations

import ctypes

import numpy as np

from . import artcam


class SwirCamera:
    def __init__(self) -> None:
        self._dll = None
        self._h = 0            # HACAM handle
        self.has_device = False
        self.device_name = ""
        self.width = 0
        self.height = 0
        self.color_mode = 0
        self.bpp = 1           # bytes per pixel
        self.pitch = 0         # row stride in bytes (4-byte aligned, like the SDK)
        self.size = 0          # total buffer size
        self._buf = None       # ctypes byte buffer for SnapShot
        self._capturing = False

    # -- connection ---------------------------------------------------------
    def open_sdk(self, hwnd: int) -> None:
        """Load the DLL (once) and initialize the SDK context.

        ``hwnd`` is the native window handle (int(widget.winId())); the SDK uses
        it as the target for its error/notify messages.
        """
        if self._dll is None:
            self._dll = artcam.load_dll()
        if not self._h:
            self._h = self._dll.ArtCam_Initialize(ctypes.c_void_p(hwnd))
            if not self._h:
                raise RuntimeError("ArtCam_Initialize failed")

    def is_open(self) -> bool:
        """True once the SDK context is initialized (DLL loaded + Initialize)."""
        return bool(self._h)

    def is_connected(self) -> bool:
        """True when the SDK is open and a device is selected."""
        return bool(self._h and self.has_device)

    def list_devices(self) -> list[str]:
        """Return the names of connected devices (empty if none)."""
        if not self._h:
            return []
        names: list[str] = []
        buf = ctypes.create_unicode_buffer(256)
        for i in range(10):
            if self._dll.ArtCam_GetDeviceNameW(self._h, i, buf, 256):
                names.append(buf.value)
            else:
                break
        return names

    def select_device(self, index: int) -> bool:
        """Select the active device (by index) and read its geometry."""
        if not self._h:
            return False
        buf = ctypes.create_unicode_buffer(256)
        if not self._dll.ArtCam_GetDeviceNameW(self._h, index, buf, 256):
            self.has_device = False
            return False
        self.device_name = buf.value
        self._dll.ArtCam_SetDeviceNumber(self._h, index)
        self._read_geometry()
        self.has_device = True
        return True

    def connect(self, hwnd: int, index: int = 0) -> bool:
        """Open the SDK (if needed) and select device ``index``.

        Returns True when a device is ready.
        """
        self.open_sdk(hwnd)
        return self.select_device(index)

    def disconnect(self) -> None:
        """Stop streaming and release the SDK context (the DLL stays loaded)."""
        self.stop()
        if self._dll and self._h:
            self._dll.ArtCam_Release(self._h)
        self._h = 0
        self.has_device = False
        self.device_name = ""
        self.width = self.height = 0
        self.size = 0
        self._buf = None

    def _read_geometry(self) -> None:
        self.color_mode = self._dll.ArtCam_GetColorMode(self._h)
        self.width = self._dll.ArtCam_Width(self._h)
        self.height = self._dll.ArtCam_Height(self._h)
        self.bpp = max(1, (self.color_mode + 7) // 8)
        self.pitch = ((self.width * self.bpp + 3) & ~3)
        self.size = self.pitch * self.height
        if self.size > 0:
            self._buf = (ctypes.c_ubyte * self.size)()

    def start(self) -> bool:
        """Begin streaming. Returns False if no device is available."""
        if not self.has_device:
            return False
        # Geometry can settle only once a device is selected; re-read to be safe.
        if self.size == 0:
            self._read_geometry()
        if self.size == 0:
            return False
        self._capturing = bool(self._dll.ArtCam_Capture(self._h))
        return self._capturing

    def grab_raw(self) -> np.ndarray | None:
        """Copy the latest frame as its native (H, W) array (uint16 if 16-bit)."""
        if not self._capturing or self._buf is None:
            return None
        # TopDown=1 -> first row is the top of the image (natural for QImage).
        ok = self._dll.ArtCam_SnapShot(self._h, self._buf, self.size, 1)
        if not ok:
            return None

        raw = np.frombuffer(self._buf, dtype=np.uint8)
        rows = raw.reshape(self.height, self.pitch)
        valid = np.ascontiguousarray(rows[:, : self.width * self.bpp])

        if self.bpp >= 2:
            return valid.view(np.uint16).reshape(self.height, self.width)
        return valid.reshape(self.height, self.width)

    def grab(self) -> np.ndarray | None:
        """Copy the latest frame and return it as an 8-bit grayscale (H, W) array."""
        raw = self.grab_raw()
        if raw is None:
            return None
        return self.to_display(raw)

    @staticmethod
    def to_display(frame: np.ndarray) -> np.ndarray:
        """Convert a native frame to an 8-bit grayscale image for display/save.

        16-bit frames are auto-scaled with robust 1/99 percentiles; 8-bit frames
        are returned as-is (contiguous).
        """
        if frame.dtype == np.uint8:
            return np.ascontiguousarray(frame)
        return SwirCamera._autoscale(frame)

    @staticmethod
    def _autoscale(img16: np.ndarray) -> np.ndarray:
        """Map a 16-bit image to 0..255 using robust 1/99 percentiles."""
        lo, hi = np.percentile(img16, (1, 99))
        if hi <= lo:
            hi = lo + 1
        scaled = (img16.astype(np.float32) - lo) * (255.0 / (hi - lo))
        return np.clip(scaled, 0, 255).astype(np.uint8)

    def fps(self) -> int:
        if not self._h:
            return 0
        return int(self._dll.ArtCam_Fps(self._h))

    # -- exposure / gain ----------------------------------------------------
    def get_camera_info(self) -> artcam.CAMERAINFO | None:
        """Return the SDK CAMERAINFO (exposure/gain min-max), or None on failure."""
        if not self._h:
            return None
        info = artcam.CAMERAINFO()
        info.lSize = ctypes.sizeof(info)
        if self._dll.ArtCam_GetCameraInfo(self._h, ctypes.byref(info)):
            return info
        return None

    def get_exposure(self) -> int:
        err = ctypes.c_int(0)
        return int(self._dll.ArtCam_GetExposureTime(self._h, ctypes.byref(err)))

    def set_exposure(self, value: int) -> bool:
        return bool(self._dll.ArtCam_SetExposureTime(self._h, int(value)))

    def get_gain(self) -> int:
        err = ctypes.c_int(0)
        return int(self._dll.ArtCam_GetGlobalGain(self._h, ctypes.byref(err)))

    def set_gain(self, value: int) -> bool:
        return bool(self._dll.ArtCam_SetGlobalGain(self._h, int(value)))

    def get_real_exposure_us(self) -> int:
        """Effective exposure time in microseconds (device-reported real value)."""
        err = ctypes.c_int(0)
        return int(self._dll.ArtCam_GetRealExposureTime(self._h, ctypes.byref(err)))

    # -- frame rate (acquisition throttle) ----------------------------------
    def get_wait_time(self) -> int:
        """Inter-frame wait time in ms. Larger -> lower acquisition fps."""
        return int(self._dll.ArtCam_GetWaitTime(self._h))

    def set_wait_time(self, ms: int) -> bool:
        """Set the inter-frame wait time in ms (minimum 1).

        Applied live to the running capture. If a given camera does not reflect
        it while streaming, stop and start again to apply.
        """
        return bool(self._dll.ArtCam_SetWaitTime(self._h, max(1, int(ms))))

    # -- mirror (flip) ------------------------------------------------------
    def get_mirror_v(self) -> bool:
        return bool(self._dll.ArtCam_GetMirrorV(self._h))

    def set_mirror_v(self, on: bool) -> bool:
        return bool(self._dll.ArtCam_SetMirrorV(self._h, 1 if on else 0))

    def get_mirror_h(self) -> bool:
        return bool(self._dll.ArtCam_GetMirrorH(self._h))

    def set_mirror_h(self, on: bool) -> bool:
        return bool(self._dll.ArtCam_SetMirrorH(self._h, 1 if on else 0))

    # -- saving (SDK side: raw 16-bit correct) ------------------------------
    def save_image_sdk(self, path: str, filetype: int) -> bool:
        """Save the SDK's current frame via ArtCam_SaveImage (raw data).

        filetype is one of artcam.FILETYPE_* (PNG/TIFF keep full 16-bit).
        The destination folder is created if needed.
        """
        if not self._h:
            return False
        import os
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        return bool(self._dll.ArtCam_SaveImage(self._h, path, int(filetype)))

    def stop(self) -> None:
        if self._dll and self._h and self._capturing:
            self._dll.ArtCam_Close(self._h)
        self._capturing = False

    def close(self) -> None:
        if self._dll and self._h:
            self._dll.ArtCam_Release(self._h)
        self._h = 0
