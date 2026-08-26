"""Image save dialog (single snapshot + burst sequence).

Layout lives in ui/save_dialog.ui (editable with pyside6-designer). Supports two
data types (raw 16-bit via the SDK, 8-bit display via Qt) and two naming modes
(auto folder+timestamp, or a per-save file dialog). Burst capture is driven by a
QTimer that writes auto-named, indexed files.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
)

from . import saver
from .camera import SwirCamera

_UI_PATH = Path(__file__).resolve().parent / "ui" / "save_dialog.ui"

_DATA_RAW16 = 0   # dataTypeCombo index: raw 16-bit via SDK
_DATA_DISP8 = 1   # dataTypeCombo index: 8-bit display via Qt

_NAMING_AUTO = 0  # namingCombo index: folder + timestamp
_NAMING_DIALOG = 1


class SaveDialog:
    def __init__(self, parent, camera: SwirCamera, get_frame) -> None:
        """`get_frame` is a callable returning the latest raw frame (ndarray) or None."""
        self.camera = camera
        self.get_frame = get_frame

        loader = QUiLoader()
        self.dialog = loader.load(str(_UI_PATH), parent)
        if self.dialog is None:
            raise RuntimeError(f"Failed to load UI: {_UI_PATH}")

        self.data_type: QComboBox = self.dialog.findChild(QComboBox, "dataTypeCombo")
        self.format: QComboBox = self.dialog.findChild(QComboBox, "formatCombo")
        self.naming: QComboBox = self.dialog.findChild(QComboBox, "namingCombo")
        self.folder: QLineEdit = self.dialog.findChild(QLineEdit, "folderEdit")
        self.prefix: QLineEdit = self.dialog.findChild(QLineEdit, "prefixEdit")
        self.count: QSpinBox = self.dialog.findChild(QSpinBox, "countSpin")
        self.interval: QSpinBox = self.dialog.findChild(QSpinBox, "intervalSpin")
        self.status: QLabel = self.dialog.findChild(QLabel, "saveStatusLabel")
        self.browse_btn: QPushButton = self.dialog.findChild(QPushButton, "browseButton")
        self.single_btn: QPushButton = self.dialog.findChild(QPushButton, "singleButton")
        self.burst_start: QPushButton = self.dialog.findChild(QPushButton, "burstStartButton")
        self.burst_stop: QPushButton = self.dialog.findChild(QPushButton, "burstStopButton")
        button_box = self.dialog.findChild(QDialogButtonBox, "buttonBox")
        button_box.rejected.connect(self.dialog.reject)
        button_box.accepted.connect(self.dialog.accept)

        self.folder.setText(str(Path.cwd() / "captures"))
        self._refresh_formats()

        self.data_type.currentIndexChanged.connect(self._refresh_formats)
        self.browse_btn.clicked.connect(self._on_browse)
        self.single_btn.clicked.connect(self._on_single)
        self.burst_start.clicked.connect(self._on_burst_start)
        self.burst_stop.clicked.connect(self._on_burst_stop)
        self.burst_stop.setEnabled(False)

        self._burst_timer = QTimer(self.dialog)
        self._burst_timer.timeout.connect(self._on_burst_tick)
        self._burst_remaining = 0
        self._burst_index = 0

    # -- helpers ------------------------------------------------------------
    def _refresh_formats(self) -> None:
        formats = (
            saver.SDK_FORMATS if self.data_type.currentIndex() == _DATA_RAW16
            else saver.QT_FORMATS
        )
        self.format.clear()
        self.format.addItems(formats)

    def _ext(self) -> str:
        return "." + self.format.currentText()

    def _set_status(self, text: str) -> None:
        self.status.setText(text)

    def _save_one(self, path: str) -> bool:
        """Save a single frame to `path` using the selected data type."""
        if self.data_type.currentIndex() == _DATA_RAW16:
            ft = saver.filetype_for(path)
            if ft is None:
                return False
            return self.camera.save_image_sdk(path, ft)
        # 8-bit display path
        raw = self.get_frame()
        if raw is None:
            return False
        return saver.save_display_qt(self.camera.to_display(raw), path)

    # -- single -------------------------------------------------------------
    def _on_browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self.dialog, "保存先フォルダ", self.folder.text()
        )
        if folder:
            self.folder.setText(folder)

    def _on_single(self) -> None:
        ext = self._ext()
        if self.naming.currentIndex() == _NAMING_DIALOG:
            start = os.path.join(self.folder.text(), self.prefix.text())
            path, _ = QFileDialog.getSaveFileName(
                self.dialog, "画像を保存", start, f"*{ext}"
            )
            if not path:
                return
        else:
            name = saver.timestamp_name(self.prefix.text(), ext)
            path = os.path.join(self.folder.text(), name)

        if self._save_one(path):
            self._set_status(f"保存しました: {path}")
        else:
            self._set_status("保存に失敗しました（フレーム/形式を確認）")

    # -- burst --------------------------------------------------------------
    def _on_burst_start(self) -> None:
        self._burst_remaining = self.count.value()
        self._burst_index = 0
        self.burst_start.setEnabled(False)
        self.burst_stop.setEnabled(True)
        self.single_btn.setEnabled(False)
        self._set_status(f"連番保存中... 0/{self.count.value()}")
        self._burst_timer.start(max(0, self.interval.value()))

    def _on_burst_tick(self) -> None:
        if self._burst_remaining <= 0:
            self._on_burst_stop()
            return
        name = saver.timestamp_name(self.prefix.text(), self._ext(), self._burst_index)
        path = os.path.join(self.folder.text(), name)
        if not self._save_one(path):
            self._set_status("連番保存に失敗しました。停止します。")
            self._on_burst_stop()
            return
        self._burst_index += 1
        self._burst_remaining -= 1
        self._set_status(f"連番保存中... {self._burst_index}/{self.count.value()}")
        if self._burst_remaining <= 0:
            self._on_burst_stop()

    def _on_burst_stop(self) -> None:
        self._burst_timer.stop()
        self.burst_start.setEnabled(True)
        self.burst_stop.setEnabled(False)
        self.single_btn.setEnabled(True)
        if self._burst_index:
            self._set_status(f"連番保存 完了/停止: {self._burst_index} 枚")

    def exec(self) -> int:
        return self.dialog.exec()
