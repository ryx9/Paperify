"""MathLive-backed equation editing (desktop) and pure-Qt fallback (Android)."""
import base64
from functools import lru_cache
import importlib
from pathlib import Path
import re

from PySide6.QtCore import QBuffer, QIODevice, QRect, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QGridLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from .mobile import enable_touch_scroll, fit_mobile_dialog


def _load_web_engine_view():
    """Dynamically import QWebEngineView so desktop uses MathLive without breaking Android packaging."""
    try:
        module = importlib.import_module('PySide6.' + 'QtWebEngineWidgets')
        return getattr(module, 'QWebEngineView', None)
    except Exception:
        return None


QWebEngineView = _load_web_engine_view()

_SUPERSCRIPTS = str.maketrans('0123456789+-=()nijkxyz', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱʲᵏˣʸᶻ')
_SUBSCRIPTS = str.maketrans('0123456789+-=()aehijklmnoprstuvx', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ')
_LATEX_SYMBOLS = (
    ('\\times', '×'), ('\\cdot', '·'), ('\\div', '÷'), ('\\pm', '±'), ('\\mp', '∓'),
    ('\\leq', '≤'), ('\\le', '≤'), ('\\geq', '≥'), ('\\ge', '≥'), ('\\neq', '≠'),
    ('\\ne', '≠'), ('\\approx', '≈'), ('\\equiv', '≡'), ('\\infty', '∞'),
    ('\\alpha', 'α'), ('\\beta', 'β'), ('\\gamma', 'γ'), ('\\delta', 'δ'),
    ('\\theta', 'θ'), ('\\lambda', 'λ'), ('\\mu', 'μ'), ('\\pi', 'π'),
    ('\\sigma', 'σ'), ('\\phi', 'φ'), ('\\omega', 'ω'),
    ('\\Delta', 'Δ'), ('\\Sigma', 'Σ'), ('\\Omega', 'Ω'), ('\\Pi', 'Π'),
    ('\\sum', '∑'), ('\\prod', '∏'), ('\\int', '∫'),
    ('\\angle', '∠'), ('\\triangle', '△'), ('\\perp', '⊥'), ('\\parallel', '∥'),
    ('\\therefore', '∴'), ('\\because', '∵'),
    ('\\notin', '∉'), ('\\in', '∈'), ('\\subset', '⊂'), ('\\subseteq', '⊆'),
    ('\\cup', '∪'), ('\\cap', '∩'), ('\\emptyset', '∅'), ('\\forall', '∀'), ('\\exists', '∃'),
    ('\\degree', '°'), ('^\\circ', '°'),
    ('\\rightarrow', '→'), ('\\leftarrow', '←'), ('\\leftrightarrow', '↔'),
    ('\\Rightarrow', '⇒'), ('\\Leftarrow', '⇐'), ('\\Leftrightarrow', '⇔'),
    ('\\left', ''), ('\\right', ''), ('\\,', ' '), ('\\;', ' '), ('\\:', ' '), ('\\!', ''),
)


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


def pretty_latex_text(source):
    """Convert common LaTeX expressions into clean Unicode math for pure-Qt rendering."""
    text = normalise_mathlive_latex(source or '').strip()
    if not text:
        return 'Equation'
    # Unwrap common text/style wrappers such as \text{cm}, \mathrm{m}, \mathbf{v}
    for cmd in ('\\operatorname', '\\mathbf', '\\mathrm', '\\mathit', '\\text'):
        while cmd in text:
            idx = text.find(cmd)
            arg, after = _latex_atom(text, idx + len(cmd))
            if not arg:
                break
            text = text[:idx] + arg + text[after:]
    # Convert \frac{a}{b} -> (a)/(b) or a/b
    while '\\frac' in text:
        idx = text.find('\\frac')
        num, after_num = _latex_atom(text, idx + 5)
        den, after_den = _latex_atom(text, after_num)
        if not num or not den:
            break
        n_disp = f'({num})' if any(c in num for c in ' +-') else num
        d_disp = f'({den})' if any(c in den for c in ' +-') else den
        text = text[:idx] + f'{n_disp}/{d_disp}' + text[after_den:]
    # Convert \sqrt{x} -> √(x) or √x
    while '\\sqrt' in text:
        idx = text.find('\\sqrt')
        arg, after = _latex_atom(text, idx + 5)
        if not arg:
            break
        disp = f'({arg})' if len(arg) > 1 else arg
        text = text[:idx] + f'√{disp}' + text[after:]
    for token, repl in _LATEX_SYMBOLS:
        text = text.replace(token, repl)
    # Superscripts and subscripts
    text = re.sub(r'\^\{([^{}]+)\}', lambda m: m.group(1).translate(_SUPERSCRIPTS), text)
    text = re.sub(r'\^([0-9a-zA-Z+-])', lambda m: m.group(1).translate(_SUPERSCRIPTS), text)
    text = re.sub(r'_\{([^{}]+)\}', lambda m: m.group(1).translate(_SUBSCRIPTS), text)
    text = re.sub(r'_([0-9a-zA-Z+-])', lambda m: m.group(1).translate(_SUBSCRIPTS), text)
    return text.replace('{', '').replace('}', '').strip() or 'Equation'


def _plain_equation_image(source):
    """Pure-Qt 3x-DPI readable math renderer (used on Android and as desktop fallback)."""
    font = QFont('DejaVu Sans', 36)
    font.setItalic(False)
    metrics = QFontMetrics(font)
    text = pretty_latex_text(source)
    width = min(2400, max(90, metrics.horizontalAdvance(text) + 32))
    height = max(64, metrics.height() + 20)
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setFont(font); painter.setPen(QColor('#17222c'))
    painter.drawText(16, 10 + metrics.ascent(), text)
    painter.end()
    return image


@lru_cache(maxsize=64)
def render_equation(source):
    if not source.strip() or "$" in source or len(source) > 512:
        raise ValueError("Enter a formula without dollar signs, up to 512 characters.")
    try:
        from matplotlib.font_manager import FontProperties
        from matplotlib.mathtext import MathTextParser
        import numpy as np

        safe_source = normalise_mathlive_latex(source)
        raster = MathTextParser("agg").parse(f"${safe_source}$", dpi=288, prop=FontProperties(size=14))
        alpha = np.asarray(raster.image)
        height, width = alpha.shape
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        rgba[:, :, 3] = alpha
        return QImage(rgba.data, width, height, width * 4, QImage.Format.Format_RGBA8888).copy()
    except Exception:
        # On Android (no matplotlib) or for LaTeX beyond Matplotlib's parser,
        # render cleanly via Qt's Unicode math formatter.
        return _plain_equation_image(source)


class EquationDialog(QDialog):
    """Host MathLive on desktop or a touch-friendly visual formula pad on Android."""

    def __init__(self, parent, source):
        super().__init__(parent)
        self.latex = source
        self.rendered_image = QImage()
        self.setWindowTitle("Maths equation")

        layout = QVBoxLayout(self)
        html = Path(__file__).resolve().parent / "assets" / "mathlive" / "editor.html"
        self._use_webengine = QWebEngineView is not None and html.is_file()

        if self._use_webengine:
            self.resize(720, 370)
            hint = QLabel("Use the visual editor or type LaTeX. MathLive opens its maths keyboard when the formula receives focus.")
            hint.setWordWrap(True)
            layout.addWidget(hint)

            self.editor = QWebEngineView()
            self.editor.setUrl(QUrl.fromLocalFile(str(html)))
            self.editor.loadFinished.connect(self._set_initial_value)
            layout.addWidget(self.editor, 1)
        else:
            from .document import is_android
            mobile = is_android()
            if mobile:
                fit_mobile_dialog(self, parent, max_width=460, height_ratio=0.76)
                layout.setContentsMargins(10, 10, 10, 10)
                layout.setSpacing(8)
            else:
                self.resize(520, 360)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            body = QWidget()
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.setSpacing(8)

            hint = QLabel("Type a formula or tap the math buttons below (supports fractions, roots, powers, and symbols):")
            hint.setWordWrap(True)
            body_layout.addWidget(hint)

            self.formula_input = QLineEdit(self.latex)
            self.formula_input.setPlaceholderText(r'e.g. \frac{x^2 + 1}{\sqrt{9}} = 3')
            self.formula_input.textChanged.connect(self._update_fallback_preview)
            body_layout.addWidget(self.formula_input)

            keypad = QGridLayout()
            keypad.setSpacing(6)
            buttons = [
                ('a/b', r'\frac{a}{b}'), ('x²', r'^{2}'), ('xₙ', r'_{1}'), ('√x', r'\sqrt{}'),
                ('±', r'\pm '), ('×', r'\times '), ('÷', r'\div '), ('π', r'\pi '),
                ('≤', r'\leq '), ('≥', r'\geq '), ('≠', r'\neq '), ('°', r'^\circ'),
            ]
            for idx, (label, snippet) in enumerate(buttons):
                btn = QPushButton(label)
                btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                if mobile:
                    btn.setMinimumHeight(44)
                    btn.setStyleSheet(
                        'background:#ffffff; border:1px solid #cbd5e1; border-radius:10px;'
                        ' color:#0f2947; font-size:15px; font-weight:600; padding:4px;'
                    )
                btn.clicked.connect(lambda _=False, s=snippet: self.formula_input.insert(s))
                keypad.addWidget(btn, idx // 4, idx % 4)
            body_layout.addLayout(keypad)

            self.preview_label = QLabel()
            self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.preview_label.setMinimumHeight(64)
            self.preview_label.setWordWrap(True)
            self.preview_label.setStyleSheet('background:#ffffff; border:1px solid #e2e8f0; border-radius:12px; padding:10px;')
            body_layout.addWidget(self.preview_label)
            body_layout.addStretch()
            scroll.setWidget(body)
            if mobile:
                enable_touch_scroll(scroll)
            layout.addWidget(scroll, 1)
            self._update_fallback_preview()

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _update_fallback_preview(self):
        text = self.formula_input.text().strip()
        if not text:
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText('Preview appears here')
            return
        try:
            img = render_equation(text)
            pm = QPixmap.fromImage(img)
            avail_w = self.preview_label.width() - 16 if self.preview_label.width() > 60 else 280
            max_w = max(200, min(460, avail_w))
            if pm.width() > max_w or pm.height() > 48:
                pm = pm.scaled(max_w, 48, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.preview_label.setPixmap(pm)
        except ValueError as exc:
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText(str(exc))

    def _set_initial_value(self, loaded):
        if loaded and self._use_webengine:
            escaped = self.latex.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "")
            self.editor.page().runJavaScript(f"window.paperifySetValue('{escaped}')")

    def save(self):
        if not self._use_webengine:
            value = self.formula_input.text().strip()
            if not value or '$' in value or len(value) > 512:
                self.preview_label.setText('Enter a valid formula without $ (up to 512 chars).')
                return
            self.latex = value
            self.rendered_image = render_equation(value)
            super().accept()
            return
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
    return base64.b64encode(bytes(buffer.data())).decode('ascii')
