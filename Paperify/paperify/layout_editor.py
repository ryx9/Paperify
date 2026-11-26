"""Image placement within a question's printable content area."""
from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPen
from PySide6.QtWidgets import QWidget
from .document import image_geometry, IMAGE_PLACEMENT_HEIGHT


class ImageLayout(QWidget):
    layoutChanged = Signal(float, float, float)
    fileDropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(260, 220)
        self.image = QImage()
        self.x, self.y, self.width_ratio = 0., 0., .45
        self.drag = None
        self.setMouseTracking(True)

    def set_image(self, image, x, width_ratio, y=0.):
        self.image = image
        self.x = max(0., min(1., x))
        self.width_ratio = max(.1, min(1., width_ratio))
        self.y = max(0., min(1., y))
        self.drag = None
        self.update()

    def paper_rect(self):
        scale = min((self.width() - 32) / 680, (self.height() - 24) / IMAGE_PLACEMENT_HEIGHT)
        width = 680 * scale
        return QRectF((self.width() - width) / 2, 12, width, IMAGE_PLACEMENT_HEIGHT * scale)

    def image_rect(self):
        paper = self.paper_rect()
        scale = paper.width() / 680
        width, height, x = image_geometry(self.image, self.width_ratio, self.x)
        y = self.y * (IMAGE_PLACEMENT_HEIGHT - height)
        return QRectF(paper.left() + x * scale, paper.top() + y * scale, width * scale, height * scale)

    def paintEvent(self, event):
        p = QPainter(self)
        paper = self.paper_rect()
        p.fillRect(self.rect(), QColor('#e6edf1'))
        p.fillRect(paper, Qt.GlobalColor.white)
        if self.image.isNull():
            p.setPen(QColor('#53616a'))
            p.drawText(paper, Qt.AlignmentFlag.AlignCenter, 'Drop an image here')
            return
        rect = self.image_rect()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(rect, self.image)
        p.setPen(QPen(QColor('#087e70'), 1, Qt.PenStyle.DashLine))
        p.drawRect(rect)
        p.fillRect(self.handle(rect), QColor('#087e70'))

    @staticmethod
    def handle(rect):
        return QRectF(rect.right()-4, rect.bottom()-4, 8, 8)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile() and QImageReader(urls[0].toLocalFile()).canRead():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            return
        self.fileDropped.emit(urls[0].toLocalFile())
        if not self.image.isNull():
            self.move_to(event.position())
            event.acceptProposedAction()

    def move_to(self, top_left):
        paper, rect = self.paper_rect(), self.image_rect()
        self.x = max(0., min(1., (top_left.x() - paper.left()) / max(1., paper.width() - rect.width())))
        self.y = max(0., min(1., (top_left.y() - paper.top()) / max(1., paper.height() - rect.height())))
        self.update()
        self.layoutChanged.emit(self.x, self.width_ratio, self.y)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.image.isNull():
            return
        pos, rect = event.position(), self.image_rect()
        if self.handle(rect).contains(pos):
            self.drag = ('resize', pos, rect)
        elif rect.contains(pos):
            self.drag = ('move', pos - rect.topLeft(), rect)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        pos, rect = event.position(), self.image_rect()
        if not self.drag:
            if self.handle(rect).contains(pos) and not self.image.isNull():
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif rect.contains(pos):
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()
            return
        mode, start, original = self.drag
        if mode == 'move':
            self.move_to(pos - start)
        else:
            delta = pos - start
            # Project the corner movement onto the image diagonal to keep its proportions.
            w, h = original.width(), original.height()
            factor = 1 + (delta.x() * w + delta.y() * h) / (w * w + h * h)
            target_width = w * factor * 680 / self.paper_rect().width()
            low, high = .1, 1.
            for _ in range(16):
                candidate = (low + high) / 2
                if image_geometry(self.image, candidate)[0] < target_width:
                    low = candidate
                else:
                    high = candidate
            self.width_ratio = high
            self.move_to(original.topLeft())

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.unsetCursor()
