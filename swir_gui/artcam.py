"""ctypes wrapper for the Artray ArtCamSdk_991SWIR.dll.

The DLL exports plain C (cdecl) functions named ``ArtCam_*``. We load it with
``ctypes.CDLL`` (cdecl) and declare argtypes/restype for every documented export
so the whole SDK surface is callable from Python, e.g.::

    dll = artcam.load_dll()
    h = dll.ArtCam_Initialize(None)
    err = ctypes.c_int(0)
    exposure = dll.ArtCam_GetExposureTime(h, ctypes.byref(err))

Key facts (confirmed from the bundled C header and C# binding):
  * Calling convention is cdecl -> use ctypes.CDLL, NOT WinDLL.
  * ``ArtCam_Initialize(HWND)`` returns a camera handle (HACAM = DWORD);
    every other call takes that handle as its first argument.
  * "Get" style setters/getters: ``ArtCam_SetXxx(h, value)`` returns BOOL,
    ``ArtCam_GetXxx(h, LPBOOL error)`` returns the value.
  * String APIs have Unicode variants (``ArtCam_GetDeviceNameW`` etc.).

Not every export exists on every camera/DLL version. Prototypes are applied
defensively: a missing symbol is skipped and recorded in ``dll.artcam_missing``
instead of breaking the load. Use :func:`has` to check availability.

NOTE: the Python interpreter bitness must match the DLL bitness (a 64-bit DLL
needs 64-bit Python), otherwise the load fails.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import (
    POINTER,
    c_char_p,
    c_double,
    c_int,
    c_ubyte,
    c_uint,
    c_uint32,
    c_void_p,
    c_wchar_p,
)
from pathlib import Path

# swir_gui/ -> parent is the repo folder that contains SDK-TNIR_SWIR/
_HERE = Path(__file__).resolve().parent
_DLL_DIR = _HERE.parent / "SDK-TNIR_SWIR"
_DLL_PATH = _DLL_DIR / "ArtCamSdk_991SWIR.dll"

DLL_NAME = _DLL_PATH.name

# ---------------------------------------------------------------------------
# Constants (from CArtCamSdk.h)
# ---------------------------------------------------------------------------

# Camera type ids for this model.
ARTCAM_CAMERATYPE_991SWIR = 536
ARTCAM_CAMERATYPE_991SWIR_TEC = 537

# Error codes (ArtCam_GetLastError).
(
    ARTCAMSDK_NOERROR,
    ARTCAMSDK_NOT_INITIALIZE,
    ARTCAMSDK_DISABLEDDEVICE,
    ARTCAMSDK_CREATETHREAD,
    ARTCAMSDK_CREATEWINDOW,
    ARTCAMSDK_OUTOFMEMORY,
    ARTCAMSDK_CAMERASET,
    ARTCAMSDK_CAMERASIZE,
    ARTCAMSDK_CAPTURE,
    ARTCAMSDK_PARAM,
    ARTCAMSDK_DIRECTSHOW,
    ARTCAMSDK_UNSUPPORTED,
    ARTCAMSDK_UNKNOWN,
    ARTCAMSDK_CAPTURELOST,
    ARTCAMSDK_FILENOTFOUND,
    ARTCAMSDK_FPGASET,
    ARTCAMSDK_TRANSIMAGEFAILED,
) = range(17)

# Image save formats (ArtCam_SaveImage).
(
    FILETYPE_BITMAP,
    FILETYPE_RAW,
    FILETYPE_JPEG_HIGH,
    FILETYPE_JPEG_NOMAL,
    FILETYPE_JPEG_LOW,
    FILETYPE_PNG,
    FILETYPE_TIFF,
) = range(7)

# Sub-sampling / binning modes (ArtCam_SetSubSample).
SUBSAMPLE_1 = 0
SUBSAMPLE_2 = 1
SUBSAMPLE_4 = 2
SUBSAMPLE_8 = 3
BINNING_2 = 0x11
BINNING_4 = 0x12

# Auto-iris modes (ArtCam_SetAutoIris).
AI_NONE = 0
AI_EXPOSURE = 1
AI_GAIN = 2
AI_BOTH = 3

# Grayscale conversion modes (ArtCam_SetGrayMode).
GRAY_NONE = 0
GRAY_BAYERCONVERT = 1
GRAY_GRAYSCALE = 2

# TNIR mask types (ArtCam_UpdateMaskData).
MASKTYPE_LOW = 0
MASKTYPE_HIGH = 1

# Image filter types (ArtCam_SetFilterValue / GetFilterValue).
ARTCAM_FILTERTYPE_BRIGHTNESS = 1
ARTCAM_FILTERTYPE_CONTRAST = 2
ARTCAM_FILTERTYPE_HUE = 3
ARTCAM_FILTERTYPE_SATURATION = 4
ARTCAM_FILTERTYPE_SHARPNESS = 5
ARTCAM_FILTERTYPE_GAMMA = 11
ARTCAM_FILTERTYPE_GLOBAL_GAIN = 13
ARTCAM_FILTERTYPE_EXPOSURETIME = 18
# TNIR-specific
ARTCAM_FILTERTYPE_PELTIER = 100
ARTCAM_FILTERTYPE_TEMPERATURE = 101
ARTCAM_FILTERTYPE_DOTFILTER = 102
ARTCAM_FILTERTYPE_MASKFILTER = 103
ARTCAM_FILTERTYPE_GAINMODE = 104

# Custom window messages the SDK posts to the window given to Initialize.
WM_APP = 0x8000
WM_GRAPHNOTIFY = WM_APP + 1
WM_GRAPHPAINT = WM_APP + 2
WM_ERROR = WM_APP + 3


# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------


class CAMERAINFO(ctypes.Structure):
    """Mirror of the SDK's CAMERAINFO struct (min/max ranges for exposure/gain)."""

    _fields_ = [
        ("lSize", c_int),
        ("lWidth", c_int),
        ("lHeight", c_int),
        ("lGlobalGainMin", c_int),
        ("lGlobalGainMax", c_int),
        ("lColorGainMin", c_int),
        ("lColorGainMax", c_int),
        ("lExposureMin", c_int),
        ("lExposureMax", c_int),
        ("dExposureExMin", c_double),
        ("dExposureExMax", c_double),
    ]


