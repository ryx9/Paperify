"""Touch scrolling, auto-growing editors, vector icons, cards, and hang-free mobile PDF export."""
import os
import re
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QScroller,
    QScrollerProperties,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def enable_touch_scroll(widget, *, horizontal=False, gesture=None):
    """Attach kinetic touch scrolling to any scroll area, list, tree, or text view."""
    target = widget.viewport() if hasattr(widget, 'viewport') else widget
    if isinstance(widget, QAbstractItemView):
        widget.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        widget.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    if not horizontal and hasattr(widget, 'setHorizontalScrollBarPolicy'):
        widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    gesture_type = gesture or QScroller.ScrollerGestureType.TouchGesture
    QScroller.grabGesture(target, gesture_type)
    scroller = QScroller.scroller(target)
    props = scroller.scrollerProperties()
    props.setScrollMetric(QScrollerProperties.ScrollMetric.DragStartDistance, 0.004)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.MousePressEventDelay, 0.06)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.DecelerationFactor, 0.14)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.MaximumVelocity, 0.9)
    props.setScrollMetric(
        QScrollerProperties.ScrollMetric.VerticalOvershootPolicy,
        QScrollerProperties.OvershootPolicy.OvershootWhenScrollable,
    )
    props.setScrollMetric(
        QScrollerProperties.ScrollMetric.HorizontalOvershootPolicy,
        (
            QScrollerProperties.OvershootPolicy.OvershootWhenScrollable
            if horizontal
            else QScrollerProperties.OvershootPolicy.OvershootAlwaysOff
        ),
    )
    scroller.setScrollerProperties(props)
    return scroller


