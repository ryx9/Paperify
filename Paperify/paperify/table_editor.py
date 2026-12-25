"""Interactive resizable and freely editable Table question widget."""
import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .document import _normalise_col_widths, default_table_data
from .mobile import configure_mobile_combo, enable_touch_scroll

BORDER_OPTIONS = [
    ('All borders', 'grid'),
    ('Horizontal lines', 'horizontal'),
    ('Outer border only', 'outer'),
    ('No borders', 'none'),
]

MIN_ROWS, MAX_ROWS = 1, 30
MIN_COLS, MAX_COLS = 1, 10
MIN_ROW_H, MAX_ROW_H = 26, 220


class TableQuestionEditor(QWidget):
    """Editable grid with drag-resizable and slider-resizable rows and columns."""

    tableChanged = Signal()

    def __init__(self, urdu_font=None, *, mobile=False, parent=None):
        super().__init__(parent)
        self._mobile = bool(mobile)
        self._urdu_font = urdu_font or self.font()
        self._syncing = False
        self._col_widths = [33.33, 33.33, 33.34]
        self._row_heights = [38, 40, 40]
        self._col_aligns = ['left', 'left', 'left']

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        hint = QLabel(
            'Tap any cell to edit text or insert maths ($LaTeX$). Use the sliders below (or drag borders) to resize columns and rows.'
            if self._mobile
            else 'Click or double-click any cell to edit (supports Urdu & $LaTeX$). Drag column/row borders or use the size controls below to resize.'
        )
        hint.setObjectName('subtle')
        hint.setWordWrap(True)
        root.addWidget(hint)

        # Row/column quick actions
        self.add_row_btn = QPushButton('+ Row')
        self.del_row_btn = QPushButton('− Row')
        self.add_col_btn = QPushButton('+ Col')
        self.del_col_btn = QPushButton('− Col')
        for b in (self.add_row_btn, self.del_row_btn, self.add_col_btn, self.del_col_btn):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_row_btn.clicked.connect(lambda: self.insert_row(after=True))
        self.del_row_btn.clicked.connect(self.remove_row)
        self.add_col_btn.clicked.connect(lambda: self.insert_column(after=True))
        self.del_col_btn.clicked.connect(self.remove_column)

        self.more_btn = QPushButton('More ▾')
        self.more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        more_menu = QMenu(self.more_btn)
        more_menu.addAction('Insert row above', lambda: self.insert_row(after=False))
        more_menu.addAction('Insert row below', lambda: self.insert_row(after=True))
        more_menu.addSeparator()
        more_menu.addAction('Insert column left', lambda: self.insert_column(after=False))
        more_menu.addAction('Insert column right', lambda: self.insert_column(after=True))
        more_menu.addSeparator()
        more_menu.addAction('Equalize column widths', self.equalize_columns)
        more_menu.addAction('Clear all cell text', self.clear_cells)
        self.more_btn.setMenu(more_menu)

        if self._mobile:
            dim_grid = QGridLayout()
            dim_grid.setSpacing(6)
            for idx, btn in enumerate((self.add_row_btn, self.del_row_btn, self.add_col_btn, self.del_col_btn)):
                dim_grid.addWidget(btn, idx // 2, idx % 2)
            dim_grid.addWidget(self.more_btn, 2, 0, 1, 2)
            root.addLayout(dim_grid)
        else:
            dim_row = QHBoxLayout()
            dim_row.setSpacing(6)
            for btn in (self.add_row_btn, self.del_row_btn, self.add_col_btn, self.del_col_btn, self.more_btn):
                dim_row.addWidget(btn)
            dim_row.addStretch()
            root.addLayout(dim_row)

        # Quick cell editor bar (essential for comfy editing on Android touchscreens)
        cell_bar = QFrame()
        cell_bar.setObjectName('subPanel')
        cell_bar_layout = QHBoxLayout(cell_bar)
        cell_bar_layout.setContentsMargins(8, 6, 8, 6)
        cell_bar_layout.setSpacing(6)
        self.cell_badge = QLabel('R1C1')
        self.cell_badge.setObjectName('fieldLabel')
        self.cell_badge.setMinimumWidth(42)
        cell_bar_layout.addWidget(self.cell_badge)
        self.cell_input = QLineEdit()
        self.cell_input.setFont(self._urdu_font)
        self.cell_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.cell_input.setPlaceholderText('Selected cell text (supports Urdu & $LaTeX$)')
        self.cell_input.textChanged.connect(self._cell_bar_edited)
        cell_bar_layout.addWidget(self.cell_input, 1)
        self.cell_eq_btn = QPushButton('fx')
        self.cell_eq_btn.setObjectName('formatButton')
        self.cell_eq_btn.setToolTip('Insert LaTeX equation into selected cell')
        self.cell_eq_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cell_eq_btn.setFixedWidth(40 if self._mobile else 34)
        self.cell_eq_btn.clicked.connect(self._insert_cell_equation)
        cell_bar_layout.addWidget(self.cell_eq_btn)
        root.addWidget(cell_bar)

        # Interactive table widget
        self.table = QTableWidget(3, 3)
        self.table.setFont(self._urdu_font)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.table.setWordWrap(True)
        h_hdr = self.table.horizontalHeader()
        v_hdr = self.table.verticalHeader()
        h_hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        v_hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        h_hdr.setMinimumSectionSize(52 if self._mobile else 44)
        v_hdr.setMinimumSectionSize(MIN_ROW_H)
        h_hdr.setStretchLastSection(False)
        h_hdr.sectionResized.connect(self._on_col_resized)
        v_hdr.sectionResized.connect(self._on_row_resized)
        self.table.setMinimumHeight(210 if self._mobile else 190)
        self.table.setMaximumHeight(340 if self._mobile else 320)
        self.table.currentCellChanged.connect(self._on_current_cell_changed)
        self.table.itemChanged.connect(self._on_item_changed)
        if self._mobile:
            enable_touch_scroll(self.table, horizontal=True)
        root.addWidget(self.table)

        # Resizable dimension & alignment controls
        size_box = QFrame()
        size_box.setObjectName('subPanel')
        size_grid = QGridLayout(size_box)
        size_grid.setContentsMargins(6, 6, 6, 6) if self._mobile else size_grid.setContentsMargins(10, 8, 10, 8)
        size_grid.setSpacing(4 if self._mobile else 6)

        size_grid.addWidget(QLabel('Col W' if self._mobile else 'Col width'), 0, 0)
        self.col_width_slider = QSlider(Qt.Orientation.Horizontal)
        self.col_width_slider.setRange(8, 85)
        self.col_width_slider.setValue(33)
        self.col_width_slider.valueChanged.connect(self._on_col_slider_changed)
        size_grid.addWidget(self.col_width_slider, 0, 1)
        self.col_width_spin = QSpinBox()
        self.col_width_spin.setRange(8, 92)
        self.col_width_spin.setSuffix('%')
        self.col_width_spin.setValue(33)
        if self._mobile:
            self.col_width_spin.setFixedWidth(74)
        self.col_width_spin.valueChanged.connect(self._on_col_spin_changed)
        size_grid.addWidget(self.col_width_spin, 0, 2)

        size_grid.addWidget(QLabel('Row H' if self._mobile else 'Row height'), 1, 0)
        self.row_height_slider = QSlider(Qt.Orientation.Horizontal)
        self.row_height_slider.setRange(MIN_ROW_H, 180)
        self.row_height_slider.setValue(38)
        self.row_height_slider.valueChanged.connect(self._on_row_slider_changed)
        size_grid.addWidget(self.row_height_slider, 1, 1)
        self.row_height_spin = QSpinBox()
        self.row_height_spin.setRange(MIN_ROW_H, MAX_ROW_H)
        self.row_height_spin.setSuffix(' px')
        self.row_height_spin.setValue(38)
        if self._mobile:
            self.row_height_spin.setFixedWidth(74)
        self.row_height_spin.valueChanged.connect(self._on_row_spin_changed)
        size_grid.addWidget(self.row_height_spin, 1, 2)
        size_grid.setColumnStretch(1, 1)

        align_row = QHBoxLayout()
        align_row.setSpacing(4 if self._mobile else 6)
        align_row.addWidget(QLabel('Align'))
        self.align_btns = {}
        for key, label in (('left', 'L'), ('center', 'C'), ('right', 'R')):
            btn = QPushButton(label)
            btn.setObjectName('formatButton')
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            if self._mobile:
                btn.setFixedWidth(34)
            btn.clicked.connect(lambda _=False, a=key: self.set_current_column_align(a))
            self.align_btns[key] = btn
            align_row.addWidget(btn)
        self.equalize_btn = QPushButton('Equalize')
        self.equalize_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.equalize_btn.clicked.connect(self.equalize_columns)
        if self._mobile:
            align_row.addStretch()
            size_grid.addLayout(align_row, 2, 0, 1, 3)
            size_grid.addWidget(self.equalize_btn, 3, 0, 1, 3)
        else:
            align_row.addWidget(self.equalize_btn)
            align_row.addStretch()
            size_grid.addLayout(align_row, 2, 0, 1, 3)
        root.addWidget(size_box)

        # Style options
        style_grid = QGridLayout()
        style_grid.setSpacing(6)
        self.header_row_cb = QCheckBox('Header row')
        self.header_row_cb.setChecked(True)
        self.header_row_cb.toggled.connect(self._refresh_visual_styles)
        self.header_col_cb = QCheckBox('Header col')
        self.header_col_cb.toggled.connect(self._refresh_visual_styles)
        self.zebra_cb = QCheckBox('Alternating rows')
        self.zebra_cb.toggled.connect(self._refresh_visual_styles)
        self.rtl_cb = QCheckBox('RTL')
        self.rtl_cb.setToolTip('Reverse column order right-to-left for Urdu/Arabic tables')
        self.rtl_cb.toggled.connect(self._refresh_visual_styles)
        self.borders_combo = QComboBox()
        for label, value in BORDER_OPTIONS:
            self.borders_combo.addItem(label, value)
        if self._mobile:
            configure_mobile_combo(self.borders_combo)
        self.borders_combo.currentIndexChanged.connect(self._refresh_visual_styles)

        if self._mobile:
            style_grid.addWidget(self.header_row_cb, 0, 0)
            style_grid.addWidget(self.header_col_cb, 0, 1)
            style_grid.addWidget(self.zebra_cb, 1, 0)
            style_grid.addWidget(self.rtl_cb, 1, 1)
            style_grid.addWidget(QLabel('Borders'), 2, 0)
            style_grid.addWidget(self.borders_combo, 2, 1)
            style_grid.setColumnStretch(0, 1)
            style_grid.setColumnStretch(1, 1)
        else:
            style_grid.addWidget(self.header_row_cb, 0, 0)
            style_grid.addWidget(self.header_col_cb, 0, 1)
            style_grid.addWidget(self.zebra_cb, 0, 2)
            style_grid.addWidget(self.rtl_cb, 0, 3)
            style_grid.addWidget(QLabel('Borders'), 1, 0)
            style_grid.addWidget(self.borders_combo, 1, 1, 1, 3)
            style_grid.setColumnStretch(3, 1)
        root.addLayout(style_grid)

        self.caption_input = QLineEdit()
        self.caption_input.setFont(self._urdu_font)
        self.caption_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.caption_input.setPlaceholderText('Optional table caption or note')
        self.caption_input.textChanged.connect(lambda *_: self.tableChanged.emit())
        root.addWidget(self.caption_input)

        self.set_data(default_table_data(3, 3))

    def _current_rc(self):
        r = self.table.currentRow()
        c = self.table.currentColumn()
        if r < 0:
            r = 0
        if c < 0:
            c = 0
        return min(r, max(0, self.table.rowCount() - 1)), min(c, max(0, self.table.columnCount() - 1))

    def _ensure_item(self, r, c):
        item = self.table.item(r, c)
        if item is None:
            item = QTableWidgetItem('')
            self.table.setItem(r, c, item)
        return item

    def _update_headers(self):
        cols = self.table.columnCount()
        rows = self.table.rowCount()
        self.table.setHorizontalHeaderLabels([f'C{i + 1}' for i in range(cols)])
        self.table.setVerticalHeaderLabels([f'{i + 1}' for i in range(rows)])

    def _apply_column_pixel_widths(self):
        cols = self.table.columnCount()
        if cols <= 0:
            return
        self._col_widths = _normalise_col_widths(self._col_widths, cols)
        avail = max(cols * 56, self.table.viewport().width() - 4)
        self._syncing = True
        try:
            for c, pct in enumerate(self._col_widths):
                px = max(44, int(round(avail * pct / 100.0)))
                self.table.setColumnWidth(c, px)
        finally:
            self._syncing = False

    def _apply_row_pixel_heights(self):
        self._syncing = True
        try:
            for r in range(self.table.rowCount()):
                h = self._row_heights[r] if r < len(self._row_heights) else 38
                self.table.setRowHeight(r, max(MIN_ROW_H, min(MAX_ROW_H, int(h))))
        finally:
            self._syncing = False

    def _refresh_visual_styles(self, *_args):
        hdr_r = self.header_row_cb.isChecked()
        hdr_c = self.header_col_cb.isChecked()
        zebra = self.zebra_cb.isChecked()
        borders = self.borders_combo.currentData() or 'grid'
        self.table.setShowGrid(borders in ('grid', 'horizontal'))

        hdr_bg = QBrush(QColor('#e7eef6'))
        hdr_col_bg = QBrush(QColor('#f1f5f9'))
        zebra_bg = QBrush(QColor('#f8fafc'))
        plain_bg = QBrush(QColor('#ffffff'))
        hdr_fg = QBrush(QColor('#123d6d'))
        body_fg = QBrush(QColor('#17222c'))

        align_map = {
            'left': Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            'center': Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            'right': Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        }

        rtl = self.rtl_cb.isChecked()
        self.table.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)

        self._syncing = True
        try:
            for r in range(self.table.rowCount()):
                for c in range(self.table.columnCount()):
                    item = self._ensure_item(r, c)
                    is_hr = hdr_r and r == 0
                    is_hc = hdr_c and c == 0
                    font = QFont(self._urdu_font)
                    font.setBold(is_hr or is_hc)
                    item.setFont(font)
                    if is_hr:
                        item.setBackground(hdr_bg)
                        item.setForeground(hdr_fg)
                    elif is_hc:
                        item.setBackground(hdr_col_bg)
                        item.setForeground(body_fg)
                    elif zebra and ((r - (1 if hdr_r else 0)) % 2 == 1):
                        item.setBackground(zebra_bg)
                        item.setForeground(body_fg)
                    else:
                        item.setBackground(plain_bg)
                        item.setForeground(body_fg)
                    meta = item.data(Qt.ItemDataRole.UserRole)
                    cell_a = meta.get('align', '') if isinstance(meta, dict) else ''
                    col_a = cell_a if cell_a in align_map else (self._col_aligns[c] if c < len(self._col_aligns) else 'left')
                    if rtl and not cell_a and col_a == 'left':
                        col_a = 'right'
                    item.setTextAlignment(align_map.get(col_a, align_map['left']))
        finally:
            self._syncing = False
        self.tableChanged.emit()

    def _sync_dimension_controls(self):
        r, c = self._current_rc()
        self._syncing = True
        try:
            self.cell_badge.setText(f'R{r + 1}C{c + 1}')
            item = self.table.item(r, c)
            self.cell_input.setText(item.text() if item is not None else '')
            w_pct = int(round(self._col_widths[c])) if c < len(self._col_widths) else 33
            r_h = int(self._row_heights[r]) if r < len(self._row_heights) else 38
            self.col_width_slider.setValue(max(self.col_width_slider.minimum(), min(self.col_width_slider.maximum(), w_pct)))
            self.col_width_spin.setValue(max(self.col_width_spin.minimum(), min(self.col_width_spin.maximum(), w_pct)))
            self.row_height_slider.setValue(max(self.row_height_slider.minimum(), min(self.row_height_slider.maximum(), r_h)))
            self.row_height_spin.setValue(max(self.row_height_spin.minimum(), min(self.row_height_spin.maximum(), r_h)))
            align = self._col_aligns[c] if c < len(self._col_aligns) else 'left'
            for key, btn in self.align_btns.items():
                btn.setChecked(key == align)
            self.col_width_slider.setEnabled(self.table.columnCount() > 1)
            self.col_width_spin.setEnabled(self.table.columnCount() > 1)
            self.del_row_btn.setEnabled(self.table.rowCount() > MIN_ROWS)
            self.del_col_btn.setEnabled(self.table.columnCount() > MIN_COLS)
        finally:
            self._syncing = False

    def _on_current_cell_changed(self, row, col, _prev_row, _prev_col):
        if self._syncing:
            return
        self._sync_dimension_controls()

    def _on_item_changed(self, item):
        if self._syncing:
            return
        meta = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(meta, dict) and meta.get('html'):
            item.setData(Qt.ItemDataRole.UserRole, {'html': '', 'align': meta.get('align', '')})
        r, c = self._current_rc()
        if item.row() == r and item.column() == c:
            self._syncing = True
            try:
                self.cell_input.setText(item.text())
            finally:
                self._syncing = False
        self.tableChanged.emit()

    def _cell_bar_edited(self, text):
        if self._syncing:
            return
        r, c = self._current_rc()
        self._syncing = True
        try:
            item = self._ensure_item(r, c)
            meta = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(meta, dict) and meta.get('html'):
                item.setData(Qt.ItemDataRole.UserRole, {'html': '', 'align': meta.get('align', '')})
            item.setText(text)
        finally:
            self._syncing = False
        self.tableChanged.emit()

    def _insert_cell_equation(self):
        from .equations import EquationDialog

        dlg = EquationDialog(self, '')
        if dlg.exec() and dlg.latex:
            snippet = f'${dlg.latex}$'
            cur = self.cell_input.text()
            sep = ' ' if cur and not cur.endswith(' ') else ''
            new_text = f'{cur}{sep}{snippet}'
            self.cell_input.setText(new_text)
            self._cell_bar_edited(new_text)

    def _on_col_resized(self, _logical_index, _old_size, _new_size):
        if self._syncing:
            return
        cols = self.table.columnCount()
        if cols <= 0:
            return
        px = [max(24, self.table.columnWidth(c)) for c in range(cols)]
        self._col_widths = _normalise_col_widths(px, cols)
        self._sync_dimension_controls()
        self.tableChanged.emit()

    def _on_row_resized(self, logical_index, _old_size, new_size):
        if self._syncing:
            return
        if 0 <= logical_index < len(self._row_heights):
            self._row_heights[logical_index] = max(MIN_ROW_H, min(MAX_ROW_H, int(new_size)))
            self._sync_dimension_controls()
            self.tableChanged.emit()

    def _set_col_width_percent(self, value):
        cols = self.table.columnCount()
        if cols <= 1:
            return
        _, c = self._current_rc()
        target = max(8.0, min(92.0, float(value)))
        others = [i for i in range(cols) if i != c]
        other_sum = sum(self._col_widths[i] for i in others)
        remaining = max(4.0 * len(others), 100.0 - target)
        target = 100.0 - remaining
        new_widths = list(self._col_widths)
        new_widths[c] = round(target, 2)
        if other_sum > 0:
            for i in others:
                new_widths[i] = round(self._col_widths[i] * remaining / other_sum, 2)
        else:
            share = round(remaining / len(others), 2)
            for i in others:
                new_widths[i] = share
        self._col_widths = _normalise_col_widths(new_widths, cols)
        self._apply_column_pixel_widths()
        self._sync_dimension_controls()
        self.tableChanged.emit()

    def _on_col_slider_changed(self, value):
        if not self._syncing:
            self._set_col_width_percent(value)

    def _on_col_spin_changed(self, value):
        if not self._syncing:
            self._set_col_width_percent(value)

    def _set_row_height_px(self, value):
        r, _ = self._current_rc()
        h = max(MIN_ROW_H, min(MAX_ROW_H, int(value)))
        if r < len(self._row_heights):
            self._row_heights[r] = h
        self._apply_row_pixel_heights()
        self._sync_dimension_controls()
        self.tableChanged.emit()

    def _on_row_slider_changed(self, value):
        if not self._syncing:
            self._set_row_height_px(value)

    def _on_row_spin_changed(self, value):
        if not self._syncing:
            self._set_row_height_px(value)

    def set_current_column_align(self, align):
        if align not in ('left', 'center', 'right'):
            align = 'left'
        _, c = self._current_rc()
        if c < len(self._col_aligns):
            self._col_aligns[c] = align
        self._refresh_visual_styles()
        self._sync_dimension_controls()

    def equalize_columns(self):
        cols = self.table.columnCount()
        if cols <= 0:
            return
        eq = round(100.0 / cols, 2)
        self._col_widths = [eq] * cols
        self._col_widths[-1] = round(100.0 - sum(self._col_widths[:-1]), 2)
        self._apply_column_pixel_widths()
        self._sync_dimension_controls()
        self.tableChanged.emit()

    def insert_row(self, *, after=True):
        rows = self.table.rowCount()
        if rows >= MAX_ROWS:
            return
        cur_r, cur_c = self._current_rc()
        pos = min(rows, cur_r + 1) if after else cur_r
        self._syncing = True
        try:
            self.table.insertRow(pos)
            self._row_heights.insert(pos, 40)
            for c in range(self.table.columnCount()):
                self.table.setItem(pos, c, QTableWidgetItem(''))
            self._update_headers()
        finally:
            self._syncing = False
        self._apply_row_pixel_heights()
        self._refresh_visual_styles()
        self.table.setCurrentCell(pos, cur_c)
        self._sync_dimension_controls()

    def remove_row(self):
        rows = self.table.rowCount()
        if rows <= MIN_ROWS:
            return
        cur_r, cur_c = self._current_rc()
        self._syncing = True
        try:
            self.table.removeRow(cur_r)
            if cur_r < len(self._row_heights):
                del self._row_heights[cur_r]
            self._update_headers()
        finally:
            self._syncing = False
        nxt_r = min(cur_r, self.table.rowCount() - 1)
        self._apply_row_pixel_heights()
        self._refresh_visual_styles()
        self.table.setCurrentCell(nxt_r, cur_c)
        self._sync_dimension_controls()

    def insert_column(self, *, after=True):
        cols = self.table.columnCount()
        if cols >= MAX_COLS:
            return
        cur_r, cur_c = self._current_rc()
        pos = min(cols, cur_c + 1) if after else cur_c
        self._syncing = True
        try:
            self.table.insertColumn(pos)
            self._col_widths.insert(pos, 100.0 / (cols + 1))
            self._col_aligns.insert(pos, 'left')
            for r in range(self.table.rowCount()):
                self.table.setItem(r, pos, QTableWidgetItem(''))
            self._update_headers()
        finally:
            self._syncing = False
        self._apply_column_pixel_widths()
        self._refresh_visual_styles()
        self.table.setCurrentCell(cur_r, pos)
        self._sync_dimension_controls()

    def remove_column(self):
        cols = self.table.columnCount()
        if cols <= MIN_COLS:
            return
        cur_r, cur_c = self._current_rc()
        self._syncing = True
        try:
            self.table.removeColumn(cur_c)
            if cur_c < len(self._col_widths):
                del self._col_widths[cur_c]
            if cur_c < len(self._col_aligns):
                del self._col_aligns[cur_c]
            self._update_headers()
        finally:
            self._syncing = False
        nxt_c = min(cur_c, self.table.columnCount() - 1)
        self._apply_column_pixel_widths()
        self._refresh_visual_styles()
        self.table.setCurrentCell(cur_r, nxt_c)
        self._sync_dimension_controls()

    def clear_cells(self):
        self._syncing = True
        try:
            for r in range(self.table.rowCount()):
                for c in range(self.table.columnCount()):
                    item = self._ensure_item(r, c)
                    item.setText('')
                    meta = item.data(Qt.ItemDataRole.UserRole)
                    if isinstance(meta, dict):
                        item.setData(Qt.ItemDataRole.UserRole, {'html': '', 'align': meta.get('align', '')})
            self.cell_input.clear()
        finally:
            self._syncing = False
        self.tableChanged.emit()

    def reset(self):
        self.set_data(default_table_data(3, 3))

    def has_content(self):
        if self.caption_input.text().strip():
            return True
        for r in range(self.table.rowCount()):
            for c in range(self.table.columnCount()):
                item = self.table.item(r, c)
                if item is not None and item.text().strip():
                    return True
        return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._syncing:
            self._apply_column_pixel_widths()

    def set_data(self, data=None):
        payload = copy.deepcopy(data) if isinstance(data, dict) else default_table_data(3, 3)
        raw_cells = payload.get('cells') or []
        rows = max(MIN_ROWS, min(MAX_ROWS, int(payload.get('rows') or len(raw_cells) or 3)))
        cols = max(
            MIN_COLS,
            min(
                MAX_COLS,
                int(
                    payload.get('cols')
                    or max((len(r) for r in raw_cells if isinstance(r, list)), default=3)
                ),
            ),
        )
        self._col_widths = _normalise_col_widths(payload.get('col_widths') or [], cols)
        raw_h = list(payload.get('row_heights') or [])
        self._row_heights = [
            max(MIN_ROW_H, min(MAX_ROW_H, int(raw_h[r]))) if r < len(raw_h) else (36 if r == 0 else 38)
            for r in range(rows)
        ]
        raw_align = list(payload.get('align') or [])
        self._col_aligns = [
            (str(raw_align[c]) if c < len(raw_align) and str(raw_align[c]) in ('left', 'center', 'right') else 'left')
            for c in range(cols)
        ]

        self._syncing = True
        try:
            self.table.setRowCount(rows)
            self.table.setColumnCount(cols)
            for r in range(rows):
                row_data = raw_cells[r] if r < len(raw_cells) and isinstance(raw_cells[r], list) else []
                for c in range(cols):
                    cell = row_data[c] if c < len(row_data) else ''
                    if isinstance(cell, dict):
                        text = str(cell.get('text') or '')
                        html = str(cell.get('html') or '')
                        c_align = str(cell.get('align') or '')
                    else:
                        text, html, c_align = str(cell or ''), '', ''
                    item = QTableWidgetItem(text)
                    if html or c_align in ('left', 'center', 'right'):
                        item.setData(Qt.ItemDataRole.UserRole, {
                            'html': html,
                            'align': c_align if c_align in ('left', 'center', 'right') else '',
                        })
                    self.table.setItem(r, c, item)
            self._update_headers()
            self.header_row_cb.setChecked(bool(payload.get('header_row', True)))
            self.header_col_cb.setChecked(bool(payload.get('header_col', False)))
            self.zebra_cb.setChecked(bool(payload.get('zebra', False)))
            self.rtl_cb.setChecked(bool(payload.get('rtl', False)))
            border_val = str(payload.get('borders') or 'grid')
            b_idx = max(0, self.borders_combo.findData(border_val))
            self.borders_combo.setCurrentIndex(b_idx)
            self.caption_input.setText(str(payload.get('caption') or ''))
        finally:
            self._syncing = False

        self._apply_column_pixel_widths()
        self._apply_row_pixel_heights()
        self._refresh_visual_styles()
        self.table.setCurrentCell(0, 0)
        self._sync_dimension_controls()

    def get_data(self):
        rows = self.table.rowCount()
        cols = self.table.columnCount()
        cells = []
        for r in range(rows):
            row_cells = []
            for c in range(cols):
                item = self.table.item(r, c)
                text = item.text() if item is not None else ''
                meta = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
                html = str(meta.get('html') or '') if isinstance(meta, dict) else ''
                c_align = str(meta.get('align') or '') if isinstance(meta, dict) else ''
                row_cells.append({
                    'text': text,
                    'html': html,
                    'align': c_align if c_align in ('left', 'center', 'right') else '',
                })
            cells.append(row_cells)
        return {
            'rows': rows,
            'cols': cols,
            'header_row': self.header_row_cb.isChecked(),
            'header_col': self.header_col_cb.isChecked(),
            'borders': self.borders_combo.currentData() or 'grid',
            'zebra': self.zebra_cb.isChecked(),
            'rtl': self.rtl_cb.isChecked(),
            'caption': self.caption_input.text().strip(),
            'col_widths': _normalise_col_widths(self._col_widths, cols),
            'row_heights': [
                max(MIN_ROW_H, min(MAX_ROW_H, int(self._row_heights[r])))
                if r < len(self._row_heights)
                else 38
                for r in range(rows)
            ],
            'align': [
                self._col_aligns[c] if c < len(self._col_aligns) else 'left'
                for c in range(cols)
            ],
            'cells': cells,
        }
