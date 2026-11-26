"""MathLive-backed equation editing and offline rendering."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QRect, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout
from PySide6.QtWebEngineWidgets import QWebEngineView


def _latex_atom(source, start):
    """Return one TeX atom, accepting both braced and compact notation."""
    start = next((i for i in range(start, len(source)) if not source[i].isspace()), len(source))
    if start >= len(source):
        return '', start
    if source[start] == '{':
        depth = 1
        for end in range(start + 1, len(source)):
            if source[end] == '{': depth += 1
            elif source[end] == '}':
                depth -= 1
                if not depth: return source[start + 1:end], end + 1
        return source[start + 1:], len(source)
    if source[start] == '\\':
        end = start + 1
        while end < len(source) and source[end].isalpha(): end += 1
        return source[start:end], end
    return source[start], start + 1


def normalise_mathlive_latex(source):
    """Make MathLive's compact fractions acceptable to Matplotlib's parser.

    MathLive quite validly emits `\\frac53`; Matplotlib only accepts
    `\\frac{5}{3}`. The stored source remains untouched—the normalized copy
    is exclusively for the offline fallback renderer.
    """
    result, index = [], 0
    commands = ('\\dfrac', '\\tfrac', '\\frac')
    while index < len(source):
        command = next((item for item in commands if source.startswith(item, index)), None)
        if not command:
            result.append(source[index]); index += 1; continue
        numerator, after_numerator = _latex_atom(source, index + len(command))
        denominator, after_denominator = _latex_atom(source, after_numerator)
        if numerator and denominator:
            # Matplotlib supports \frac but not all MathLive display variants.
            result.append(f'\\frac{{{numerator}}}{{{denominator}}}')
            index = after_denominator
        else:
            result.append(command); index += len(command)
    return ''.join(result)


def _plain_equation_image(source):
    """Last-resort visible rendering—never discard a teacher's equation."""
    font = QFont('DejaVu Sans', 15)
    metrics = QFontMetrics(font)
    text = source.strip() or 'Equation'
    width = min(1600, max(80, metrics.horizontalAdvance(text) + 20))
    image = QImage(width, max(36, metrics.height() + 16), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setFont(font); painter.setPen(QColor('#17222c'))
    painter.drawText(10, 8 + metrics.ascent(), text)
    painter.end()
    return image


@lru_cache(maxsize=64)
def render_equation(source):
    from matplotlib.font_manager import FontProperties
    from matplotlib.mathtext import MathTextParser
    import numpy as np

    if not source.strip() or "$" in source or len(source) > 512:
        raise ValueError("Enter a formula without dollar signs, up to 512 characters.")
    try:
        safe_source = normalise_mathlive_latex(source)
        raster = MathTextParser("agg").parse(f"${safe_source}$", dpi=288, prop=FontProperties(size=14))
        alpha = np.asarray(raster.image)
        height, width = alpha.shape
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        rgba[:, :, 3] = alpha
        return QImage(rgba.data, width, height, width * 4, QImage.Format.Format_RGBA8888).copy()
    except Exception:
        # MathLive supports substantially more LaTeX than Matplotlib. If a
        # screenshot cannot be captured, preserve the source visibly instead
        # of crashing after the user presses Save.
        return _plain_equation_image(source)


class EquationDialog(QDialog):
    """Host the MathLive visual equation editor from bundled local assets."""

    def __init__(self, parent, source):
        super().__init__(parent)
        self.latex = source
        self.rendered_image = QImage()
        self.setWindowTitle("Maths equation")
        self.resize(720, 370)

        layout = QVBoxLayout(self)
        hint = QLabel("Use the visual editor or type LaTeX. MathLive opens its maths keyboard when the formula receives focus.")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.editor = QWebEngineView()
        html = Path(__file__).resolve().parent / "assets" / "mathlive" / "editor.html"
        self.editor.setUrl(QUrl.fromLocalFile(str(html)))
        self.editor.loadFinished.connect(self._set_initial_value)
        layout.addWidget(self.editor, 1)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _set_initial_value(self, loaded):
        if loaded:
            escaped = self.latex.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "")
            self.editor.page().runJavaScript(f"window.paperifySetValue('{escaped}')")

    def save(self):
        self.editor.page().runJavaScript("window.paperifyGetValue()", self._save_value)

    def _save_value(self, value):
        if isinstance(value, str) and value.strip():
            self.latex = value.strip()
            self.editor.page().runJavaScript(
                "(() => { const r = document.querySelector('math-field').getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height}; })()",
                self._capture_formula,
            )
        else:
            self.editor.page().runJavaScript("window.paperifyShowError('Enter an equation before saving.')")

    def _capture_formula(self, rect):
        """Keep MathLive's rendering for faithful printing of advanced LaTeX."""
        self.buttons.setEnabled(False)
        self._grab_formula(rect, attempts=3)

    def _grab_formula(self, rect, attempts):
        if isinstance(rect, dict):
            image = self.editor.grab().toImage()
            ratio = image.devicePixelRatio()
            crop = QRect(
                round(rect.get('x', 0) * ratio), round(rect.get('y', 0) * ratio),
                round(rect.get('w', 0) * ratio), round(rect.get('h', 0) * ratio),
            ).intersected(image.rect())
            if not crop.isEmpty():
                self.rendered_image = image.copy(crop)
                super().accept()
                return
        if attempts > 1:
            # Let Chromium finish MathLive's paint before taking the snapshot.
            QTimer.singleShot(80, lambda: self._grab_formula(rect, attempts - 1))
        else:
            super().accept()


def image_to_base64(image):
    if image.isNull():
        return ''
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    import base64
    return base64.b64encode(bytes(buffer.data())).decode('ascii')