class GP_INFO(ctypes.Structure):
    """Frame info passed via WM_GRAPHPAINT (wParam) when using CallBackPreview."""

    _fields_ = [
        ("lSize", c_int),
        ("lWidth", c_int),
        ("lHeight", c_int),
        ("lBpp", c_int),
        ("lFps", c_int),        # actual fps * 10
        ("pImage", POINTER(c_ubyte)),
    ]


LPCAMERAINFO = POINTER(CAMERAINFO)
LPGP_INFO = POINTER(GP_INFO)


# ---------------------------------------------------------------------------
# ctype aliases matching the SDK typedefs
# ---------------------------------------------------------------------------
_HACAM = c_uint32          # HACAM = DWORD
_BOOL = c_int
_LONG = c_int
_DWORD = c_uint32
_UINT = c_uint
_BYTE = c_ubyte
_HWND = c_void_p
_PBYTE = POINTER(c_ubyte)
_PLONG = POINTER(c_int)
_PBOOL = POINTER(c_int)
_WSTR = c_wchar_p
_ASTR = c_char_p
_DBL = c_double


def _set(name: str):
    """ArtCam_Set<x>(HACAM, LONG) -> BOOL"""
    return (name, _BOOL, [_HACAM, _LONG])


def _get(name: str):
    """ArtCam_Get<x>(HACAM, LPBOOL error) -> LONG"""
    return (name, _LONG, [_HACAM, _PBOOL])


def _getset(base: str):
    return [_set(f"ArtCam_Set{base}"), _get(f"ArtCam_Get{base}")]


# Set(LONG)/Get(LPBOOL) parameter pairs that all share the same shape.
_FILTER_PAIRS = [
    "Brightness", "Contrast", "Hue", "Saturation", "Sharpness",
    "BayerGainRGB", "BayerGainRed", "BayerGainGreen", "BayerGainBlue",
    "BayerGainAuto", "Gamma", "BayerMode",
    "GlobalGain",
    "ColorGainRed", "ColorGainGreen1", "ColorGainGreen2", "ColorGainBlue",
    "ExposureTime", "HalfClock", "AutoIris", "SamplingRate",
    "GrayMode",
    "GrayGainR", "GrayGainG1", "GrayGainG2", "GrayGainB",
    "GrayOffsetR", "GrayOffsetG1", "GrayOffsetG2", "GrayOffsetB",
    "CameraType",
    "Peltier", "DotFilter", "MaskFilter",
    "SyncV", "SyncH",
]

