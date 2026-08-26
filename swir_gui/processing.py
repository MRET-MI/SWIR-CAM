"""Real-time frame processing hook.

A processor is a function ``process(raw) -> ndarray`` that receives the latest
native frame (uint16 for 16-bit cameras, full sensor bit depth) and returns a
2-D grayscale array. The returned array is then converted to 8-bit for display
by ``SwirCamera.to_display`` (uint8 is passed through, anything else is
auto-scaled).

To add your own processing: write a function with the signature below and add it
to ``PROCESSORS``. It will appear in the main window's "処理" combo box.
Keep it fast (it runs every frame); heavy work should eventually move to a
worker thread.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

# A processor maps a raw (H, W) frame to a processed (H, W) frame.
Processor = Callable[[np.ndarray], np.ndarray]


def identity(raw: np.ndarray) -> np.ndarray:
    """No processing: return the frame unchanged."""
    return raw


def invert(raw: np.ndarray) -> np.ndarray:
    """Invert intensities within the frame's data range (dark<->bright)."""
    return raw.max() - raw


def gamma(raw: np.ndarray, g: float = 0.5) -> np.ndarray:
    """Apply a gamma curve (g<1 brightens shadows). Output stays in-range."""
    f = raw.astype(np.float32)
    peak = float(f.max())
    if peak <= 0:
        return raw
    normalized = f / peak
    return (np.power(normalized, g) * peak).astype(np.float32)


# Ordered registry shown in the UI. First entry is the default (no-op).
# Add entries here to extend the "処理" combo box.
PROCESSORS: dict[str, Processor] = {
    "なし (raw)": identity,
    "反転 (invert)": invert,
    "ガンマ 0.5": gamma,
}
