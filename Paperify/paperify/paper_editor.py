"""Rich-text editing for the printable paper and its running text."""
import json

from PySide6.QtCore import QByteArray, QMimeData, QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDrag, QFont, QImage, QKeySequence, QPainter, QPen, QPixmap, QTextCursor, QTextDocument, QTextFormat, QTextImageFormat, QTextTable
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox, QTextEdit

from .document import clock_png, image_geometry, image_url


class PaperEditor(QTextEdit):
    IMAGE_MIME = 'application/x-paperify-paper-image'

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._image_drag_start = None
        self._image_drag_cursor = None
        self._received_internal_image_drop = False
        # These are deliberately editor-local rather than a modal "image
        # properties" workflow: an image behaves like an object on the paper.
        self._canvas_image_cursor = None
        self._canvas_image_rect = QRectF()
        self._resize_state = None

    def toggle_bold(self):
        self.setFontWeight(QFont.Weight.Normal if self.fontWeight() >= QFont.Weight.Bold else QFont.Weight.Bold)

    def toggle_italic(self):
        self.setFontItalic(not self.fontItalic())

    def toggle_underline(self):
        self.setFontUnderline(not self.fontUnderline())

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Bold):
            self.toggle_bold()
            event.accept()
            return
        if event.matches(QKeySequence.StandardKey.Italic):
            self.toggle_italic()
            event.accept()
            return
        if event.matches(QKeySequence.StandardKey.Underline):
            self.toggle_underline()
            event.accept()
            return
        super().keyPressEvent(event)

    def insert_image(self, image):
        fmt = QTextImageFormat()
        fmt.setName(image_url(image))
        width, height, _ = image_geometry(image)
        fmt.setWidth(max(1, width))
        fmt.setHeight(max(1, height))
        self.textCursor().insertImage(fmt)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Insert or replace image', '', 'Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if path:
            from .document import read_file_bytes
            try:
                image = QImage.fromData(read_file_bytes(path))
            except OSError:
                image = QImage()
            if image.isNull():
                QMessageBox.warning(self, 'Image error', 'Could not read the image.')
            else:
                self.insert_image(image)

    def canInsertFromMimeData(self, source):
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        if source.hasUrls() and len(source.urls()) == 1 and source.urls()[0].isLocalFile():
            image = QImage(source.urls()[0].toLocalFile())
            if not image.isNull():
                self.insert_image(image)
                return
        if source.hasImage():
            self.insert_image(QImage(source.imageData()))
            return
        super().insertFromMimeData(source)

    def mouseDoubleClickEvent(self, event):
        cursor = self.image_cursor_at(event.position())
        if cursor:
            self.setTextCursor(cursor)
            return
        super().mouseDoubleClickEvent(event)

    def image_cursor_at(self, point):
        pos = self.document().documentLayout().hitTest(
            QPointF(point) + self.scroll_offset(), Qt.HitTestAccuracy.ExactHit)
        if pos < 0 or self.document().characterAt(pos) != '\ufffc':
            return None
        cursor = QTextCursor(self.document())
        cursor.setPosition(pos)
        cursor.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
        return cursor

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton and self._canvas_image_cursor
                and self.resize_handle(self._canvas_image_rect).contains(event.position())):
            self._resize_state = (QPointF(event.position()), self._image_format(self._canvas_image_cursor),
                                  QRectF(self._canvas_image_rect))
            event.accept()
            return
        cursor = self.image_cursor_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and cursor:
            self.setTextCursor(cursor)
            self._canvas_image_cursor = QTextCursor(cursor)
            self._image_drag_cursor = QTextCursor(cursor)
            self._image_drag_start = event.position().toPoint()
            self.viewport().update()
            event.accept()
            return
        self._canvas_image_cursor = None
        self._canvas_image_rect = QRectF()
        self._image_drag_cursor = None
        self.viewport().update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._resize_state and event.buttons() & Qt.MouseButton.LeftButton:
            start, image, rect = self._resize_state
            delta = event.position() - start
            # Resize from the lower-right handle while preserving aspect ratio.
            factor = max(.08, (rect.width() + delta.x()) / max(1., rect.width()))
            image.setWidth(max(24, min(680, round(rect.width() * factor))))
            image.setHeight(max(24, round(rect.height() * factor)))
            self._apply_image_format(self._canvas_image_cursor, image)
            self.viewport().update()
            event.accept()
            return
        if self._canvas_image_cursor and self.resize_handle(self._canvas_image_rect).contains(event.position()):
            self.viewport().setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif self._image_drag_cursor:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.viewport().unsetCursor()
        if (self._image_drag_cursor and event.buttons() & Qt.MouseButton.LeftButton
                and (event.position().toPoint() - self._image_drag_start).manhattanLength()
                >= QApplication.startDragDistance()):
            self.start_image_drag()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._resize_state:
            self._resize_state = None
            self._image_drag_cursor = None
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    @staticmethod
    def resize_handle(rect):
        return QRectF(rect.right() - 7, rect.bottom() - 7, 14, 14)

    @staticmethod
    def _image_format(cursor):
        probe = QTextCursor(cursor)
        probe.setPosition(cursor.selectionEnd())
        return probe.charFormat().toImageFormat()

    def _apply_image_format(self, cursor, image_format):
        selected = QTextCursor(cursor)
        selected.setCharFormat(image_format)
        self._canvas_image_cursor = QTextCursor(selected)
        self.setTextCursor(selected)

    def image_rect_for_cursor(self, cursor):
        """Return the displayed rectangle for a selected inline image."""
        if not cursor or cursor.selectedText() != '\ufffc':
            return QRectF()
        image = self._image_format(cursor)
        # QTextEdit knows the exact line and image baseline; its cursor rect is
        # the reliable bridge from document coordinates to the visible canvas.
        probe = QTextCursor(cursor)
        probe.setPosition(cursor.selectionStart())
        caret = self.cursorRect(probe)
        return QRectF(caret.left(), caret.top(), max(1., image.width()), max(1., image.height()))

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._canvas_image_cursor:
            return
        rect = self.image_rect_for_cursor(self._canvas_image_cursor)
        if rect.isEmpty():
            return
        self._canvas_image_rect = rect
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor('#0b7c75'), 1, Qt.PenStyle.DashLine))
        painter.drawRect(rect)
        handle = self.resize_handle(rect)
        painter.fillRect(handle, QColor('#0b7c75'))
        painter.setPen(QPen(Qt.GlobalColor.white, 1))
        painter.drawLine(handle.topLeft() + QPointF(3, 8), handle.bottomRight() - QPointF(3, 8))
        painter.drawLine(handle.topLeft() + QPointF(8, 3), handle.bottomRight() - QPointF(8, 3))
        painter.end()

    def start_image_drag(self):
        cursor = self._image_drag_cursor
        image_format = cursor.charFormat().toImageFormat()
        resource = self.document().resource(QTextDocument.ResourceType.ImageResource, QUrl(image_format.name()))
        if not isinstance(resource, QImage) or resource.isNull():
            self._image_drag_cursor = None
            return
        payload = {
            'alt': image_format.stringProperty(QTextFormat.Property.ImageAltText),
            'width': image_format.width(),
            'height': image_format.height(),
        }
        mime = QMimeData()
        mime.setImageData(resource)
        mime.setData(self.IMAGE_MIME, QByteArray(json.dumps(payload).encode()))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(QPixmap.fromImage(resource).scaled(120, 80, Qt.AspectRatioMode.KeepAspectRatio,
                                                        Qt.TransformationMode.SmoothTransformation))
        self._received_internal_image_drop = False
        result = drag.exec(Qt.DropAction.MoveAction)
        if result == Qt.DropAction.MoveAction and self._received_internal_image_drop:
            cursor.removeSelectedText()
        self._image_drag_cursor = None

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(self.IMAGE_MIME) or event.mimeData().hasImage():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(self.IMAGE_MIME) or event.mimeData().hasImage():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasFormat(self.IMAGE_MIME):
            image = QImage(event.mimeData().imageData())
            if not image.isNull():
                payload = json.loads(bytes(event.mimeData().data(self.IMAGE_MIME)).decode())
                image_format = QTextImageFormat()
                image_format.setName(image_url(image))
                image_format.setWidth(payload['width'])
                image_format.setHeight(payload['height'])
                image_format.setProperty(QTextFormat.Property.ImageAltText, payload['alt'])
                cursor = self.cursorForPosition(event.position().toPoint())
                cursor.insertImage(image_format)
                cursor.movePosition(QTextCursor.MoveOperation.PreviousCharacter)
                cursor.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(cursor)
                self._canvas_image_cursor = QTextCursor(cursor)
                self._received_internal_image_drop = event.source() is self
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
                self.viewport().update()
                return
        super().dropEvent(event)

    def scroll_offset(self):
        return QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def select_element(self):
        cursor = self.textCursor()
        table = cursor.currentTable()
        if table:
            root = self.document().rootFrame()
            while table.parentFrame() is not None and table.parentFrame() != root:
                parent = table.parentFrame()
                if isinstance(parent, QTextTable):
                    table = parent
                else:
                    break
            cursor.setPosition(table.firstPosition() - 1)
            cursor.setPosition(table.lastPosition() + 1, QTextCursor.MoveMode.KeepAnchor)
        else:
            cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
        self.setTextCursor(cursor)
        self.setFocus()

    def edit_equation(self):
        from .equations import EquationDialog, render_equation
        cursor = self.textCursor()
        source = ''
        if cursor.selectedText() == '\ufffc':
            end = QTextCursor(cursor)
            end.setPosition(cursor.selectionEnd())
            alt = end.charFormat().stringProperty(QTextFormat.Property.ImageAltText)
            if alt.startswith('Equation: '):
                source = alt.removeprefix('Equation: ')
        dialog = EquationDialog(self, source)
        if dialog.exec():
            source = dialog.latex
            if not source:
                cursor.removeSelectedText()
                return
            image = dialog.rendered_image if not dialog.rendered_image.isNull() else render_equation(source)
            self.insert_equation(source, image, cursor)

    def insert_equation(self, source, image=None, cursor=None):
        """Insert a MathLive rendering inline at the current text position."""
        if image is None or image.isNull():
            from .equations import render_equation
            image = render_equation(source)
        scale = min(1 / 3, 680 / image.width(), 210 / image.height())
        fmt = QTextImageFormat()
        fmt.setName(image_url(image))
        fmt.setProperty(QTextFormat.Property.ImageAltText, 'Equation: ' + source)
        fmt.setWidth(max(1, round(image.width() * scale)))
        fmt.setHeight(max(1, round(image.height() * scale)))
        (cursor if cursor is not None else self.textCursor()).insertImage(fmt)

    def edit_clock(self):
        from PySide6.QtCore import QTime
        cursor = self.textCursor()
        end = QTextCursor(cursor)
        end.setPosition(cursor.selectionEnd())
        alt = end.charFormat().stringProperty(QTextFormat.Property.ImageAltText)
        source = alt.removeprefix('Clock: ') if alt.startswith('Clock: ') else ''
        value, ok = QInputDialog.getText(self, 'Clock', 'Time (HH:MM), or leave blank', text=source)
        if not ok:
            return
        value = value.strip()
        if value:
            time = QTime.fromString(value, 'H:mm')
            if not time.isValid() or not 1 <= time.hour() <= 12:
                QMessageBox.warning(self, 'Invalid time', 'Enter a time from 1:00 to 12:59.')
                return
        fmt = QTextImageFormat()
        fmt.setName(image_url(QImage.fromData(clock_png(value))))
        fmt.setProperty(QTextFormat.Property.ImageAltText, 'Clock: ' + value)
        fmt.setWidth(150)
        fmt.setHeight(150)
        cursor.insertImage(fmt)

    def insert_table(self):
        rows, ok = QInputDialog.getInt(self, 'Insert table', 'Rows', 2, 1, 100)
        if ok:
            columns, ok = QInputDialog.getInt(self, 'Insert table', 'Columns', 2, 1, 12)
            if ok:
                self.textCursor().insertTable(rows, columns)

    def font_size(self):
        value, ok = QInputDialog.getInt(self, 'Font size', 'Size (points)',
                                        round(self.fontPointSize()) or 12, 4, 144)
        if ok:
            self.setFontPointSize(value)

    def resize_image(self):
        cursor = self.textCursor()
        if cursor.selectedText() != '\ufffc':
            QMessageBox.information(self, 'Image size', 'Double-click an image to select it first.')
            return
        cursor.setPosition(cursor.selectionEnd())
        image = cursor.charFormat().toImageFormat()
        width, ok = QInputDialog.getInt(self, 'Image size', 'Printed width (pixels)', max(1, int(image.width())), 1, 680)
        if ok:
            image.setHeight(image.height() * width / max(1, image.width()))
            image.setWidth(width)
            self.textCursor().setCharFormat(image)
