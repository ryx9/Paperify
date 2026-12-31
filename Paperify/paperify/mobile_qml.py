"""Qt Quick / QML Material entrypoint for Paperify Android mobile UI."""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QFontDatabase, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from .document import register_brand_font, register_urdu_font
from .mobile_backend import PaperifyBackend, PaperifyImageProvider, _crash_log_path


def _install_crash_logger() -> None:
    orig_hook = sys.excepthook

    def _hook(exc_type, exc_val, exc_tb):
        try:
            text = ''.join(traceback.format_exception(exc_type, exc_val, exc_tb))
            _crash_log_path().write_text(text, encoding='utf-8')
        except Exception:
            pass
        orig_hook(exc_type, exc_val, exc_tb)

    sys.excepthook = _hook


def run_qml(argv: list[str] | None = None) -> int:
    """Launch Paperify's modern QML Material mobile app."""
    _install_crash_logger()
    os.environ.setdefault('QT_QUICK_CONTROLS_STYLE', 'Material')
    QQuickStyle.setStyle('Material')

    app = QApplication.instance() or QApplication(sys.argv if argv is None else argv)
    app.setApplicationName('Paperify')
    app.setOrganizationName('Paperify')

    assets_dir = Path(__file__).resolve().parent / 'assets'
    icon_path = assets_dir / 'icons' / 'paperify.png'
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Register bundled Urdu Nastaleeq and brand fonts for both QML and PDF rendering.
    register_urdu_font()
    register_brand_font()
    font_path = assets_dir / 'fonts' / 'JameelNooriNastaleeq.ttf'
    if font_path.is_file():
        QFontDatabase.addApplicationFont(str(font_path))

    backend = PaperifyBackend()
    engine = QQmlApplicationEngine()
    engine.addImageProvider('paperify', PaperifyImageProvider(backend))
    engine.rootContext().setContextProperty('backend', backend)

    qml_dir = Path(__file__).resolve().parent / 'qml'
    engine.addImportPath(str(qml_dir))
    main_qml = qml_dir / 'Main.qml'
    engine.load(QUrl.fromLocalFile(str(main_qml)))

    if not engine.rootObjects():
        err = f'Failed to load QML UI: {main_qml}'
        print(err, file=sys.stderr)
        try:
            _crash_log_path().write_text(err, encoding='utf-8')
        except OSError:
            pass
        return 1

    return app.exec()
