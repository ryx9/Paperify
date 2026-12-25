"""Purpose-built interactive authoring widgets for Paperify's Question Editor.

Each structured editor stays bidirectionally synced with its underlying
canonical control (QTextEdit / QLineEdit / QComboBox) so rich-text lines,
inline equations, Bulk-text editing, Android mode, and existing automation
continue to work seamlessly.
"""

from __future__ import annotations

import random

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .document import direction, extract_rich_lines, make_document, set_rich_lines
from .paper_editor import PaperEditor


def _clear_layout(layout) -> None:
    """Immediately detach, hide, and schedule deletion of all widgets in a layout."""
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


class _RowEnterFilter(QObject):
    """Intercept Return/Enter inside single-line row PaperEditors to jump/add rows."""

    def __init__(self, on_enter, parent=None):
        super().__init__(parent)
        self._on_enter = on_enter

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self._on_enter(obj)
                return True
        return super().eventFilter(obj, event)


class PillSelector(QWidget):
    """Segmented toggle pills bidirectionally synced with an underlying QComboBox."""

    def __init__(self, combo, labels=None, mobile=False, max_per_row=0, parent=None):
        super().__init__(parent)
        self.combo = combo
        self._buttons = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._syncing = False

        count = combo.count()
        texts = [labels[idx] if labels and idx < len(labels) else combo.itemText(idx) for idx in range(count)]
        wide_mobile = bool(mobile and ((count >= 3 and sum(len(t) for t in texts) > 22) or count >= 4))
        use_grid = bool(max_per_row and count > max_per_row) or wide_mobile
        if max_per_row and not wide_mobile:
            cols = max_per_row
        elif wide_mobile:
            cols = max_per_row if (max_per_row and max_per_row <= 3 and sum(len(t) for t in texts[:max_per_row]) <= 22) else 2
        else:
            cols = 3
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding if use_grid else QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        if use_grid:
            layout = QGridLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
        else:
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(5)

        for idx, text in enumerate(texts):
            btn = QPushButton(text)
            btn.setObjectName('pillOption')
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setSizePolicy(
                QSizePolicy.Policy.Expanding if (mobile and use_grid) else QSizePolicy.Policy.Preferred,
                QSizePolicy.Policy.Fixed,
            )
            self._group.addButton(btn, idx)
            self._buttons.append(btn)
            if use_grid:
                layout.addWidget(btn, idx // cols, idx % cols)
            else:
                layout.addWidget(btn)
        if not use_grid:
            layout.addStretch()

        self._group.idClicked.connect(self._pill_clicked)
        self.combo.currentIndexChanged.connect(self._combo_changed)
        self._combo_changed(self.combo.currentIndex())

    def _pill_clicked(self, idx):
        if self._syncing:
            return
        self._syncing = True
        try:
            if 0 <= idx < self.combo.count():
                self.combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def _combo_changed(self, idx):
        if self._syncing:
            return
        self._syncing = True
        try:
            if 0 <= idx < len(self._buttons):
                self._buttons[idx].setChecked(True)
        finally:
            self._syncing = False


class WordBankChipsBar(QWidget):
    """Live pill preview of parsed Word Bank entries."""

    def __init__(self, source_editor, urdu_font: QFont | None = None, mobile: bool = False, parent=None):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._mobile = bool(mobile)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._layout = QGridLayout(self)
        self._layout.setContentsMargins(0, 2, 0, 2)
        self._layout.setSpacing(5)
        self.source.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        _clear_layout(self._layout)
        plain, rich = extract_rich_lines(self.source, drop_empty=True)
        words = []
        for p_line, r_line in zip(plain, rich):
            if ',' in p_line and '<img' not in r_line.lower():
                words.extend(w.strip() for w in p_line.split(',') if w.strip())
            elif p_line.strip():
                words.append(p_line.strip())
        if not words:
            self.hide()
            return
        self.show()
        count_lbl = QLabel(f'{len(words)} words:')
        count_lbl.setObjectName('subtle')
        cols = 3 if self._mobile else 5
        self._layout.addWidget(count_lbl, 0, 0)
        max_show = 8
        slot = 1
        for word in words[:max_show]:
            chip = QLabel(word)
            chip.setObjectName('wordChip')
            if self.urdu_font is not None:
                chip.setFont(self.urdu_font)
            self._layout.addWidget(chip, slot // cols, slot % cols)
            slot += 1
        if len(words) > max_show:
            more = QLabel(f'+{len(words) - max_show} more')
            more.setObjectName('subtle')
            self._layout.addWidget(more, slot // cols, slot % cols)


class McqOptionListEditor(QWidget):
    """Interactive (A)(B)(C)(D) MCQ option builder synced with a PaperEditor."""

    changed = Signal()
    answerKeyPicked = Signal(str)

    def __init__(
        self,
        source_editor: PaperEditor,
        urdu_font: QFont,
        register_editor_cb=None,
        mobile=False,
        parent=None,
    ):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._register_editor = register_editor_cb
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []
        self._selected_key = ''
        self._enter_filter = _RowEnterFilter(self._handle_row_enter, self)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        self.tip_label = QLabel('Click a letter badge to set the answer key. Supports Urdu & equations.')
        self.tip_label.setObjectName('subtle')
        self.tip_label.setWordWrap(True)
        hdr.addWidget(self.tip_label, 1)
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.setToolTip('Switch between individual option rows and one-per-line bulk editing')
        self.bulk_btn.toggled.connect(self._toggle_bulk)
        hdr.addWidget(self.bulk_btn)
        outer.addLayout(hdr)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        self.add_row_bar = QHBoxLayout()
        self.add_row_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add option')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _checked=False: self.add_option(focus=True))
        self.add_row_bar.addWidget(self.add_btn)
        self.add_row_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(self.add_row_bar)
        outer.addWidget(self.add_bar_widget)

        self.source.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', '', '', ''], ['', '', '', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    def set_answer_key_hint(self, key_text: str):
        """Highlight the letter badge matching the question's current answer key."""
        clean = (key_text or '').strip().upper()
        letter = ''
        if clean and len(clean) >= 1 and 'A' <= clean[0] <= 'Z':
            if len(clean) == 1 or clean[1] in (' ', '(', ')', '.', ':', '-', ','):
                letter = clean[0]
        self._selected_key = letter
        for idx, row in enumerate(self._rows):
            lbl = chr(65 + idx) if idx < 26 else str(idx + 1)
            row['badge'].blockSignals(True)
            row['badge'].setChecked(bool(letter and lbl == letter))
            row['badge'].blockSignals(False)

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _make_row_widget(self, idx: int, plain: str, rich: str):
        letter = chr(65 + idx) if idx < 26 else str(idx + 1)
        row_w = QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hl = QHBoxLayout(row_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)

        badge = QPushButton(letter)
        badge.setObjectName('mcqKeyBadge')
        badge.setCheckable(True)
        badge.setChecked(bool(self._selected_key and letter == self._selected_key))
        badge.setFixedSize(30, 30)
        badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        badge.setToolTip(f'Mark Option {letter} as the correct answer')
        badge.clicked.connect(lambda checked, l=letter: self._pick_key(l, checked))
        hl.addWidget(badge)

        ed = PaperEditor()
        ed.setObjectName('inlineRowEditor')
        ed.setFont(self.urdu_font)
        ed.setPlaceholderText(f'Option {letter}…')
        ed.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        ed.setFixedHeight(40 if self._mobile else 36)
        ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ed.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ed.installEventFilter(self._enter_filter)
        if self._register_editor is not None:
            self._register_editor(ed)
        if rich and ('<img' in rich.lower() or '<b' in rich.lower() or '<i' in rich.lower() or '<u' in rich.lower() or 'font-weight' in rich.lower()):
            ed.setHtml(rich)
        elif plain:
            ed.setPlainText(plain)
        ed.textChanged.connect(self._on_row_edited)
        hl.addWidget(ed, 1)

        up_btn = QPushButton('↑')
        up_btn.setObjectName('miniIconBtn')
        up_btn.setFixedSize(26, 28)
        up_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        up_btn.setToolTip('Move option up')
        up_btn.clicked.connect(lambda _c=False, w=row_w: self._move_row_widget(w, -1))
        hl.addWidget(up_btn)

        dn_btn = QPushButton('↓')
        dn_btn.setObjectName('miniIconBtn')
        dn_btn.setFixedSize(26, 28)
        dn_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        dn_btn.setToolTip('Move option down')
        dn_btn.clicked.connect(lambda _c=False, w=row_w: self._move_row_widget(w, 1))
        hl.addWidget(dn_btn)

        rm_btn = QPushButton('×')
        rm_btn.setObjectName('miniIconBtn')
        rm_btn.setFixedSize(26, 28)
        rm_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rm_btn.setToolTip('Remove option')
        rm_btn.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
        hl.addWidget(rm_btn)

        return {'widget': row_w, 'badge': badge, 'editor': ed, 'up': up_btn, 'dn': dn_btn, 'rm': rm_btn}

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            letter = chr(65 + idx) if idx < 26 else str(idx + 1)
            row['badge'].setText(letter)
            row['badge'].setToolTip(f'Mark Option {letter} as the correct answer')
            row['badge'].blockSignals(True)
            row['badge'].setChecked(bool(self._selected_key and letter == self._selected_key))
            row['badge'].blockSignals(False)
            row['editor'].setPlaceholderText(f'Option {letter}…')
            row['up'].setEnabled(idx > 0)
            row['dn'].setEnabled(idx < n - 1)
            row['rm'].setEnabled(n > 2)

    def _rebuild_rows(self, plain_lines: list[str], rich_lines: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            items = list(zip(plain_lines, rich_lines))
            while len(items) < 4:
                items.append(('', ''))
            for idx, (p, r) in enumerate(items):
                row = self._make_row_widget(idx, p, r)
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def _pick_key(self, letter: str, checked: bool):
        self._selected_key = letter if checked else ''
        for idx, row in enumerate(self._rows):
            lbl = chr(65 + idx) if idx < 26 else str(idx + 1)
            row['badge'].blockSignals(True)
            row['badge'].setChecked(bool(self._selected_key and lbl == self._selected_key))
            row['badge'].blockSignals(False)
        self.answerKeyPicked.emit(self._selected_key)
        self.changed.emit()

    def _handle_row_enter(self, editor):
        for idx, row in enumerate(self._rows):
            if row['editor'] is editor:
                if idx + 1 < len(self._rows):
                    self._rows[idx + 1]['editor'].setFocus()
                else:
                    self.add_option(focus=True)
                return

    def add_option(self, text: str = '', focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), text, '')
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if text:
            self._push_to_source()
        if focus:
            row['editor'].setFocus()

    def _move_row_widget(self, widget, delta: int):
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        new_idx = idx + delta
        if idx < 0 or not (0 <= new_idx < len(self._rows)):
            return
        self._rows[idx], self._rows[new_idx] = self._rows[new_idx], self._rows[idx]
        for row in self._rows:
            self.rows_layout.removeWidget(row['widget'])
        for row in self._rows:
            self.rows_layout.addWidget(row['widget'])
        self._relabel_rows()
        self._push_to_source()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 2:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def _extract_row_lines(self):
        plain_out, rich_out = [], []
        for row in self._rows:
            p_lines, r_lines = extract_rich_lines(row['editor'], drop_empty=True)
            if p_lines or any('<img' in h.lower() for h in r_lines):
                plain_out.append(' '.join(p_lines))
                rich_out.append(' '.join(r_lines))
        return plain_out, rich_out

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            plain_out, rich_out = self._extract_row_lines()
            set_rich_lines(self.source, plain_out, rich_out)
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        plain, rich = extract_rich_lines(self.source, drop_empty=True)
        self._rebuild_rows(plain, rich)


class TrueFalseListEditor(QWidget):
    """Interactive True / False statement rows with 1-click T/F answer-key buttons."""

    changed = Signal()
    answerKeyGenerated = Signal(str)

    def __init__(
        self,
        source_editor: PaperEditor,
        urdu_font: QFont,
        register_editor_cb=None,
        mobile: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._register_editor = register_editor_cb
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []
        self._enter_filter = _RowEnterFilter(self._handle_row_enter, self)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        tip = QLabel('Optional: click T or F on each row to auto-fill the Answer Key. Urdu uses صحیح / غلط.')
        tip.setObjectName('subtle')
        tip.setWordWrap(True)
        hdr.addWidget(tip, 1)
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.toggled.connect(self._toggle_bulk)
        hdr.addWidget(self.bulk_btn)
        outer.addLayout(hdr)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        add_bar = QHBoxLayout()
        add_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add statement')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _c=False: self.add_statement(focus=True))
        add_bar.addWidget(self.add_btn)
        add_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(add_bar)
        outer.addWidget(self.add_bar_widget)

        self.source.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', ''], ['', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _make_row_widget(self, idx: int, plain: str, rich: str):
        row_w = QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hl = QHBoxLayout(row_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)

        num = QLabel(f'{idx + 1}.')
        num.setObjectName('rowIndexBadge')
        num.setFixedWidth(22)
        hl.addWidget(num)

        ed = PaperEditor()
        ed.setObjectName('inlineRowEditor')
        ed.setFont(self.urdu_font)
        ed.setPlaceholderText(f'Statement {idx + 1}…')
        ed.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        ed.setFixedHeight(40 if self._mobile else 36)
        ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ed.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ed.installEventFilter(self._enter_filter)
        if self._register_editor is not None:
            self._register_editor(ed)
        if rich and ('<img' in rich.lower() or '<b' in rich.lower() or '<i' in rich.lower() or '<u' in rich.lower() or 'font-weight' in rich.lower()):
            ed.setHtml(rich)
        elif plain:
            ed.setPlainText(plain)
        ed.textChanged.connect(self._on_row_edited)
        hl.addWidget(ed, 1)

        btn_t = QPushButton('T')
        btn_t.setObjectName('tfKeyTrue')
        btn_t.setCheckable(True)
        btn_t.setFixedSize(30, 28)
        btn_t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_t.setToolTip('Mark as True in Answer Key')

        btn_f = QPushButton('F')
        btn_f.setObjectName('tfKeyFalse')
        btn_f.setCheckable(True)
        btn_f.setFixedSize(30, 28)
        btn_f.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_f.setToolTip('Mark as False in Answer Key')

        btn_t.clicked.connect(lambda checked, bt=btn_t, bf=btn_f: self._toggle_tf_key(bt, bf, checked))
        btn_f.clicked.connect(lambda checked, bt=btn_t, bf=btn_f: self._toggle_tf_key(bf, bt, checked))
        hl.addWidget(btn_t)
        hl.addWidget(btn_f)

        rm = QPushButton('×')
        rm.setObjectName('miniIconBtn')
        rm.setFixedSize(26, 28)
        rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
        hl.addWidget(rm)

        return {'widget': row_w, 'num': num, 'editor': ed, 'btn_t': btn_t, 'btn_f': btn_f, 'rm': rm}

    def _toggle_tf_key(self, clicked_btn, other_btn, checked):
        if checked:
            other_btn.setChecked(False)
        self._emit_answer_key()

    def _emit_answer_key(self):
        plain_list, _ = self._extract_row_lines()
        is_urdu = any(direction(s) == 'rtl' for s in plain_list)
        t_lbl, f_lbl = ('صحیح', 'غلط') if is_urdu else ('T', 'F')
        entries = []
        nonempty_idx = 0
        for row in self._rows:
            txt = row['editor'].toPlainText().strip()
            has_content = bool(txt or '<img' in row['editor'].toHtml().lower())
            if has_content:
                nonempty_idx += 1
                num = nonempty_idx
            else:
                num = len(entries) + 1
            if row['btn_t'].isChecked():
                entries.append(f'{num}: {t_lbl}')
            elif row['btn_f'].isChecked():
                entries.append(f'{num}: {f_lbl}')
        if entries:
            self.answerKeyGenerated.emit(', '.join(entries))

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            row['num'].setText(f'{idx + 1}.')
            row['editor'].setPlaceholderText(f'Statement {idx + 1}…')
            row['rm'].setEnabled(n > 1)

    def _rebuild_rows(self, plain_lines: list[str], rich_lines: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            items = list(zip(plain_lines, rich_lines))
            while len(items) < 2:
                items.append(('', ''))
            for idx, (p, r) in enumerate(items):
                row = self._make_row_widget(idx, p, r)
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def _handle_row_enter(self, editor):
        for idx, row in enumerate(self._rows):
            if row['editor'] is editor:
                if idx + 1 < len(self._rows):
                    self._rows[idx + 1]['editor'].setFocus()
                else:
                    self.add_statement(focus=True)
                return

    def add_statement(self, text: str = '', focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), text, '')
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if text:
            self._push_to_source()
        if focus:
            row['editor'].setFocus()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 1:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def _extract_row_lines(self):
        plain_out, rich_out = [], []
        for row in self._rows:
            p_lines, r_lines = extract_rich_lines(row['editor'], drop_empty=True)
            if p_lines or any('<img' in h.lower() for h in r_lines):
                plain_out.append(' '.join(p_lines))
                rich_out.append(' '.join(r_lines))
        return plain_out, rich_out

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            plain_out, rich_out = self._extract_row_lines()
            set_rich_lines(self.source, plain_out, rich_out)
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        plain, rich = extract_rich_lines(self.source, drop_empty=True)
        self._rebuild_rows(plain, rich)


class CircleTickListEditor(QWidget):
    """Structured row editor for Circle / tick choices (Label + slash choices)."""

    changed = Signal()

    def __init__(self, source_editor: PaperEditor, urdu_font: QFont, mobile: bool = False, parent=None):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        tip = QLabel('Separate choices with / (e.g. a / b / e / k). Row label is optional.')
        tip.setObjectName('subtle')
        tip.setWordWrap(True)
        hdr.addWidget(tip, 1)
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.toggled.connect(self._toggle_bulk)
        hdr.addWidget(self.bulk_btn)
        outer.addLayout(hdr)

        lbl_w = 84 if mobile else 128
        col_hdr = QHBoxLayout()
        col_hdr.setContentsMargins(24, 0, 32, 0)
        col_hdr.setSpacing(6)
        l_lbl = QLabel('Label (opt.)' if mobile else 'Row label (optional)')
        l_lbl.setObjectName('subtle')
        l_lbl.setFixedWidth(lbl_w)
        c_lbl = QLabel('Choices (a / b / c)')
        c_lbl.setObjectName('subtle')
        col_hdr.addWidget(l_lbl)
        col_hdr.addWidget(c_lbl, 1)
        self.col_hdr_widget = QWidget()
        self.col_hdr_widget.setLayout(col_hdr)
        outer.addWidget(self.col_hdr_widget)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        add_bar = QHBoxLayout()
        add_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add row')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _c=False: self.add_row(focus=True))
        add_bar.addWidget(self.add_btn)
        add_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(add_bar)
        outer.addWidget(self.add_bar_widget)

        self.source.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.col_hdr_widget.setVisible(not checked)
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    @staticmethod
    def _split_line(line: str):
        if ':' in line:
            lbl, rest = line.split(':', 1)
            return lbl.strip(), rest.strip()
        return '', line.strip()

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _make_row_widget(self, idx: int, raw_line: str):
        label_txt, choices_txt = self._split_line(raw_line)
        row_w = QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hl = QHBoxLayout(row_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(5)

        num = QLabel(f'{idx + 1}.')
        num.setObjectName('rowIndexBadge')
        num.setFixedWidth(20)
        hl.addWidget(num)

        row_h = 42 if self._mobile else 34
        lbl_ed = QLineEdit(label_txt)
        lbl_ed.setFont(self.urdu_font)
        lbl_ed.setPlaceholderText('Label')
        lbl_ed.setFixedSize(84 if self._mobile else 128, row_h)
        lbl_ed.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        lbl_ed.textChanged.connect(self._on_row_edited)
        hl.addWidget(lbl_ed)

        ch_ed = QLineEdit(choices_txt)
        ch_ed.setFont(self.urdu_font)
        ch_ed.setPlaceholderText('e.g. a / b / e / k')
        ch_ed.setFixedHeight(row_h)
        ch_ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ch_ed.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        ch_ed.textChanged.connect(self._on_row_edited)
        hl.addWidget(ch_ed, 1)

        rm = QPushButton('×')
        rm.setObjectName('miniIconBtn')
        rm.setFixedSize(26, 28)
        rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
        hl.addWidget(rm)

        return {'widget': row_w, 'num': num, 'label': lbl_ed, 'choices': ch_ed, 'rm': rm}

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            row['num'].setText(f'{idx + 1}.')
            row['rm'].setEnabled(n > 1)

    def _rebuild_rows(self, lines: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            items = list(lines)
            while len(items) < 2:
                items.append('')
            for idx, line in enumerate(items):
                row = self._make_row_widget(idx, line)
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def add_row(self, focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), '')
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if focus:
            row['choices'].setFocus()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 1:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            lines = []
            for row in self._rows:
                lbl = row['label'].text().strip()
                ch = row['choices'].text().strip()
                if lbl and ch:
                    lines.append(f'{lbl}: {ch}')
                elif ch:
                    lines.append(ch)
                elif lbl:
                    lines.append(lbl)
            self.source.setPlainText('\n'.join(lines))
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        lines = [ln.strip() for ln in self.source.toPlainText().splitlines() if ln.strip()]
        self._rebuild_rows(lines)


class MatchPairsEditor(QWidget):
    """Side-by-side Column A ↔ Column B pair builder synced with extra & match PaperEditors."""

    changed = Signal()

    def __init__(
        self,
        source_a: PaperEditor,
        source_b: PaperEditor,
        urdu_font: QFont,
        register_editor_cb=None,
        mobile: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.source_a = source_a
        self.source_b = source_b
        self.urdu_font = urdu_font
        self._register_editor = register_editor_cb
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []
        self._enter_filter = _RowEnterFilter(self._handle_row_enter, self)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        tip = QLabel('Enter Column A and Column B side by side. Shuffle Col B to scramble answers for students.')
        tip.setObjectName('subtle')
        tip.setWordWrap(True)
        self.shuffle_b_btn = QPushButton('Shuffle Col B')
        self.shuffle_b_btn.setObjectName('subtleToggle')
        self.shuffle_b_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shuffle_b_btn.setToolTip('Randomly reorder Column B entries without touching Column A')
        self.shuffle_b_btn.clicked.connect(lambda _c=False: self.shuffle_column_b())
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.toggled.connect(self._toggle_bulk)
        if mobile:
            outer.addWidget(tip)
            hdr = QHBoxLayout()
            hdr.setContentsMargins(0, 0, 0, 0)
            hdr.setSpacing(6)
            hdr.addWidget(self.shuffle_b_btn)
            hdr.addWidget(self.bulk_btn)
            hdr.addStretch()
            outer.addLayout(hdr)
        else:
            hdr = QHBoxLayout()
            hdr.setContentsMargins(0, 0, 0, 0)
            hdr.setSpacing(6)
            hdr.addWidget(tip, 1)
            hdr.addWidget(self.shuffle_b_btn)
            hdr.addWidget(self.bulk_btn)
            outer.addLayout(hdr)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        add_bar = QHBoxLayout()
        add_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add pair')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _c=False: self.add_pair(focus=True))
        add_bar.addWidget(self.add_btn)
        add_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(add_bar)
        outer.addWidget(self.add_bar_widget)

        self.source_a.textChanged.connect(self._on_source_changed)
        self.source_b.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', '', ''], ['', '', ''], ['', '', ''], ['', '', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source_a.setVisible(checked)
        self.source_b.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _make_cell_editor(self, placeholder: str, plain: str, rich: str) -> PaperEditor:
        ed = PaperEditor()
        ed.setObjectName('inlineRowEditor')
        ed.setFont(self.urdu_font)
        ed.setPlaceholderText(placeholder)
        ed.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        ed.setFixedHeight(40 if self._mobile else 36)
        ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ed.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ed.installEventFilter(self._enter_filter)
        if self._register_editor is not None:
            self._register_editor(ed)
        if rich and ('<img' in rich.lower() or '<b' in rich.lower() or '<i' in rich.lower() or '<u' in rich.lower() or 'font-weight' in rich.lower()):
            ed.setHtml(rich)
        elif plain:
            ed.setPlainText(plain)
        ed.textChanged.connect(self._on_row_edited)
        return ed

    def _make_row_widget(self, idx: int, pa: str, ra: str, pb: str, rb: str):
        b_lbl = f'({chr(97 + idx)})' if idx < 26 else f'({idx + 1})'
        row_w = QFrame() if self._mobile else QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if self._mobile:
            row_w.setObjectName('subPanel')
            vl = QVBoxLayout(row_w)
            vl.setContentsMargins(8, 6, 8, 6)
            vl.setSpacing(4)
            r1 = QHBoxLayout(); r1.setSpacing(6)
            num_a = QLabel(f'{idx + 1}.'); num_a.setObjectName('rowIndexBadge'); num_a.setFixedWidth(24)
            ed_a = self._make_cell_editor(f'Col A item {idx + 1}…', pa, ra)
            rm = QPushButton('×'); rm.setObjectName('miniIconBtn'); rm.setFixedSize(26, 28); rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
            r1.addWidget(num_a); r1.addWidget(ed_a, 1); r1.addWidget(rm)
            vl.addLayout(r1)
            r2 = QHBoxLayout(); r2.setSpacing(6)
            num_b = QLabel(b_lbl); num_b.setObjectName('rowIndexBadge'); num_b.setFixedWidth(24)
            ed_b = self._make_cell_editor(f'Col B item {b_lbl}…', pb, rb)
            r2.addWidget(num_b); r2.addWidget(ed_b, 1)
            vl.addLayout(r2)
            up_btn = dn_btn = None
        else:
            hl = QHBoxLayout(row_w)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(5)
            num_a = QLabel(f'{idx + 1}.'); num_a.setObjectName('rowIndexBadge'); num_a.setFixedWidth(22)
            ed_a = self._make_cell_editor(f'Col A · {idx + 1}', pa, ra)
            arrow = QLabel('↔'); arrow.setObjectName('subtle'); arrow.setAlignment(Qt.AlignmentFlag.AlignCenter); arrow.setFixedWidth(16)
            num_b = QLabel(b_lbl); num_b.setObjectName('rowIndexBadge'); num_b.setFixedWidth(26)
            ed_b = self._make_cell_editor(f'Col B · {b_lbl}', pb, rb)
            up_btn = QPushButton('↑'); up_btn.setObjectName('miniIconBtn'); up_btn.setFixedSize(24, 28); up_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            up_btn.clicked.connect(lambda _c=False, w=row_w: self._move_row_widget(w, -1))
            dn_btn = QPushButton('↓'); dn_btn.setObjectName('miniIconBtn'); dn_btn.setFixedSize(24, 28); dn_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            dn_btn.clicked.connect(lambda _c=False, w=row_w: self._move_row_widget(w, 1))
            rm = QPushButton('×'); rm.setObjectName('miniIconBtn'); rm.setFixedSize(24, 28); rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
            hl.addWidget(num_a); hl.addWidget(ed_a, 1); hl.addWidget(arrow)
            hl.addWidget(num_b); hl.addWidget(ed_b, 1)
            hl.addWidget(up_btn); hl.addWidget(dn_btn); hl.addWidget(rm)
        return {'widget': row_w, 'num_a': num_a, 'num_b': num_b, 'ed_a': ed_a, 'ed_b': ed_b, 'up': up_btn, 'dn': dn_btn, 'rm': rm}

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            b_lbl = f'({chr(97 + idx)})' if idx < 26 else f'({idx + 1})'
            row['num_a'].setText(f'{idx + 1}.')
            row['num_b'].setText(b_lbl)
            row['rm'].setEnabled(n > 2)
            if row['up'] is not None:
                row['up'].setEnabled(idx > 0)
            if row['dn'] is not None:
                row['dn'].setEnabled(idx < n - 1)

    def _rebuild_rows(self, pa: list[str], ra: list[str], pb: list[str], rb: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            count = max(3, len(pa), len(pb))
            for idx in range(count):
                row = self._make_row_widget(
                    idx,
                    pa[idx] if idx < len(pa) else '',
                    ra[idx] if idx < len(ra) else '',
                    pb[idx] if idx < len(pb) else '',
                    rb[idx] if idx < len(rb) else '',
                )
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def _handle_row_enter(self, editor):
        for idx, row in enumerate(self._rows):
            if row['ed_a'] is editor:
                row['ed_b'].setFocus()
                return
            if row['ed_b'] is editor:
                if idx + 1 < len(self._rows):
                    self._rows[idx + 1]['ed_a'].setFocus()
                else:
                    self.add_pair(focus=True)
                return

    def add_pair(self, focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), '', '', '', '')
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if focus:
            row['ed_a'].setFocus()

    def _move_row_widget(self, widget, delta: int):
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        new_idx = idx + delta
        if idx < 0 or not (0 <= new_idx < len(self._rows)):
            return
        self._rows[idx], self._rows[new_idx] = self._rows[new_idx], self._rows[idx]
        for row in self._rows:
            self.rows_layout.removeWidget(row['widget'])
        for row in self._rows:
            self.rows_layout.addWidget(row['widget'])
        self._relabel_rows()
        self._push_to_source()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 2:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def shuffle_column_b(self, rng=None):
        pa, ra, pb, rb = self._extract_columns()
        nonempty = [i for i, (p, r) in enumerate(zip(pb, rb)) if p.strip() or '<img' in r.lower()]
        if len(nonempty) < 2:
            return
        shuffler = rng if rng is not None else random
        vals = [(pb[i], rb[i]) for i in nonempty]
        original = list(vals)
        for _ in range(6):
            shuffler.shuffle(vals)
            if vals != original:
                break
        for i, (p, r) in zip(nonempty, vals):
            pb[i], rb[i] = p, r
        self._syncing = True
        try:
            set_rich_lines(self.source_b, pb, rb)
            self._rebuild_rows(pa, ra, pb, rb)
        finally:
            self._syncing = False
        self.changed.emit()

    def _extract_columns(self):
        pa, ra, pb, rb = [], [], [], []
        for row in self._rows:
            p1, r1 = extract_rich_lines(row['ed_a'], drop_empty=True)
            p2, r2 = extract_rich_lines(row['ed_b'], drop_empty=True)
            has_a = bool(p1 or any('<img' in h.lower() for h in r1))
            has_b = bool(p2 or any('<img' in h.lower() for h in r2))
            pa.append(' '.join(p1) if has_a else '')
            ra.append(' '.join(r1) if has_a else '')
            pb.append(' '.join(p2) if has_b else '')
            rb.append(' '.join(r2) if has_b else '')
        while pa and not pa[-1] and not ra[-1] and not pb[-1] and not rb[-1]:
            pa.pop(); ra.pop(); pb.pop(); rb.pop()
        return pa, ra, pb, rb

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            pa, ra, pb, rb = self._extract_columns()
            set_rich_lines(self.source_a, pa, ra)
            set_rich_lines(self.source_b, pb, rb)
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        pa, ra = extract_rich_lines(self.source_a, drop_empty=False)
        pb, rb = extract_rich_lines(self.source_b, drop_empty=False)
        while pa and not pa[-1].strip() and '<img' not in (ra[-1] if ra else '').lower():
            pa.pop(); ra.pop()
        while pb and not pb[-1].strip() and '<img' not in (rb[-1] if rb else '').lower():
            pb.pop(); rb.pop()
        self._rebuild_rows(pa, ra, pb, rb)


class BlankStatementsEditor(QWidget):
    """Numbered Fill-in-the-blanks statements builder with 1-click ___ blank insertion per row."""

    changed = Signal()

    def __init__(
        self,
        source_editor: PaperEditor,
        urdu_font: QFont,
        register_editor_cb=None,
        mobile: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._register_editor = register_editor_cb
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []
        self._enter_filter = _RowEnterFilter(self._handle_row_enter, self)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        tip = QLabel('Click ___ on any row (or type ___) to insert a blank line.')
        tip.setObjectName('subtle')
        tip.setWordWrap(True)
        hdr.addWidget(tip, 1)
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.toggled.connect(self._toggle_bulk)
        hdr.addWidget(self.bulk_btn)
        outer.addLayout(hdr)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        add_bar = QHBoxLayout()
        add_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add blank sentence')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _c=False: self.add_row(focus=True))
        add_bar.addWidget(self.add_btn)
        add_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(add_bar)
        outer.addWidget(self.add_bar_widget)

        self.source.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', ''], ['', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _insert_blank_into(self, ed: PaperEditor):
        ed.setFocus()
        ed.insertPlainText('________')

    def _make_row_widget(self, idx: int, plain: str, rich: str):
        row_w = QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hl = QHBoxLayout(row_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(5)

        num = QLabel(f'{idx + 1}.')
        num.setObjectName('rowIndexBadge')
        num.setFixedWidth(22)
        hl.addWidget(num)

        ed = PaperEditor()
        ed.setObjectName('inlineRowEditor')
        ed.setFont(self.urdu_font)
        ed.setPlaceholderText('e.g. The ___ rises in the east.' if idx == 0 else f'Sentence {idx + 1} with ___…')
        ed.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        ed.setFixedHeight(46)
        ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ed.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ed.installEventFilter(self._enter_filter)
        if self._register_editor is not None:
            self._register_editor(ed)
        if rich and ('<img' in rich.lower() or '<b' in rich.lower() or '<i' in rich.lower() or '<u' in rich.lower() or 'font-weight' in rich.lower()):
            ed.setHtml(rich)
        elif plain:
            ed.setPlainText(plain)
        ed.textChanged.connect(self._on_row_edited)
        hl.addWidget(ed, 1)

        blk_btn = QPushButton('___')
        blk_btn.setObjectName('miniIconBtn')
        blk_btn.setFixedSize(34, 28)
        blk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        blk_btn.setToolTip('Insert blank line at cursor')
        blk_btn.clicked.connect(lambda _c=False, e=ed: self._insert_blank_into(e))
        hl.addWidget(blk_btn)

        rm = QPushButton('×')
        rm.setObjectName('miniIconBtn')
        rm.setFixedSize(26, 28)
        rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
        hl.addWidget(rm)

        return {'widget': row_w, 'num': num, 'editor': ed, 'rm': rm}

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            row['num'].setText(f'{idx + 1}.')
            row['rm'].setEnabled(n > 1)

    def _rebuild_rows(self, plain_lines: list[str], rich_lines: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            items = list(zip(plain_lines, rich_lines))
            while len(items) < 2:
                items.append(('', ''))
            for idx, (p, r) in enumerate(items):
                row = self._make_row_widget(idx, p, r)
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def _handle_row_enter(self, editor):
        for idx, row in enumerate(self._rows):
            if row['editor'] is editor:
                if idx + 1 < len(self._rows):
                    self._rows[idx + 1]['editor'].setFocus()
                else:
                    self.add_row(focus=True)
                return

    def add_row(self, focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), '', '')
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if focus:
            row['editor'].setFocus()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 1:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            plain_out, rich_out = [], []
            for row in self._rows:
                p_lines, r_lines = extract_rich_lines(row['editor'], drop_empty=True)
                if p_lines or any('<img' in h.lower() for h in r_lines):
                    plain_out.append(' '.join(p_lines))
                    rich_out.append(' '.join(r_lines))
            set_rich_lines(self.source, plain_out, rich_out)
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        plain, rich = extract_rich_lines(self.source, drop_empty=True)
        self._rebuild_rows(plain, rich)


class OrderingListEditor(QWidget):
    """Numbered item builder with reorder arrows & shuffle for Ordering / sorting."""

    changed = Signal()

    def __init__(self, source_editor: PaperEditor, urdu_font: QFont, mobile: bool = False, parent=None):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        tip = QLabel('Add items to order or sort. Use Shuffle to scramble them for the exam sheet.')
        tip.setObjectName('subtle')
        tip.setWordWrap(True)
        self.shuffle_btn = QPushButton('Shuffle')
        self.shuffle_btn.setObjectName('subtleToggle')
        self.shuffle_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shuffle_btn.clicked.connect(lambda _c=False: self.shuffle_items())
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.toggled.connect(self._toggle_bulk)
        if mobile:
            outer.addWidget(tip)
            hdr = QHBoxLayout()
            hdr.setContentsMargins(0, 0, 0, 0)
            hdr.setSpacing(6)
            hdr.addWidget(self.shuffle_btn)
            hdr.addWidget(self.bulk_btn)
            hdr.addStretch()
            outer.addLayout(hdr)
        else:
            hdr = QHBoxLayout()
            hdr.setContentsMargins(0, 0, 0, 0)
            hdr.setSpacing(6)
            hdr.addWidget(tip, 1)
            hdr.addWidget(self.shuffle_btn)
            hdr.addWidget(self.bulk_btn)
            outer.addLayout(hdr)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        add_bar = QHBoxLayout()
        add_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add item')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _c=False: self.add_item(focus=True))
        add_bar.addWidget(self.add_btn)
        add_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(add_bar)
        outer.addWidget(self.add_bar_widget)

        self.source.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', '', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _make_row_widget(self, idx: int, text: str):
        row_w = QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hl = QHBoxLayout(row_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(5)

        num = QLabel(f'{idx + 1}.')
        num.setObjectName('rowIndexBadge')
        num.setFixedWidth(22)
        hl.addWidget(num)

        inp = QLineEdit(text)
        inp.setFont(self.urdu_font)
        inp.setPlaceholderText(f'Item {idx + 1}…')
        inp.setFixedHeight(42 if self._mobile else 34)
        inp.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        inp.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        inp.textChanged.connect(self._on_row_edited)
        inp.returnPressed.connect(lambda w=row_w: self._enter_next(w))
        hl.addWidget(inp, 1)

        up_btn = QPushButton('↑'); up_btn.setObjectName('miniIconBtn'); up_btn.setFixedSize(26, 28); up_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        up_btn.clicked.connect(lambda _c=False, w=row_w: self._move_row_widget(w, -1))
        dn_btn = QPushButton('↓'); dn_btn.setObjectName('miniIconBtn'); dn_btn.setFixedSize(26, 28); dn_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        dn_btn.clicked.connect(lambda _c=False, w=row_w: self._move_row_widget(w, 1))
        rm = QPushButton('×'); rm.setObjectName('miniIconBtn'); rm.setFixedSize(26, 28); rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
        hl.addWidget(up_btn); hl.addWidget(dn_btn); hl.addWidget(rm)
        return {'widget': row_w, 'num': num, 'input': inp, 'up': up_btn, 'dn': dn_btn, 'rm': rm}

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            row['num'].setText(f'{idx + 1}.')
            row['input'].setPlaceholderText(f'Item {idx + 1}…')
            row['up'].setEnabled(idx > 0)
            row['dn'].setEnabled(idx < n - 1)
            row['rm'].setEnabled(n > 1)

    def _rebuild_rows(self, items: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            vals = list(items)
            while len(vals) < 3:
                vals.append('')
            for idx, txt in enumerate(vals):
                row = self._make_row_widget(idx, txt)
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def _enter_next(self, widget):
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if 0 <= idx < len(self._rows) - 1:
            self._rows[idx + 1]['input'].setFocus()
        else:
            self.add_item(focus=True)

    def add_item(self, text: str = '', focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), text)
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if text:
            self._push_to_source()
        if focus:
            row['input'].setFocus()

    def shuffle_items(self, rng=None):
        lines = [r['input'].text().strip() for r in self._rows if r['input'].text().strip()]
        if len(lines) < 2:
            return
        shuffler = rng if rng is not None else random
        orig = list(lines)
        for _ in range(6):
            shuffler.shuffle(lines)
            if lines != orig:
                break
        self._syncing = True
        try:
            self.source.setPlainText('\n'.join(lines))
            self._rebuild_rows(lines)
        finally:
            self._syncing = False
        self.changed.emit()

    def _move_row_widget(self, widget, delta: int):
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        new_idx = idx + delta
        if idx < 0 or not (0 <= new_idx < len(self._rows)):
            return
        self._rows[idx], self._rows[new_idx] = self._rows[new_idx], self._rows[idx]
        for row in self._rows:
            self.rows_layout.removeWidget(row['widget'])
        for row in self._rows:
            self.rows_layout.addWidget(row['widget'])
        self._relabel_rows()
        self._push_to_source()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 1:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            lines = [r['input'].text().strip() for r in self._rows if r['input'].text().strip()]
            self.source.setPlainText('\n'.join(lines))
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        lines = [ln.strip() for ln in self.source.toPlainText().splitlines() if ln.strip()]
        self._rebuild_rows(lines)


class TracingRowsEditor(QWidget):
    """Structured tracing rows with 1-click starter sets (English letters, numbers, Urdu)."""

    changed = Signal()

    def __init__(self, source_editor: PaperEditor, urdu_font: QFont, mobile: bool = False, parent=None):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        preset_btns = []
        for caption, items in (
            ('Aa Bb Cc', ['Aa', 'Bb', 'Cc']),
            ('1 2 3', ['1', '2', '3']),
            ('ا ب پ', ['ا', 'ب', 'پ']),
        ):
            btn = QPushButton(caption)
            btn.setObjectName('subtleToggle')
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda _c=False, vals=items: self.apply_preset(vals))
            preset_btns.append(btn)
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.toggled.connect(self._toggle_bulk)

        if mobile:
            lbl = QLabel('Quick fill:')
            lbl.setObjectName('subtle')
            top_row = QHBoxLayout()
            top_row.setContentsMargins(0, 0, 0, 0)
            top_row.setSpacing(6)
            top_row.addWidget(lbl)
            top_row.addStretch()
            top_row.addWidget(self.bulk_btn)
            outer.addLayout(top_row)
            p_row = QHBoxLayout()
            p_row.setContentsMargins(0, 0, 0, 0)
            p_row.setSpacing(5)
            for btn in preset_btns:
                p_row.addWidget(btn)
            p_row.addStretch()
            outer.addLayout(p_row)
        else:
            preset_row = QHBoxLayout()
            preset_row.setContentsMargins(0, 0, 0, 0)
            preset_row.setSpacing(5)
            lbl = QLabel('Quick fill:')
            lbl.setObjectName('subtle')
            preset_row.addWidget(lbl)
            for btn in preset_btns:
                preset_row.addWidget(btn)
            preset_row.addStretch()
            preset_row.addWidget(self.bulk_btn)
            outer.addLayout(preset_row)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        add_bar = QHBoxLayout()
        add_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add tracing row')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _c=False: self.add_row(focus=True))
        add_bar.addWidget(self.add_btn)
        add_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(add_bar)
        outer.addWidget(self.add_bar_widget)

        self.source.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    def apply_preset(self, values: list[str]):
        self.source.setPlainText('\n'.join(values))
        if not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _make_row_widget(self, idx: int, text: str):
        row_w = QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hl = QHBoxLayout(row_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        num = QLabel(f'{idx + 1}.')
        num.setObjectName('rowIndexBadge')
        num.setFixedWidth(22)
        hl.addWidget(num)
        inp = QLineEdit(text)
        inp.setFont(self.urdu_font)
        inp.setPlaceholderText('Letter, word, or short phrase (e.g. Aa, apple, ا)…')
        inp.setFixedHeight(42 if self._mobile else 34)
        inp.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        inp.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        inp.textChanged.connect(self._on_row_edited)
        inp.returnPressed.connect(lambda w=row_w: self._enter_next(w))
        hl.addWidget(inp, 1)
        rm = QPushButton('×')
        rm.setObjectName('miniIconBtn')
        rm.setFixedSize(26, 28)
        rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
        hl.addWidget(rm)
        return {'widget': row_w, 'num': num, 'input': inp, 'rm': rm}

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            row['num'].setText(f'{idx + 1}.')
            row['rm'].setEnabled(n > 1)

    def _rebuild_rows(self, items: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            vals = list(items)
            while len(vals) < 2:
                vals.append('')
            for idx, txt in enumerate(vals):
                row = self._make_row_widget(idx, txt)
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def _enter_next(self, widget):
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if 0 <= idx < len(self._rows) - 1:
            self._rows[idx + 1]['input'].setFocus()
        else:
            self.add_row(focus=True)

    def add_row(self, focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), '')
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if focus:
            row['input'].setFocus()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 1:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            lines = [r['input'].text().strip() for r in self._rows if r['input'].text().strip()]
            self.source.setPlainText('\n'.join(lines))
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        lines = [ln.strip() for ln in self.source.toPlainText().splitlines() if ln.strip()]
        self._rebuild_rows(lines)


class WordsListEditor(QWidget):
    """Numbered word/phrase builder for Words / Sentences questions synced with words_input."""

    changed = Signal()

    def __init__(
        self,
        source_editor: PaperEditor,
        urdu_font: QFont,
        register_editor_cb=None,
        mobile: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.source = source_editor
        self.urdu_font = urdu_font
        self._register_editor = register_editor_cb
        self._mobile = mobile
        self._syncing = False
        self._rows: list[dict] = []
        self._enter_filter = _RowEnterFilter(self._handle_row_enter, self)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        tip = QLabel('Add words or phrases (press Enter for next). Supports English, اردو & equations.')
        tip.setObjectName('subtle')
        tip.setWordWrap(True)
        hdr.addWidget(tip, 1)
        self.bulk_btn = QPushButton('Bulk text')
        self.bulk_btn.setObjectName('subtleToggle')
        self.bulk_btn.setCheckable(True)
        self.bulk_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bulk_btn.toggled.connect(self._toggle_bulk)
        hdr.addWidget(self.bulk_btn)
        outer.addLayout(hdr)

        self.rows_host = QWidget()
        self.rows_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        outer.addWidget(self.rows_host)

        add_bar = QHBoxLayout()
        add_bar.setContentsMargins(0, 2, 0, 0)
        self.add_btn = QPushButton('+ Add word')
        self.add_btn.setObjectName('secondaryButton')
        self.add_btn.clicked.connect(lambda _c=False: self.add_word(focus=True))
        add_bar.addWidget(self.add_btn)
        add_bar.addStretch()
        self.add_bar_widget = QWidget()
        self.add_bar_widget.setLayout(add_bar)
        outer.addWidget(self.add_bar_widget)

        self.source.textChanged.connect(self._on_source_changed)
        self._rebuild_rows(['', '', ''], ['', '', ''])

    def is_bulk_mode(self) -> bool:
        return self.bulk_btn.isChecked()

    def _toggle_bulk(self, checked: bool):
        self.rows_host.setVisible(not checked)
        self.add_bar_widget.setVisible(not checked)
        self.source.setVisible(checked)
        if not checked:
            self.sync_from_source()
        self.changed.emit()

    def _clear_rows(self):
        self._rows.clear()
        _clear_layout(self.rows_layout)

    def _make_row_widget(self, idx: int, plain: str, rich: str):
        row_w = QWidget()
        row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hl = QHBoxLayout(row_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)

        num = QLabel(f'{idx + 1}.')
        num.setObjectName('rowIndexBadge')
        num.setFixedWidth(22)
        hl.addWidget(num)

        ed = PaperEditor()
        ed.setObjectName('inlineRowEditor')
        ed.setFont(self.urdu_font)
        ed.setPlaceholderText(f'Word or phrase {idx + 1}…')
        ed.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        ed.setFixedHeight(40 if self._mobile else 36)
        ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ed.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ed.installEventFilter(self._enter_filter)
        if self._register_editor is not None:
            self._register_editor(ed)
        if rich and ('<img' in rich.lower() or '<b' in rich.lower() or '<i' in rich.lower() or '<u' in rich.lower() or 'font-weight' in rich.lower()):
            ed.setHtml(rich)
        elif plain:
            ed.setPlainText(plain)
        ed.textChanged.connect(self._on_row_edited)
        hl.addWidget(ed, 1)

        rm = QPushButton('×')
        rm.setObjectName('miniIconBtn')
        rm.setFixedSize(26, 28)
        rm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rm.clicked.connect(lambda _c=False, w=row_w: self._remove_row_widget(w))
        hl.addWidget(rm)
        return {'widget': row_w, 'num': num, 'editor': ed, 'rm': rm}

    def _relabel_rows(self):
        n = len(self._rows)
        for idx, row in enumerate(self._rows):
            row['num'].setText(f'{idx + 1}.')
            row['editor'].setPlaceholderText(f'Word or phrase {idx + 1}…')
            row['rm'].setEnabled(n > 1)

    def _rebuild_rows(self, plain_lines: list[str], rich_lines: list[str]):
        self._syncing = True
        try:
            self._clear_rows()
            items = list(zip(plain_lines, rich_lines))
            while len(items) < 3:
                items.append(('', ''))
            for idx, (p, r) in enumerate(items):
                row = self._make_row_widget(idx, p, r)
                self._rows.append(row)
                self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False

    def _handle_row_enter(self, editor):
        for idx, row in enumerate(self._rows):
            if row['editor'] is editor:
                if idx + 1 < len(self._rows):
                    self._rows[idx + 1]['editor'].setFocus()
                else:
                    self.add_word(focus=True)
                return

    def add_word(self, focus: bool = False):
        self._syncing = True
        try:
            row = self._make_row_widget(len(self._rows), '', '')
            self._rows.append(row)
            self.rows_layout.addWidget(row['widget'])
            self._relabel_rows()
        finally:
            self._syncing = False
        if focus:
            row['editor'].setFocus()

    def _remove_row_widget(self, widget):
        if len(self._rows) <= 1:
            return
        idx = next((i for i, r in enumerate(self._rows) if r['widget'] is widget), -1)
        if idx < 0:
            return
        row = self._rows.pop(idx)
        self.rows_layout.removeWidget(row['widget'])
        row['widget'].hide()
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._relabel_rows()
        self._push_to_source()

    def _push_to_source(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            plain_out, rich_out = [], []
            for row in self._rows:
                p_lines, r_lines = extract_rich_lines(row['editor'], drop_empty=True)
                if p_lines or any('<img' in h.lower() for h in r_lines):
                    plain_out.append(' '.join(p_lines))
                    rich_out.append(' '.join(r_lines))
            set_rich_lines(self.source, plain_out, rich_out)
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_row_edited(self):
        if self._syncing:
            return
        self._push_to_source()

    def _on_source_changed(self):
        if self._syncing:
            return
        if self.isVisible() and not self.is_bulk_mode():
            self.sync_from_source()
        self.changed.emit()

    def sync_from_source(self):
        if self._syncing:
            return
        plain, rich = extract_rich_lines(self.source, drop_empty=True)
        self._rebuild_rows(plain, rich)


class DrawBoxesVisualEditor(QWidget):
    """Visual 1-to-4 framed drawing-box cards with inline editable box titles."""

    changed = Signal()

    def __init__(self, boxes_spin, size_combo, labels_input: QLineEdit, urdu_font: QFont, mobile: bool = False, parent=None):
        super().__init__(parent)
        self.boxes_spin = boxes_spin
        self.size_combo = size_combo
        self.labels_input = labels_input
        self.urdu_font = urdu_font
        self._mobile = bool(mobile)
        self._syncing = False
        self._inputs: list[QLineEdit] = []

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 4, 0, 2)
        self._grid.setSpacing(8)

        self.boxes_spin.valueChanged.connect(lambda _v: self.rebuild())
        self.size_combo.currentIndexChanged.connect(lambda _i: self.rebuild())
        self.labels_input.textChanged.connect(self._on_labels_changed)
        self.rebuild()

    def _parse_labels(self) -> list[str]:
        raw = self.labels_input.text().strip()
        if not raw:
            return []
        if '|' in raw:
            return [s.strip() for s in raw.split('|')]
        if ',' in raw:
            return [s.strip() for s in raw.split(',')]
        return [raw]

    def rebuild(self):
        self._syncing = True
        try:
            self._inputs.clear()
            _clear_layout(self._grid)

            count = max(1, min(4, int(self.boxes_spin.value() or 1)))
            size_key = str(self.size_combo.currentData() or 'medium')
            preview_h = {'small': 74, 'medium': 96, 'large': 118, 'full': 136}.get(size_key, 96)
            labels = self._parse_labels()
            cols = 1 if (count == 1 or self._mobile) else 2

            for i in range(count):
                card = QFrame()
                card.setObjectName('drawPreviewBox')
                card.setFixedHeight(preview_h)
                card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                cv = QVBoxLayout(card)
                cv.setContentsMargins(8, 6, 8, 8)
                cv.setSpacing(4)

                inp = QLineEdit(labels[i] if i < len(labels) else '')
                inp.setObjectName('drawBoxTitleInput')
                inp.setFont(self.urdu_font)
                inp.setAlignment(Qt.AlignmentFlag.AlignCenter)
                inp.setPlaceholderText(f'Box {i + 1} label (optional)')
                inp.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
                inp.textChanged.connect(self._on_box_input_edited)
                cv.addWidget(inp)

                hint = QLabel('Drawing / colouring area')
                hint.setObjectName('subtle')
                hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cv.addWidget(hint, 1)

                self._inputs.append(inp)
                self._grid.addWidget(card, i // cols, i % cols)
        finally:
            self._syncing = False

    def _on_box_input_edited(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            vals = [inp.text().strip() for inp in self._inputs]
            while vals and not vals[-1]:
                vals.pop()
            self.labels_input.setText(' | '.join(vals))
        finally:
            self._syncing = False
        self.changed.emit()

    def _on_labels_changed(self):
        if self._syncing:
            return
        labels = self._parse_labels()
        self._syncing = True
        try:
            for i, inp in enumerate(self._inputs):
                target = labels[i] if i < len(labels) else ''
                if inp.text() != target:
                    inp.setText(target)
        finally:
            self._syncing = False
        self.changed.emit()


class LiveQuestionPreview(QFrame):
    """Live single-question paper preview panel using document.py's exact renderer."""

    def __init__(self, get_draft_question_cb, parent=None):
        super().__init__(parent)
        self.setObjectName('livePreviewCard')
        self._get_draft = get_draft_question_cb

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 10)
        layout.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        title = QLabel('LIVE PAPER PREVIEW')
        title.setObjectName('previewEyebrow')
        hdr.addWidget(title, 1)
        self.answers_cb = QCheckBox('Answer space')
        self.answers_cb.setChecked(True)
        self.answers_cb.toggled.connect(self.render_now)
        hdr.addWidget(self.answers_cb)
        layout.addLayout(hdr)

        self.browser = QTextBrowser()
        self.browser.setObjectName('livePreviewBody')
        self.browser.setOpenExternalLinks(False)
        self.browser.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.browser, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(160)
        self._timer.timeout.connect(self.render_now)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.schedule_refresh()

    def schedule_refresh(self):
        if self.isVisible():
            self._timer.start()

    def render_now(self):
        if not self.isVisible():
            return
        q = self._get_draft()
        if not q:
            self.browser.setHtml(
                '<html><body style="font-family:sans-serif; color:#7a8d9e; padding:18px; text-align:center">'
                '<p style="margin-top:24px; font-size:10pt">Start typing to see an exact live preview of how this question will print on the exam sheet.</p>'
                '</body></html>'
            )
            return
        mini_exam = {'sections': [{'name': '', 'questions': [q]}]}
        cw = max(310, min(620, self.browser.viewport().width() - 24))
        try:
            doc = make_document(
                mini_exam,
                answers=self.answers_cb.isChecked(),
                content_width=cw,
                preview_only=True,
            )
            doc.setParent(self.browser)
            self._doc = doc
            self.browser.setDocument(doc)
        except Exception:
            pass
