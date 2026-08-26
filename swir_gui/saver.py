"""Image saving helpers.

Two save paths are supported:
  * raw 16-bit  -> the SDK's ArtCam_SaveImage (see SwirCamera.save_image_sdk),
    which writes full-depth PNG/TIFF (and BMP/JPEG/RAW). Use `filetype_for`.
  * 8-bit display -> Qt's QImage.save (this module's save_display_qt), writing
    the auto-scaled preview exactly as shown.
"""

from __future__ import annotations

import os
from datetime import datetime

import numpy as np
from PySide6.QtGui import QImage

from . import artcam

# Extension -> SDK FILETYPE (for the raw 16-bit / SDK save path).
_EXT_TO_FILETYPE = {
    ".bmp": artcam.FILETYPE_BITMAP,
    ".jpg": artcam.FILETYPE_JPEG_HIGH,
    ".jpeg": artcam.FILETYPE_JPEG_HIGH,
    ".tif": artcam.FILETYPE_TIFF,
    ".tiff": artcam.FILETYPE_TIFF,
    ".png": artcam.FILETYPE_PNG,
    ".raw": artcam.FILETYPE_RAW,
}

# Formats offered per data type (extension shown in the UI).
SDK_FORMATS = ["png", "tiff", "bmp", "jpg", "raw"]   # raw 16-bit via SDK
QT_FORMATS = ["png", "jpg", "bmp", "tiff"]           # 8-bit display via Qt


def filetype_for(path: str) -> int | None:
    """Return the SDK FILETYPE for a path's extension, or None if unsupported."""
    return _EXT_TO_FILETYPE.get(os.path.splitext(path)[1].lower())


def save_display_qt(arr8: np.ndarray, path: str) -> bool:
    """Save an 8-bit grayscale (H, W) array as an image via Qt.

    The format is inferred from the file extension (png/jpg/bmp/tiff).
    """
    if arr8 is None or arr8.dtype != np.uint8 or arr8.ndim != 2:
        return False
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    arr8 = np.ascontiguousarray(arr8)
    h, w = arr8.shape
    image = QImage(arr8.data, w, h, w, QImage.Format.Format_Grayscale8)
    # QImage does not own the buffer; copy() so it survives past this call.
    return bool(image.copy().save(path))


def timestamp_name(prefix: str, ext: str, index: int | None = None) -> str:
    """Build a timestamped file name, optionally with a zero-padded index."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    ext = ext.lstrip(".")
    if index is not None:
        return f"{prefix}{stamp}_{index:04d}.{ext}"
    return f"{prefix}{stamp}.{ext}"
