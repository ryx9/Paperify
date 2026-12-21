"""Touch scrolling, auto-growing editors, and responsive dialog helpers for Android."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QScroller,
    QScrollerProperties,
    QSizePolicy,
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
        if vp_w < 40:
            target = min_height
        else:
            doc_h = int(editor.document().size().height()) + 22
            target = max(min_height, doc_h)
        if editor.minimumHeight() != target or editor.maximumHeight() != target:
            editor.setFixedHeight(target)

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