def configure_mobile_combo(combo):
    """Prevent long dropdown items from overflowing narrow screens and enable touch scroll."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    if combo.view() is not None:
        enable_touch_scroll(combo.view())
    return combo


def bind_auto_grow_editor(editor, min_height=88):
    """Auto-expand a PaperEditor vertically inside a mobile QScrollArea.

    Disabling nested scrollbars and touch-event interception on the inner editor's
    viewport lets vertical finger swipes scroll the parent form smoothly while
    taps still focus the field and open the on-screen keyboard.
    """
    editor.setMinimumHeight(min_height)
    editor.setMaximumHeight(16777215)
    editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    editor.viewport().setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, False)

    def _sync_height(*_args):
        vp_w = editor.viewport().width()
        doc_h = int(editor.document().size().height())
        if not editor.isVisible() or vp_w < 40:
            doc_h = max(doc_h, editor.document().blockCount() * 22)
        target = max(min_height, doc_h + 22)
        if editor.minimumHeight() != target or editor.maximumHeight() != target:
            editor.setFixedHeight(target)
            if not editor.isVisible():
                editor.resize(editor.width(), target)

    editor._sync_auto_grow = _sync_height
    editor.document().documentLayout().documentSizeChanged.connect(_sync_height)
    editor.textChanged.connect(_sync_height)
    QTimer.singleShot(0, _sync_height)
    _sync_height()


def fit_mobile_dialog(dialog, parent=None, *, max_width=460, height_ratio=0.82):
    """Resize a dialog to fit comfortably inside an Android viewport without clipping."""
    screen = None
    if parent is not None and parent.window() is not None:
        screen = parent.window().screen()
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    if screen is not None:
        avail = screen.availableGeometry()
        width = min(max_width, max(280, int(avail.width() * 0.94)))
        height = max(300, int(avail.height() * height_ratio))
        dialog.resize(width, height)
        dialog.setMaximumWidth(avail.width())
    else:
        dialog.resize(340, 480)


def make_mobile_card(title=None, subtitle=None, *, object_name='mobileCard', parent=None):
    """Create a sleek elevated rounded white card frame for Android views."""
    card = QFrame(parent)
    card.setObjectName(object_name)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 14, 14, 14)
    layout.setSpacing(10)
    if title:
        heading = QLabel(title.upper())
        heading.setObjectName('cardEyebrow')
        heading.setWordWrap(True)
        layout.addWidget(heading)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName('subtle')
        sub.setWordWrap(True)
        layout.addWidget(sub)
    return card, layout


def make_nav_icon(kind, color='#475569', size=22):
    """Draw crisp vector-style icons with QPainter (zero font/glyph dependency on Android)."""
    dpr = 2
    px = size * dpr
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.85 * dpr, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def s(x, y):
        return QPointF(x * dpr * size / 24.0, y * dpr * size / 24.0)

    def r(x, y, w, h):
        return QRectF(x * dpr * size / 24.0, y * dpr * size / 24.0, w * dpr * size / 24.0, h * dpr * size / 24.0)

    if kind == 'outline':
        for y, x0 in ((6.5, 8.5), (12, 8.5), (17.5, 11)):
            p.drawLine(s(x0, y), s(20, y))
            dot_x = x0 - 4.2
            p.save()
            p.setBrush(QColor(color))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(s(dot_x, y), 1.3 * dpr, 1.3 * dpr)
            p.restore()
    elif kind == 'details':
        p.drawRoundedRect(r(4, 3.5, 16, 17), 2.5 * dpr, 2.5 * dpr)
        p.drawLine(s(8, 8.5), s(16, 8.5))
        p.drawLine(s(8, 12.5), s(16, 12.5))
        p.drawLine(s(8, 16.5), s(12.5, 16.5))
    elif kind == 'question':
        p.drawRoundedRect(r(4, 4, 16, 16), 3 * dpr, 3 * dpr)
        p.drawLine(s(12, 8), s(12, 16))
        p.drawLine(s(8, 12), s(16, 12))
    elif kind == 'paper':
        path = QPainterPath()
        path.moveTo(s(6, 3.5))
        path.lineTo(s(14.5, 3.5))
        path.lineTo(s(19, 8))
        path.lineTo(s(19, 20.5))
        path.lineTo(s(6, 20.5))
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(s(14, 3.5), s(14, 8.5))
        p.drawLine(s(14, 8.5), s(19, 8.5))
        p.drawLine(s(9, 13), s(16, 13))
        p.drawLine(s(9, 16.5), s(14, 16.5))
    elif kind == 'menu':
        for y in (6.5, 12, 17.5):
            p.drawLine(s(4.5, y), s(19.5, y))
    elif kind == 'pdf':
        p.drawLine(s(12, 4), s(12, 14.5))
        p.drawLine(s(8, 10.5), s(12, 14.5))
        p.drawLine(s(16, 10.5), s(12, 14.5))
        p.drawLine(s(5, 18.5), s(19, 18.5))
    elif kind == 'edit':
        p.drawLine(s(5, 19), s(8.5, 18.5))
        p.drawLine(s(8.5, 18.5), s(18, 9))
        p.drawLine(s(18, 9), s(15, 6))
        p.drawLine(s(15, 6), s(5.5, 15.5))
        p.drawLine(s(5.5, 15.5), s(5, 19))
    elif kind == 'trash':
        p.drawLine(s(5, 7), s(19, 7))
        p.drawLine(s(9, 4.5), s(15, 4.5))
        p.drawRoundedRect(r(7, 7, 10, 12.5), 1.5 * dpr, 1.5 * dpr)
        p.drawLine(s(10.5, 10.5), s(10.5, 16))
        p.drawLine(s(13.5, 10.5), s(13.5, 16))
    elif kind == 'table':
        p.drawRoundedRect(r(3.5, 4.5, 17, 15), 2 * dpr, 2 * dpr)
        p.drawLine(s(3.5, 9.5), s(20.5, 9.5))
        p.drawLine(s(3.5, 14.5), s(20.5, 14.5))
        p.drawLine(s(9.5, 4.5), s(9.5, 19.5))
        p.drawLine(s(14.5, 4.5), s(14.5, 19.5))
    elif kind == 'plus':
        p.drawLine(s(12, 5.5), s(12, 18.5))
        p.drawLine(s(5.5, 12), s(18.5, 12))
    elif kind == 'check':
        p.drawLine(s(5, 12.5), s(10, 17.5))
        p.drawLine(s(10, 17.5), s(19, 7))

    p.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


def sanitize_pdf_filename(name):
    """Return a safe PDF filename without path separators or invalid characters."""
    raw = str(name or '').strip()
    if raw.lower().endswith('.pdf'):
        raw = raw[:-4]
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '-', raw)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' .-')
    if not cleaned:
        cleaned = 'paperify-test'
    return f'{cleaned[:80]}.pdf'


def _is_writable_dir(directory):
    try:
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        fd, probe = tempfile.mkstemp(prefix='.paperify_probe_', dir=str(target))
        os.close(fd)
        Path(probe).unlink(missing_ok=True)
        return target
    except OSError:
        return None


def android_export_dir():
    """Return the best guaranteed-writable local folder for exported PDFs on Android."""
    candidates = []
    for loc in (
        QStandardPaths.StandardLocation.DownloadLocation,
        QStandardPaths.StandardLocation.DocumentsLocation,
        QStandardPaths.StandardLocation.AppDataLocation,
    ):
        found = QStandardPaths.writableLocation(loc)
        if found:
            candidates.append(Path(found) / 'Paperify')
    android_private = os.environ.get('ANDROID_PRIVATE')
    if android_private:
        candidates.append(Path(android_private) / 'exports')
    candidates.append(Path.home() / 'Paperify')
    candidates.append(Path(tempfile.gettempdir()) / 'Paperify')
    for candidate in candidates:
        writable = _is_writable_dir(candidate)
        if writable is not None:
            return writable
    return Path(tempfile.gettempdir())


def unique_pdf_path(directory, filename):
    """Return a non-overwriting path inside `directory` for `filename`."""
    safe = sanitize_pdf_filename(filename)
    base = safe[:-4]
    target = Path(directory) / safe
    counter = 1
    while target.exists():
        target = Path(directory) / f'{base} ({counter}).pdf'
        counter += 1
    return target


class MobileExportDialog(QDialog):
    """Hang-free Android PDF export sheet that renders to a local file before any SAF copy."""

    def __init__(self, parent, exam, include_answers=True):
        super().__init__(parent)
        self.exam = exam
        self.saved_path = None
        self.setWindowTitle('Export PDF')
        fit_mobile_dialog(self, parent, max_width=440, height_ratio=0.72)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        title = QLabel('Export printable A4 PDF')
        title.setObjectName('sectionHeading')
        layout.addWidget(title)

        default_name = sanitize_pdf_filename(
            ' - '.join(
                str(exam.get(k) or '').strip()
                for k in ('subject', 'test')
                if str(exam.get(k) or '').strip()
            )
            or 'paperify-test'
        )
        form_card, form_layout = make_mobile_card('File settings')
        name_label = QLabel('File name')
        name_label.setObjectName('fieldLabel')
        self.name_input = QLineEdit(default_name)
        self.name_input.setPlaceholderText('paper.pdf')
        form_layout.addWidget(name_label)
        form_layout.addWidget(self.name_input)

        self.answers_check = QCheckBox('Include answer lines & spaces')
        self.answers_check.setChecked(bool(include_answers))
        form_layout.addWidget(self.answers_check)

        self.answer_key_check = QCheckBox('Export teacher Answer Key instead')
        self.answer_key_check.setChecked(False)
        self.answer_key_check.toggled.connect(lambda checked: self.answers_check.setEnabled(not checked))
        form_layout.addWidget(self.answer_key_check)

        export_dir = android_export_dir()
        self.export_dir = export_dir
        dest_note = QLabel(f'Saves to: {export_dir}')
        dest_note.setObjectName('subtle')
        dest_note.setWordWrap(True)
        form_layout.addWidget(dest_note)
        layout.addWidget(form_card)

        self.status_card, status_layout = make_mobile_card('Export status')
        self.status_label = QLabel('Ready to build PDF offline.')
        self.status_label.setWordWrap(True)
        status_layout.addWidget(self.status_label)
        self.path_label = QLabel('')
        self.path_label.setObjectName('subtle')
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_label.hide()
        status_layout.addWidget(self.path_label)
        self.status_card.hide()
        layout.addWidget(self.status_card)

        self.post_row = QHBoxLayout()
        self.post_row.setSpacing(8)
        self.open_btn = QPushButton('Open PDF')
        self.open_btn.setObjectName('secondaryButton')
        self.open_btn.clicked.connect(self._open_saved)
        self.copy_path_btn = QPushButton('Copy path')
        self.copy_path_btn.clicked.connect(self._copy_path)
        self.save_as_btn = QPushButton('Save copy…')
        self.save_as_btn.clicked.connect(self._save_copy_elsewhere)
        for btn in (self.open_btn, self.copy_path_btn, self.save_as_btn):
            btn.hide()
            self.post_row.addWidget(btn, 1)
        layout.addLayout(self.post_row)

        layout.addStretch()
        scroll.setWidget(body)
        enable_touch_scroll(scroll)
        outer.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.export_btn = QPushButton('Save PDF')
        self.export_btn.setObjectName('primaryButton')
        self.export_btn.setIcon(make_nav_icon('pdf', '#ffffff', 18))
        self.export_btn.clicked.connect(lambda _checked=False: self.run_export())
        self.close_btn = QPushButton('Close')
        self.close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.export_btn, 2)
        btn_row.addWidget(self.close_btn, 1)
        outer.addLayout(btn_row)

    def run_export(self, target_path=None):
        """Render the PDF directly to a guaranteed-writable local file without hanging."""
        from .document import export_pdf

        if isinstance(target_path, bool):
            target_path = None
        self.status_card.show()
        self.export_btn.setEnabled(False)
        self.export_btn.setText('Generating…')
        self.status_label.setText('Building A4 PDF offline… please wait a moment.')
        QApplication.processEvents()
        try:
            dest = Path(target_path) if target_path is not None else unique_pdf_path(self.export_dir, self.name_input.text())
            export_pdf(
                self.exam,
                dest,
                self.answers_check.isChecked(),
                answer_key=self.answer_key_check.isChecked(),
            )
            self.saved_path = dest
            size_kb = max(1, round(dest.stat().st_size / 1024))
            size_label = f'{size_kb / 1024:.2f} MB' if size_kb >= 1024 else f'{size_kb} KB'
            self.status_label.setText(f'Saved successfully ({size_label})')
            self.path_label.setText(str(dest))
            self.path_label.show()
            for btn in (self.open_btn, self.copy_path_btn, self.save_as_btn):
                btn.show()
            self.export_btn.setText('Save again')
        except Exception as exc:
            self.status_label.setText(f'Export failed: {exc}')
            self.path_label.hide()
            self.export_btn.setText('Retry PDF')
        finally:
            self.export_btn.setEnabled(True)

    def _copy_path(self):
        if self.saved_path is None:
            return
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(str(self.saved_path))
        self.status_label.setText('File path copied to clipboard.')

    def _open_saved(self):
        if self.saved_path is None:
            return
        try:
            ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.saved_path)))
            if not ok:
                self.status_label.setText('No PDF viewer opened automatically. Use the saved file path or Save copy…')
        except Exception as exc:
            self.status_label.setText(f'Could not launch viewer: {exc}')

    def _save_copy_elsewhere(self):
        if self.saved_path is None or not self.saved_path.is_file():
            return
        from .document import write_file_bytes

        chosen, _ = QFileDialog.getSaveFileName(
            self,
            'Save PDF copy',
            self.saved_path.name,
            'PDF files (*.pdf)',
        )
        if not chosen:
            return
        try:
            if not chosen.startswith('content://') and not chosen.lower().endswith('.pdf'):
                chosen += '.pdf'
            if chosen.startswith('content://'):
                write_file_bytes(chosen, self.saved_path.read_bytes())
            else:
                shutil.copyfile(self.saved_path, chosen)
            self.status_label.setText('Copy saved successfully!')
            self.path_label.setText(chosen)
        except Exception as exc:
            QMessageBox.warning(self, 'Could not save copy', str(exc))
