"""Entry point.

Preferred launch (from the swir-camera-control folder):
    python -m swir_gui.main

Running this file directly (e.g. an IDE "Run" button) also works: when there is
no parent package we add the repo root to sys.path and import absolutely.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

if __package__ in (None, ""):
    # Launched as a plain script: make the repo root importable.
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from swir_gui.main_window import Controller
else:
    from .main_window import Controller


def main() -> int:
    app = QApplication(sys.argv)
    controller = Controller()
    controller.window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