_MONITOR_GAIN_PAIRS = [
    "BayerGainAuto", "BayerGainLock", "BayerGainRed", "BayerGainGreen", "BayerGainBlue",
]


def _build_prototypes():
    p: list[tuple] = []

    # -- lifecycle -----------------------------------------------------------
    p += [
        ("ArtCam_GetDllVersion", _DWORD, []),
        ("ArtCam_GetLastError", _LONG, [_HACAM]),
        ("ArtCam_Initialize", _HACAM, [_HWND]),
        ("ArtCam_Release", _BOOL, [_HACAM]),
        ("ArtCam_Close", _BOOL, [_HACAM]),
    ]

    # -- streaming / capture -------------------------------------------------
    p += [
        ("ArtCam_Preview", _BOOL, [_HACAM]),
        ("ArtCam_StartPreview", _BOOL, [_HACAM]),
        ("ArtCam_StopPreview", _BOOL, [_HACAM]),
        ("ArtCam_Capture", _BOOL, [_HACAM]),
        ("ArtCam_SnapShot", _BOOL, [_HACAM, _PBYTE, _LONG, _BOOL]),
        ("ArtCam_GetImage", _BOOL, [_HACAM, _PBYTE, _LONG, _BOOL]),
        ("ArtCam_CallBackPreview", _BOOL, [_HACAM, _HWND, _PBYTE, _LONG, _BOOL]),
        ("ArtCam_Trigger", _BOOL, [_HACAM, _HWND, _PBYTE, _LONG, _BOOL]),
        ("ArtCam_RecordW", _BOOL, [_HACAM, _WSTR, _UINT, _BOOL]),
        ("ArtCam_Record", _BOOL, [_HACAM, _WSTR, _UINT, _BOOL]),
        ("ArtCam_SaveImage", _BOOL, [_HACAM, _WSTR, _LONG]),
    ]

    # -- windows / geometry --------------------------------------------------
    p += [
        ("ArtCam_SetPreviewWindow", _BOOL, [_HACAM, _HWND, _LONG, _LONG, _LONG, _LONG]),
        ("ArtCam_SetCaptureWindow", _BOOL, [_HACAM, _LONG, _LONG, _LONG]),
        ("ArtCam_SetCaptureWindowEx", _BOOL,
         [_HACAM, _LONG, _LONG, _LONG, _LONG, _LONG, _LONG]),
        ("ArtCam_GetCaptureWindowEx", _BOOL,
         [_HACAM, _PLONG, _PLONG, _PLONG, _PLONG, _PLONG, _PLONG]),
        ("ArtCam_Width", _LONG, [_HACAM]),
        ("ArtCam_Height", _LONG, [_HACAM]),
        ("ArtCam_Fps", _LONG, [_HACAM]),
        ("ArtCam_SetColorMode", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_GetColorMode", _LONG, [_HACAM]),
        ("ArtCam_SetSubSample", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_GetSubSample", _LONG, [_HACAM]),
        ("ArtCam_SetWaitTime", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_GetWaitTime", _LONG, [_HACAM]),
        ("ArtCam_SetCrossbar", _BOOL, [_HACAM, _LONG, _LONG]),
    ]

    # -- device selection ----------------------------------------------------
    p += [
        ("ArtCam_SetDeviceNumber", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_EnumDeviceW", _LONG, [_HACAM, c_void_p]),
        ("ArtCam_EnumDevice", _LONG, [_HACAM, c_void_p]),
        ("ArtCam_GetDeviceNameW", _BOOL, [_HACAM, _LONG, _WSTR, _LONG]),
        ("ArtCam_GetDeviceName", _BOOL, [_HACAM, _LONG, _ASTR, _LONG]),
    ]

    # -- built-in setup dialogs ---------------------------------------------
    p += [
        ("ArtCam_SetCameraDlg", _BOOL, [_HACAM, _HWND]),
        ("ArtCam_SetImageDlg", _BOOL, [_HACAM, _HWND]),
        ("ArtCam_SetAnalogDlg", _BOOL, [_HACAM, _HWND]),
    ]

    # -- I/O port ------------------------------------------------------------
    p += [
        ("ArtCam_SetIOPort", _BOOL, [_HACAM, _BYTE, _LONG, _DWORD]),
        ("ArtCam_GetIOPort", _BOOL, [_HACAM, _PBYTE, _PLONG, _DWORD]),
    ]

    # -- generic filter get/set ---------------------------------------------
    p += [
        ("ArtCam_SetFilterValue", _BOOL, [_HACAM, _LONG, _LONG]),
        ("ArtCam_GetFilterValue", _LONG, [_HACAM, _LONG, _PBOOL]),
    ]

    # -- mirror (Get has no error argument) ---------------------------------
    p += [
        ("ArtCam_SetMirrorV", _BOOL, [_HACAM, _BOOL]),
        ("ArtCam_GetMirrorV", _BOOL, [_HACAM]),
        ("ArtCam_SetMirrorH", _BOOL, [_HACAM, _BOOL]),
        ("ArtCam_GetMirrorH", _BOOL, [_HACAM]),
    ]

    # -- all the Set(LONG)/Get(LPBOOL) parameter pairs ----------------------
    for base in _FILTER_PAIRS:
        p += _getset(base)

    # -- exposure (Ex, seconds) & real exposure -----------------------------
    p += [
        ("ArtCam_GetRealExposureTime", _LONG, [_HACAM, _PBOOL]),
        ("ArtCam_SetRealExposureTime", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_SetExposureTimeEx", _BOOL, [_HACAM, _DBL]),
        ("ArtCam_GetExposureTimeEx", _DBL, [_HACAM, _PBOOL]),
    ]

    # -- video / SROM --------------------------------------------------------
    p += [
        ("ArtCam_GetVideoFormat", _LONG, [_HACAM, _PBOOL]),
        ("ArtCam_WriteSromID", _BOOL, [_HACAM, _LONG, _LONG]),
        ("ArtCam_ReadSromID", _LONG, [_HACAM, _LONG, _PBOOL]),
    ]

    # -- camera info / status ------------------------------------------------
    p += [
        ("ArtCam_GetCameraInfo", _BOOL, [_HACAM, LPCAMERAINFO]),
        ("ArtCam_GetStatus", _LONG, [_HACAM, _PBOOL]),
    ]

    # -- registers -----------------------------------------------------------
    p += [
        ("ArtCam_WriteRegister", _BOOL, [_HACAM, _BYTE, _DWORD]),
        ("ArtCam_ReadRegister", _DWORD, [_HACAM, _BYTE, _PBOOL]),
        ("ArtCam_WriteRegisterEx", _BOOL, [_HACAM, _DWORD, _DWORD]),
        ("ArtCam_ReadRegisterEx", _DWORD, [_HACAM, _DWORD, _PBOOL]),
        ("ArtCam_Fpga_WriteRegister", _BOOL, [_HACAM, _BYTE, _DWORD]),
        ("ArtCam_Fpga_ReadRegister", _DWORD, [_HACAM, _BYTE, _PBOOL]),
    ]

    # -- temperature / TEC / corrections ------------------------------------
    p += [
        ("ArtCam_GetTemperature", _LONG, [_HACAM, _PBOOL]),
        ("ArtCam_GetTemperatureEx", _DBL, [_HACAM, _PBOOL]),
        ("ArtCam_SetInternalCorrection", _BOOL, [_HACAM, _BOOL]),
        ("ArtCam_GetInternalCorrection", _BOOL, [_HACAM, _PBOOL]),
        ("ArtCam_SaveMaskFile", _BOOL, [_HACAM, _WSTR]),
        ("ArtCam_LoadMaskFile", _BOOL, [_HACAM, _WSTR]),
        ("ArtCam_UpdateMaskData", _BOOL, [_HACAM, _LONG]),
    ]

    # -- config files --------------------------------------------------------
    p += [
        ("ArtCam_LoadConfigFileW", _BOOL, [_HACAM, _WSTR]),
        ("ArtCam_LoadConfigFileA", _BOOL, [_HACAM, _ASTR]),
        ("ArtCam_SetConfigFilter", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_GetConfigFilter", _LONG, [_HACAM]),
    ]

    # -- monitor (MOUT) series ----------------------------------------------
    p += [
        ("ArtCam_Monitor_SetPreviewMode", _BOOL, [_HACAM, _BOOL]),
        ("ArtCam_Monitor_GetPreviewMode", _BOOL, [_HACAM, _PBOOL]),
        ("ArtCam_Monitor_SetPreviewSize", _BOOL, [_HACAM, _LONG, _LONG]),
        ("ArtCam_Monitor_GetPreviewSize", _BOOL, [_HACAM, _PLONG, _PLONG]),
        ("ArtCam_Monitor_SetColorMode", _BOOL, [_HACAM, _BOOL]),
        ("ArtCam_Monitor_GetColorMode", _BOOL, [_HACAM, _PBOOL]),
        ("ArtCam_Monitor_SetCameraClock", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_Monitor_GetCameraClock", _LONG, [_HACAM, _PBOOL]),
        ("ArtCam_Monitor_SaveCurrentSettings", _BOOL, [_HACAM]),
        ("ArtCam_Monitor_InitRegisterSettings", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_Monitor_SetAutoIrisMode", _BOOL, [_HACAM, _LONG]),
        ("ArtCam_Monitor_GetAutoIrisMode", _LONG, [_HACAM, _PBOOL]),
        ("ArtCam_Monitor_SetAutoIrisRange", _BOOL, [_HACAM, _LONG, _LONG]),
        ("ArtCam_Monitor_GetAutoIrisRange", _BOOL, [_HACAM, _PLONG, _PLONG]),
        ("ArtCam_Monitor_LoadFirmware", _BOOL, [_HACAM, _WSTR]),
    ]
    for base in _MONITOR_GAIN_PAIRS:
        p += [
            (f"ArtCam_Monitor_Set{base}", _BOOL, [_HACAM, _LONG]),
            (f"ArtCam_Monitor_Get{base}", _LONG, [_HACAM, _PBOOL]),
        ]

    # -- monitor cross cursor -----------------------------------------------
    for chan in ("Mode", "ColorR", "ColorG", "ColorB", "ColorRGB"):
        p += [
            (f"ArtCam_Monitor_SetCrossCursor{chan}", _BOOL, [_HACAM, _LONG, _LONG]),
            (f"ArtCam_Monitor_GetCrossCursor{chan}", _LONG, [_HACAM, _LONG, _PBOOL]),
        ]
    p += [
        ("ArtCam_Monitor_SetCrossCursorPos", _BOOL, [_HACAM, _LONG, _LONG, _LONG]),
        ("ArtCam_Monitor_GetCrossCursorPos", _BOOL, [_HACAM, _LONG, _PLONG, _PLONG]),
        ("ArtCam_Monitor_SetCrossCursorSize", _BOOL, [_HACAM, _LONG, _LONG, _LONG]),
        ("ArtCam_Monitor_GetCrossCursorSize", _BOOL, [_HACAM, _LONG, _PLONG, _PLONG]),
    ]

    return p


_PROTOTYPES = _build_prototypes()


def load_dll(dll_path: Path | None = None) -> ctypes.CDLL:
    """Load the ArtCam SDK DLL and configure the prototypes we know about.

    Raises FileNotFoundError if the DLL is missing, or OSError if the DLL
    cannot be loaded (most often a 32/64-bit mismatch with the interpreter).

    The loaded object gets two extra attributes:
      * ``dll.artcam_available`` - set of export names that were configured
      * ``dll.artcam_missing``   - list of export names not present in this DLL
    """
    path = Path(dll_path) if dll_path else _DLL_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Place ArtCamSdk_991SWIR.dll under SDK-TNIR_SWIR/."
        )

    # Make sure dependent DLLs next to it can be resolved (Python 3.8+).
    if path.parent.is_dir():
        os.add_dll_directory(str(path.parent))

    dll = ctypes.CDLL(str(path))
    _setup_prototypes(dll)
    return dll


def _setup_prototypes(dll: ctypes.CDLL) -> None:
    available: set[str] = set()
    missing: list[str] = []
    for name, restype, argtypes in _PROTOTYPES:
        try:
            fn = getattr(dll, name)
        except AttributeError:
            missing.append(name)
            continue
        fn.restype = restype
        fn.argtypes = argtypes
        available.add(name)
    dll.artcam_available = available
    dll.artcam_missing = missing


def has(dll: ctypes.CDLL, name: str) -> bool:
    """Return True if the given ArtCam_* export is available on this DLL."""
    return name in getattr(dll, "artcam_available", set())
