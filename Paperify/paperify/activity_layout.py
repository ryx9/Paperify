"""Direct-manipulation editor for multi-column worksheet activities."""
import base64

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from .document import clock_png


class ActivityGridCanvas(QWidget):
    """A compact paper canvas whose activity tiles can be reordered directly."""

    itemsChanged = Signal(list)
    selectionChanged = Signal(int)
    fileDropped = Signal(str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(230)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.items, self.columns, self.selected = [], 3, -1
        self._drag_index, self._drag_start = -1, None

    def set_activity(self, items, columns, selected=-1):
        self.items = [dict(item) for item in items]
        self.columns = max(1, min(4, int(columns)))
        self.selected = selected if 0 <= selected < len(self.items) else -1
        self.update()

    def cells(self):
        margin, gap = 14, 10
        width = max(40, (self.width() - margin * 2 - gap * (self.columns - 1)) / self.columns)
        rows = max(1, (len(self.items) + self.columns - 1) // self.columns)
        height = max(105, (self.height() - margin * 2 - gap * (rows - 1)) / rows)
        return [QRectF(margin + (index % self.columns) * (width + gap),
                      margin + (index // self.columns) * (height + gap), width, height)
                for index in range(len(self.items))]

    def index_at(self, point):
        for index, cell in enumerate(self.cells()):
            if cell.contains(point):
                return index
        return -1

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#e8eef3'))
        cells = self.cells()
        if not self.items:
            painter.setPen(QColor('#607486'))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             'Add tiles, or drop an image here to begin a multi-column activity')
            return
        for index, (item, rect) in enumerate(zip(self.items, cells)):
            selected = index == self.selected
            painter.setBrush(QColor('white'))
            painter.setPen(QPen(QColor('#0b7c75') if selected else QColor('#bdcbd6'), 2 if selected else 1))
            painter.drawRoundedRect(rect, 5, 5)
            inner = rect.adjusted(8, 8, -8, -8)
            kind = item.get('kind', 'clock')
            if kind == 'clock':
                image = QImage.fromData(clock_png(item.get('clock', '')))
                side = min(inner.width(), inner.height() * .55, 82)
                target = QRectF(inner.center().x() - side / 2, inner.top(), side, side)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawImage(target, image)
            elif kind == 'image':
                try:
                    image = QImage.fromData(base64.b64decode(item.get('image', ''), validate=True))
                except (ValueError, TypeError):
                    image = QImage()
                if not image.isNull():
                    size = image.size(); size.scale(int(inner.width()), int(inner.height() * .55), Qt.AspectRatioMode.KeepAspectRatio)
                    target = QRectF(inner.center().x() - size.width() / 2, inner.top(), size.width(), size.height())
                    painter.drawImage(target, image)
                else:
                    painter.setPen(QColor('#607486')); painter.drawText(inner, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter, 'Image')
            caption = item.get('caption', '').strip()
            if kind == 'prompt':
                prompt_rect = QRectF(inner.left(), inner.top(), inner.width(), inner.height() * .66)
                painter.setPen(QColor('#23384a'))
                painter.drawText(prompt_rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, caption or 'Prompt')
            elif caption:
                painter.setPen(QColor('#23384a'))
                painter.drawText(QRectF(inner.left(), inner.top() + inner.height() * .58, inner.width(), 16),
                                 Qt.AlignmentFlag.AlignCenter, caption)
            answer = item.get('answer', 'Box')
            answer_rect = QRectF(inner.left(), inner.bottom() - inner.height() * .28, inner.width(), inner.height() * .24)
            painter.setPen(QPen(QColor('#607486'), 1))
            if answer == 'Box':
                painter.drawRect(answer_rect)
            elif answer == 'Lines':
                painter.drawLine(answer_rect.left(), answer_rect.center().y(), answer_rect.right(), answer_rect.center().y())
            elif answer == 'Blank space':
                painter.setPen(QColor('#8b9cab'))
                painter.drawText(answer_rect, Qt.AlignmentFlag.AlignCenter, 'answer space')
        painter.end()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        index = self.index_at(event.position())
        self.selected = index
        self.selectionChanged.emit(index)
        self._drag_index, self._drag_start = index, QPointF(event.position())
        self.update()

    def mouseMoveEvent(self, event):
        index = self.index_at(event.position())
        if self._drag_index >= 0 and event.buttons() & Qt.MouseButton.LeftButton:
            if (event.position() - self._drag_start).manhattanLength() >= QApplication.startDragDistance():
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        self.setCursor(Qt.CursorShape.OpenHandCursor if index >= 0 else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event):
        if self._drag_index >= 0:
            target = self.index_at(event.position())
            if target >= 0 and target != self._drag_index:
                item = self.items.pop(self._drag_index)
                self.items.insert(target, item)
                self.selected = target
                self.itemsChanged.emit([dict(item) for item in self.items])
            self._drag_index, self._drag_start = -1, None
            self.unsetCursor(); self.update()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile() and QImageReader(urls[0].toLocalFile()).canRead():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            self.fileDropped.emit(urls[0].toLocalFile(), self.index_at(event.position()))
            event.acceptProposedAction()
