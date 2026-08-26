"""Controller that loads the Qt Designer .ui and drives the camera.

The UI layout lives in ui/main_window.ui and is editable with
``pyside6-designer``. We load it at runtime with QUiLoader (no build step) and
wire behaviour here. Widget object names in the .ui must stay in sync with the
names looked up below (previewLabel, startButton, stopButton, statusLabel,
fpsLabel).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QImage, QPixmap
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QMenu, QPushButton

from . import processing
from .camera import SwirCamera
from .save_dialog import SaveDialog
from .settings_dialog import SettingsDialog

_UI_PATH = Path(__file__).resolve().parent / "ui" / "main_window.ui"
_DISPLAY_RATES = [15, 30, 60]     # fps options offered by displayRateCombo
_DEFAULT_RATE_INDEX = 1           # 30 fps


class Controller(QObject):
    def __init__(self) -> None:
        super().__init__()

        loader = QUiLoader()
        self.window = loader.load(str(_UI_PATH))
        if self.window is None:
            raise RuntimeError(f"Failed to load UI: {_UI_PATH}")

        self.preview: QLabel = self.window.findChild(QLabel, "previewLabel")
        self.status: QLabel = self.window.findChild(QLabel, "statusLabel")
        self.fps: QLabel = self.window.findChild(QLabel, "fpsLabel")
        self.start_btn: QPushButton = self.window.findChild(QPushButton, "startButton")
        self.stop_btn: QPushButton = self.window.findChild(QPushButton, "stopButton")
        self.action_connect: QAction = self.window.findChild(QAction, "actionConnect")
        self.action_disconnect: QAction = self.window.findChild(
            QAction, "actionDisconnect"
        )
        self.menu_devices: QMenu = self.window.findChild(QMenu, "menuDevices")
        self._device_group = QActionGroup(self.window)
        self._device_group.setExclusive(True)
        self._device_index = 0

        self.action_settings: QAction = self.window.findChild(
            QAction, "actionCameraSettings"
        )
        self.action_save: QAction = self.window.findChild(QAction, "actionSaveImage")
        self.display_rate: QComboBox = self.window.findChild(
            QComboBox, "displayRateCombo"
        )
        self.processor_combo: QComboBox = self.window.findChild(
            QComboBox, "processorCombo"
        )
        self.processor_combo.addItems(list(processing.PROCESSORS.keys()))
        self._processor = processing.identity

        self.start_btn.clicked.connect(self._on_start)
        self.stop_btn.clicked.connect(self._on_stop)
        self.action_connect.triggered.connect(self._on_connect)
        self.action_disconnect.triggered.connect(self._on_disconnect)
        self.action_settings.triggered.connect(self._open_settings)
        self.action_save.triggered.connect(self._open_save)
        self.display_rate.currentIndexChanged.connect(self._on_display_rate_changed)
        self.processor_combo.currentTextChanged.connect(self._on_processor_changed)
        self._set_connected_ui(False)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_frame)
        self.display_rate.setCurrentIndex(_DEFAULT_RATE_INDEX)
        self._apply_display_rate(_DEFAULT_RATE_INDEX)

        self._last = None            # 8-bit display frame (kept alive for QImage)
        self._last_raw = None        # latest raw frame (uint16/uint8)
        self._last_processed = None  # latest processed frame (feeds display + 8-bit save)

        self.camera = SwirCamera()
        self._init_sdk()

        QApplication.instance().aboutToQuit.connect(self._cleanup)

    # -- setup / connection -------------------------------------------------
    def _init_sdk(self) -> None:
        """Load the SDK, list devices, and auto-connect the first one if present."""
        try:
            self.camera.open_sdk(int(self.window.winId()))
        except (FileNotFoundError, OSError, RuntimeError) as exc:
            self._set_status(f"SDK error: {exc}")
            self.action_connect.setEnabled(False)
            return

        devices = self._rebuild_device_menu()
        if devices:
            self._connect_to(0)
        else:
            self._set_status("SDK loaded, but no camera detected - カメラ→接続で再検出")

    def _rebuild_device_menu(self) -> list[str]:
        """Re-enumerate devices into the 'デバイス選択' submenu (radio actions)."""
        for action in self._device_group.actions():
            self._device_group.removeAction(action)
        self.menu_devices.clear()

        devices = self.camera.list_devices()
        for i, name in enumerate(devices):
            action = QAction(f"{i}: {name}", self.menu_devices)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked, idx=i: self._connect_to(idx))
            self._device_group.addAction(action)
            self.menu_devices.addAction(action)
        self.menu_devices.setEnabled(bool(devices))
        return devices

    def _connect_to(self, index: int) -> None:
        if self.camera.connect(int(self.window.winId()), index):
            self._device_index = index
            actions = self._device_group.actions()
            if 0 <= index < len(actions):
                actions[index].setChecked(True)
            self._set_connected_ui(True)
            self._set_status(
                f"Connected: {self.camera.device_name} "
                f"({self.camera.width}x{self.camera.height}) - press Start"
            )
        else:
            self._set_connected_ui(False)
            self._set_status("接続に失敗しました（デバイスを確認）")

    def _on_connect(self) -> None:
        if not self.camera.is_open():
            try:
                self.camera.open_sdk(int(self.window.winId()))
            except (FileNotFoundError, OSError, RuntimeError) as exc:
                self._set_status(f"SDK error: {exc}")
                return
        devices = self._rebuild_device_menu()
        if not devices:
            self._set_status("カメラが見つかりません")
            return
        self._connect_to(self._device_index if self._device_index < len(devices) else 0)

    def _on_disconnect(self) -> None:
        self._timer.stop()
        self.camera.disconnect()
        self._set_connected_ui(False)
        self.fps.setText("0 fps")
        self._set_status("切断しました")

    def _set_connected_ui(self, connected: bool) -> None:
        """Enable/disable controls that require an active connection."""
        self.start_btn.setEnabled(connected)
        self.action_settings.setEnabled(connected)
        self.action_save.setEnabled(connected)
        self.action_disconnect.setEnabled(connected)
        if not connected:
            self.stop_btn.setEnabled(False)

    # -- actions ------------------------------------------------------------
    def _on_start(self) -> None:
        if self.camera.start():
            self.start_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
            self._set_status("Previewing")
            self._timer.start()
        else:
            self._set_status("Failed to start capture (camera connected?)")

    def _on_stop(self) -> None:
        self._timer.stop()
        self.camera.stop()
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.fps.setText("0 fps")
        self._set_status("Stopped")

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.window, self.camera)
        dialog.exec()

    def _open_save(self) -> None:
        # 8-bit save reflects the processed (displayed) frame; 16-bit SDK save
        # uses the SDK's own current frame regardless.
        dialog = SaveDialog(self.window, self.camera, lambda: self._last_processed)
        dialog.exec()

    def _on_processor_changed(self, name: str) -> None:
        self._processor = processing.PROCESSORS.get(name, processing.identity)

    def _on_display_rate_changed(self, index: int) -> None:
        self._apply_display_rate(index)

    def _apply_display_rate(self, index: int) -> None:
        """Set the preview refresh (QTimer) interval from the selected fps."""
        fps = _DISPLAY_RATES[index] if 0 <= index < len(_DISPLAY_RATES) else 30
        self._timer.setInterval(max(1, 1000 // fps))

    def _on_frame(self) -> None:
        raw = self.camera.grab_raw()
        if raw is None:
            return
        self._last_raw = raw

        # Apply the selected real-time processor; fall back to raw on error.
        try:
            processed = self._processor(raw)
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            processed = raw
            self._set_status(f"処理エラー: {exc}")
        self._last_processed = processed

        arr = self.camera.to_display(processed)
        self._last = arr  # QImage does not copy; hold a reference
        h, w = arr.shape
        image = QImage(arr.data, w, h, w, QImage.Format.Format_Grayscale8)
        pixmap = QPixmap.fromImage(image).scaled(
            self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.preview.setPixmap(pixmap)
        self.fps.setText(f"{self.camera.fps()} fps")

    # -- helpers ------------------------------------------------------------
    def _set_status(self, text: str) -> None:
        self.status.setText(f"Status: {text}")

    def _cleanup(self) -> None:
        self._timer.stop()
        self.camera.stop()
        self.camera.close()
