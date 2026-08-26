"""Camera settings dialog (exposure / global gain).

Layout lives in ui/settings_dialog.ui (editable with pyside6-designer). Values
are applied to the camera immediately on change, so adjustments are visible in
the live preview while the dialog is open.

For each parameter we show both the settable range (min-max) and the value that
is actually reflected in the camera, which we read back with a Get call after
each Set (the camera may clamp or quantize the requested value).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QLabel, QSpinBox

from .camera import SwirCamera

_UI_PATH = Path(__file__).resolve().parent / "ui" / "settings_dialog.ui"


class SettingsDialog:
    def __init__(self, parent, camera: SwirCamera) -> None:
        self.camera = camera

        loader = QUiLoader()
        self.dialog = loader.load(str(_UI_PATH), parent)
        if self.dialog is None:
            raise RuntimeError(f"Failed to load UI: {_UI_PATH}")

        self.exposure: QSpinBox = self.dialog.findChild(QSpinBox, "exposureSpin")
        self.gain: QSpinBox = self.dialog.findChild(QSpinBox, "gainSpin")
        self.exposure_info: QLabel = self.dialog.findChild(QLabel, "exposureInfoLabel")
        self.gain_info: QLabel = self.dialog.findChild(QLabel, "gainInfoLabel")
        self.mirror_v: QCheckBox = self.dialog.findChild(QCheckBox, "mirrorVCheck")
        self.mirror_h: QCheckBox = self.dialog.findChild(QCheckBox, "mirrorHCheck")
        self.wait_time: QSpinBox = self.dialog.findChild(QSpinBox, "waitTimeSpin")
        self.wait_time_info: QLabel = self.dialog.findChild(QLabel, "waitTimeInfoLabel")
        self.fps_value: QLabel = self.dialog.findChild(QLabel, "fpsValueLabel")

        button_box = self.dialog.findChild(QDialogButtonBox, "buttonBox")
        button_box.rejected.connect(self.dialog.reject)
        button_box.accepted.connect(self.dialog.accept)

        self._populate()

        # Apply live once the initial values/ranges are in place.
        self.exposure.valueChanged.connect(self._on_exposure_changed)
        self.gain.valueChanged.connect(self._on_gain_changed)
        self.mirror_v.toggled.connect(self.camera.set_mirror_v)
        self.mirror_h.toggled.connect(self.camera.set_mirror_h)
        self.wait_time.valueChanged.connect(self._on_wait_time_changed)

        # Periodically refresh the measured fps (and the reflected wait time).
        self._fps_timer = QTimer(self.dialog)
        self._fps_timer.setInterval(500)
        self._fps_timer.timeout.connect(self._refresh_live)
        self._fps_timer.start()

    # -- setup --------------------------------------------------------------
    def _populate(self) -> None:
        info = self.camera.get_camera_info()
        if info is not None and info.lExposureMax > info.lExposureMin:
            self.exposure.setRange(max(0, info.lExposureMin), info.lExposureMax)
        if info is not None and info.lGlobalGainMax > info.lGlobalGainMin:
            self.gain.setRange(max(0, info.lGlobalGainMin), info.lGlobalGainMax)

        # Set current values without triggering the live-apply signal.
        for widget, value in (
            (self.exposure, self.camera.get_exposure()),
            (self.gain, self.camera.get_gain()),
            (self.mirror_v, self.camera.get_mirror_v()),
            (self.mirror_h, self.camera.get_mirror_h()),
            (self.wait_time, self.camera.get_wait_time()),
        ):
            widget.blockSignals(True)
            if isinstance(widget, QCheckBox):
                widget.setChecked(value)
            else:
                widget.setValue(value)
            widget.blockSignals(False)

        self._update_exposure_info()
        self._update_gain_info()
        self._update_wait_time_info()

    # -- live apply ---------------------------------------------------------
    def _on_exposure_changed(self, value: int) -> None:
        self.camera.set_exposure(value)
        self._update_exposure_info()

    def _on_gain_changed(self, value: int) -> None:
        self.camera.set_gain(value)
        self._update_gain_info()

    def _on_wait_time_changed(self, value: int) -> None:
        self.camera.set_wait_time(value)
        self._update_wait_time_info()

    # -- range / actual-value display --------------------------------------
    def _update_exposure_info(self) -> None:
        actual = self.camera.get_exposure()
        real_ms = self.camera.get_real_exposure_us() / 1000.0
        self.exposure_info.setText(
            f"範囲: {self.exposure.minimum()}–{self.exposure.maximum()}"
            f" ／ 反映値: {actual} ({real_ms:.2f} ms)"
        )

    def _update_gain_info(self) -> None:
        actual = self.camera.get_gain()
        self.gain_info.setText(
            f"範囲: {self.gain.minimum()}–{self.gain.maximum()}"
            f" ／ 反映値: {actual}"
        )

    def _update_wait_time_info(self) -> None:
        actual = self.camera.get_wait_time()
        self.wait_time_info.setText(
            f"範囲: {self.wait_time.minimum()}–{self.wait_time.maximum()}"
            f" ／ 反映値: {actual}"
        )

    def _refresh_live(self) -> None:
        """Periodic update of the measured fps and the reflected wait time."""
        self.fps_value.setText(f"{self.camera.fps()} fps")
        self._update_wait_time_info()

    def exec(self) -> int:
        return self.dialog.exec()
