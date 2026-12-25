"""Paperify: an offline, printable test builder."""
import base64
import copy
import os
import random
import re
import sys
from pathlib import Path
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QIcon, QImage, QKeySequence, QPixmap,
    QShortcut, QStandardItem, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (QApplication, QWidget, QMainWindow, QVBoxLayout, QHBoxLayout,
    QLabel, QTextEdit, QPushButton, QComboBox, QTreeWidget, QTreeWidgetItem, QMessageBox,
    QLineEdit, QSpinBox, QFormLayout, QGroupBox, QFileDialog, QDialog, QDialogButtonBox,
    QAbstractItemView, QSplitter, QListWidget, QCheckBox, QInputDialog,
    QStackedWidget, QButtonGroup, QGridLayout, QFrame, QScrollArea, QSizePolicy, QMenu,
    QSpacerItem, QToolButton)
from .storage import (
    EXAM_FILE_EXT,
    Library,
    export_exam_json,
    import_csv,
    import_exam_json,
    sanitize_exam_filename,
)
from .document import (
    COUNTING_SYMBOLS,
    FIXED_SCHOOL_NAME,
    body_edit_matches_outline,
    body_key,
    bundled_school_logo,
    counting_symbol_icon,
    exam_total_marks,
    export_pdf,
    extract_rich_lines,
    is_android,
    is_branding_locked,
    iter_sections,
    make_answer_key_document,
    make_document,
    normalize_question_type,
    read_file_bytes,
    register_brand_font,
    register_urdu_font,
    running_document,
    section_at,
    section_total_marks,
    set_rich_lines,
)
from .paper_editor import PaperEditor
from .layout_editor import ImageLayout
from .activity_layout import ActivityGridCanvas
from .equations import EquationDialog, image_to_base64
from .mobile import (
    MobileExportDialog,
    android_export_dir,
    bind_auto_grow_editor,
    configure_mobile_combo,
    enable_touch_scroll,
    fit_mobile_dialog,
    make_mobile_card,
    make_nav_icon,
)
from .question_widgets import (
    BlankStatementsEditor,
    CircleTickListEditor,
    DrawBoxesVisualEditor,
    LiveQuestionPreview,
    MatchPairsEditor,
    McqOptionListEditor,
    OrderingListEditor,
    PillSelector,
    TracingRowsEditor,
    TrueFalseListEditor,
    WordBankChipsBar,
    WordsListEditor,
)
from .table_editor import TableQuestionEditor

TYPE_GROUPS = (
    ('Written & Reading', (
        'Short/Long Question',
        'Fill in the blanks',
        'Comprehension / Sub-questions',
        'Words / Sentences',
    )),
    ('Objective & Selection', (
        'Multiple choice',
        'True / False',
        'Match Columns',
        'Circle / tick',
        'Ordering / sorting',
    )),
    ('Visual, Data & Primary', (
        'Table',
        'Activity / Clocks',
        'Tracing / handwriting',
        'Draw / colour',
        'Counting',
    )),
)
TYPES = [t for _group, items in TYPE_GROUPS for t in items]
STYLES = ['None', 'Lines', 'Four-line English', 'Blank space', 'Box']
OUTER_ANSWER_TYPES = frozenset({'Short/Long Question', 'Fill in the blanks'})
BLANK_BUTTON_TYPES = frozenset({'Short/Long Question', 'Fill in the blanks', 'Comprehension / Sub-questions'})
PRIMARY_PROMPT_TYPES = frozenset({'Short/Long Question', 'Multiple choice'})
PROMPT_LABELS = {
    'Short/Long Question': 'Question',
    'Multiple choice': 'Question stem',
    'Fill in the blanks': 'Heading / prompt (optional)',
    'Comprehension / Sub-questions': 'Heading / instruction (optional)',
    'Words / Sentences': 'Instruction',
    'True / False': 'Heading / instruction (optional)',
    'Match Columns': 'Heading / instruction (optional)',
    'Circle / tick': 'Heading / instruction (optional)',
    'Ordering / sorting': 'Heading / instruction (optional)',
    'Table': 'Instruction above table (optional)',
    'Activity / Clocks': 'Instruction',
    'Tracing / handwriting': 'Heading / instruction (optional)',
    'Draw / colour': 'Drawing instruction',
    'Counting': 'Heading / instruction (optional)',
}
PROMPT_PLACEHOLDERS = {
    'Short/Long Question': 'Write your question here — English, اردو, or both',
    'Fill in the blanks': 'Optional heading (defaults to "Fill in the blanks:") — or put ___ directly here',
    'Comprehension / Sub-questions': 'Optional heading (defaults to "Read the passage…" or "Answer the following parts:")',
    'Words / Sentences': 'Instruction, e.g. "Make sentences using the following words:"',
    'Multiple choice': 'Write the question stem here — English, اردو, or equations',
    'True / False': 'Optional heading (defaults to "Write True or False:")',
    'Match Columns': 'Optional heading (defaults to "Match Column A with Column B:")',
    'Circle / tick': 'Optional heading (defaults to "Circle or tick the correct option:")',
    'Ordering / sorting': 'Optional heading (defaults to "Arrange or sort the items below:")',
    'Table': 'Optional instruction above the table',
    'Activity / Clocks': 'Instruction, e.g. "Write the time shown on each clock:"',
    'Tracing / handwriting': 'Optional heading (defaults to "Trace and write neatly:")',
    'Draw / colour': 'Instruction, e.g. "Draw and colour a plant:"',
    'Counting': 'Optional heading (defaults to "Count the objects and write the number:")',
}
ITEM_DATA_ROLE = Qt.ItemDataRole.UserRole
ITEM_KIND_ROLE = Qt.ItemDataRole.UserRole + 1
ITEM_PATH_ROLE = Qt.ItemDataRole.UserRole + 2

def _as_path(value):
    if value is None:
        return None
    if isinstance(value, int):
        return (value,)
    return tuple(int(i) for i in value)

def blank_exam():
    return {'school':'', 'test':'Untitled test', 'code':'', 'session':'', 'paper_date':'', 'syllabus':'', 'class':'', 'subject':'', 'time':'', 'marks':'', 'instructions':'', 'sections':[]}

class SectionDialog(QDialog):
    def __init__(self, parent, section=None, parent_choices=None, default_parent=None):
        super().__init__(parent); self.setWindowTitle('Section details')
        mobile = is_android()
        if mobile:
            fit_mobile_dialog(self, parent, max_width=460, height_ratio=0.78)
        else:
            self.setMinimumWidth(420)
        section = section or {}; layout = QVBoxLayout(self)
        if mobile:
            layout.setContentsMargins(10, 10, 10, 10); layout.setSpacing(8)
        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        if mobile:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            form.setVerticalSpacing(8)
        content_layout.addLayout(form)
        urdu_font = getattr(parent, 'urdu_ui_font', self.font())
        self.name = QLineEdit(section.get('name','')); self.name.setFont(urdu_font); self.name.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.name.setPlaceholderText('e.g. English, Mathematics, Section A, Part I')
        self.parent_combo = QComboBox()
        for label, path in (parent_choices or [('(Top level)', None)]):
            self.parent_combo.addItem(label, _as_path(path))
        if mobile:
            configure_mobile_combo(self.parent_combo)
        target_parent = _as_path(default_parent)
        for idx in range(self.parent_combo.count()):
            if _as_path(self.parent_combo.itemData(idx)) == target_parent:
                self.parent_combo.setCurrentIndex(idx)
                break
        self.desc = QLineEdit(section.get('desc','')); self.desc.setFont(urdu_font); self.desc.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.desc.setPlaceholderText('Optional instructions for this subject or section')
        self.marks = QSpinBox(); self.marks.setRange(0,1000); self.marks.setValue(int(section.get('marks_per_q',1)))
        self.count = QSpinBox(); self.count.setRange(0,1000); self.count.setValue(int(section.get('attempt_count',1)))
        self.is_subject = QCheckBox('Subject / major part banner' if mobile else 'Subject / major part banner (for multi-subject papers)')
        self.is_subject.setChecked(bool(section.get('is_subject', False)))
        self.page_break = QCheckBox('Start on a new page' if mobile else 'Start this subject/section on a new page')
        self.page_break.setChecked(bool(section.get('page_break', False)))
        self.continue_numbering = QCheckBox('Continue question numbering from previous section')
        self.continue_numbering.setChecked(bool(section.get('continue_numbering', False)))
        for label, widget in [
            ('Title', self.name),
            ('Parent section', self.parent_combo),
            ('Instructions', self.desc),
            ('Marks per question', self.marks),
            ('Questions to attempt', self.count),
        ]:
            form.addRow(label, widget)
        if mobile:
            content_layout.addWidget(self.is_subject)
            content_layout.addWidget(self.page_break)
            content_layout.addWidget(self.continue_numbering)
        else:
            form.addRow('', self.is_subject)
            form.addRow('', self.page_break)
            form.addRow('', self.continue_numbering)
        tip = QLabel('Tip: Set marks to 0 on a parent/subject section to automatically sum marks from its subsections.')
        tip.setWordWrap(True); tip.setObjectName('subtle'); content_layout.addWidget(tip)
        if mobile:
            content_layout.addStretch()
            scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(content_widget)
            enable_touch_scroll(scroll)
            layout.addWidget(scroll, 1)
        else:
            layout.addWidget(content_widget)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
    def result_data(self):
        return {
            'name': self.name.text().strip() or 'Section',
            'desc': self.desc.text(),
            'marks_per_q': self.marks.value(),
            'attempt_count': self.count.value(),
            'is_subject': self.is_subject.isChecked(),
            'page_break': self.page_break.isChecked(),
            'continue_numbering': self.continue_numbering.isChecked(),
        }
    def parent_path(self):
        return _as_path(self.parent_combo.currentData())

class SchoolBrandingDialog(QDialog):
    def __init__(self, parent, branding):
        super().__init__(parent)
        self.setWindowTitle('School branding'); self.resize(480, 380)
        self.logo = branding.get('school_logo', '')
        layout = QVBoxLayout(self)
        help_text = QLabel('Save a school name and logo for new papers. Saving also applies them to the paper currently open.')
        help_text.setWordWrap(True); layout.addWidget(help_text)
        form = QFormLayout(); layout.addLayout(form)
        self.name = QLineEdit(branding.get('school', '')); self.name.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        form.addRow('School name', self.name)
        self.preview = QLabel(); self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter); self.preview.setMinimumHeight(110)
        layout.addWidget(self.preview)
        row = QHBoxLayout(); layout.addLayout(row)
        choose = QPushButton('Choose logo'); choose.clicked.connect(self.choose_logo); row.addWidget(choose)
        remove = QPushButton('Remove logo'); remove.clicked.connect(self.remove_logo); row.addWidget(remove)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
        self.update_preview()

    def update_preview(self):
        image = QImage()
        if self.logo:
            try: image = QImage.fromData(base64.b64decode(self.logo, validate=True))
            except (ValueError, TypeError): pass
        if image.isNull(): self.preview.clear(); self.preview.setText('No logo selected')
        else: self.preview.setPixmap(QPixmap.fromImage(image).scaled(180, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def choose_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Choose school logo', '', 'Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if not path: return
        try:
            data = read_file_bytes(path)
            if QImage.fromData(data).isNull(): raise ValueError('Unsupported or invalid image')
            self.logo = base64.b64encode(data).decode('ascii'); self.update_preview()
        except (OSError, ValueError) as exc: QMessageBox.critical(self, 'Could not load logo', str(exc))

    def remove_logo(self): self.logo = ''; self.update_preview()
    def branding(self): return {'school': self.name.text().strip(), 'school_logo': self.logo}

class App(QMainWindow):
    def __init__(self):
        super().__init__()
        self._android = is_android()
        self._branding_locked = is_branding_locked()
        self._preview_dirty = True
        self._pending_paper_key = None
        self._mobile_scroll_areas = []
        self._kb_spacers = []
        self.library = Library(); self.exam = blank_exam(); self.exam_id = None; self.loading = False; self.edit_item = None; self.image = ''
        self.urdu_ui_font = QFont(register_urdu_font(), 13)
        self.setWindowTitle('Paperify')
        if not self._android:
            self.resize(1280, 850)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(500); self.timer.timeout.connect(self.persist)
        self._paper_edit_timer = QTimer(self); self._paper_edit_timer.setSingleShot(True); self._paper_edit_timer.setInterval(250); self._paper_edit_timer.timeout.connect(self._flush_paper_edit)
        self.build_ui()
        if self._android:
            self._connect_mobile_keyboard()
        self.restore_last_exam()

    def _connect_mobile_keyboard(self):
        im = QGuiApplication.inputMethod()
        if im is not None:
            im.visibleChanged.connect(self._adjust_for_keyboard)
            im.keyboardRectangleChanged.connect(self._adjust_for_keyboard)
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._ensure_focus_visible)

    def _disconnect_mobile_keyboard(self):
        im = QGuiApplication.inputMethod()
        if im is not None:
            for sig in (im.visibleChanged, im.keyboardRectangleChanged):
                try:
                    sig.disconnect(self._adjust_for_keyboard)
                except (RuntimeError, TypeError):
                    pass
        app = QApplication.instance()
        if app is not None:
            try:
                app.focusChanged.disconnect(self._ensure_focus_visible)
            except (RuntimeError, TypeError):
                pass

    def _adjust_for_keyboard(self):
        im = QGuiApplication.inputMethod()
        pad = 0
        if im is not None and im.isVisible():
            kb_rect = im.keyboardRectangle()
            if kb_rect.height() > 0:
                pad = max(0, min(int(kb_rect.height()), max(120, self.height() // 2)))
        for spacer, layout in self._kb_spacers:
            spacer.changeSize(0, pad, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            layout.invalidate()
        if pad > 0:
            QTimer.singleShot(60, self._ensure_focus_visible)

    def _ensure_focus_visible(self, *_args):
        focused = QApplication.focusWidget()
        if focused is None:
            return
        for area in self._mobile_scroll_areas:
            if area.isVisible() and area.isAncestorOf(focused):
                area.ensureWidgetVisible(focused, 12, 64)
                break

    def _set_mobile_paper_editable(self, editable):
        if not self._android:
            return
        if not editable:
            self._flush_paper_edit()
        self.preview.setReadOnly(not editable)
        self.preview.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextEditorInteraction
            if editable
            else Qt.TextInteractionFlag.NoTextInteraction
        )
        if hasattr(self, 'preview_toolbar_widget'):
            self.preview_toolbar_widget.setVisible(editable)
        if hasattr(self, 'mobile_edit_paper_btn'):
            self.mobile_edit_paper_btn.blockSignals(True)
            self.mobile_edit_paper_btn.setChecked(editable)
            self.mobile_edit_paper_btn.setText('Done' if editable else 'Edit text')
            self.mobile_edit_paper_btn.blockSignals(False)
        self.update_paper_hint()

    def build_ui(self):
        root = QWidget(); root.setObjectName('appRoot'); self.setCentralWidget(root)
        outer = QVBoxLayout(root); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)

        header = QFrame(); header.setObjectName('header'); top = QHBoxLayout(header)
        if self._android:
            top.setContentsMargins(10, 8, 10, 8); top.setSpacing(8)
        else:
            top.setContentsMargins(24, 14, 24, 14); top.setSpacing(12)
        brand = QLabel('PAPERIFY'); brand.setObjectName('brand')
        divider = QLabel(' / '); divider.setObjectName('mutedHeader')
        self.header_title = QLabel('Untitled test'); self.header_title.setObjectName('headerTitle')
        self.status = QLabel('Saved locally'); self.status.setObjectName('saveStatus')

        file_button = QPushButton('' if self._android else 'File')
        file_button.setObjectName('headerIconButton' if self._android else 'headerButton')
        file_menu = QMenu(file_button)
        file_button.setMenu(file_menu)
        file_menu.addAction('New paper', self.new_exam)
        file_menu.addAction('Open library…', self.open_library)
        self.recent_menu = file_menu.addMenu('Recent papers')
        self.recent_menu.aboutToShow.connect(self.populate_recent)
        file_menu.addSeparator()
        save_action = file_menu.addAction('Save paper', self.save_paper)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.addAction(save_action)
        file_menu.addAction('Duplicate paper', self.duplicate_exam)
        file_menu.addSeparator()
        file_menu.addAction('Export paper (.paperify.json)…', self.export_json)
        file_menu.addAction('Import paper (.paperify.json)…', self.import_json)
        file_menu.addAction('Import CSV…', self.import_old)
        file_menu.addSeparator()
        file_menu.addAction('Export Answer Key PDF…', self.export_answer_key)

        export_button = QPushButton('PDF' if self._android else 'Export PDF')
        export_button.setObjectName('headerPdfButton' if self._android else 'primaryButton')
        export_button.clicked.connect(self.export)

        if self._android:
            file_button.setIcon(make_nav_icon('menu', '#f1f5f9', 20))
            file_button.setFixedSize(42, 42)
            file_button.setToolTip('File menu')
            top.addWidget(file_button)

            title_stack = QVBoxLayout()
            title_stack.setContentsMargins(0, 0, 0, 0)
            title_stack.setSpacing(0)
            brand_row = QHBoxLayout()
            brand_row.setContentsMargins(0, 0, 0, 0)
            brand_row.setSpacing(6)
            brand_row.addWidget(brand)
            self.status.setObjectName('mobileSaveBadge')
            self.status.setText('Saved')
            brand_row.addWidget(self.status)
            brand_row.addStretch()
            title_stack.addLayout(brand_row)
            self.header_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            title_stack.addWidget(self.header_title)
            top.addLayout(title_stack, 1)

            divider.hide()
            export_button.setIcon(make_nav_icon('pdf', '#0f2947', 17))
            top.addWidget(export_button)
        else:
            top.addWidget(brand)
            top.addWidget(file_button)
            top.addWidget(divider)
            top.addWidget(self.header_title, 1)
            top.addWidget(self.status)
            top.addWidget(export_button)
        outer.addWidget(header)

        self.navigation = QButtonGroup(self)
        self._mobile_nav_meta = {}
        mobile_nav = None
        if self._android:
            mobile_nav = QFrame(); mobile_nav.setObjectName('mobileNav')
            nav_row = QHBoxLayout(mobile_nav); nav_row.setContentsMargins(8, 6, 8, 8); nav_row.setSpacing(6)
            for index, label, icon_name in (
                (3, 'Outline', 'outline'),
                (0, 'Details', 'details'),
                (1, 'Question', 'question'),
                (2, 'Paper', 'paper'),
            ):
                button = QToolButton()
                button.setObjectName('mobileNavButton')
                button.setText(label)
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                button.setCheckable(True)
                button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                button.setIcon(make_nav_icon(icon_name, '#64748b', 22))
                self.navigation.addButton(button, index)
                self._mobile_nav_meta[index] = (button, icon_name)
                nav_row.addWidget(button, 1)
            self.navigation.button(0).setChecked(True)
            self._sync_mobile_nav_icons(0)

        sidebar = QFrame(); sidebar.setObjectName('mobileOutlinePage' if self._android else 'sidebar'); side = QVBoxLayout(sidebar)
        if self._android:
            side.setContentsMargins(12, 12, 12, 12); side.setSpacing(10)
        else:
            side.setContentsMargins(20, 22, 20, 20); side.setSpacing(10)
            for index, label in enumerate(('Paper details', 'Question editor', 'Paper editor')):
                button = QPushButton(label)
                button.setObjectName('navigation')
                button.setCheckable(True)
                self.navigation.addButton(button, index)
                side.addWidget(button)
            self.navigation.button(0).setChecked(True)
            side.addSpacing(14)

        title = QLabel('Paper outline'); title.setObjectName('pageHeading' if self._android else 'sectionHeading')
        self.outline_summary = QLabel(); self.outline_summary.setObjectName('pillBadge' if self._android else 'subtle')
        self.tree = QTreeWidget(); self.tree.setFont(self.urdu_ui_font); self.tree.setHeaderHidden(True); self.tree.setIndentation(18)
        if self._android:
            self.tree.setObjectName('mobileTree')
            # Avoid touch drags triggering accidental drag-and-drop instead of scrolling.
            self.tree.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)
            self.tree.setExpandsOnDoubleClick(False)
            enable_touch_scroll(self.tree)
        else:
            self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove); self.tree.setDefaultDropAction(Qt.DropAction.MoveAction)
            self.tree.model().rowsMoved.connect(self.tree_moved)
        self.tree.itemDoubleClicked.connect(self.select_item)
        self.tree.itemSelectionChanged.connect(self.update_outline_actions)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_outline_context_menu)
        self.outline_hint = QLabel(); self.outline_hint.setWordWrap(True); self.outline_hint.setObjectName('subtle')
        add = QPushButton('+ Section'); add.clicked.connect(self.add_section)
        self.add_subsection_btn = QPushButton('+ Sub' if self._android else '+ Subsection'); self.add_subsection_btn.clicked.connect(self.add_subsection)
        self.edit_outline = QPushButton('Edit'); self.edit_outline.clicked.connect(self.edit_selected)
        self.dup_outline = QPushButton('Copy' if self._android else 'Duplicate'); self.dup_outline.clicked.connect(self.duplicate_selected)
        self.up_outline = QPushButton('↑'); self.up_outline.setToolTip('Move up'); self.up_outline.clicked.connect(lambda: self.move_selected(-1))
        self.down_outline = QPushButton('↓'); self.down_outline.setToolTip('Move down'); self.down_outline.clicked.connect(lambda: self.move_selected(1))
        self.delete_outline = QPushButton('Delete'); self.delete_outline.clicked.connect(self.delete_item)
        new_question = QPushButton('+ New question'); new_question.setObjectName('primaryButton' if self._android else 'secondaryButton'); new_question.clicked.connect(self.start_question)

        if self._android:
            outline_top = QVBoxLayout()
            outline_top.setSpacing(4)
            outline_top.addWidget(title)
            badge_row = QHBoxLayout()
            badge_row.setContentsMargins(0, 0, 0, 0)
            badge_row.addWidget(self.outline_summary)
            badge_row.addStretch()
            outline_top.addLayout(badge_row)
            side.addLayout(outline_top)

            tree_card, tree_card_layout = make_mobile_card()
            tree_card_layout.setContentsMargins(8, 8, 8, 8)
            tree_card_layout.addWidget(self.tree, 1)
            side.addWidget(tree_card, 1)

            self.outline_hint.setContentsMargins(2, 0, 2, 0)
            side.addWidget(self.outline_hint)

            self.delete_outline.setObjectName('dangerButton')
            add.setIcon(make_nav_icon('plus', '#143c79', 16))
            self.edit_outline.setIcon(make_nav_icon('edit', '#1e293b', 16))
            self.delete_outline.setIcon(make_nav_icon('trash', '#b91c1c', 16))
            new_question.setIcon(make_nav_icon('plus', '#ffffff', 18))

            actions_grid = QGridLayout(); actions_grid.setSpacing(8)
            actions_grid.addWidget(add, 0, 0)
            actions_grid.addWidget(self.add_subsection_btn, 0, 1)
            actions_grid.addWidget(self.edit_outline, 1, 0)
            actions_grid.addWidget(self.dup_outline, 1, 1)
            actions_grid.addWidget(self.up_outline, 2, 0)
            actions_grid.addWidget(self.down_outline, 2, 1)
            actions_grid.addWidget(self.delete_outline, 3, 0, 1, 2)
            side.addLayout(actions_grid)
            side.addWidget(new_question)
        else:
            side.addWidget(title)
            side.addWidget(self.outline_summary)
            side.addWidget(self.tree, 1)
            side.addWidget(self.outline_hint)
            actions = QHBoxLayout(); side.addLayout(actions)
            actions.addWidget(add)
            actions.addWidget(self.add_subsection_btn)
            actions2 = QHBoxLayout(); side.addLayout(actions2)
            actions2.addWidget(self.edit_outline)
            actions2.addWidget(self.dup_outline)
            actions2.addWidget(self.delete_outline)
            actions3 = QHBoxLayout(); side.addLayout(actions3)
            actions3.addWidget(self.up_outline)
            actions3.addWidget(self.down_outline)
            side.addWidget(new_question)

        self.tabs = QStackedWidget()
        self.navigation.idClicked.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(
            lambda index: (
                self.navigation.button(index).setChecked(True) if self.navigation.button(index) else None,
                self._sync_mobile_nav_icons(index) if self._android else None,
            )
        )
        if self._android:
            self._mobile_sidebar = sidebar
            outer.addWidget(self.tabs, 1)
            outer.addWidget(mobile_nav)
        else:
            split = QSplitter(Qt.Orientation.Horizontal); split.setChildrenCollapsible(False); outer.addWidget(split, 1)
            split.addWidget(sidebar)
            workspace = QWidget(); work = QVBoxLayout(workspace); work.setContentsMargins(28, 22, 28, 20); split.addWidget(workspace); split.setSizes([340, 860])
            work.addWidget(self.tabs)

        details_scroll = self.details_scroll = QScrollArea(); details_scroll.setWidgetResizable(True); details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        details = QWidget(); details_layout = QVBoxLayout(details)
        if self._android:
            details_layout.setContentsMargins(12, 12, 12, 18); details_layout.setSpacing(12)
        else:
            details_layout.setContentsMargins(18, 22, 18, 18)
        heading = QLabel('Paper details')
        heading.setObjectName('pageHeading')
        details_layout.addWidget(heading)
        if self._android and self._branding_locked:
            hero = QFrame(); hero.setObjectName('brandingHero')
            hero_row = QHBoxLayout(hero); hero_row.setContentsMargins(14, 12, 14, 12); hero_row.setSpacing(12)
            logo_wrap = QLabel(); logo_wrap.setObjectName('heroLogoWrap'); logo_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter); logo_wrap.setFixedSize(48, 52)
            logo_wrap.setPixmap(
                QPixmap.fromImage(bundled_school_logo()).scaled(
                    38, 44, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            hero_row.addWidget(logo_wrap)
            hero_text = QVBoxLayout(); hero_text.setSpacing(2)
            hero_eyebrow = QLabel('FIXED SCHOOL BRANDING'); hero_eyebrow.setObjectName('heroEyebrow')
            hero_name = QLabel(FIXED_SCHOOL_NAME); hero_name.setObjectName('heroTitle'); hero_name.setWordWrap(True)
            hero_text.addWidget(hero_eyebrow); hero_text.addWidget(hero_name)
            hero_row.addLayout(hero_text, 1)
            details_layout.addWidget(hero)
        self.fields = {}
        self.branding_button = None
        groups = (
            ('School and paper identity', [('school', 'School'), ('test', 'Test title'), ('code', 'Paper code'), ('session', 'Academic session')]),
            ('Exam details', [('class', 'Class'), ('subject', 'Subject'), ('time', 'Duration'), ('marks', 'Total marks'), ('paper_date', 'Paper date'), ('syllabus', 'Syllabus / coverage'), ('instructions', 'General instructions (optional)')]),
        )
        grid_cols = 1 if self._android else 2
        for group_title, fields in groups:
            if self._android:
                card, card_v = make_mobile_card(group_title)
                grid = QGridLayout()
                grid.setContentsMargins(0, 0, 0, 0)
                grid.setVerticalSpacing(6)
                card_v.addLayout(grid)
            else:
                card = QGroupBox(group_title)
                grid = QGridLayout(card)
                grid.setContentsMargins(16, 18, 16, 14)
            for i, (key, label) in enumerate(fields):
                field = QLineEdit()
                field.setFont(self.urdu_ui_font)
                field.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
                if key == 'school' and self._branding_locked:
                    field.setText(FIXED_SCHOOL_NAME)
                    field.setReadOnly(True)
                    field.setEnabled(False)
                if key == 'instructions':
                    field.setPlaceholderText('e.g. Attempt all questions. Use blue or black ink.')
                field.textChanged.connect(self.paper_details_changed)
                self.fields[key] = field
                caption = QLabel(label)
                caption.setObjectName('fieldLabel')
                caption.setBuddy(field)
                if self._android and key == 'school' and self._branding_locked:
                    caption.hide()
                    field.hide()
                    continue
                if key == 'instructions':
                    row = ((i + grid_cols - 1) // grid_cols) * 2
                    grid.addWidget(caption, row, 0, 1, grid_cols)
                    grid.addWidget(field, row + 1, 0, 1, grid_cols)
                    continue
                row, col = divmod(i, grid_cols)
                grid.addWidget(caption, row * 2, col)
                if key == 'marks':
                    marks_row = QHBoxLayout()
                    marks_row.setContentsMargins(0, 0, 0, 0)
                    marks_row.setSpacing(6)
                    marks_row.addWidget(field, 1)
                    auto_marks_btn = QPushButton('Auto')
                    auto_marks_btn.setToolTip('Sum total marks from sections and questions')
                    auto_marks_btn.clicked.connect(self.auto_fill_total_marks)
                    marks_row.addWidget(auto_marks_btn)
                    grid.addLayout(marks_row, row * 2 + 1, col)
                else:
                    grid.addWidget(field, row * 2 + 1, col)
                grid.setColumnStretch(col, 1)
            if fields[0][0] == 'school' and not (self._android and self._branding_locked):
                bottom_row = ((len(fields) + grid_cols - 1) // grid_cols) * 2
                if self._branding_locked:
                    badge = QWidget()
                    badge_row = QHBoxLayout(badge); badge_row.setContentsMargins(0, 4, 0, 0); badge_row.setSpacing(10)
                    logo_preview = QLabel()
                    logo_img = bundled_school_logo()
                    logo_preview.setPixmap(
                        QPixmap.fromImage(logo_img).scaled(
                            36, 44, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                        )
                    )
                    badge_row.addWidget(logo_preview)
                    locked_note = QLabel(f'Fixed school branding: {FIXED_SCHOOL_NAME}')
                    locked_note.setObjectName('subtle')
                    locked_note.setWordWrap(True)
                    badge_row.addWidget(locked_note, 1)
                    grid.addWidget(badge, bottom_row, 0, 1, grid_cols)
                else:
                    branding = QPushButton('School name and logo…')
                    branding.clicked.connect(self.edit_branding)
                    self.branding_button = branding
                    grid.addWidget(branding, bottom_row, 0, 1, grid_cols, Qt.AlignmentFlag.AlignLeft)
            details_layout.addWidget(card)
        details_layout.addStretch()
        if self._android:
            kb_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            details_layout.addItem(kb_spacer)
            self._kb_spacers.append((kb_spacer, details_layout))
            enable_touch_scroll(details_scroll)
            self._mobile_scroll_areas.append(details_scroll)
        details_scroll.setWidget(details)
        self.tabs.addWidget(details_scroll)

        self._dynamic_q_editors = []
        scroll = self.editor_scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        editor = QWidget(); ql = QVBoxLayout(editor)
        if self._android:
            ql.setContentsMargins(12, 12, 12, 18); ql.setSpacing(10)
        else:
            ql.setContentsMargins(12, 10, 14, 16); ql.setSpacing(10)

        # Compact header + desktop Live Preview toggle
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(8)
        self.editor_heading = QLabel('Create a question'); self.editor_heading.setObjectName('pageHeading')
        hdr_row.addWidget(self.editor_heading, 1)
        self.live_preview_toggle = None
        if not self._android:
            self.live_preview_toggle = QPushButton('Live preview')
            self.live_preview_toggle.setObjectName('subtleToggle')
            self.live_preview_toggle.setCheckable(True)
            self.live_preview_toggle.setChecked(True)
            self.live_preview_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.live_preview_toggle.setToolTip('Show or hide the live single-question paper preview')
            hdr_row.addWidget(self.live_preview_toggle)
        ql.addLayout(hdr_row)

        self.section = QComboBox(); self.kind = QComboBox()
        self._populate_kind_combo()
        self.kind.currentTextChanged.connect(self.update_type)
        if self._android:
            configure_mobile_combo(self.section)
            configure_mobile_combo(self.kind)
        else:
            for cb in (self.section, self.kind):
                cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                cb.setMinimumContentsLength(10)

        self.q_marks = QSpinBox(); self.q_marks.setRange(0, 100); self.q_marks.setValue(0)
        self.q_marks.setSpecialValueText('—')
        self.q_marks.setToolTip('Optional marks badge printed beside this question (0 = hide / use section marks)')
        self.q_marks.valueChanged.connect(self._schedule_live_preview)
        self.q_show_or = QCheckBox('Show OR')
        self.q_show_or.setToolTip('Print an "— OR —" separator before this question for alternative choices')
        self.q_show_or.toggled.connect(self._schedule_live_preview)
        self.q_page_break = QCheckBox('New page')
        self.q_page_break.setToolTip('Start this question on a new page')
        self.q_page_break.toggled.connect(self._schedule_live_preview)

        if self._android:
            setup_card, setup_v = make_mobile_card('Question setup')
            qform = QFormLayout()
            qform.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            qform.setVerticalSpacing(6)
            qform.addRow('Section', self.section)
            qform.addRow('Question type', self.kind)
            setup_v.addLayout(qform)
            qmeta_marks = QHBoxLayout(); qmeta_marks.setSpacing(8)
            qmeta_marks.addWidget(QLabel('Marks'))
            self.q_marks.setFixedWidth(74)
            qmeta_marks.addWidget(self.q_marks)
            qmeta_marks.addStretch()
            setup_v.addLayout(qmeta_marks)
            qmeta_flags = QHBoxLayout(); qmeta_flags.setSpacing(12)
            qmeta_flags.addWidget(self.q_show_or)
            qmeta_flags.addWidget(self.q_page_break)
            qmeta_flags.addStretch()
            setup_v.addLayout(qmeta_flags)
            ql.addWidget(setup_card)
        else:
            meta_card = QFrame(); meta_card.setObjectName('editorCard')
            mc_v = QVBoxLayout(meta_card); mc_v.setContentsMargins(12, 10, 12, 10); mc_v.setSpacing(8)
            row1 = QHBoxLayout(); row1.setSpacing(8)
            sec_lbl = QLabel('Section'); sec_lbl.setObjectName('fieldLabel')
            typ_lbl = QLabel('Type'); typ_lbl.setObjectName('fieldLabel')
            row1.addWidget(sec_lbl)
            row1.addWidget(self.section, 1)
            row1.addSpacing(6)
            row1.addWidget(typ_lbl)
            row1.addWidget(self.kind, 1)
            mc_v.addLayout(row1)
            row2 = QHBoxLayout(); row2.setSpacing(12)
            m_lbl = QLabel('Marks'); m_lbl.setObjectName('subtle')
            row2.addWidget(m_lbl)
            self.q_marks.setFixedWidth(70)
            row2.addWidget(self.q_marks)
            row2.addWidget(self.q_show_or)
            row2.addWidget(self.q_page_break)
            row2.addStretch()
            mc_v.addLayout(row2)
            ql.addWidget(meta_card)

        # Prompt card with compact inline formatting & equation toolbar
        self.prompt_label = QLabel('Question'); self.prompt_label.setObjectName('fieldLabel')
        self.insert_blank_btn = QPushButton('___')
        self.insert_blank_btn.setObjectName('formatButton')
        self.insert_blank_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.insert_blank_btn.setToolTip('Insert a blank line (________) at the cursor')
        self.insert_blank_btn.clicked.connect(self._insert_blank_marker)

        self.equation = ''
        self.equation_image = ''
        self.equation_button = QPushButton('∑ Eq')
        self.equation_button.setObjectName('formatButton')
        self.equation_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.equation_button.clicked.connect(self.edit_equation)
        self.equation_button.setToolTip('Insert a maths equation at the cursor (works in questions, MCQ options, matching columns, blanks, and sub-questions).')

        fmt_w = 36 if self._android else 30
        self.q_bold_btn = QPushButton('B'); self.q_bold_btn.setObjectName('formatButton'); self.q_bold_btn.setCheckable(True); self.q_bold_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus); self.q_bold_btn.setToolTip('Bold (Ctrl+B)'); self.q_bold_btn.setFixedWidth(fmt_w)
        self.q_italic_btn = QPushButton('I'); self.q_italic_btn.setObjectName('formatButton'); self.q_italic_btn.setCheckable(True); self.q_italic_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus); self.q_italic_btn.setToolTip('Italic (Ctrl+I)'); self.q_italic_btn.setFixedWidth(fmt_w)
        self.q_underline_btn = QPushButton('U'); self.q_underline_btn.setObjectName('formatButton'); self.q_underline_btn.setCheckable(True); self.q_underline_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus); self.q_underline_btn.setToolTip('Underline (Ctrl+U)'); self.q_underline_btn.setFixedWidth(fmt_w)
        self.q_bold_btn.setStyleSheet('font-weight: bold;')
        self.q_italic_btn.setStyleSheet('font-style: italic;')
        self.q_underline_btn.setStyleSheet('text-decoration: underline;')
        self.q_bold_btn.clicked.connect(lambda: self._apply_question_format('bold'))
        self.q_italic_btn.clicked.connect(lambda: self._apply_question_format('italic'))
        self.q_underline_btn.clicked.connect(lambda: self._apply_question_format('underline'))

        self.text = PaperEditor(); self.text.setFont(self.urdu_ui_font); self.text.setPlaceholderText('Write your question here — English, اردو, or both'); self.text.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.text.setMinimumHeight(92); self.text.setMaximumHeight(145)
        self.text.textChanged.connect(self._schedule_live_preview)
        self._active_q_editor = self.text

        if self._android:
            prompt_card, prompt_v = make_mobile_card()
            self.prompt_label.setWordWrap(True)
            prompt_v.addWidget(self.prompt_label)
            fmt_row = QHBoxLayout(); fmt_row.setContentsMargins(0, 0, 0, 0); fmt_row.setSpacing(6)
            fmt_row.addWidget(self.insert_blank_btn)
            fmt_row.addWidget(self.equation_button)
            fmt_row.addWidget(self.q_bold_btn)
            fmt_row.addWidget(self.q_italic_btn)
            fmt_row.addWidget(self.q_underline_btn)
            fmt_row.addStretch()
            prompt_v.addLayout(fmt_row)
            prompt_v.addWidget(self.text)
            ql.addWidget(prompt_card)
        else:
            text_header = QHBoxLayout(); text_header.setContentsMargins(0, 0, 0, 0); text_header.setSpacing(4)
            text_header.addWidget(self.prompt_label, 1)
            text_header.addWidget(self.insert_blank_btn)
            text_header.addWidget(self.equation_button)
            text_header.addWidget(self.q_bold_btn)
            text_header.addWidget(self.q_italic_btn)
            text_header.addWidget(self.q_underline_btn)
            prompt_card = QFrame(); prompt_card.setObjectName('editorCard')
            prompt_v = QVBoxLayout(prompt_card); prompt_v.setContentsMargins(12, 10, 12, 10); prompt_v.setSpacing(6)
            prompt_v.addLayout(text_header)
            prompt_v.addWidget(self.text)
            ql.addWidget(prompt_card)

        def _editor_card(title):
            if self._android:
                return make_mobile_card(title)
            card = QFrame(); card.setObjectName('editorCard')
            cv = QVBoxLayout(card); cv.setContentsMargins(12, 10, 12, 12); cv.setSpacing(8)
            heading = QLabel(title.upper()); heading.setObjectName('cardEyebrow')
            cv.addWidget(heading)
            return card, cv

        # Underlying canonical text editors for MCQ options / Match Col A & Col B
        self.extra_label = QLabel(); self.extra_label.setObjectName('fieldLabel')
        self.extra = PaperEditor(); self.extra.setFont(self.urdu_ui_font); self.extra.setPlaceholderText('One item per line — supports ∑ Eq or inline $LaTeX$'); self.extra.setMinimumHeight(90); self.extra.setMaximumHeight(145); self.extra.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.extra.textChanged.connect(self._schedule_live_preview)
        self.match_label = QLabel('Column B · one item per line'); self.match_label.setObjectName('fieldLabel')
        self.match = PaperEditor(); self.match.setFont(self.urdu_ui_font); self.match.setPlaceholderText('One item per line — supports ∑ Eq or inline $LaTeX$'); self.match.setMinimumHeight(90); self.match.setMaximumHeight(145); self.match.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.match.textChanged.connect(self._schedule_live_preview)
        self.options_card = None

        # --- 1. Multiple choice tailored workspace ---
        self.mcq_group, mcq_v = _editor_card('Multiple choice options')
        self.mcq_opts_row = QWidget()
        mcq_row_l = QVBoxLayout(self.mcq_opts_row)
        mcq_row_l.setContentsMargins(0, 0, 0, 0); mcq_row_l.setSpacing(6)
        self.mcq_mode_combo = QComboBox()
        self.mcq_mode_combo.addItem('Text options', 'text')
        self.mcq_mode_combo.addItem('Picture options', 'picture')
        self.mcq_mode_combo.currentIndexChanged.connect(self.update_mcq_mode)
        self.mcq_mode_combo.hide()
        self.mcq_mode_pills = PillSelector(self.mcq_mode_combo, ['Text options', 'Picture options'], mobile=self._android)

        self.mcq_cols = QComboBox()
        self.mcq_cols.addItem('Auto', 0)
        self.mcq_cols.addItem('1 column', 1)
        self.mcq_cols.addItem('2 columns', 2)
        self.mcq_cols.addItem('4 columns', 4)
        self.mcq_cols.currentIndexChanged.connect(self._schedule_live_preview)
        self.mcq_cols.hide()
        self.mcq_cols_pills = PillSelector(self.mcq_cols, ['Auto', '1 col', '2 cols', '4 cols'], mobile=self._android, max_per_row=4)

        self.shuffle_mcq_btn = QPushButton('Shuffle')
        self.shuffle_mcq_btn.setObjectName('subtleToggle')
        self.shuffle_mcq_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shuffle_mcq_btn.setToolTip('Randomly reorder the options')
        self.shuffle_mcq_btn.clicked.connect(lambda _checked=False: self.shuffle_mcq_options())

        if self._android:
            mcq_row_l.addWidget(self.mcq_mode_pills)
            m_cols_hdr = QHBoxLayout(); m_cols_hdr.setContentsMargins(0, 0, 0, 0); m_cols_hdr.setSpacing(6)
            c_lbl = QLabel('Columns'); c_lbl.setObjectName('subtle')
            m_cols_hdr.addWidget(c_lbl)
            m_cols_hdr.addStretch()
            m_cols_hdr.addWidget(self.shuffle_mcq_btn)
            mcq_row_l.addLayout(m_cols_hdr)
            mcq_row_l.addWidget(self.mcq_cols_pills)
        else:
            m_top = QHBoxLayout(); m_top.setContentsMargins(0, 0, 0, 0); m_top.setSpacing(6)
            m_top.addWidget(self.mcq_mode_pills, 1)
            m_top.addWidget(self.shuffle_mcq_btn)
            mcq_row_l.addLayout(m_top)
            m_cols = QHBoxLayout(); m_cols.setContentsMargins(0, 0, 0, 0); m_cols.setSpacing(6)
            c_lbl = QLabel('Columns:'); c_lbl.setObjectName('subtle')
            m_cols.addWidget(c_lbl)
            m_cols.addWidget(self.mcq_cols_pills)
            m_cols.addStretch()
            mcq_row_l.addLayout(m_cols)
        mcq_v.addWidget(self.mcq_opts_row)

        self.mcq_list_editor = McqOptionListEditor(
            self.extra,
            self.urdu_ui_font,
            register_editor_cb=self._register_rich_editor,
            mobile=self._android,
        )
        self.mcq_list_editor.answerKeyPicked.connect(self._mcq_answer_key_picked)
        self.mcq_list_editor.changed.connect(self._schedule_live_preview)
        self.mcq_list_editor.bulk_btn.toggled.connect(self._mcq_bulk_toggled)
        mcq_v.addWidget(self.mcq_list_editor)
        self.mcq_bulk_host = QWidget()
        self.mcq_bulk_layout = QVBoxLayout(self.mcq_bulk_host)
        self.mcq_bulk_layout.setContentsMargins(0, 0, 0, 0); self.mcq_bulk_layout.setSpacing(4)
        self.extra_label.hide()
        self.extra.hide()
        self.mcq_bulk_layout.addWidget(self.extra_label)
        self.mcq_bulk_layout.addWidget(self.extra)
        self.mcq_bulk_host.hide()
        mcq_v.addWidget(self.mcq_bulk_host)

        # Picture options sub-area inside Multiple choice card
        self.pic_choice_items = []
        self.pic_choice_group = QWidget()
        pc_v = QVBoxLayout(self.pic_choice_group); pc_v.setContentsMargins(0, 4, 0, 0); pc_v.setSpacing(6)
        pc_hdr = QHBoxLayout(); pc_hdr.setContentsMargins(0, 0, 0, 0)
        pc_help = QLabel('Click a letter badge to set the answer key. Rendered with circular (A)(B)(C)(D) badges.')
        pc_help.setObjectName('subtle'); pc_help.setWordWrap(True); pc_hdr.addWidget(pc_help, 1)
        pc_add_btn = QPushButton('+ Add picture'); pc_add_btn.setObjectName('secondaryButton'); pc_add_btn.clicked.connect(lambda _checked=False: self.add_picture_option())
        pc_hdr.addWidget(pc_add_btn)
        pc_v.addLayout(pc_hdr)
        self.pic_choice_rows_host = QWidget()
        self.pic_choice_rows_layout = QVBoxLayout(self.pic_choice_rows_host)
        self.pic_choice_rows_layout.setContentsMargins(0, 0, 0, 0); self.pic_choice_rows_layout.setSpacing(6)
        pc_v.addWidget(self.pic_choice_rows_host)
        mcq_v.addWidget(self.pic_choice_group)
        ql.addWidget(self.mcq_group)

        # --- 2. Match Columns tailored side-by-side workspace ---
        self.match_group, match_v = _editor_card('Match Columns (side by side)')
        self.match_titles_row = QWidget()
        mt_l = QGridLayout(self.match_titles_row)
        mt_l.setContentsMargins(0, 0, 0, 2); mt_l.setSpacing(6)
        self.match_col_a_title = QLineEdit(); self.match_col_a_title.setFont(self.urdu_ui_font)
        self.match_col_a_title.setPlaceholderText('Column A (optional)')
        self.match_col_a_title.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.match_col_a_title.textChanged.connect(self._schedule_live_preview)
        self.match_col_b_title = QLineEdit(); self.match_col_b_title.setFont(self.urdu_ui_font)
        self.match_col_b_title.setPlaceholderText('Column B (optional)')
        self.match_col_b_title.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.match_col_b_title.textChanged.connect(self._schedule_live_preview)
        ca_lbl = QLabel('Column A header'); ca_lbl.setObjectName('subtle')
        cb_lbl = QLabel('Column B header'); cb_lbl.setObjectName('subtle')
        mt_l.addWidget(ca_lbl, 0, 0); mt_l.addWidget(cb_lbl, 0, 1)
        mt_l.addWidget(self.match_col_a_title, 1, 0); mt_l.addWidget(self.match_col_b_title, 1, 1)
        match_v.addWidget(self.match_titles_row)

        self.match_pairs_editor = MatchPairsEditor(
            self.extra,
            self.match,
            self.urdu_ui_font,
            register_editor_cb=self._register_rich_editor,
            mobile=self._android,
        )
        self.match_pairs_editor.changed.connect(self._schedule_live_preview)
        match_v.addWidget(self.match_pairs_editor)
        self.match_bulk_host = QWidget()
        self.match_bulk_layout = QVBoxLayout(self.match_bulk_host)
        self.match_bulk_layout.setContentsMargins(0, 0, 0, 0); self.match_bulk_layout.setSpacing(4)
        self.match_bulk_a_layout = QVBoxLayout()
        self.match_bulk_a_layout.setContentsMargins(0, 0, 0, 0); self.match_bulk_a_layout.setSpacing(4)
        self.match_bulk_layout.addLayout(self.match_bulk_a_layout)
        self.match_bulk_layout.addWidget(self.match_label)
        self.match_bulk_layout.addWidget(self.match)
        self.match_bulk_host.hide()
        match_v.addWidget(self.match_bulk_host)
        self.match_pairs_editor.bulk_btn.toggled.connect(self._match_bulk_toggled)
        ql.addWidget(self.match_group)

        # --- 3. Fill in the blanks tailored workspace ---
        self.blanks_group, blanks_v = _editor_card('Fill in the blanks')
        wb_lbl = QLabel('Word bank (optional · separate with commas or new lines)'); wb_lbl.setObjectName('fieldLabel'); wb_lbl.setWordWrap(True); blanks_v.addWidget(wb_lbl)
        self.word_bank_input = PaperEditor(); self.word_bank_input.setFont(self.urdu_ui_font)
        self.word_bank_input.setPlaceholderText('e.g. sun, moon, stars, clouds')
        self.word_bank_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.word_bank_input.setMinimumHeight(46); self.word_bank_input.setMaximumHeight(82)
        self.word_bank_input.textChanged.connect(self._schedule_live_preview)
        blanks_v.addWidget(self.word_bank_input)
        self.word_bank_chips = WordBankChipsBar(self.word_bank_input, urdu_font=self.urdu_ui_font, mobile=self._android)
        blanks_v.addWidget(self.word_bank_chips)
        bi_lbl = QLabel('Blank statements (optional if blanks are in the heading above)'); bi_lbl.setObjectName('fieldLabel'); bi_lbl.setWordWrap(True); blanks_v.addWidget(bi_lbl)
        self.blank_items_input = PaperEditor(); self.blank_items_input.setFont(self.urdu_ui_font)
        self.blank_items_input.setPlaceholderText('e.g. The ___ rises in the east.')
        self.blank_items_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.blank_items_input.setMinimumHeight(84); self.blank_items_input.setMaximumHeight(145)
        self.blank_items_input.textChanged.connect(self._schedule_live_preview)
        self.blank_items_input.hide()
        self.blank_statements_editor = BlankStatementsEditor(
            self.blank_items_input,
            self.urdu_ui_font,
            register_editor_cb=self._register_rich_editor,
            mobile=self._android,
        )
        self.blank_statements_editor.changed.connect(self._schedule_live_preview)
        blanks_v.addWidget(self.blank_statements_editor)
        blanks_v.addWidget(self.blank_items_input)
        ql.addWidget(self.blanks_group)

        # --- 4. True / False tailored workspace ---
        self.tf_group, tf_v = _editor_card('True / False statements')
        tf_lbl = QLabel('Response style'); tf_lbl.setObjectName('subtle')
        self.tf_style_combo = QComboBox()
        self.tf_style_combo.addItem('Boxes (T / F)', 'boxes')
        self.tf_style_combo.addItem('Circles (True / False)', 'circles')
        self.tf_style_combo.addItem('Blank line', 'blank')
        self.tf_style_combo.currentIndexChanged.connect(self._schedule_live_preview)
        self.tf_style_combo.hide()
        self.tf_style_pills = PillSelector(self.tf_style_combo, ['T / F boxes', 'True / False circles', 'Blank line'], mobile=self._android)
        if self._android:
            tf_v.addWidget(tf_lbl)
            tf_v.addWidget(self.tf_style_pills)
        else:
            tf_row = QHBoxLayout(); tf_row.setSpacing(8)
            tf_row.addWidget(tf_lbl)
            tf_row.addWidget(self.tf_style_pills, 1)
            tf_v.addLayout(tf_row)
        self.tf_input = PaperEditor(); self.tf_input.setFont(self.urdu_ui_font)
        self.tf_input.setPlaceholderText('One statement per line…')
        self.tf_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.tf_input.setMinimumHeight(88); self.tf_input.setMaximumHeight(145)
        self.tf_input.textChanged.connect(self._schedule_live_preview)
        self.tf_input.hide()
        self.tf_list_editor = TrueFalseListEditor(
            self.tf_input,
            self.urdu_ui_font,
            register_editor_cb=self._register_rich_editor,
            mobile=self._android,
        )
        self.tf_list_editor.changed.connect(self._schedule_live_preview)
        tf_v.addWidget(self.tf_list_editor)
        tf_v.addWidget(self.tf_input)
        ql.addWidget(self.tf_group)

        # --- 5. Circle / tick tailored workspace ---
        self.ct_group, ct_v = _editor_card('Circle / tick choices')
        ct_lbl = QLabel('Mode'); ct_lbl.setObjectName('subtle')
        self.ct_mode_combo = QComboBox()
        self.ct_mode_combo.addItem('Circle the answer', 'circle')
        self.ct_mode_combo.addItem('Tick the checkbox', 'tick')
        self.ct_mode_combo.currentIndexChanged.connect(self._schedule_live_preview)
        self.ct_mode_combo.hide()
        self.ct_mode_pills = PillSelector(self.ct_mode_combo, ['Circle answer', 'Tick checkbox'], mobile=self._android)
        if self._android:
            ct_v.addWidget(ct_lbl)
            ct_v.addWidget(self.ct_mode_pills)
        else:
            ct_row = QHBoxLayout(); ct_row.setSpacing(8)
            ct_row.addWidget(ct_lbl)
            ct_row.addWidget(self.ct_mode_pills, 1)
            ct_v.addLayout(ct_row)
        self.ct_input = PaperEditor(); self.ct_input.setFont(self.urdu_ui_font)
        self.ct_input.setPlaceholderText('e.g. Vowels: a / b / e / k')
        self.ct_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.ct_input.setMinimumHeight(88); self.ct_input.setMaximumHeight(145)
        self.ct_input.textChanged.connect(self._schedule_live_preview)
        self.ct_input.hide()
        self.ct_list_editor = CircleTickListEditor(self.ct_input, self.urdu_ui_font, mobile=self._android)
        self.ct_list_editor.changed.connect(self._schedule_live_preview)
        ct_v.addWidget(self.ct_list_editor)
        ct_v.addWidget(self.ct_input)
        ql.addWidget(self.ct_group)

        # --- 6. Ordering / sorting tailored workspace ---
        self.order_group, order_v = _editor_card('Ordering / sorting')
        ord_lbl = QLabel('Layout'); ord_lbl.setObjectName('subtle')
        self.order_mode_combo = QComboBox()
        self.order_mode_combo.addItem('Number boxes beside items', 'boxes')
        self.order_mode_combo.addItem('Word bank + sequence lines', 'sequence')
        self.order_mode_combo.addItem('Sort into 2 categories', 'sort_two')
        self.order_mode_combo.currentIndexChanged.connect(self.update_order_mode)
        self.order_mode_combo.hide()
        self.order_mode_pills = PillSelector(self.order_mode_combo, ['Number boxes', 'Sequence lines', '2-column sort'], mobile=self._android)
        if self._android:
            order_v.addWidget(ord_lbl)
            order_v.addWidget(self.order_mode_pills)
        else:
            order_row = QHBoxLayout(); order_row.setSpacing(8)
            order_row.addWidget(ord_lbl)
            order_row.addWidget(self.order_mode_pills, 1)
            order_v.addLayout(order_row)
        self.sort_cols_widget = QWidget()
        sc_l = QGridLayout(self.sort_cols_widget); sc_l.setContentsMargins(0, 2, 0, 2); sc_l.setSpacing(6)
        self.sort_col_a_input = QLineEdit(); self.sort_col_a_input.setFont(self.urdu_ui_font); self.sort_col_a_input.setPlaceholderText('Category A (e.g. Living)')
        self.sort_col_b_input = QLineEdit(); self.sort_col_b_input.setFont(self.urdu_ui_font); self.sort_col_b_input.setPlaceholderText('Category B (e.g. Non-living)')
        self.sort_col_a_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.sort_col_b_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.sort_col_a_input.textChanged.connect(self._schedule_live_preview)
        self.sort_col_b_input.textChanged.connect(self._schedule_live_preview)
        sc_l.addWidget(QLabel('Category A'), 0, 0); sc_l.addWidget(QLabel('Category B'), 0, 1)
        sc_l.addWidget(self.sort_col_a_input, 1, 0); sc_l.addWidget(self.sort_col_b_input, 1, 1)
        order_v.addWidget(self.sort_cols_widget)
        self.order_input = PaperEditor(); self.order_input.setFont(self.urdu_ui_font)
        self.order_input.setPlaceholderText('One item per line…')
        self.order_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.order_input.setMinimumHeight(88); self.order_input.setMaximumHeight(145)
        self.order_input.textChanged.connect(self._schedule_live_preview)
        self.order_input.hide()
        self.order_list_editor = OrderingListEditor(self.order_input, self.urdu_ui_font, mobile=self._android)
        self.order_list_editor.changed.connect(self._schedule_live_preview)
        order_v.addWidget(self.order_list_editor)
        order_v.addWidget(self.order_input)
        ql.addWidget(self.order_group)

        # --- 7. Tracing / handwriting tailored workspace ---
        self.tracing_group, tr_v = _editor_card('Tracing / handwriting')
        tr_lbl = QLabel('Guide'); tr_lbl.setObjectName('subtle')
        self.trace_style_combo = QComboBox(); self.trace_style_combo.addItems(['Four-line English', 'Lines'])
        self.trace_style_combo.currentIndexChanged.connect(self._schedule_live_preview)
        self.trace_style_combo.hide()
        self.trace_style_pills = PillSelector(self.trace_style_combo, ['Four-line English', 'Lines'], mobile=self._android)
        rep_lbl = QLabel('Repeats'); rep_lbl.setObjectName('subtle')
        self.trace_repeats_spin = QSpinBox(); self.trace_repeats_spin.setRange(1, 8); self.trace_repeats_spin.setValue(4)
        self.trace_repeats_spin.setFixedWidth(64 if self._android else 58)
        self.trace_repeats_spin.valueChanged.connect(self._schedule_live_preview)
        if self._android:
            tr_v.addWidget(tr_lbl)
            tr_v.addWidget(self.trace_style_pills)
            rep_row = QHBoxLayout(); rep_row.setSpacing(8)
            rep_row.addWidget(rep_lbl); rep_row.addWidget(self.trace_repeats_spin); rep_row.addStretch()
            tr_v.addLayout(rep_row)
        else:
            tr_opts = QHBoxLayout(); tr_opts.setSpacing(8)
            tr_opts.addWidget(tr_lbl)
            tr_opts.addWidget(self.trace_style_pills, 1)
            tr_opts.addWidget(rep_lbl)
            tr_opts.addWidget(self.trace_repeats_spin)
            tr_v.addLayout(tr_opts)
        self.trace_input = PaperEditor(); self.trace_input.setFont(self.urdu_ui_font)
        self.trace_input.setPlaceholderText('One letter or word per row, e.g.\nAa\nBb\napple')
        self.trace_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.trace_input.setMinimumHeight(76); self.trace_input.setMaximumHeight(130)
        self.trace_input.textChanged.connect(self._schedule_live_preview)
        self.trace_input.hide()
        self.trace_rows_editor = TracingRowsEditor(self.trace_input, self.urdu_ui_font, mobile=self._android)
        self.trace_rows_editor.changed.connect(self._schedule_live_preview)
        tr_v.addWidget(self.trace_rows_editor)
        tr_v.addWidget(self.trace_input)
        ql.addWidget(self.tracing_group)

        # --- 8. Draw / colour tailored visual workspace ---
        self.draw_group, dr_v = _editor_card('Draw / colour box')
        self.draw_size_combo = QComboBox()
        for lbl, val in (('Small', 'small'), ('Medium', 'medium'), ('Large', 'large'), ('Full', 'full')):
            self.draw_size_combo.addItem(lbl, val)
        self.draw_size_combo.setCurrentIndex(1)
        self.draw_size_combo.currentIndexChanged.connect(self._schedule_live_preview)
        self.draw_size_combo.hide()
        self.draw_size_pills = PillSelector(self.draw_size_combo, ['Small', 'Medium', 'Large', 'Full'], mobile=self._android, max_per_row=4)
        self.draw_boxes_spin = QSpinBox(); self.draw_boxes_spin.setRange(1, 4); self.draw_boxes_spin.setValue(1)
        self.draw_boxes_spin.setFixedWidth(64 if self._android else 58)
        self.draw_boxes_spin.valueChanged.connect(self._schedule_live_preview)
        sz_lbl = QLabel('Size'); sz_lbl.setObjectName('subtle')
        bx_lbl = QLabel('Boxes'); bx_lbl.setObjectName('subtle')
        if self._android:
            dr_v.addWidget(sz_lbl)
            dr_v.addWidget(self.draw_size_pills)
            box_row = QHBoxLayout(); box_row.setSpacing(8)
            box_row.addWidget(bx_lbl); box_row.addWidget(self.draw_boxes_spin); box_row.addStretch()
            dr_v.addLayout(box_row)
        else:
            dr_opts = QHBoxLayout(); dr_opts.setSpacing(8)
            dr_opts.addWidget(sz_lbl)
            dr_opts.addWidget(self.draw_size_pills, 1)
            dr_opts.addSpacing(8)
            dr_opts.addWidget(bx_lbl)
            dr_opts.addWidget(self.draw_boxes_spin)
            dr_v.addLayout(dr_opts)
        self.draw_labels_input = QLineEdit(); self.draw_labels_input.setFont(self.urdu_ui_font)
        self.draw_labels_input.setPlaceholderText('e.g. Morning | Night')
        self.draw_labels_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.draw_labels_input.textChanged.connect(self._schedule_live_preview)
        self.draw_labels_input.hide()
        self.draw_boxes_visual = DrawBoxesVisualEditor(self.draw_boxes_spin, self.draw_size_combo, self.draw_labels_input, self.urdu_ui_font, mobile=self._android)
        self.draw_boxes_visual.changed.connect(self._schedule_live_preview)
        dr_v.addWidget(self.draw_boxes_visual)
        dr_v.addWidget(self.draw_labels_input)
        ql.addWidget(self.draw_group)

        # --- 9. Counting tailored visual workspace ---
        self.count_items = []
        self.counting_group, cnt_v = _editor_card('Counting shapes')
        cnt_help = QLabel('Prints crisp vector shapes with an "= [ ]" answer box.')
        cnt_help.setObjectName('subtle'); cnt_help.setWordWrap(True)
        cnt_quick_btns = []
        for quick_sym, quick_lbl in (('star', '+ Stars'), ('apple', '+ Apples'), ('circle', '+ Circles')):
            if self._android and quick_sym == 'circle':
                continue
            qb = QPushButton(quick_lbl)
            qb.setObjectName('subtleToggle')
            qb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            qb.setIcon(QIcon(QPixmap.fromImage(counting_symbol_icon(quick_sym, 18))))
            qb.clicked.connect(lambda _c=False, s=quick_sym: self.add_count_row(symbol=s, count=5))
            cnt_quick_btns.append(qb)
        cnt_add_btn = QPushButton('+ Row'); cnt_add_btn.setObjectName('secondaryButton'); cnt_add_btn.clicked.connect(lambda _checked=False: self.add_count_row())
        if self._android:
            cnt_v.addWidget(cnt_help)
            cnt_btns = QHBoxLayout(); cnt_btns.setSpacing(6)
            for qb in cnt_quick_btns:
                cnt_btns.addWidget(qb)
            cnt_btns.addStretch()
            cnt_btns.addWidget(cnt_add_btn)
            cnt_v.addLayout(cnt_btns)
        else:
            cnt_v.addWidget(cnt_help)
            cnt_hdr = QHBoxLayout(); cnt_hdr.setSpacing(6)
            for qb in cnt_quick_btns:
                cnt_hdr.addWidget(qb)
            cnt_hdr.addStretch()
            cnt_hdr.addWidget(cnt_add_btn)
            cnt_v.addLayout(cnt_hdr)
        self.count_rows_host = QWidget()
        self.count_rows_layout = QVBoxLayout(self.count_rows_host)
        self.count_rows_layout.setContentsMargins(0, 0, 0, 0); self.count_rows_layout.setSpacing(6)
        cnt_v.addWidget(self.count_rows_host)
        ql.addWidget(self.counting_group)

        # --- 10. Resizable & editable Table workspace ---
        self.table_editor = TableQuestionEditor(urdu_font=self.urdu_ui_font, mobile=self._android)
        self.table_editor.table.itemChanged.connect(lambda _it: self._schedule_live_preview())
        self.table_group, table_v = _editor_card('Table builder')
        table_v.addWidget(self.table_editor)
        ql.addWidget(self.table_group)

        # --- 11. Words / Sentences tailored workspace ---
        self.words_group, words_layout = _editor_card('Words / Sentences')
        self.words_layout = QComboBox(); self.words_layout.addItems(['Word + sentence lines', 'Multi-column word list'])
        self.words_layout.currentIndexChanged.connect(self.update_words_mode)
        self.words_layout.hide()
        self.words_layout_pills = PillSelector(self.words_layout, ['Word + lines', 'Multi-column grid'], mobile=self._android)
        self.words_numbered = QCheckBox('Number words'); self.words_numbered.setChecked(True)
        self.words_numbered.toggled.connect(self._schedule_live_preview)
        self.words_style_label = QLabel('Guide'); self.words_style_label.setObjectName('subtle')
        self.words_line_style = QComboBox(); self.words_line_style.addItems(['Lines', 'Four-line English'])
        self.words_line_style.currentIndexChanged.connect(self._schedule_live_preview)
        self.words_line_style.hide()
        self.words_style_pills = PillSelector(self.words_line_style, ['Lines', 'Four-line'], mobile=self._android)
        self.words_lines_label = QLabel('Lines/word'); self.words_lines_label.setObjectName('subtle')
        self.words_lines_per_word = QSpinBox(); self.words_lines_per_word.setRange(1, 6); self.words_lines_per_word.setValue(2)
        self.words_lines_per_word.setFixedWidth(64 if self._android else 58)
        self.words_lines_per_word.valueChanged.connect(self._schedule_live_preview)
        self.words_cols_label = QLabel('Columns'); self.words_cols_label.setObjectName('subtle')
        self.words_columns = QSpinBox(); self.words_columns.setRange(2, 6); self.words_columns.setValue(4)
        self.words_columns.setFixedWidth(64 if self._android else 58)
        self.words_columns.valueChanged.connect(self._schedule_live_preview)

        if self._android:
            words_layout.addWidget(self.words_layout_pills)
            words_layout.addWidget(self.words_numbered)
            words_layout.addWidget(self.words_style_pills)
            words_detail = QHBoxLayout(); words_detail.setSpacing(6)
            words_detail.addWidget(self.words_lines_label)
            words_detail.addWidget(self.words_lines_per_word)
            words_detail.addWidget(self.words_cols_label)
            words_detail.addWidget(self.words_columns)
            words_detail.addStretch()
            words_layout.addLayout(words_detail)
        else:
            words_top = QHBoxLayout(); words_top.setSpacing(8)
            words_top.addWidget(self.words_layout_pills, 1)
            words_top.addWidget(self.words_numbered)
            words_layout.addLayout(words_top)
            words_detail = QHBoxLayout(); words_detail.setSpacing(8)
            words_detail.addWidget(self.words_style_label)
            words_detail.addWidget(self.words_style_pills)
            words_detail.addWidget(self.words_lines_label)
            words_detail.addWidget(self.words_lines_per_word)
            words_detail.addWidget(self.words_cols_label)
            words_detail.addWidget(self.words_columns)
            words_detail.addStretch()
            words_layout.addLayout(words_detail)

        self.words_input = PaperEditor(); self.words_input.setFont(self.urdu_ui_font); self.words_input.setPlaceholderText('One word or phrase per line'); self.words_input.setMinimumHeight(85); self.words_input.setMaximumHeight(140); self.words_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.words_input.textChanged.connect(self._schedule_live_preview)
        self.words_input.hide()
        self.words_list_editor = WordsListEditor(
            self.words_input,
            self.urdu_ui_font,
            register_editor_cb=self._register_rich_editor,
            mobile=self._android,
        )
        self.words_list_editor.changed.connect(self._schedule_live_preview)
        words_layout.addWidget(self.words_list_editor)
        words_layout.addWidget(self.words_input)
        ql.addWidget(self.words_group)

        # --- 12. Comprehension / Sub-questions (a, b, c…) tailored workspace ---
        self.comp_items, self.comp_selected, self._updating_comp = [], -1, False
        self.comp_group, comp_layout = _editor_card('Comprehension / Sub-questions (a, b, c…)')
        self.comp_has_passage = QCheckBox('Include framed reading passage')
        self.comp_has_passage.setToolTip('Show a framed reading passage box above the (a), (b), (c)… sub-questions')
        self.comp_has_passage.toggled.connect(self.update_comp_passage_visible)
        comp_layout.addWidget(self.comp_has_passage)
        self.comp_passage_label = QLabel('Reading passage'); self.comp_passage_label.setObjectName('fieldLabel')
        comp_layout.addWidget(self.comp_passage_label)
        self.comp_passage = PaperEditor(); self.comp_passage.setFont(self.urdu_ui_font); self.comp_passage.setPlaceholderText('Enter or paste the reading passage here (supports Bold, Italic, Underline and English/Urdu)'); self.comp_passage.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.comp_passage.setMinimumHeight(96); self.comp_passage.setMaximumHeight(190); self.comp_passage.textChanged.connect(self._schedule_live_preview); comp_layout.addWidget(self.comp_passage)

        comp_add = QPushButton('+ Part'); comp_add.setObjectName('secondaryButton'); comp_add.clicked.connect(self.add_comp_question)
        comp_up = QPushButton('↑'); comp_up.setObjectName('miniIconBtn'); comp_up.setFixedWidth(28); comp_up.setToolTip('Move part up'); comp_up.clicked.connect(lambda: self.move_comp_question(-1))
        comp_down = QPushButton('↓'); comp_down.setObjectName('miniIconBtn'); comp_down.setFixedWidth(28); comp_down.setToolTip('Move part down'); comp_down.clicked.connect(lambda: self.move_comp_question(1))
        comp_remove = QPushButton('Remove'); comp_remove.setObjectName('subtleToggle'); comp_remove.clicked.connect(self.remove_comp_question)
        parts_lbl = QLabel('Parts (a, b, c…)'); parts_lbl.setObjectName('fieldLabel')
        if self._android:
            comp_layout.addWidget(parts_lbl)
            comp_q_header = QHBoxLayout(); comp_q_header.setSpacing(6)
            for b in (comp_add, comp_up, comp_down, comp_remove):
                comp_q_header.addWidget(b)
            comp_q_header.addStretch()
            comp_layout.addLayout(comp_q_header)
        else:
            comp_q_header = QHBoxLayout(); comp_q_header.setSpacing(6)
            comp_q_header.addWidget(parts_lbl, 1)
            for b in (comp_add, comp_up, comp_down, comp_remove):
                comp_q_header.addWidget(b)
            comp_layout.addLayout(comp_q_header)
        self.comp_list = QListWidget(); self.comp_list.setMaximumHeight(110); self.comp_list.currentRowChanged.connect(self.comp_question_selected); comp_layout.addWidget(self.comp_list)
        if self._android:
            enable_touch_scroll(self.comp_list)

        comp_part_card = QFrame(); comp_part_card.setObjectName('subPanel')
        cp_v = QVBoxLayout(comp_part_card); cp_v.setContentsMargins(10, 8, 10, 10); cp_v.setSpacing(6)
        self.comp_part_heading = QLabel('Part (a)'); self.comp_part_heading.setObjectName('fieldLabel')
        self.comp_part_mode = QComboBox()
        self.comp_part_mode.addItem('Open-ended', 'open')
        self.comp_part_mode.addItem('MCQ part', 'mcq')
        self.comp_part_mode.currentIndexChanged.connect(self._update_comp_part_mode)
        self.comp_part_mode.hide()
        self.comp_part_mode_pills = PillSelector(self.comp_part_mode, ['Open-ended', 'MCQ part'], mobile=self._android)
        self.comp_q_marks = QSpinBox(); self.comp_q_marks.setRange(0, 100); self.comp_q_marks.setSpecialValueText('—'); self.comp_q_marks.setFixedWidth(64); self.comp_q_marks.valueChanged.connect(self.update_comp_question)
        if self._android:
            cp_r1 = QHBoxLayout(); cp_r1.setSpacing(6)
            cp_r1.addWidget(self.comp_part_heading, 1)
            cp_r1.addWidget(QLabel('Marks'))
            cp_r1.addWidget(self.comp_q_marks)
            cp_v.addLayout(cp_r1)
            cp_v.addWidget(self.comp_part_mode_pills)
        else:
            cp_top = QHBoxLayout(); cp_top.setSpacing(8)
            cp_top.addWidget(self.comp_part_heading)
            cp_top.addWidget(self.comp_part_mode_pills, 1)
            cp_top.addWidget(QLabel('Marks'))
            cp_top.addWidget(self.comp_q_marks)
            cp_v.addLayout(cp_top)

        self.comp_q_text = PaperEditor(); self.comp_q_text.setFont(self.urdu_ui_font); self.comp_q_text.setPlaceholderText('Type the sub-question prompt here (English, اردو, equations)…'); self.comp_q_text.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.comp_q_text.setMinimumHeight(60); self.comp_q_text.setMaximumHeight(105); self.comp_q_text.textChanged.connect(self.update_comp_question); cp_v.addWidget(self.comp_q_text)

        self.comp_mcq_wrap = QWidget()
        cm_v = QVBoxLayout(self.comp_mcq_wrap); cm_v.setContentsMargins(0, 0, 0, 0); cm_v.setSpacing(4)
        cm_lbl = QLabel('MCQ options (one per line · supports equations & $LaTeX$)'); cm_lbl.setObjectName('subtle'); cm_lbl.setWordWrap(True)
        cm_v.addWidget(cm_lbl)
        self.comp_q_options = PaperEditor(); self.comp_q_options.setFont(self.urdu_ui_font); self.comp_q_options.setPlaceholderText('Option A\nOption B\nOption C\nOption D'); self.comp_q_options.setMinimumHeight(62); self.comp_q_options.setMaximumHeight(96); self.comp_q_options.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.comp_q_options.textChanged.connect(self.update_comp_question)
        cm_v.addWidget(self.comp_q_options)
        cp_v.addWidget(self.comp_mcq_wrap)

        self.comp_ans_wrap = QWidget()
        comp_ans = QHBoxLayout(self.comp_ans_wrap); comp_ans.setContentsMargins(0, 0, 0, 0); comp_ans.setSpacing(8)
        ca_lbl = QLabel('Answer space'); ca_lbl.setObjectName('subtle'); comp_ans.addWidget(ca_lbl)
        self.comp_q_answer_style = QComboBox(); self.comp_q_answer_style.addItems(STYLES); self.comp_q_answer_style.currentTextChanged.connect(self.update_comp_question)
        if self._android:
            configure_mobile_combo(self.comp_q_answer_style)
        comp_ans.addWidget(self.comp_q_answer_style, 1)
        cs_lbl = QLabel('Size'); cs_lbl.setObjectName('subtle'); comp_ans.addWidget(cs_lbl)
        self.comp_q_answer_lines = QSpinBox(); self.comp_q_answer_lines.setRange(1, 20); self.comp_q_answer_lines.setValue(2); self.comp_q_answer_lines.setFixedWidth(60); self.comp_q_answer_lines.valueChanged.connect(self.update_comp_question); comp_ans.addWidget(self.comp_q_answer_lines)
        cp_v.addWidget(self.comp_ans_wrap)

        self.comp_q_answer_key = QLineEdit(); self.comp_q_answer_key.setFont(self.urdu_ui_font)
        self.comp_q_answer_key.setPlaceholderText('Optional answer key for this part')
        self.comp_q_answer_key.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.comp_q_answer_key.textChanged.connect(self.update_comp_question)
        cp_v.addWidget(self.comp_q_answer_key)
        comp_layout.addWidget(comp_part_card)
        ql.addWidget(self.comp_group)

        self._rich_q_editors = (
            self.text, self.extra, self.match, self.words_input,
            self.comp_passage, self.comp_q_text, self.comp_q_options,
            self.word_bank_input, self.blank_items_input, self.tf_input,
            self.ct_input, self.order_input, self.trace_input,
        )
        for q_ed in self._rich_q_editors:
            q_ed.installEventFilter(self)
            q_ed.currentCharFormatChanged.connect(lambda _fmt, ed=q_ed: self._sync_question_format_buttons(ed))
        if self._android:
            for q_ed, min_h in (
                (self.text, 78), (self.extra, 88), (self.match, 88), (self.words_input, 84),
                (self.comp_passage, 100), (self.comp_q_text, 68), (self.comp_q_options, 68),
                (self.word_bank_input, 50), (self.blank_items_input, 84), (self.tf_input, 84),
                (self.ct_input, 84), (self.order_input, 84), (self.trace_input, 72),
            ):
                bind_auto_grow_editor(q_ed, min_height=min_h)

        # --- 13. Activity / Clocks tailored visual workspace (2-row zero-overflow toolbar) ---
        self.activity_items, self.activity_selected, self._updating_activity = [], -1, False
        self.activity_group, activity_layout = _editor_card('Activity & Clocks designer')
        self.activity_columns = QSpinBox(); self.activity_columns.setRange(1, 4); self.activity_columns.setValue(3); self.activity_columns.valueChanged.connect(self.activity_columns_changed)
        preset_one_clock = QPushButton('1 clock'); preset_one_clock.setObjectName('subtleToggle'); preset_one_clock.clicked.connect(lambda _checked=False: self.activity_single_clock_preset())
        preset = QPushButton('3 clocks'); preset.setObjectName('subtleToggle'); preset.clicked.connect(self.activity_clock_preset)
        preset_boxes = QPushButton('4 boxes'); preset_boxes.setObjectName('subtleToggle'); preset_boxes.clicked.connect(lambda _checked=False: self.activity_boxes_preset())
        preset_prompts = QPushButton('2×2 prompts'); preset_prompts.setObjectName('subtleToggle'); preset_prompts.clicked.connect(lambda _checked=False: self.activity_prompts_preset())
        add_clock = QPushButton('+ Clock'); add_clock.setObjectName('secondaryButton'); add_clock.clicked.connect(lambda: self.add_activity_tile('clock'))
        add_image = QPushButton('+ Image'); add_image.setObjectName('secondaryButton'); add_image.clicked.connect(self.add_activity_image)
        add_prompt = QPushButton('+ Prompt'); add_prompt.setObjectName('secondaryButton'); add_prompt.clicked.connect(lambda: self.add_activity_tile('prompt'))
        remove_tile = QPushButton('Remove'); remove_tile.setObjectName('subtleToggle'); remove_tile.clicked.connect(self.remove_activity_tile)
        if self._android:
            cols_row = QHBoxLayout()
            self.activity_columns.setFixedWidth(64)
            cols_row.addWidget(QLabel('Columns')); cols_row.addWidget(self.activity_columns); cols_row.addStretch()
            activity_layout.addLayout(cols_row)
            act_grid = QGridLayout(); act_grid.setSpacing(6)
            for idx, btn in enumerate((preset_one_clock, preset, preset_boxes, preset_prompts, add_clock, add_image, add_prompt, remove_tile)):
                act_grid.addWidget(btn, idx // 2, idx % 2)
            activity_layout.addLayout(act_grid)
        else:
            row_presets = QHBoxLayout(); row_presets.setSpacing(4)
            p_lbl = QLabel('Cols'); p_lbl.setObjectName('subtle')
            row_presets.addWidget(p_lbl)
            self.activity_columns.setFixedWidth(54)
            row_presets.addWidget(self.activity_columns)
            row_presets.addStretch()
            activity_layout.addLayout(row_presets)

            row_add = QHBoxLayout(); row_add.setSpacing(5)
            pr_lbl = QLabel('Presets:'); pr_lbl.setObjectName('subtle')
            row_add.addWidget(pr_lbl)
            for btn in (preset_one_clock, preset, preset_boxes, preset_prompts):
                row_add.addWidget(btn)
            row_add.addStretch()
            activity_layout.addLayout(row_add)

            row_tiles = QHBoxLayout(); row_tiles.setSpacing(5)
            for btn in (add_clock, add_image, add_prompt):
                row_tiles.addWidget(btn)
            row_tiles.addStretch()
            row_tiles.addWidget(remove_tile)
            activity_layout.addLayout(row_tiles)

        self.activity_canvas = ActivityGridCanvas(); self.activity_canvas.itemsChanged.connect(self.activity_tiles_reordered); self.activity_canvas.selectionChanged.connect(self.activity_tile_selected); self.activity_canvas.fileDropped.connect(self.activity_image_dropped); activity_layout.addWidget(self.activity_canvas)

        act_insp = QFrame(); act_insp.setObjectName('subPanel')
        act_insp_l = QVBoxLayout(act_insp); act_insp_l.setContentsMargins(10, 8, 10, 8); act_insp_l.setSpacing(6)
        activity_form = QFormLayout(); activity_form.setContentsMargins(0, 0, 0, 0); activity_form.setSpacing(6)
        if self._android:
            activity_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.activity_caption = QLineEdit(); self.activity_caption.setFont(self.urdu_ui_font); self.activity_caption.setPlaceholderText('Optional label below the tile'); self.activity_caption.textChanged.connect(self.update_activity_tile); activity_form.addRow('Tile label', self.activity_caption)

        clk_wrap = QWidget()
        self.activity_clock = QLineEdit(); self.activity_clock.setFont(self.urdu_ui_font); self.activity_clock.setPlaceholderText('HH:MM or blank'); self.activity_clock.textChanged.connect(self.update_activity_tile)
        self._clock_preset_btns = []
        for clk_txt, clk_val in (('3:00', '3:00'), ('6:30', '6:30'), ('9:15', '9:15'), ('Blank', '')):
            cb = QPushButton(clk_txt); cb.setObjectName('miniIconBtn'); cb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            cb.clicked.connect(lambda _c=False, v=clk_val: self._apply_quick_clock_time(v))
            self._clock_preset_btns.append(cb)
        if self._android:
            clk_v = QVBoxLayout(clk_wrap); clk_v.setContentsMargins(0, 0, 0, 0); clk_v.setSpacing(5)
            clk_v.addWidget(self.activity_clock)
            clk_btns = QHBoxLayout(); clk_btns.setContentsMargins(0, 0, 0, 0); clk_btns.setSpacing(4)
            for cb in self._clock_preset_btns:
                clk_btns.addWidget(cb, 1)
            clk_v.addLayout(clk_btns)
        else:
            clk_row = QHBoxLayout(clk_wrap); clk_row.setContentsMargins(0, 0, 0, 0); clk_row.setSpacing(4)
            clk_row.addWidget(self.activity_clock, 1)
            for cb in self._clock_preset_btns:
                clk_row.addWidget(cb)
        activity_form.addRow('Clock time', clk_wrap)

        self.activity_answer = QComboBox(); self.activity_answer.addItems(['Box', 'Lines', 'Blank space', 'None']); self.activity_answer.currentTextChanged.connect(self.update_activity_tile)
        self.activity_answer.hide()
        self.activity_answer_pills = PillSelector(self.activity_answer, ['Box', 'Lines', 'Blank', 'None'], mobile=self._android, max_per_row=4)
        activity_form.addRow('Answer area', self.activity_answer_pills)
        act_insp_l.addLayout(activity_form)
        activity_layout.addWidget(act_insp)
        ql.addWidget(self.activity_group)

        # --- Contextual Image, Answer Area (with Pills) & Answer Key card ---
        img_row = QHBoxLayout(); img_row.setContentsMargins(0, 0, 0, 0); img_row.setSpacing(6)
        self.image_label = QLabel('No image attached'); self.image_label.setObjectName('subtle'); self.image_label.setWordWrap(True); img_row.addWidget(self.image_label, 1)
        img_attach_btn = QPushButton('Attach image'); img_attach_btn.setObjectName('subtleToggle'); img_attach_btn.clicked.connect(self.attach_image); img_row.addWidget(img_attach_btn)
        self.img_remove_btn = QPushButton('Remove'); self.img_remove_btn.setObjectName('subtleToggle'); self.img_remove_btn.clicked.connect(self.remove_image); img_row.addWidget(self.img_remove_btn)
        self.draft_layout = ImageLayout()
        self.draft_layout.setAcceptDrops(True)
        self.draft_layout.setToolTip('Drop an image, drag to position it, or drag its lower-right corner to resize.')
        self.draft_layout.fileDropped.connect(self.load_image_file)
        self.draft_layout.layoutChanged.connect(self._schedule_live_preview)
        if self._android:
            self.draft_layout.hide()

        self.answer_area_widget = QWidget()
        ans_area_v = QVBoxLayout(self.answer_area_widget)
        ans_area_v.setContentsMargins(0, 2, 0, 2); ans_area_v.setSpacing(6)
        answer_label = QLabel('Student answer area'); answer_label.setObjectName('fieldLabel')
        self.answer_style = QComboBox(); self.answer_style.addItems(STYLES)
        self.answer_style.currentTextChanged.connect(self._on_answer_style_changed)
        self.answer_style.hide()
        self.answer_style_pills = PillSelector(self.answer_style, ['None', 'Lines', 'Four-line', 'Blank', 'Box'], mobile=self._android, max_per_row=5 if not self._android else 3)
        self.answer_lines_label = QLabel('Size'); self.answer_lines_label.setObjectName('subtle')
        self.answer_lines = QSpinBox(); self.answer_lines.setRange(1, 20); self.answer_lines.setValue(3)
        self.answer_lines.setFixedWidth(64 if self._android else 60)
        self.answer_lines.valueChanged.connect(self._schedule_live_preview)
        ans_hdr = QHBoxLayout(); ans_hdr.setContentsMargins(0, 0, 0, 0); ans_hdr.setSpacing(6)
        ans_hdr.addWidget(answer_label, 1)
        ans_hdr.addWidget(self.answer_lines_label)
        ans_hdr.addWidget(self.answer_lines)
        ans_area_v.addLayout(ans_hdr)
        ans_area_v.addWidget(self.answer_style_pills)

        key_label = QLabel('Answer key / marking note (optional)'); key_label.setObjectName('fieldLabel')
        self.q_answer_key = QLineEdit(); self.q_answer_key.setFont(self.urdu_ui_font)
        self.q_answer_key.setPlaceholderText('Shown only in Answer Key preview & PDF export')
        self.q_answer_key.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.q_answer_key.textChanged.connect(self._on_answer_key_edited)
        # Connect True/False auto-fill answer key now that q_answer_key exists
        self.tf_list_editor.answerKeyGenerated.connect(self.q_answer_key.setText)

        media_card, media_v = _editor_card('Image, answer space & key')
        media_v.addWidget(self.answer_area_widget)
        media_v.addLayout(img_row)
        media_v.addWidget(self.draft_layout)
        sep_k = QFrame(); sep_k.setFrameShape(QFrame.Shape.HLine); sep_k.setObjectName('cardDivider')
        media_v.addWidget(sep_k)
        media_v.addWidget(key_label)
        media_v.addWidget(self.q_answer_key)
        ql.addWidget(media_card)

        ql.addStretch()
        if self._android:
            kb_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            ql.addItem(kb_spacer)
            self._kb_spacers.append((kb_spacer, ql))
            enable_touch_scroll(scroll)
            self._mobile_scroll_areas.append(scroll)
        scroll.setWidget(editor)

        action_bar = QFrame()
        if self._android:
            action_bar.setObjectName('mobileActionBar')
        buttons = QHBoxLayout(action_bar)
        if self._android:
            buttons.setContentsMargins(12, 8, 12, 8); buttons.setSpacing(10)
        else:
            buttons.setContentsMargins(12, 8, 14, 4); buttons.setSpacing(8)
        self.save_q = QPushButton('Add question'); self.save_q.setObjectName('primaryButton'); self.save_q.clicked.connect(self.save_question)
        clear_btn = QPushButton('Clear' if self._android else 'Clear editor'); clear_btn.clicked.connect(self.clear_editor)
        if self._android:
            self.save_q.setIcon(make_nav_icon('check', '#ffffff', 17))
            buttons.addWidget(self.save_q, 2)
            buttons.addWidget(clear_btn, 1)
        else:
            buttons.addWidget(self.save_q); buttons.addWidget(clear_btn); buttons.addStretch()

        editor_left = QWidget()
        editor_left_l = QVBoxLayout(editor_left)
        editor_left_l.setContentsMargins(0, 0, 0, 0); editor_left_l.setSpacing(0)
        editor_left_l.addWidget(scroll, 1)
        editor_left_l.addWidget(action_bar)

        if self._android:
            self.live_q_preview = None
            self.tabs.addWidget(editor_left)
        else:
            editor_split = QSplitter(Qt.Orientation.Horizontal)
            editor_split.setChildrenCollapsible(False)
            editor_split.addWidget(editor_left)
            self.live_q_preview = LiveQuestionPreview(self._build_draft_question_dict)
            self.live_q_preview.setMinimumWidth(340)
            editor_split.addWidget(self.live_q_preview)
            editor_split.setStretchFactor(0, 5)
            editor_split.setStretchFactor(1, 4)
            editor_split.setSizes([540, 420])
            self.live_preview_toggle.toggled.connect(self._toggle_live_preview)
            self.tabs.addWidget(editor_split)

        preview_page = QWidget(); preview_page.setObjectName('mobilePaperPage' if self._android else ''); pv = QVBoxLayout(preview_page)
        if self._android:
            pv.setContentsMargins(10, 10, 10, 10); pv.setSpacing(8)
        else:
            pv.setContentsMargins(18, 22, 18, 18)
        preview_bar_host = QFrame()
        if self._android:
            preview_bar_host.setObjectName('mobileControlBar')
            preview_bar = QHBoxLayout(preview_bar_host); preview_bar.setContentsMargins(10, 8, 10, 8); preview_bar.setSpacing(8)
            pv.addWidget(preview_bar_host)
        else:
            preview_bar = QHBoxLayout(); preview_bar.setSpacing(6); pv.addLayout(preview_bar)
        preview_title = QLabel('Paper editor'); preview_title.setObjectName('pageHeading')
        if not self._android:
            preview_bar.addWidget(preview_title, 1)
        self.with_answers = QCheckBox('Answers' if self._android else 'Include answer space'); self.with_answers.setChecked(True); self.with_answers.toggled.connect(self.refresh_preview); preview_bar.addWidget(self.with_answers)
        self.paper_part = QComboBox()
        self.paper_part.addItem('Paper body', 'body')
        if not self._branding_locked:
            self.paper_part.addItem('Running header', 'header')
        self.paper_part.addItem('Footer', 'footer')
        self.paper_part.addItem('Answer key', 'answer_key')
        self.paper_part.currentIndexChanged.connect(self.refresh_preview)
        if self._android:
            configure_mobile_combo(self.paper_part)
            preview_bar.addWidget(self.paper_part, 1)
            self.mobile_edit_paper_btn = QPushButton('Edit text')
            self.mobile_edit_paper_btn.setCheckable(True)
            self.mobile_edit_paper_btn.setObjectName('secondaryButton')
            self.mobile_edit_paper_btn.toggled.connect(self._set_mobile_paper_editable)
            preview_bar.addWidget(self.mobile_edit_paper_btn)
        else:
            preview_bar.addWidget(self.paper_part)
        self.paper_hint = QLabel()
        self.paper_hint.setObjectName('subtle')
        self.paper_hint.setWordWrap(True)
        pv.addWidget(self.paper_hint)
        self.preview_toolbar_widget = QFrame()
        if self._android:
            self.preview_toolbar_widget.setObjectName('mobileControlBar')
        toolbar = QHBoxLayout(self.preview_toolbar_widget)
        toolbar.setContentsMargins(8, 6, 8, 6) if self._android else toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(5 if self._android else 6)
        pv.addWidget(self.preview_toolbar_widget)
        preview_split = QSplitter(Qt.Orientation.Vertical if self._android else Qt.Orientation.Horizontal); preview_split.setChildrenCollapsible(False); pv.addWidget(preview_split, 1)
        self.preview = PaperEditor(); self.preview.setObjectName('paperPreview')
        if self._android:
            self.preview.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
            enable_touch_scroll(self.preview, horizontal=True)
        else:
            self.preview.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth); self.preview.setLineWrapColumnOrWidth(680)
        preview_split.addWidget(self.preview)
        self.preview.textChanged.connect(self.paper_edited)
        edit_menu = QMenu(self)
        for label, action in [('Undo', self.preview.undo), ('Redo', self.preview.redo),
                              ('Cut', self.preview.cut), ('Copy', self.preview.copy), ('Paste', self.preview.paste),
                              ('Select paragraph or table', self.preview.select_element),
                              ('Insert or replace image…', self.preview.choose_image),
                              ('Resize selected image…', self.preview.resize_image),
                              ('Insert or edit equation…', self.preview.edit_equation),
                              ('Insert or edit clock…', self.preview.edit_clock),
                              ('Insert table…', self.preview.insert_table),
                              ('Font size…', self.preview.font_size),
                              ('Restore generated layout…', self.reset_paper_part)]:
            edit_menu.addAction(label, action)
        menu_button = QPushButton('Edit')
        menu_button.setMenu(edit_menu)
        toolbar.addWidget(menu_button)
        self.p_bold_btn = QPushButton('B' if self._android else 'Bold'); self.p_bold_btn.setObjectName('formatButton'); self.p_bold_btn.setCheckable(True); self.p_bold_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.p_bold_btn.clicked.connect(self.preview.toggle_bold)
        toolbar.addWidget(self.p_bold_btn)
        self.p_italic_btn = QPushButton('I' if self._android else 'Italic'); self.p_italic_btn.setObjectName('formatButton'); self.p_italic_btn.setCheckable(True); self.p_italic_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.p_italic_btn.clicked.connect(self.preview.toggle_italic)
        toolbar.addWidget(self.p_italic_btn)
        self.p_underline_btn = QPushButton('U' if self._android else 'Underline'); self.p_underline_btn.setObjectName('formatButton'); self.p_underline_btn.setCheckable(True); self.p_underline_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.p_underline_btn.clicked.connect(self.preview.toggle_underline)
        toolbar.addWidget(self.p_underline_btn)
        self.preview.currentCharFormatChanged.connect(self._sync_preview_format_buttons)
        align_buttons = (
            [('L', Qt.AlignmentFlag.AlignLeft), ('C', Qt.AlignmentFlag.AlignHCenter), ('R', Qt.AlignmentFlag.AlignRight)]
            if self._android
            else [('Left', Qt.AlignmentFlag.AlignLeft), ('Center', Qt.AlignmentFlag.AlignHCenter), ('Right', Qt.AlignmentFlag.AlignRight)]
        )
        for label, align in align_buttons:
            button = QPushButton(label)
            if self._android:
                button.setObjectName('formatButton')
            button.clicked.connect(lambda checked=False, alignment=align: self.preview.setAlignment(alignment))
            toolbar.addWidget(button)
        if not self._android:
            toolbar.addStretch()
        placement = self.placement_panel = QWidget(); place_layout = QVBoxLayout(placement)
        place_layout.setContentsMargins(0, 8, 0, 0) if self._android else place_layout.setContentsMargins(14, 0, 0, 0)
        heading = QLabel('Image placement'); heading.setObjectName('sectionHeading'); place_layout.addWidget(heading)
        tip = QLabel('Select an image below. Drag it across the paper and drag the corner to resize. Text flows above and below it.'); tip.setObjectName('subtle'); tip.setWordWrap(True); place_layout.addWidget(tip)
        self.image_selector = QComboBox(); self.image_selector.currentIndexChanged.connect(self.select_layout_image)
        if self._android:
            configure_mobile_combo(self.image_selector)
        place_layout.addWidget(self.image_selector)
        self.image_layout = ImageLayout(); self.image_layout.layoutChanged.connect(self.image_layout_changed); place_layout.addWidget(self.image_layout)
        self.layout_hint = QLabel('Add an image to a question to arrange it here.'); self.layout_hint.setObjectName('subtle'); self.layout_hint.setWordWrap(True); place_layout.addWidget(self.layout_hint); place_layout.addStretch()
        preview_split.addWidget(placement); preview_split.setSizes([600, 300])
        if self._android:
            self._set_mobile_paper_editable(False)
        self.tabs.addWidget(preview_page)
        if self._android:
            self.tabs.addWidget(self._mobile_sidebar)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.update_words_mode()
        self.update_order_mode()
        self.update_type(); self.update_outline_actions()
        stylesheet = """
            QMainWindow, QWidget#appRoot { background: #f4f6f9; color: #202b3b; }
            QWidget { font-size: 13px; color: #202b3b; }
            QFrame#header { background: #172a3e; }
            QLabel#brand { color: #f0cf71; font-weight: 800; letter-spacing: 2px; font-size: 15px; }
            QLabel#headerTitle { color: white; font-weight: 600; font-size: 14px; }
            QLabel#mutedHeader, QLabel#saveStatus { color: #b6c8d5; }
            QFrame#sidebar { background: #eaf0f4; border-right: 1px solid #d7e1e8; }
            QFrame#subPanel { background: #f4f7fa; border: 1px solid #d7e1e8; border-radius: 8px; }
            QLabel#sectionHeading { font-size: 18px; font-weight: 700; color: #172a3e; }
            QLabel#pageHeading { font-size: 23px; font-weight: 700; color: #172a3e; }
            QLabel#subtle { color: #617486; font-size: 12px; }
            QLabel#fieldLabel { font-weight: 600; }
            QLineEdit, QTextEdit, QComboBox, QSpinBox, QTreeWidget, QListWidget, QTableWidget { background: white; border: 1px solid #cbd7e0; border-radius: 6px; padding: 7px; selection-background-color: #c8e9e0; selection-color: #152d39; }
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QTreeWidget:focus, QTableWidget:focus { border: 1px solid #168979; }
            QTreeWidget::item { padding: 7px 4px; border-radius: 4px; }
            QPushButton { background: white; border: 1px solid #bfced8; border-radius: 6px; padding: 8px 13px; font-weight: 600; }
            QPushButton:hover { background: #e5f3f0; border-color: #7abeb1; }
            QPushButton:pressed { background: #cce8e2; border-color: #168979; }
            QPushButton:disabled { color: #a0aeba; background: #f2f4f6; border-color: #dbe3e9; }
            QPushButton#formatButton { padding: 5px 9px; }
            QPushButton#formatButton:checked { background: #183963; color: white; border-color: #183963; }
            QPushButton#headerButton { background: #263d52; color: white; border-color: #496074; }
            QPushButton#headerButton:hover { background: #35566c; }
            QPushButton#headerButton:pressed { background: #1c3144; }
            QPushButton#primaryButton { background: #214c79; color: white; border-color: #214c79; }
            QPushButton#primaryButton:hover { background: #096c61; }
            QPushButton#primaryButton:pressed { background: #06534b; }
            QPushButton#secondaryButton { background: #d9eee9; color: #116c60; border-color: #a6d6cc; }
            QPushButton#secondaryButton:pressed { background: #bae0d7; }
            QTabWidget::pane { background: #f9fbfc; border: 1px solid #d8e2e8; border-radius: 7px; }
            QTabBar::tab { background: transparent; color: #607486; padding: 10px 18px; font-weight: 600; }
            QTabBar::tab:selected { color: #214c79; border-bottom: 3px solid #214c79; }
            QPushButton#navigation { text-align:left; background:transparent; border:0; padding:9px 12px; }
            QPushButton#navigation:checked { background:#183963; color:white; }
            QGroupBox { background:white; border:1px solid #d1dce5; border-radius:8px; margin-top:14px; font-weight:bold; }
            QGroupBox::title { subcontrol-origin:margin; left:12px; padding:0 5px; }
            QMenu { background:white; color:#202b3b; padding:4px; }
            QMenu::item:selected { background:#dae8f5; }
            QScrollArea { background: transparent; }
            QTextEdit#paperPreview { background: white; padding: 24px; }

            QFrame#editorCard { background: #ffffff; border: 1px solid #d8e2eb; border-radius: 10px; }
            QLabel#cardEyebrow { color: #5b7186; font-size: 11px; font-weight: 800; letter-spacing: 0.9px; }
            QFrame#cardDivider { background: #e3ebf2; max-height: 1px; border: 0; margin: 2px 0; }
            QTextEdit#inlineRowEditor { padding: 4px 8px; }
            QPushButton#pillOption { background: #f2f6fa; color: #364b60; border: 1px solid #cfdbe6; border-radius: 14px; padding: 4px 9px; font-size: 12px; font-weight: 600; }
            QPushButton#pillOption:hover { background: #e4eef7; border-color: #93b3cf; }
            QPushButton#pillOption:checked { background: #214c79; color: #ffffff; border-color: #214c79; }
            QPushButton#subtleToggle { background: #f5f8fb; color: #435a70; border: 1px solid #d2dde7; border-radius: 6px; padding: 4px 9px; font-size: 12px; font-weight: 600; }
            QPushButton#subtleToggle:hover { background: #e7f3f0; border-color: #82c4b7; color: #115f55; }
            QPushButton#subtleToggle:checked { background: #168979; color: #ffffff; border-color: #168979; }
            QPushButton#miniIconBtn { background: #f5f8fb; color: #475e73; border: 1px solid #d2dde7; border-radius: 6px; padding: 2px 5px; font-size: 12px; font-weight: 700; }
            QPushButton#miniIconBtn:hover { background: #e5f3f0; border-color: #7abeb1; color: #115f55; }
            QPushButton#miniIconBtn:disabled { color: #b5c3cf; background: #f8fafc; border-color: #e4ebf1; }
            QPushButton#mcqKeyBadge { background: #eef4f9; color: #214c79; border: 1px solid #bdd0e2; border-radius: 14px; padding: 0; font-size: 12px; font-weight: 800; }
            QPushButton#mcqKeyBadge:hover { background: #dce9f5; border-color: #6a97c2; }
            QPushButton#mcqKeyBadge:checked { background: #168979; color: #ffffff; border-color: #168979; }
            QPushButton#tfKeyTrue, QPushButton#tfKeyFalse { background: #f4f7fa; color: #54697d; border: 1px solid #cfdbe5; border-radius: 6px; padding: 0; font-size: 12px; font-weight: 800; }
            QPushButton#tfKeyTrue:hover { background: #dff4ef; border-color: #66bcae; color: #0e6d60; }
            QPushButton#tfKeyTrue:checked { background: #168979; color: #ffffff; border-color: #168979; }
            QPushButton#tfKeyFalse:hover { background: #fceaea; border-color: #e09c9c; color: #a62626; }
            QPushButton#tfKeyFalse:checked { background: #c53030; color: #ffffff; border-color: #c53030; }
            QLabel#wordChip { background: #e8f3f1; color: #115e54; border: 1px solid #b5ded6; border-radius: 10px; padding: 2px 8px; font-size: 12px; font-weight: 600; }
            QLabel#rowIndexBadge { color: #51667a; font-size: 12px; font-weight: 700; }
            QFrame#drawPreviewBox { background: #fbfdff; border: 1.5px dashed #93acc4; border-radius: 8px; }
            QLineEdit#drawBoxTitleInput { background: #ffffff; border: 1px solid #d4e0ea; border-radius: 6px; padding: 4px 8px; font-weight: 600; }
            QFrame#livePreviewCard { background: #eef3f7; border-left: 1px solid #d4dfe8; }
            QLabel#previewEyebrow { color: #36506b; font-size: 11px; font-weight: 800; letter-spacing: 1px; }
            QTextBrowser#livePreviewBody { background: #ffffff; border: 1px solid #d0dce6; border-radius: 8px; padding: 10px; }
        """
        if self._android:
            stylesheet += """
                QMainWindow, QWidget#appRoot { background: #eef2f7; color: #0f172a; }
                QWidget { font-size: 14px; color: #0f172a; }
                QFrame#header { background: #0f2947; border-bottom: 2px solid #d9ad36; }
                QLabel#brand { color: #f4d36a; font-size: 11px; font-weight: 800; letter-spacing: 1.5px; }
                QLabel#headerTitle { color: #ffffff; font-size: 16px; font-weight: 700; }
                QLabel#mobileSaveBadge { color: #94f0d8; font-size: 11px; font-weight: 600; background: rgba(15, 118, 110, 0.35); border-radius: 8px; padding: 1px 6px; }
                QPushButton#headerIconButton { background: rgba(255, 255, 255, 0.10); border: 1px solid rgba(255, 255, 255, 0.18); border-radius: 12px; padding: 0; min-height: 40px; }
                QPushButton#headerIconButton:pressed { background: rgba(255, 255, 255, 0.22); }
                QPushButton#headerPdfButton { background: #f4d36a; color: #0f2947; border: 0; border-radius: 12px; padding: 8px 12px; font-weight: 800; min-height: 40px; }
                QPushButton#headerPdfButton:pressed { background: #e1be4f; }

                QFrame#mobileOutlinePage { background: #eef2f7; }
                QWidget#mobilePaperPage { background: #e2e8f0; }
                QFrame#mobileCard { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; }
                QFrame#mobileControlBar { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; }
                QFrame#subPanel { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; }
                QFrame#cardDivider { background: #e2e8f0; max-height: 1px; border: 0; margin: 2px 0; }
                QFrame#brandingHero { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #143c79, stop:1 #1d4e89); border-radius: 14px; border: 0; }
                QLabel#heroLogoWrap { background: #ffffff; border-radius: 10px; padding: 2px; }
                QLabel#heroEyebrow { color: #f4d36a; font-size: 10px; font-weight: 800; letter-spacing: 1.2px; }
                QLabel#heroTitle { color: #ffffff; font-size: 16px; font-weight: 800; }

                QLabel#cardEyebrow { color: #64748b; font-size: 11px; font-weight: 800; letter-spacing: 1px; }
                QLabel#pageHeading { font-size: 20px; font-weight: 800; color: #0f2947; }
                QLabel#sectionHeading { font-size: 16px; font-weight: 700; color: #0f2947; }
                QLabel#subtle { color: #64748b; font-size: 12px; }
                QLabel#fieldLabel { color: #334155; font-size: 13px; font-weight: 600; }
                QLabel#pillBadge { background: #dbeafe; color: #1e3a8a; border-radius: 11px; padding: 4px 10px; font-size: 12px; font-weight: 700; }

                QFrame#mobileNav { background: #ffffff; border-top: 1px solid #dbe3ed; }
                QToolButton#mobileNavButton { background: transparent; border: 0; border-radius: 14px; padding: 6px 4px; color: #64748b; font-size: 11px; font-weight: 700; min-height: 54px; }
                QToolButton#mobileNavButton:pressed { background: #e2e8f0; }
                QToolButton#mobileNavButton:checked { background: #e0ecfa; color: #143c79; }
                QFrame#mobileActionBar { background: #ffffff; border-top: 1px solid #dbe3ed; }

                QLineEdit, QTextEdit, QComboBox, QSpinBox { background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 10px; padding: 8px 10px; min-height: 42px; color: #0f172a; }
                QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus { background: #ffffff; border: 1.5px solid #143c79; }
                QTextEdit#inlineRowEditor { padding: 5px 8px; min-height: 36px; }
                QLineEdit#drawBoxTitleInput { min-height: 34px; padding: 4px 8px; }
                QTreeWidget#mobileTree { background: transparent; border: 0; }
                QTreeWidget::item, QListWidget::item { padding: 11px 8px; border-radius: 8px; }
                QTreeWidget::item:selected, QListWidget::item:selected { background: #dbeafe; color: #0f2947; }
                QTableWidget { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 10px; gridline-color: #cbd5e1; }
                QHeaderView::section { background: #eef2f7; color: #334155; font-weight: 700; border: 0; border-bottom: 1px solid #cbd5e1; border-right: 1px solid #e2e8f0; padding: 5px; }
                QSlider::groove:horizontal { height: 6px; background: #cbd5e1; border-radius: 3px; }
                QSlider::sub-page:horizontal { background: #143c79; border-radius: 3px; }
                QSlider::handle:horizontal { background: #143c79; width: 22px; height: 22px; margin: -8px 0; border-radius: 11px; border: 2px solid #ffffff; }

                QPushButton { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 11px; min-height: 42px; padding: 8px 12px; font-weight: 700; color: #1e293b; }
                QPushButton:pressed { background: #e2e8f0; border-color: #94a3b8; }
                QPushButton#primaryButton { background: #143c79; color: #ffffff; border: 0; border-radius: 12px; }
                QPushButton#primaryButton:pressed { background: #0f2947; }
                QPushButton#secondaryButton { background: #e6f4f1; color: #0f766e; border: 1px solid #99d5cc; border-radius: 11px; min-height: 36px; padding: 6px 10px; }
                QPushButton#secondaryButton:pressed { background: #ccebe5; }
                QPushButton#dangerButton { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; border-radius: 11px; }
                QPushButton#dangerButton:pressed { background: #fee2e2; }
                QPushButton#formatButton { min-height: 34px; min-width: 32px; padding: 4px 7px; border-radius: 9px; }
                QPushButton#formatButton:checked { background: #143c79; color: #ffffff; border-color: #143c79; }
                QPushButton#pillOption { background: #f1f5f9; color: #334155; border: 1px solid #cbd5e1; border-radius: 15px; min-height: 32px; padding: 4px 10px; font-size: 12px; font-weight: 700; }
                QPushButton#pillOption:checked { background: #143c79; color: #ffffff; border-color: #143c79; }
                QPushButton#subtleToggle { background: #f8fafc; color: #334155; border: 1px solid #cbd5e1; border-radius: 9px; min-height: 32px; padding: 4px 8px; font-size: 12px; font-weight: 700; }
                QPushButton#subtleToggle:checked { background: #0f766e; color: #ffffff; border-color: #0f766e; }
                QPushButton#miniIconBtn { background: #f8fafc; color: #334155; border: 1px solid #cbd5e1; border-radius: 8px; min-height: 28px; padding: 2px 4px; font-size: 12px; font-weight: 700; }
                QPushButton#mcqKeyBadge { background: #e8f0fa; color: #143c79; border: 1px solid #b5cde9; border-radius: 14px; min-height: 28px; padding: 0; font-size: 12px; font-weight: 800; }
                QPushButton#mcqKeyBadge:checked { background: #0f766e; color: #ffffff; border-color: #0f766e; }
                QPushButton#tfKeyTrue, QPushButton#tfKeyFalse { background: #f8fafc; color: #475569; border: 1px solid #cbd5e1; border-radius: 7px; min-height: 28px; padding: 0; font-size: 12px; font-weight: 800; }
                QPushButton#tfKeyTrue:checked { background: #0f766e; color: #ffffff; border-color: #0f766e; }
                QPushButton#tfKeyFalse:checked { background: #b91c1c; color: #ffffff; border-color: #b91c1c; }

                QCheckBox { spacing: 8px; font-weight: 600; color: #334155; }
                QCheckBox::indicator { width: 20px; height: 20px; border-radius: 6px; border: 1.5px solid #94a3b8; background: #ffffff; }
                QCheckBox::indicator:checked { background: #143c79; border-color: #143c79; }

                QComboBox QAbstractItemView { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 10px; }
                QComboBox QAbstractItemView::item { min-height: 44px; padding: 8px 12px; }
                QMenu { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 12px; padding: 6px; }
                QMenu::item { padding: 11px 16px; border-radius: 8px; }
                QMenu::item:selected { background: #e0ecfa; color: #0f2947; }

                QTextEdit#paperPreview { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 12px; padding: 14px; }
                QDialog { background: #eef2f7; }
                QScrollBar:vertical { width: 5px; background: transparent; margin: 2px 0; }
                QScrollBar::handle:vertical { background: rgba(15, 41, 71, 0.25); border-radius: 2.5px; min-height: 28px; }
                QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
                QScrollBar:horizontal { height: 5px; background: transparent; margin: 0 2px; }
                QScrollBar::handle:horizontal { background: rgba(15, 41, 71, 0.25); border-radius: 2.5px; min-width: 28px; }
                QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
            """
        self.setStyleSheet(stylesheet)
    def _sync_mobile_nav_icons(self, active_index):
        for idx, (btn, icon_name) in getattr(self, '_mobile_nav_meta', {}).items():
            color = '#143c79' if idx == active_index else '#64748b'
            btn.setIcon(make_nav_icon(icon_name, color, 22))
    def _is_rich_q_editor(self, obj):
        return obj in getattr(self, '_rich_q_editors', ()) or obj in getattr(self, '_dynamic_q_editors', ())

    def _register_rich_editor(self, editor):
        if editor is None:
            return
        if not hasattr(self, '_dynamic_q_editors'):
            self._dynamic_q_editors = []
        if editor not in self._dynamic_q_editors:
            self._dynamic_q_editors.append(editor)
            editor.installEventFilter(self)
            editor.currentCharFormatChanged.connect(lambda _fmt, ed=editor: self._sync_question_format_buttons(ed))
            editor.destroyed.connect(lambda _obj=None, ed=editor: self._unregister_rich_editor(ed))

    def _unregister_rich_editor(self, editor):
        if hasattr(self, '_dynamic_q_editors'):
            self._dynamic_q_editors = [e for e in self._dynamic_q_editors if e is not editor]
        if getattr(self, '_active_q_editor', None) is editor:
            self._active_q_editor = getattr(self, 'text', None)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FocusIn and self._is_rich_q_editor(obj):
            self._active_q_editor = obj
            self._sync_question_format_buttons(obj)
        return super().eventFilter(obj, event)
    def _apply_question_format(self, mode):
        editor = self._active_q_editor if self._is_rich_q_editor(self._active_q_editor) else self.text
        if mode == 'bold':
            editor.toggle_bold()
        elif mode == 'italic':
            editor.toggle_italic()
        elif mode == 'underline':
            editor.toggle_underline()
        self._sync_question_format_buttons(editor)
    def _sync_question_format_buttons(self, editor=None):
        editor = editor or self._active_q_editor or self.text
        if editor is not self._active_q_editor:
            return
        self.q_bold_btn.setChecked(editor.fontWeight() >= QFont.Weight.Bold)
        self.q_italic_btn.setChecked(editor.fontItalic())
        self.q_underline_btn.setChecked(editor.fontUnderline())
    def _sync_preview_format_buttons(self, *args):
        self.p_bold_btn.setChecked(self.preview.fontWeight() >= QFont.Weight.Bold)
        self.p_italic_btn.setChecked(self.preview.fontItalic())
        self.p_underline_btn.setChecked(self.preview.fontUnderline())
    def _populate_kind_combo(self):
        self.kind.blockSignals(True)
        self.kind.clear()
        model = self.kind.model()
        for group_name, items in TYPE_GROUPS:
            header = QStandardItem(group_name)
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            font = header.font()
            font.setBold(True)
            header.setFont(font)
            header.setForeground(QColor('#4a6073'))
            header.setData('header', Qt.ItemDataRole.UserRole)
            model.appendRow(header)
            for label in items:
                item = QStandardItem(label)
                item.setData('type', Qt.ItemDataRole.UserRole)
                model.appendRow(item)
        self.kind.setCurrentText(TYPES[0])
        self.kind.blockSignals(False)

    def _schedule_live_preview(self, *_args):
        preview = getattr(self, 'live_q_preview', None)
        if preview is not None:
            preview.schedule_refresh()

    def _toggle_live_preview(self, visible):
        preview = getattr(self, 'live_q_preview', None)
        if preview is not None:
            preview.setVisible(bool(visible))
            if visible:
                preview.render_now()

    def _build_draft_question_dict(self):
        if not self.editor_has_content():
            return None
        kind = normalize_question_type(self.kind.currentText())
        question_html = self.text.toHtml()
        question_text = self.text.toPlainText().replace('\ufffc', ' [equation] ')
        q = {
            'equation': self.equation,
            'equation_image': self.equation_image,
            'text_html': question_html,
            'image_x': self.draft_layout.x,
            'image_y': self.draft_layout.y,
            'image_width': self.draft_layout.width_ratio,
            'type': kind,
            'text': question_text,
            'image': self.image,
            'answer_style': self.answer_style.currentText(),
            'answer_lines': self.answer_lines.value(),
            'activity_grid': {'columns': self.activity_columns.value(), 'items': copy.deepcopy(self.activity_items)} if kind == 'Activity / Clocks' else {},
            'marks': self.q_marks.value(),
            'show_or': self.q_show_or.isChecked(),
            'page_break_before': self.q_page_break.isChecked(),
            'answer_key': self.q_answer_key.text().strip(),
        }
        if kind == 'Multiple choice':
            mcq_mode = str(self.mcq_mode_combo.currentData() or 'text')
            cols_val = int(self.mcq_cols.currentData() or 0)
            q['mcq_mode'] = mcq_mode
            q['mcq_columns'] = cols_val if cols_val in (1, 2, 4) else 0
            if mcq_mode == 'picture':
                q['picture_options'] = [
                    {'image': it.get('image', ''), 'label': str(it.get('label') or '').strip()}
                    for it in self.pic_choice_items
                    if it.get('image') or str(it.get('label') or '').strip()
                ]
                q['options'], q['options_html'] = [], []
            else:
                q['options'], q['options_html'] = extract_rich_lines(self.extra, drop_empty=True)
        elif kind == 'Match Columns':
            q['col_a'], q['col_a_html'] = extract_rich_lines(self.extra, drop_empty=False)
            q['col_b'], q['col_b_html'] = extract_rich_lines(self.match, drop_empty=False)
            q['col_a_title'] = self.match_col_a_title.text().strip()
            q['col_b_title'] = self.match_col_b_title.text().strip()
        elif kind == 'Fill in the blanks':
            wb_items, wb_html = [], []
            wb_raw, wb_raw_html = extract_rich_lines(self.word_bank_input, drop_empty=True)
            for p_line, r_line in zip(wb_raw, wb_raw_html):
                if ',' in p_line and '<img' not in r_line.lower():
                    parts = [w.strip() for w in p_line.split(',') if w.strip()]
                    wb_items.extend(parts)
                    wb_html.extend([''] * len(parts))
                else:
                    wb_items.append(p_line)
                    wb_html.append(r_line)
            q['word_bank'] = wb_items
            q['word_bank_html'] = wb_html
            q['blank_items'], q['blank_items_html'] = extract_rich_lines(self.blank_items_input, drop_empty=True)
        elif kind == 'True / False':
            q['tf_items'], q['tf_items_html'] = extract_rich_lines(self.tf_input, drop_empty=True)
            q['tf_style'] = str(self.tf_style_combo.currentData() or 'boxes')
        elif kind == 'Circle / tick':
            q['ct_items'], _ = extract_rich_lines(self.ct_input, drop_empty=True)
            q['ct_mode'] = str(self.ct_mode_combo.currentData() or 'circle')
        elif kind == 'Ordering / sorting':
            q['order_items'], _ = extract_rich_lines(self.order_input, drop_empty=True)
            q['order_mode'] = str(self.order_mode_combo.currentData() or 'boxes')
            q['sort_col_a'] = self.sort_col_a_input.text().strip()
            q['sort_col_b'] = self.sort_col_b_input.text().strip()
        elif kind == 'Tracing / handwriting':
            q['trace_items'], _ = extract_rich_lines(self.trace_input, drop_empty=True)
            q['trace_style'] = self.trace_style_combo.currentText()
            q['trace_repeats'] = self.trace_repeats_spin.value()
        elif kind == 'Draw / colour':
            q['draw_size'] = str(self.draw_size_combo.currentData() or 'medium')
            q['draw_boxes'] = self.draw_boxes_spin.value()
            raw_lbls = self.draw_labels_input.text().strip()
            if '|' in raw_lbls:
                q['draw_labels'] = [s.strip() for s in raw_lbls.split('|')]
            elif ',' in raw_lbls:
                q['draw_labels'] = [s.strip() for s in raw_lbls.split(',')]
            else:
                q['draw_labels'] = [raw_lbls] if raw_lbls else []
        elif kind == 'Counting':
            q['count_items'] = [dict(it) for it in self.count_items]
        elif kind == 'Words / Sentences':
            q['words'], q['words_html'] = extract_rich_lines(self.words_input, drop_empty=True)
            q['words_layout'] = 'columns' if self.words_layout.currentIndex() == 1 else 'word_lines'
            q['words_numbered'] = self.words_numbered.isChecked()
            q['words_line_style'] = self.words_line_style.currentText()
            q['words_lines_per_word'] = self.words_lines_per_word.value()
            q['words_columns'] = self.words_columns.value()
        elif kind == 'Comprehension / Sub-questions':
            if self.comp_has_passage.isChecked():
                q['passage'] = self.comp_passage.toPlainText()
                q['passage_html'] = self.comp_passage.toHtml()
            else:
                q['passage'] = ''
                q['passage_html'] = ''
            q['subquestions'] = [
                copy.deepcopy(sq) for sq in self.comp_items
                if (sq.get('text') or '').strip()
                or sq.get('options')
                or any('<img' in str(h).lower() for h in sq.get('options_html', []))
                or '<img' in (sq.get('text_html') or '').lower()
            ]
        elif kind == 'Table':
            q['table_data'] = self.table_editor.get_data()
        return q

    def _mcq_answer_key_picked(self, letter):
        if letter:
            self.q_answer_key.setText(letter)
        else:
            cur = self.q_answer_key.text().strip().upper()
            if len(cur) == 1 and 'A' <= cur <= 'Z':
                self.q_answer_key.clear()

    def _on_answer_key_edited(self, text):
        if hasattr(self, 'mcq_list_editor'):
            self.mcq_list_editor.set_answer_key_hint(text)
        if hasattr(self, '_pic_key_badges'):
            clean = (text or '').strip().upper()
            letter = clean[0] if clean and 'A' <= clean[0] <= 'Z' and (len(clean) == 1 or clean[1] in (' ', '(', ')', '.', ':', '-', ',')) else ''
            for lbl, btn in self._pic_key_badges:
                btn.blockSignals(True)
                btn.setChecked(bool(letter and lbl == letter))
                btn.blockSignals(False)
        self._schedule_live_preview()

    def _on_answer_style_changed(self, style_text):
        show_size = style_text != 'None'
        if hasattr(self, 'answer_lines_label'):
            self.answer_lines_label.setVisible(show_size)
        self.answer_lines.setVisible(show_size)
        self._sync_answer_area_visibility()
        self._schedule_live_preview()

    def _place_extra_editor(self, target):
        """Reparent shared self.extra_label / self.extra between MCQ and Match bulk areas."""
        if target == 'match':
            if self.extra.parentWidget() is not self.match_bulk_host:
                self.mcq_bulk_layout.removeWidget(self.extra_label)
                self.mcq_bulk_layout.removeWidget(self.extra)
                self.match_bulk_a_layout.addWidget(self.extra_label)
                self.match_bulk_a_layout.addWidget(self.extra)
        else:
            if self.extra.parentWidget() is not self.mcq_bulk_host:
                self.match_bulk_a_layout.removeWidget(self.extra_label)
                self.match_bulk_a_layout.removeWidget(self.extra)
                self.mcq_bulk_layout.addWidget(self.extra_label)
                self.mcq_bulk_layout.addWidget(self.extra)

    def _mcq_bulk_toggled(self, checked):
        kind = normalize_question_type(self.kind.currentText())
        is_text_mcq = kind == 'Multiple choice' and self.mcq_mode_combo.currentData() != 'picture'
        show = bool(checked and is_text_mcq)
        self._place_extra_editor('mcq')
        self.mcq_bulk_host.setVisible(show)
        self.extra_label.setVisible(show)
        self.extra.setVisible(show)

    def _match_bulk_toggled(self, checked):
        kind = normalize_question_type(self.kind.currentText())
        show = bool(checked and kind == 'Match Columns')
        self._place_extra_editor('match')
        self.extra_label.setText('Column A · one item per line')
        self.match_bulk_host.setVisible(show)
        self.extra_label.setVisible(show)
        self.extra.setVisible(show)
        self.match_label.setVisible(show)
        self.match.setVisible(show)

    def _apply_quick_clock_time(self, value):
        if self.activity_clock.isEnabled():
            self.activity_clock.setText(value)

    def _update_comp_part_mode(self, *_args):
        is_mcq = self.comp_part_mode.currentData() == 'mcq'
        self.comp_mcq_wrap.setVisible(is_mcq)
        self.comp_ans_wrap.setVisible(not is_mcq)
        self._schedule_live_preview()

    def _sync_draft_layout_visibility(self):
        kind = normalize_question_type(self.kind.currentText())
        has_img = bool(self.image)
        if self._android:
            self.draft_layout.setVisible(has_img)
        else:
            self.draft_layout.setVisible(has_img or kind == 'Short/Long Question')
        if hasattr(self, 'img_remove_btn'):
            self.img_remove_btn.setVisible(has_img)

    def _sync_all_structured_editors(self):
        for w in (
            self.mcq_list_editor,
            self.match_pairs_editor,
            self.blank_statements_editor,
            self.tf_list_editor,
            self.ct_list_editor,
            self.order_list_editor,
            self.trace_rows_editor,
            self.words_list_editor,
        ):
            w.sync_from_source()
        self.word_bank_chips.refresh()
        self.draw_boxes_visual.rebuild()
        self.mcq_list_editor.set_answer_key_hint(self.q_answer_key.text())

    def _insert_blank_marker(self):
        editor = self._active_q_editor if self._is_rich_q_editor(self._active_q_editor) else self.text
        editor.insertPlainText(' ________ ')
        editor.setFocus()

    def shuffle_mcq_options(self):
        if self.mcq_mode_combo.currentData() == 'picture':
            if len(self.pic_choice_items) < 2:
                return
            original = list(self.pic_choice_items)
            random.shuffle(self.pic_choice_items)
            if self.pic_choice_items == original:
                self.pic_choice_items = self.pic_choice_items[1:] + self.pic_choice_items[:1]
            self._rebuild_pic_choice_rows()
            self._schedule_live_preview()
            return
        plain, rich = extract_rich_lines(self.extra, drop_empty=True)
        pairs = list(zip(plain, rich))
        if len(pairs) < 2:
            return
        original = list(pairs)
        random.shuffle(pairs)
        if pairs == original and len(pairs) >= 2:
            pairs = pairs[1:] + pairs[:1]
        set_rich_lines(self.extra, [p for p, _ in pairs], [r for _, r in pairs])
        self.mcq_list_editor.sync_from_source()
        self._schedule_live_preview()

    def auto_fill_total_marks(self):
        total = exam_total_marks(self.exam)
        if total > 0:
            self.fields['marks'].setText(str(total))
            self.paper_details_changed()
        else:
            QMessageBox.information(self, 'No marks yet', 'Set marks on questions or sections first, then click Auto to sum them.')

    def _show_outline_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is not None:
            self.tree.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction('Add section…', self.add_section)
        if item is not None:
            menu.addAction('Add subsection…', self.add_subsection)
            menu.addAction('Add question here', self.start_question)
            menu.addSeparator()
            menu.addAction('Edit', self.edit_selected)
            menu.addAction('Duplicate', self.duplicate_selected)
            menu.addAction('Move up', lambda: self.move_selected(-1))
            menu.addAction('Move down', lambda: self.move_selected(1))
            menu.addSeparator()
            menu.addAction('Delete', self.delete_item)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _find_section_tree_item(self, target_path):
        def _walk(parent_item):
            count = parent_item.childCount() if parent_item is not None else self.tree.topLevelItemCount()
            for i in range(count):
                child = parent_item.child(i) if parent_item is not None else self.tree.topLevelItem(i)
                if child.data(0, ITEM_KIND_ROLE) == 'section' and _as_path(child.data(0, ITEM_PATH_ROLE)) == target_path:
                    return child
                found = _walk(child)
                if found is not None:
                    return found
            return None
        return _walk(None)

    def duplicate_selected(self):
        sec_path, q_idx = self.selected_indices()
        if sec_path is None:
            return
        if q_idx is None:
            parent_list = self._sections_list_for_parent(sec_path[:-1] or None)
            cloned = copy.deepcopy(parent_list[sec_path[-1]])
            cloned['name'] = f"{cloned.get('name', 'Section')} (copy)"
            insert_at = sec_path[-1] + 1
            parent_list.insert(insert_at, cloned)
            new_path = sec_path[:-1] + (insert_at,)
            self.invalidate_body_edits(); self.rebuild()
            self._select_section_path(new_path)
            sec_item = self._find_section_tree_item(new_path)
            if sec_item is not None:
                self.tree.setCurrentItem(sec_item)
        else:
            questions = section_at(self.exam, sec_path).setdefault('questions', [])
            cloned_q = copy.deepcopy(questions[q_idx])
            insert_at = q_idx + 1
            questions.insert(insert_at, cloned_q)
            self.invalidate_body_edits(); self.rebuild()
            target_item = self._find_question_tree_item(sec_path, insert_at)
            if target_item is not None:
                self.tree.setCurrentItem(target_item)
        self.changed(); self._mark_preview_dirty()

    def move_selected(self, delta):
        sec_path, q_idx = self.selected_indices()
        if sec_path is None or delta == 0:
            return
        if q_idx is None:
            parent_list = self._sections_list_for_parent(sec_path[:-1] or None)
            idx = sec_path[-1]
            new_idx = idx + delta
            if not (0 <= new_idx < len(parent_list)):
                return
            parent_list[idx], parent_list[new_idx] = parent_list[new_idx], parent_list[idx]
            new_path = sec_path[:-1] + (new_idx,)
            self.invalidate_body_edits(); self.rebuild()
            self._select_section_path(new_path)
            sec_item = self._find_section_tree_item(new_path)
            if sec_item is not None:
                self.tree.setCurrentItem(sec_item)
        else:
            questions = section_at(self.exam, sec_path).setdefault('questions', [])
            new_idx = q_idx + delta
            if not (0 <= new_idx < len(questions)):
                return
            questions[q_idx], questions[new_idx] = questions[new_idx], questions[q_idx]
            if self.edit_item == (sec_path, q_idx):
                self.edit_item = (sec_path, new_idx)
            elif self.edit_item == (sec_path, new_idx):
                self.edit_item = (sec_path, q_idx)
            self.invalidate_body_edits(); self.rebuild()
            target_item = self._find_question_tree_item(sec_path, new_idx)
            if target_item is not None:
                self.tree.setCurrentItem(target_item)
        self.changed(); self._mark_preview_dirty()

    def duplicate_exam(self):
        if not self.confirm_discard():
            return
        if not self.persist():
            return
        cloned = copy.deepcopy(self.exam)
        base_title = str(cloned.get('test') or 'Untitled test').strip()
        cloned['test'] = f'{base_title} (copy)'
        self._enforce_locked_branding(cloned)
        self.set_exam(cloned, exam_id=None)

    def export_json(self, exam=None):
        if isinstance(exam, dict):
            target_exam = exam
        else:
            if not self.persist():
                return
            target_exam = self.exam
        suggested = sanitize_exam_filename(
            target_exam.get('test') or target_exam.get('subject') or 'paper',
            EXAM_FILE_EXT,
        )
        if self._android:
            target = android_export_dir() / suggested
            try:
                export_exam_json(target_exam, target)
                self.status.setText('Exported paper')
                QMessageBox.information(self, 'Exported', f'Saved paper package to:\n{target}')
            except Exception as exc:
                QMessageBox.critical(self, 'Export failed', str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            'Export paper (.paperify.json)',
            suggested,
            'Paperify paper (*.paperify.json *.json);;All files (*)',
        )
        if not path:
            return
        if not path.startswith('content://') and not path.lower().endswith('.json'):
            path += EXAM_FILE_EXT
        try:
            export_exam_json(target_exam, path)
            self.status.setText('Exported paper')
            QMessageBox.information(self, 'Exported', f'Saved paper package to:\n{path}')
        except Exception as exc:
            QMessageBox.critical(self, 'Export failed', str(exc))

    def import_json(self):
        if not self.confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            'Import paper (.paperify.json)',
            '',
            'Paperify paper (*.paperify.json *.json);;All files (*)',
        )
        if not path:
            return
        try:
            imported = import_exam_json(path)
            self._enforce_locked_branding(imported)
            if self.persist():
                self.set_exam(imported, exam_id=None)
                self.status.setText('Imported paper')
        except Exception as exc:
            QMessageBox.critical(self, 'Import failed', str(exc))

    def export_answer_key(self):
        if not self.persist():
            return
        suggested = f"{(self.exam.get('subject') or self.exam.get('test') or 'test').strip()}-answer-key.pdf"
        path, _ = QFileDialog.getSaveFileName(self, 'Export Answer Key PDF', suggested, 'PDF files (*.pdf)')
        if not path:
            return
        if not path.startswith('content://') and not path.lower().endswith('.pdf'):
            path += '.pdf'
        try:
            export_pdf(self.exam, path, answers=True, answer_key=True)
            QMessageBox.information(self, 'Exported', f'Saved Answer Key PDF to {path}')
        except Exception as exc:
            QMessageBox.critical(self, 'Export failed', str(exc))

    def update_outline_actions(self):
        sec_path, q_idx = self.selected_indices()
        selected = sec_path is not None
        self.add_subsection_btn.setEnabled(selected)
        self.edit_outline.setEnabled(selected)
        self.delete_outline.setEnabled(selected)
        self.dup_outline.setEnabled(selected)
        can_up = can_down = False
        if selected:
            if q_idx is None:
                siblings = self._sections_list_for_parent(sec_path[:-1] or None)
                can_up = sec_path[-1] > 0
                can_down = sec_path[-1] < len(siblings) - 1
            else:
                questions = section_at(self.exam, sec_path).get('questions', [])
                can_up = q_idx > 0
                can_down = q_idx < len(questions) - 1
        self.up_outline.setEnabled(can_up)
        self.down_outline.setEnabled(can_down)
    def edit_selected(self):
        item = self.tree.currentItem()
        if item: self.select_item(item, 0)
    def start_question(self):
        if self.editor_has_content() and QMessageBox.question(self, 'Discard draft?', 'Discard the question currently in the editor?') != QMessageBox.StandardButton.Yes: return
        sec_path, _ = self.selected_indices(); self.clear_editor()
        if sec_path is not None: self._select_section_path(sec_path)
        self.tabs.setCurrentIndex(1); self.text.setFocus()
    def edit_equation(self):
        # PaperEditor owns MathLive / the Android formula pad and inserts the
        # rendered equation at the current cursor across all question fields.
        editor = self._active_q_editor if self._is_rich_q_editor(self._active_q_editor) else self.text
        editor.edit_equation()
        self.equation = ''
        self.equation_image = ''
        self.equation_button.setText('∑ Eq')
        self._schedule_live_preview()

    def set_equation(self, source, image=''):
        """Compatibility bridge for papers saved before inline equations."""
        self.equation = source
        self.equation_image = image
        self.equation_button.setText('∑ Eq')
        self.equation_button.setToolTip(source or 'Insert a maths equation at the cursor')

    def editor_has_content(self):
        def _has_sub_list(items):
            return any(
                (sq.get('text') or '').strip()
                or '<img' in (sq.get('text_html') or '').lower()
                or any(str(o).strip() for o in sq.get('options', []))
                or any('<img' in str(h).lower() for h in sq.get('options_html', []))
                or (sq.get('answer_key') or '').strip()
                for sq in items
            )
        has_pic_opts = any(item.get('image') or str(item.get('label') or '').strip() for item in self.pic_choice_items)
        has_passage = self.comp_has_passage.isChecked() and bool(
            self.comp_passage.toPlainText().strip() or '<img' in self.comp_passage.toHtml().lower()
        )
        return bool(
            self.equation or self.text.toPlainText().strip() or self.extra.toPlainText().strip()
            or self.match.toPlainText().strip() or self.words_input.toPlainText().strip()
            or self.word_bank_input.toPlainText().strip() or self.blank_items_input.toPlainText().strip()
            or self.tf_input.toPlainText().strip() or self.ct_input.toPlainText().strip()
            or self.order_input.toPlainText().strip() or self.trace_input.toPlainText().strip()
            or self.draw_labels_input.text().strip() or self.q_answer_key.text().strip()
            or has_pic_opts or self.count_items
            or has_passage or _has_sub_list(self.comp_items)
            or (self.kind.currentText() == 'Table' and self.table_editor.has_content())
            or self.image or self.activity_items
        )
    def _mark_preview_dirty(self, refresh_desktop=True):
        self._preview_dirty = True
        if self.tabs.currentIndex() == 2 or (not self._android and refresh_desktop):
            self.refresh_preview()

    def tab_changed(self, index):
        if index != 2:
            self._flush_paper_edit()
        if index == 1 and getattr(self, 'live_q_preview', None) is not None and self.live_q_preview.isVisible():
            self.live_q_preview.render_now()
        if index == 2 and (self._preview_dirty or not self._android):
            self.refresh_preview()

    def refresh_activity_canvas(self):
        self.activity_canvas.set_activity(self.activity_items, self.activity_columns.value(), self.activity_selected)
        self._schedule_live_preview()

    def load_activity(self, data=None):
        data = data or {}
        self._updating_activity = True
        self.activity_items = [dict(item) for item in data.get('items', [])]
        self.activity_columns.setValue(max(1, min(4, int(data.get('columns', 3)))))
        self.activity_selected = 0 if self.activity_items else -1
        self._updating_activity = False
        self.refresh_activity_canvas(); self.activity_tile_selected(self.activity_selected)

    def activity_columns_changed(self, value):
        if not self._updating_activity: self.refresh_activity_canvas()

    def activity_tile_selected(self, index):
        self.activity_selected = index
        self._updating_activity = True
        item = self.activity_items[index] if 0 <= index < len(self.activity_items) else {}
        is_clock = item.get('kind') == 'clock'
        self.activity_caption.setText(item.get('caption', ''))
        self.activity_clock.setText(item.get('clock', ''))
        self.activity_clock.setEnabled(is_clock)
        for btn in getattr(self, '_clock_preset_btns', ()):
            btn.setEnabled(is_clock)
        self.activity_answer.setCurrentText(item.get('answer', 'Box'))
        self.activity_caption.setEnabled(bool(item))
        self.activity_answer.setEnabled(bool(item))
        if hasattr(self, 'activity_answer_pills'):
            self.activity_answer_pills.setEnabled(bool(item))
        self._updating_activity = False
        self.refresh_activity_canvas()

    def update_activity_tile(self, *args):
        if self._updating_activity or not (0 <= self.activity_selected < len(self.activity_items)):
            return
        item = self.activity_items[self.activity_selected]
        item['caption'] = self.activity_caption.text().strip()
        item['answer'] = self.activity_answer.currentText()
        if item.get('kind') == 'clock': item['clock'] = self.activity_clock.text().strip()
        self.refresh_activity_canvas()

    def add_activity_tile(self, kind):
        item = {'kind': kind, 'caption': '', 'answer': 'Box'}
        if kind == 'clock': item['clock'] = ''
        self.activity_items.append(item); self.activity_tile_selected(len(self.activity_items) - 1)

    def activity_single_clock_preset(self):
        self._updating_activity = True; self.activity_columns.setValue(1); self._updating_activity = False
        self.activity_items = [{'kind': 'clock', 'clock': '', 'caption': '', 'answer': 'Box'}]
        self.activity_tile_selected(0)
        self.activity_clock.setFocus()

    def activity_clock_preset(self):
        self._updating_activity = True; self.activity_columns.setValue(3); self._updating_activity = False
        self.activity_items = [{'kind': 'clock', 'clock': '', 'caption': '', 'answer': 'Box'} for _ in range(3)]
        self.activity_tile_selected(0)

    def activity_boxes_preset(self):
        self._updating_activity = True; self.activity_columns.setValue(2); self._updating_activity = False
        self.activity_items = [{'kind': 'prompt', 'caption': f'Item {i}', 'answer': 'Box'} for i in range(1, 5)]
        self.activity_tile_selected(0)

    def activity_prompts_preset(self):
        self._updating_activity = True; self.activity_columns.setValue(2); self._updating_activity = False
        self.activity_items = [{'kind': 'prompt', 'caption': f'Prompt {i}', 'answer': 'Lines'} for i in range(1, 5)]
        self.activity_tile_selected(0)

    def add_activity_image(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Choose tile image', '', 'Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if path: self.activity_image_dropped(path, -1)

    def activity_image_dropped(self, path, index):
        try:
            data = read_file_bytes(path)
            if QImage.fromData(data).isNull(): raise ValueError('Unsupported or invalid image')
            item = {'kind': 'image', 'image': base64.b64encode(data).decode('ascii'), 'caption': '', 'answer': 'Box'}
            index = len(self.activity_items) if index < 0 else min(index + 1, len(self.activity_items))
            self.activity_items.insert(index, item); self.activity_tile_selected(index)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Image error', str(exc))

    def remove_activity_tile(self):
        if 0 <= self.activity_selected < len(self.activity_items):
            del self.activity_items[self.activity_selected]
            self.activity_tile_selected(min(self.activity_selected, len(self.activity_items) - 1))

    def activity_tiles_reordered(self, items):
        self.activity_items = [dict(item) for item in items]
        self.activity_tile_selected(self.activity_canvas.selected)

    def update_words_mode(self, *args):
        word_lines = self.words_layout.currentIndex() == 0
        self.words_style_label.setVisible(word_lines)
        if hasattr(self, 'words_style_pills'):
            self.words_style_pills.setVisible(word_lines)
        self.words_lines_label.setVisible(word_lines)
        self.words_lines_per_word.setVisible(word_lines)
        self.words_cols_label.setVisible(not word_lines)
        self.words_columns.setVisible(not word_lines)
        self._schedule_live_preview()

    def load_words(self, data=None):
        data = data or {}
        set_rich_lines(self.words_input, data.get('words', []), data.get('words_html'))
        if hasattr(self, 'words_list_editor'):
            self.words_list_editor.sync_from_source()
        layout = data.get('words_layout', 'word_lines')
        self.words_layout.setCurrentIndex(1 if layout == 'columns' else 0)
        self.words_numbered.setChecked(bool(data.get('words_numbered', True)))
        style = data.get('words_line_style', 'Lines')
        self.words_line_style.setCurrentText(style if style in ('Lines', 'Four-line English') else 'Lines')
        self.words_lines_per_word.setValue(max(1, min(6, int(data.get('words_lines_per_word', 2)))))
        self.words_columns.setValue(max(2, min(6, int(data.get('words_columns', 4)))))
        self.update_words_mode()

    @staticmethod
    def _comp_item_label(idx, item):
        prefix = f'({chr(97 + idx)})' if idx < 26 else f'({idx + 1})'
        summary = (item.get('text') or '').replace('\n', ' ').strip() or 'New sub-question'
        return f'{prefix} {summary[:60]}'

    def update_comp_passage_visible(self, *args):
        show = self.comp_has_passage.isChecked()
        self.comp_passage_label.setVisible(show)
        self.comp_passage.setVisible(show)
        self._schedule_live_preview()

    def _refresh_comp_list(self, selected=None):
        self._updating_comp = True
        self.comp_list.clear()
        for idx, item in enumerate(self.comp_items):
            self.comp_list.addItem(self._comp_item_label(idx, item))
        if selected is None:
            selected = self.comp_selected
        if 0 <= selected < len(self.comp_items):
            self.comp_list.setCurrentRow(selected)
        self._updating_comp = False
        self.comp_question_selected(self.comp_list.currentRow())

    def load_comprehension(self, data=None, raw_kind=''):
        data = data or {}
        self._updating_comp = True
        has_passage = (
            bool(str(data.get('passage') or '').strip())
            or '<img' in str(data.get('passage_html') or '').lower()
            or raw_kind == 'Comprehension passage'
        )
        self.comp_has_passage.setChecked(has_passage)
        self.update_comp_passage_visible()
        if data.get('passage_html'):
            self.comp_passage.setHtml(data['passage_html'])
        else:
            self.comp_passage.setPlainText(data.get('passage', ''))
        subs = [copy.deepcopy(sq) for sq in (data.get('subquestions') or []) if isinstance(sq, dict)]
        if not subs and normalize_question_type(self.kind.currentText()) == 'Comprehension / Sub-questions':
            subs = [{'text': '', 'text_html': '', 'options': [], 'options_html': [], 'answer_style': 'None', 'answer_lines': 2, 'marks': 0, 'answer_key': ''}]
        self.comp_items = subs
        self.comp_selected = 0 if self.comp_items else -1
        self._updating_comp = False
        self._refresh_comp_list(self.comp_selected)

    def comp_question_selected(self, row):
        if self._updating_comp:
            return
        self.comp_selected = row
        self._updating_comp = True
        item = self.comp_items[row] if 0 <= row < len(self.comp_items) else None
        enabled = item is not None
        if hasattr(self, 'comp_part_heading'):
            lbl = f'Part ({chr(97 + row)})' if 0 <= row < 26 else (f'Part ({row + 1})' if row >= 0 else 'Part')
            self.comp_part_heading.setText(lbl)
        if hasattr(self, 'comp_part_mode_pills'):
            self.comp_part_mode_pills.setEnabled(enabled)
        self.comp_q_text.setEnabled(enabled)
        self.comp_q_options.setEnabled(enabled)
        self.comp_q_answer_style.setEnabled(enabled)
        self.comp_q_answer_lines.setEnabled(enabled)
        self.comp_q_marks.setEnabled(enabled)
        self.comp_q_answer_key.setEnabled(enabled)
        if item is not None:
            if item.get('text_html'):
                self.comp_q_text.setHtml(item['text_html'])
            else:
                self.comp_q_text.setPlainText(item.get('text', ''))
            set_rich_lines(self.comp_q_options, item.get('options', []), item.get('options_html'))
            has_opts = bool(item.get('options')) or any('<img' in str(h).lower() for h in (item.get('options_html') or []))
            if hasattr(self, 'comp_part_mode'):
                self.comp_part_mode.setCurrentIndex(1 if has_opts else 0)
            self.comp_q_answer_style.setCurrentText(item.get('answer_style', 'None'))
            self.comp_q_answer_lines.setValue(max(1, min(20, int(item.get('answer_lines', 2)))))
            self.comp_q_marks.setValue(max(0, min(100, int(item.get('marks') or 0))))
            self.comp_q_answer_key.setText(str(item.get('answer_key') or ''))
        else:
            self.comp_q_text.clear()
            self.comp_q_options.clear()
            if hasattr(self, 'comp_part_mode'):
                self.comp_part_mode.setCurrentIndex(0)
            self.comp_q_answer_style.setCurrentText('None')
            self.comp_q_answer_lines.setValue(2)
            self.comp_q_marks.setValue(0)
            self.comp_q_answer_key.clear()
        self._updating_comp = False
        if hasattr(self, 'comp_part_mode'):
            self._update_comp_part_mode()

    def update_comp_question(self, *args):
        if self._updating_comp or not (0 <= self.comp_selected < len(self.comp_items)):
            return
        item = self.comp_items[self.comp_selected]
        item['text'] = self.comp_q_text.toPlainText().replace('\ufffc', ' [equation] ')
        item['text_html'] = self.comp_q_text.toHtml()
        opt_plain, opt_html = extract_rich_lines(self.comp_q_options, drop_empty=True)
        item['options'] = opt_plain
        item['options_html'] = opt_html
        item['answer_style'] = self.comp_q_answer_style.currentText()
        item['answer_lines'] = self.comp_q_answer_lines.value()
        item['marks'] = self.comp_q_marks.value()
        item['answer_key'] = self.comp_q_answer_key.text().strip()
        list_item = self.comp_list.item(self.comp_selected)
        if list_item is not None:
            list_item.setText(self._comp_item_label(self.comp_selected, item))
        self._schedule_live_preview()

    def add_comp_question(self):
        default_style = self.comp_q_answer_style.currentText() if self.comp_items else 'None'
        default_lines = self.comp_q_answer_lines.value() if self.comp_items else 2
        self.comp_items.append({'text': '', 'text_html': '', 'options': [], 'options_html': [], 'answer_style': default_style, 'answer_lines': default_lines, 'marks': 0, 'answer_key': ''})
        self._refresh_comp_list(len(self.comp_items) - 1)
        self.comp_q_text.setFocus()

    def move_comp_question(self, delta):
        idx = self.comp_selected
        new_idx = idx + delta
        if 0 <= idx < len(self.comp_items) and 0 <= new_idx < len(self.comp_items):
            self.comp_items[idx], self.comp_items[new_idx] = self.comp_items[new_idx], self.comp_items[idx]
            self._refresh_comp_list(new_idx)

    def remove_comp_question(self):
        if 0 <= self.comp_selected < len(self.comp_items):
            del self.comp_items[self.comp_selected]
            nxt = min(self.comp_selected, len(self.comp_items) - 1)
            self._refresh_comp_list(nxt)

    def update_order_mode(self, *args):
        is_sort = self.order_mode_combo.currentData() == 'sort_two'
        self.sort_cols_widget.setVisible(is_sort)
        self._schedule_live_preview()

    # --- Picture options card helpers (used by Multiple choice -> Picture options) ---
    def _clear_layout_widgets(self, layout):
        while layout.count():
            child = layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def load_picture_choice(self, data=None):
        data = data or {}
        raw = data.get('picture_options') or []
        self.pic_choice_items = [
            {'image': str(it.get('image') or ''), 'label': str(it.get('label') or '')}
            for it in raw if isinstance(it, dict)
        ]
        self._rebuild_pic_choice_rows()

    def _rebuild_pic_choice_rows(self):
        self._clear_layout_widgets(self.pic_choice_rows_layout)
        self._pic_key_badges = []
        if not self.pic_choice_items:
            empty = QLabel('No picture options yet. Click "+ Add picture" to add image cards.')
            empty.setObjectName('subtle'); empty.setWordWrap(True)
            self.pic_choice_rows_layout.addWidget(empty)
            return
        cur_key = (self.q_answer_key.text() if hasattr(self, 'q_answer_key') else '').strip().upper()
        cur_letter = cur_key[0] if cur_key and 'A' <= cur_key[0] <= 'Z' and (len(cur_key) == 1 or cur_key[1] in (' ', '(', ')', '.', ':', '-', ',')) else ''
        for idx, item in enumerate(self.pic_choice_items):
            card = QFrame(); card.setObjectName('subPanel')
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if not self._android:
                card.setMinimumHeight(58)
            letter = chr(65 + idx) if idx < 26 else str(idx + 1)
            badge = QPushButton(letter)
            badge.setObjectName('mcqKeyBadge')
            badge.setCheckable(True)
            badge.setChecked(bool(cur_letter and letter == cur_letter))
            badge.setFixedSize(28, 28)
            badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            badge.setToolTip(f'Click to mark ({letter}) as the correct answer')
            badge.clicked.connect(lambda checked, l=letter: self._mcq_answer_key_picked(l if checked else ''))
            self._pic_key_badges.append((letter, badge))
            thumb = QLabel(); thumb.setFixedSize(44, 44); thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setStyleSheet('border: 1px solid #cbd7e0; background: white; border-radius: 4px;')
            raw_b64 = item.get('image', '')
            if raw_b64:
                try:
                    img = QImage.fromData(base64.b64decode(raw_b64, validate=True))
                    if not img.isNull():
                        thumb.setPixmap(QPixmap.fromImage(img).scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                    else:
                        thumb.setText('?')
                except (ValueError, TypeError):
                    thumb.setText('?')
            else:
                thumb.setText('No\nimg')
                thumb.setStyleSheet('border: 1px dashed #9fb2c2; background: #f8fafc; color: #64748b; font-size: 9px; border-radius: 4px;')
            lbl_edit = QLineEdit(item.get('label', '')); lbl_edit.setFont(self.urdu_ui_font)
            lbl_edit.setPlaceholderText('Optional caption…')
            lbl_edit.setFixedHeight(42 if self._android else 34)
            lbl_edit.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
            lbl_edit.textChanged.connect(lambda val, i=idx: self._update_pic_choice_label(i, val))
            img_btn = QPushButton('Image…'); img_btn.setObjectName('subtleToggle'); img_btn.clicked.connect(lambda _c=False, i=idx: self._pick_picture_option_image(i))
            up_btn = QPushButton('↑'); up_btn.setObjectName('miniIconBtn'); up_btn.setFixedSize(26, 28); up_btn.setEnabled(idx > 0); up_btn.clicked.connect(lambda _c=False, i=idx: self._move_picture_option(i, -1))
            dn_btn = QPushButton('↓'); dn_btn.setObjectName('miniIconBtn'); dn_btn.setFixedSize(26, 28); dn_btn.setEnabled(idx < len(self.pic_choice_items) - 1); dn_btn.clicked.connect(lambda _c=False, i=idx: self._move_picture_option(i, 1))
            rm_btn = QPushButton('×'); rm_btn.setObjectName('miniIconBtn'); rm_btn.setFixedSize(26, 28); rm_btn.setToolTip('Remove option'); rm_btn.clicked.connect(lambda _c=False, i=idx: self._remove_picture_option(i))
            if self._android:
                cv = QVBoxLayout(card); cv.setContentsMargins(8, 6, 8, 6); cv.setSpacing(6)
                r1 = QHBoxLayout(); r1.setSpacing(6)
                r1.addWidget(badge); r1.addWidget(thumb); r1.addWidget(lbl_edit, 1)
                cv.addLayout(r1)
                r2 = QHBoxLayout(); r2.setSpacing(6)
                r2.addWidget(img_btn); r2.addStretch()
                for b in (up_btn, dn_btn, rm_btn):
                    r2.addWidget(b)
                cv.addLayout(r2)
            else:
                row = QHBoxLayout(card); row.setContentsMargins(8, 6, 8, 6); row.setSpacing(6)
                row.addWidget(badge); row.addWidget(thumb); row.addWidget(lbl_edit, 1)
                for b in (img_btn, up_btn, dn_btn, rm_btn):
                    row.addWidget(b)
            self.pic_choice_rows_layout.addWidget(card)

    def _update_pic_choice_label(self, idx, val):
        if 0 <= idx < len(self.pic_choice_items):
            self.pic_choice_items[idx]['label'] = val
            self._schedule_live_preview()

    def add_picture_option(self, image_b64='', label=''):
        self.pic_choice_items.append({'image': image_b64, 'label': label})
        self._rebuild_pic_choice_rows()
        self._schedule_live_preview()

    def _pick_picture_option_image(self, idx):
        if not (0 <= idx < len(self.pic_choice_items)):
            return
        path, _ = QFileDialog.getOpenFileName(self, 'Choose option image', '', 'Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if not path:
            return
        try:
            data = read_file_bytes(path)
            if QImage.fromData(data).isNull():
                raise ValueError('Unsupported or invalid image')
            self.pic_choice_items[idx]['image'] = base64.b64encode(data).decode('ascii')
            self._rebuild_pic_choice_rows()
            self._schedule_live_preview()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Image error', str(exc))

    def _move_picture_option(self, idx, delta):
        new_idx = idx + delta
        if 0 <= idx < len(self.pic_choice_items) and 0 <= new_idx < len(self.pic_choice_items):
            self.pic_choice_items[idx], self.pic_choice_items[new_idx] = self.pic_choice_items[new_idx], self.pic_choice_items[idx]
            self._rebuild_pic_choice_rows()
            self._schedule_live_preview()

    def _remove_picture_option(self, idx):
        if 0 <= idx < len(self.pic_choice_items):
            del self.pic_choice_items[idx]
            self._rebuild_pic_choice_rows()
            self._schedule_live_preview()

    # --- Counting row helpers ---
    def load_counting(self, data=None):
        data = data or {}
        raw = data.get('count_items') or []
        self.count_items = [
            {
                'symbol': str(it.get('symbol') or 'circle') if str(it.get('symbol') or 'circle') in COUNTING_SYMBOLS else 'circle',
                'count': max(1, min(20, int(it.get('count') or 1))),
                'label': str(it.get('label') or ''),
            }
            for it in raw if isinstance(it, dict)
        ]
        self._rebuild_count_rows()

    def _rebuild_count_rows(self):
        self._clear_layout_widgets(self.count_rows_layout)
        if not self.count_items:
            empty = QLabel('No counting rows yet. Click "+ Stars", "+ Apples", or "+ Row" to insert shapes.')
            empty.setObjectName('subtle'); empty.setWordWrap(True)
            self.count_rows_layout.addWidget(empty)
            return
        for idx, item in enumerate(self.count_items):
            row_w = QFrame(); row_w.setObjectName('subPanel')
            row_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            num_lbl = QLabel(f'{idx + 1}.'); num_lbl.setObjectName('rowIndexBadge')
            sym_combo = QComboBox()
            for sym in COUNTING_SYMBOLS:
                icon = QIcon(QPixmap.fromImage(counting_symbol_icon(sym, 18)))
                sym_combo.addItem(icon, sym.capitalize(), sym)
            sym_combo.setCurrentIndex(max(0, COUNTING_SYMBOLS.index(item['symbol'])))
            sym_combo.currentIndexChanged.connect(lambda _i, r=idx, cb=sym_combo: self._update_count_row(r, 'symbol', cb.currentData()))
            if self._android:
                configure_mobile_combo(sym_combo)
            cnt_spin = QSpinBox(); cnt_spin.setRange(1, 20); cnt_spin.setValue(int(item['count']))
            cnt_spin.setFixedWidth(64 if self._android else 56)
            cnt_spin.valueChanged.connect(lambda val, r=idx: self._update_count_row(r, 'count', val))
            lbl_edit = QLineEdit(item.get('label', '')); lbl_edit.setFont(self.urdu_ui_font)
            lbl_edit.setPlaceholderText('Optional label')
            lbl_edit.setFixedHeight(42 if self._android else 34)
            lbl_edit.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
            lbl_edit.textChanged.connect(lambda val, r=idx: self._update_count_row(r, 'label', val))
            rm_btn = QPushButton('×'); rm_btn.setObjectName('miniIconBtn'); rm_btn.setFixedSize(26, 28); rm_btn.setToolTip('Remove row'); rm_btn.clicked.connect(lambda _c=False, r=idx: self._remove_count_row(r))
            if self._android:
                cv = QVBoxLayout(row_w); cv.setContentsMargins(8, 6, 8, 6); cv.setSpacing(6)
                r1 = QHBoxLayout(); r1.setSpacing(6)
                r1.addWidget(num_lbl); r1.addWidget(sym_combo, 1); r1.addWidget(QLabel('×')); r1.addWidget(cnt_spin); r1.addWidget(rm_btn)
                cv.addLayout(r1)
                cv.addWidget(lbl_edit)
            else:
                row = QHBoxLayout(row_w); row.setContentsMargins(8, 5, 8, 5); row.setSpacing(6)
                row.addWidget(num_lbl); row.addWidget(sym_combo); row.addWidget(QLabel('×')); row.addWidget(cnt_spin); row.addWidget(lbl_edit, 1); row.addWidget(rm_btn)
            self.count_rows_layout.addWidget(row_w)

    def _update_count_row(self, idx, key, val):
        if 0 <= idx < len(self.count_items):
            self.count_items[idx][key] = val
            self._schedule_live_preview()

    def add_count_row(self, symbol='star', count=5, label=''):
        sym = symbol if symbol in COUNTING_SYMBOLS else 'circle'
        self.count_items.append({'symbol': sym, 'count': max(1, min(20, int(count))), 'label': label})
        self._rebuild_count_rows()
        self._schedule_live_preview()

    def _remove_count_row(self, idx):
        if 0 <= idx < len(self.count_items):
            del self.count_items[idx]
            self._rebuild_count_rows()
            self._schedule_live_preview()

    def update_mcq_mode(self, *args):
        kind = normalize_question_type(self.kind.currentText())
        is_mcq = kind == 'Multiple choice'
        is_matching = kind == 'Match Columns'
        is_pic = is_mcq and self.mcq_mode_combo.currentData() == 'picture'
        self.mcq_group.setVisible(is_mcq)
        self.match_group.setVisible(is_matching)
        self.mcq_list_editor.setVisible(is_mcq and not is_pic)
        self.pic_choice_group.setVisible(is_pic)
        if is_mcq:
            self._place_extra_editor('mcq')
            self.extra_label.setText('Options · one per line')
            show_bulk = (not is_pic) and self.mcq_list_editor.is_bulk_mode()
            self.mcq_bulk_host.setVisible(show_bulk)
            self.extra_label.setVisible(show_bulk)
            self.extra.setVisible(show_bulk)
            self.match_bulk_host.hide()
            if not is_pic:
                self.mcq_list_editor.sync_from_source()
        elif is_matching:
            self._place_extra_editor('match')
            self.extra_label.setText('Column A · one item per line')
            show_bulk = self.match_pairs_editor.is_bulk_mode()
            self.match_bulk_host.setVisible(show_bulk)
            self.extra_label.setVisible(show_bulk)
            self.extra.setVisible(show_bulk)
            self.match_label.setVisible(show_bulk)
            self.match.setVisible(show_bulk)
            self.mcq_bulk_host.hide()
            self.match_pairs_editor.sync_from_source()
        else:
            self.mcq_bulk_host.hide()
            self.match_bulk_host.hide()
            self.extra_label.hide()
            self.extra.hide()
            self.match_label.hide()
            self.match.hide()
        if is_pic and not self.pic_choice_items:
            self._rebuild_pic_choice_rows()
        self._schedule_live_preview()

    def _sync_answer_area_visibility(self):
        kind = normalize_question_type(self.kind.currentText())
        show_outer = kind in OUTER_ANSWER_TYPES or self.answer_style.currentText() != 'None'
        self.answer_area_widget.setVisible(show_outer)
        show_size = self.answer_style.currentText() != 'None'
        if hasattr(self, 'answer_lines_label'):
            self.answer_lines_label.setVisible(show_size)
        self.answer_lines.setVisible(show_size)

    def update_type(self):
        # Guard against ever landing on a non-selectable category header row.
        if self.kind.currentData() == 'header':
            for idx in range(self.kind.count()):
                if self.kind.itemData(idx) == 'type':
                    self.kind.setCurrentIndex(idx)
                    return
        kind = normalize_question_type(self.kind.currentText())
        is_mcq = kind == 'Multiple choice'
        is_matching = kind == 'Match Columns'
        self.mcq_opts_row.setVisible(is_mcq)
        self.match_titles_row.setVisible(is_matching)
        self.update_mcq_mode()
        self.blanks_group.setVisible(kind == 'Fill in the blanks')
        self.tf_group.setVisible(kind == 'True / False')
        self.ct_group.setVisible(kind == 'Circle / tick')
        self.order_group.setVisible(kind == 'Ordering / sorting')
        self.update_order_mode()
        self.tracing_group.setVisible(kind == 'Tracing / handwriting')
        self.draw_group.setVisible(kind == 'Draw / colour')
        self.counting_group.setVisible(kind == 'Counting')
        if kind == 'Counting' and not self.count_items:
            self._rebuild_count_rows()
        self.table_group.setVisible(kind == 'Table')
        self.activity_group.setVisible(kind == 'Activity / Clocks')
        self.words_group.setVisible(kind == 'Words / Sentences')
        is_comp = kind == 'Comprehension / Sub-questions'
        if is_comp and not self.comp_items:
            self.comp_items = [{'text': '', 'text_html': '', 'options': [], 'options_html': [], 'answer_style': 'None', 'answer_lines': 2, 'marks': 0, 'answer_key': ''}]
            self._refresh_comp_list(0)
        self.comp_group.setVisible(is_comp)
        if is_comp:
            self.update_comp_passage_visible()
        # Contextual authoring aids: prompt label, adaptive height, blank button, image canvas, answer area
        self.prompt_label.setText(PROMPT_LABELS.get(kind, 'Question'))
        if not self._android:
            if kind in PRIMARY_PROMPT_TYPES:
                self.text.setMinimumHeight(88)
                self.text.setMaximumHeight(150)
            else:
                self.text.setMinimumHeight(52)
                self.text.setMaximumHeight(88)
        self.insert_blank_btn.setVisible(kind in BLANK_BUTTON_TYPES)
        self.text.setPlaceholderText(PROMPT_PLACEHOLDERS.get(kind, 'Write your question here — English, اردو, or both'))
        if self.edit_item is None and kind not in OUTER_ANSWER_TYPES and self.answer_style.currentText() != 'None':
            self.answer_style.setCurrentText('None')
        self._sync_answer_area_visibility()
        self._sync_draft_layout_visibility()
        self._schedule_live_preview()
    def changed(self, *args):
        if not self.loading:
            self.status.setText('Saving…'); self.header_title.setText(self.fields['test'].text().strip() or 'Untitled test'); self.timer.start()

    def invalidate_body_edits(self):
        """Generated questions are authoritative after any outline change."""
        edits = self.exam.get('paper_edits', {})
        removed = False
        for key in (body_key(True), body_key(False)):
            if key in edits:
                del edits[key]
                removed = True
        return removed

    def invalidate_chrome_edits(self):
        """Header/footer snapshots contain metadata and must never go stale."""
        edits = self.exam.get('paper_edits', {})
        removed = False
        for key in ('header', 'footer'):
            if key in edits:
                del edits[key]
                removed = True
        return removed

    def discard_stale_body_edits(self):
        edits = self.exam.get('paper_edits', {})
        removed = False
        for answers in (True, False):
            key = body_key(answers)
            if key in edits and not body_edit_matches_outline(self.exam, edits[key]):
                del edits[key]
                removed = True
        return removed

    def _enforce_locked_branding(self, exam=None):
        if not self._branding_locked:
            return
        target = self.exam if exam is None else exam
        target['school'] = FIXED_SCHOOL_NAME
        target['school_logo'] = ''
        edits = target.get('paper_edits')
        if isinstance(edits, dict):
            edits.pop('header', None)

    def paper_details_changed(self, *args):
        if self.loading:
            return
        self.invalidate_body_edits()
        self.invalidate_chrome_edits()
        self._preview_dirty = True
        self.changed()
        if self.tabs.currentIndex() == 2 and self.paper_part.currentData() == 'body':
            self.refresh_preview()
    def persist(self):
        if self.loading: return False
        self._flush_paper_edit()
        try:
            for k, field in self.fields.items(): self.exam[k] = field.text()
            self._enforce_locked_branding()
            self.exam_id = self.library.save(self.exam, self.exam_id); self.status.setText('Saved' if self._android else 'Saved locally'); self.timer.stop(); return True
        except Exception as exc:
            self.status.setText('Save failed'); QMessageBox.critical(self,'Could not save',str(exc)); return False
    def save_paper(self):
        if (self.edit_item is not None or self.editor_has_content()) and not self.save_question(): return
        self.persist()
    def restore_last_exam(self):
        exam_id = self.library.last_exam_id()
        if exam_id is None:
            self.new_exam(); return
        try:
            self.set_exam(self.library.load(exam_id), exam_id)
        except Exception as exc:
            QMessageBox.critical(self, 'Could not open last paper', str(exc))
            self.status.setText('Open failed')
    def populate_recent(self):
        self.recent_menu.clear()
        rows = self.library.list()[:10]
        if not rows:
            self.recent_menu.addAction('No recent papers').setEnabled(False)
            return
        for exam_id, title, updated in rows:
            action = self.recent_menu.addAction(f'{title}  ·  {updated[:10]}')
            action.setToolTip(f'Last saved {updated}')
            action.triggered.connect(lambda checked=False, ident=exam_id: self.open_recent(ident))
    def open_recent(self, exam_id):
        if exam_id == self.exam_id: return
        if not self.confirm_discard(): return
        try:
            exam = self.library.load(exam_id)
            if self.exam_id is not None and not self.persist(): return
            self.set_exam(exam, exam_id)
        except Exception as exc:
            QMessageBox.critical(self, 'Could not open paper', str(exc))
    def set_exam(self, exam, exam_id=None):
        self._paper_edit_timer.stop(); self._pending_paper_key = None
        self.loading=True; self.exam=exam; self.exam.setdefault('sections',[]); self.exam_id=exam_id
        self._enforce_locked_branding()
        for k,field in self.fields.items(): field.setText(str(exam.get(k,'')))
        self.clear_editor(); self.rebuild(); self.loading=False
        self.discard_stale_body_edits()
        self.persist(); self._mark_preview_dirty()
    def confirm_discard(self):
        return not self.editor_has_content() or QMessageBox.question(self, 'Discard draft?', 'The question in the editor has not been added or updated. Discard it?') == QMessageBox.StandardButton.Yes
    def new_exam(self):
        if not self.confirm_discard(): return
        if self.exam_id is not None and not self.persist(): return
        exam = blank_exam()
        if not self._branding_locked:
            exam.update(self.library.get_branding())
        self._enforce_locked_branding(exam)
        self.set_exam(exam)
    def edit_branding(self):
        if self._branding_locked:
            return
        dialog = SchoolBrandingDialog(self, self.library.get_branding())
        if not dialog.exec(): return
        branding = dialog.branding()
        try:
            self.library.save_branding(branding)
            self.fields['school'].setText(branding['school'])
            self.exam['school_logo'] = branding['school_logo']
            self.invalidate_body_edits()
            self.invalidate_chrome_edits()
            self.persist(); self._mark_preview_dirty()
        except Exception as exc: QMessageBox.critical(self, 'Could not save school branding', str(exc))
    def open_library(self):
        if not self.confirm_discard(): return
        if not self.persist(): return
        dlg=QDialog(self); dlg.setWindowTitle('Test library')
        if self._android:
            fit_mobile_dialog(dlg, self, max_width=460, height_ratio=0.78)
        else:
            dlg.resize(480,400)
        layout=QVBoxLayout(dlg); listing=QListWidget(); layout.addWidget(listing, 1)
        if self._android:
            enable_touch_scroll(listing)
        for ident,title,updated in self.library.list():
            listing.addItem(f'{title}  —  {updated[:10]}'); listing.item(listing.count()-1).setData(Qt.ItemDataRole.UserRole,ident)
        op=QPushButton('Open'); op.setObjectName('primaryButton'); exp_btn=QPushButton('Export…'); imp_btn=QPushButton('Import…'); delete=QPushButton('Delete')
        row=QHBoxLayout(); layout.addLayout(row)
        if self._android:
            close_btn = QPushButton('Close'); close_btn.clicked.connect(dlg.reject)
            row.addWidget(op, 1); row.addWidget(delete, 1); row.addWidget(close_btn, 1)
            io_row=QHBoxLayout(); layout.addLayout(io_row)
            io_row.addWidget(exp_btn, 1); io_row.addWidget(imp_btn, 1)
        else:
            row.addWidget(op, 1); row.addWidget(exp_btn, 1); row.addWidget(imp_btn, 1); row.addWidget(delete, 1)
        op.clicked.connect(dlg.accept); listing.itemDoubleClicked.connect(lambda _: dlg.accept())
        def export_selected():
            item=listing.currentItem()
            if item:
                ident=item.data(Qt.ItemDataRole.UserRole)
                self.export_json(self.library.load(ident))
        def import_into_library():
            path, _ = QFileDialog.getOpenFileName(
                dlg,
                'Import paper (.paperify.json)',
                '',
                'Paperify paper (*.paperify.json *.json);;All files (*)',
            )
            if not path:
                return
            try:
                imported = import_exam_json(path)
                self._enforce_locked_branding(imported)
                new_id = self.library.save(imported)
                title = (imported.get('test') or 'Untitled test').strip()
                listing.insertItem(0, f'{title}  —  just now')
                listing.item(0).setData(Qt.ItemDataRole.UserRole, new_id)
                listing.setCurrentRow(0)
            except Exception as exc:
                QMessageBox.critical(dlg, 'Import failed', str(exc))
        exp_btn.clicked.connect(export_selected)
        imp_btn.clicked.connect(import_into_library)
        deleted_current = False
        def remove():
            nonlocal deleted_current
            item=listing.currentItem()
            if item and QMessageBox.question(dlg,'Delete test','Permanently delete this test?') == QMessageBox.StandardButton.Yes:
                ident=item.data(Qt.ItemDataRole.UserRole); self.library.delete(ident); listing.takeItem(listing.row(item))
                if ident == self.exam_id:
                    deleted_current = True; self.exam_id = None; self.timer.stop()
        delete.clicked.connect(remove)
        accepted = dlg.exec()
        if accepted and listing.currentItem():
            ident=listing.currentItem().data(Qt.ItemDataRole.UserRole); self.set_exam(self.library.load(ident),ident)
        elif deleted_current:
            exam = blank_exam()
            if not self._branding_locked:
                exam.update(self.library.get_branding())
            self._enforce_locked_branding(exam)
            self.set_exam(exam)
    def import_old(self):
        if not self.confirm_discard(): return
        path,_=QFileDialog.getOpenFileName(self,'Import old CSV','','CSV files (*.csv)')
        if path:
            try:
                imported = import_csv(path)
                self._enforce_locked_branding(imported)
                if self.persist(): self.set_exam(imported)
            except Exception as exc: QMessageBox.critical(self,'Import failed',str(exc))
    def _section_label(self, path):
        names = []
        sections = self.exam['sections']
        for idx in path:
            sec = sections[idx]
            names.append(sec.get('name', 'Section'))
            sections = sec.get('sections', [])
        return ' › '.join(names)

    def _select_section_path(self, path):
        target = _as_path(path)
        for idx in range(self.section.count()):
            if _as_path(self.section.itemData(idx)) == target:
                self.section.setCurrentIndex(idx)
                return

    def _parent_choices(self, exclude_path=None):
        exclude = _as_path(exclude_path)
        choices = [('(Top level)', None)]
        for path, sec in iter_sections(self.exam['sections']):
            if exclude is not None and path[:len(exclude)] == exclude:
                continue
            indent = '  ' * (len(path) - 1)
            prefix = f'{indent}└ ' if len(path) > 1 else ''
            choices.append((f"{prefix}{sec.get('name', 'Section')}", path))
        return choices

    def _sections_list_for_parent(self, parent_path):
        parent_path = _as_path(parent_path)
        if parent_path is None:
            return self.exam['sections']
        return section_at(self.exam, parent_path).setdefault('sections', [])

    def _remove_section_at(self, path):
        path = _as_path(path)
        parent_list = self._sections_list_for_parent(path[:-1] or None)
        return parent_list.pop(path[-1])

    def _find_question_tree_item(self, sec_path, q_idx):
        target = (_as_path(sec_path), int(q_idx))
        def walk(parent_item):
            count = parent_item.childCount() if parent_item is not None else self.tree.topLevelItemCount()
            for i in range(count):
                child = parent_item.child(i) if parent_item is not None else self.tree.topLevelItem(i)
                if child.data(0, ITEM_KIND_ROLE) == 'question':
                    raw = child.data(0, ITEM_PATH_ROLE)
                    if raw is not None and (_as_path(raw[0]), int(raw[1])) == target:
                        return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(None)

    def rebuild(self):
        self.loading=True; self.tree.clear(); self.section.clear()
        section_font = QFont(self.urdu_ui_font)
        section_font.setBold(True)
        section_count = [0]
        question_count = [0]

        def add_section_nodes(sections, parent_widget, prefix=()):
            for idx, sec in enumerate(sections or ()):
                if not isinstance(sec, dict):
                    continue
                path = prefix + (idx,)
                section_count[0] += 1
                self.section.addItem(self._section_label(path), path)
                item = QTreeWidgetItem(parent_widget, [sec.get('name', 'Section')])
                item.setFont(0, section_font)
                item.setData(0, ITEM_DATA_ROLE, sec)
                item.setData(0, ITEM_KIND_ROLE, 'section')
                item.setData(0, ITEM_PATH_ROLE, path)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDropEnabled)
                for q_idx, q in enumerate(sec.get('questions', [])):
                    question_count[0] += 1
                    tbl = q.get('table_data') if isinstance(q.get('table_data'), dict) else None
                    tbl_summary = f"{tbl.get('rows', len(tbl.get('cells') or []))}×{tbl.get('cols', 0)} table" if tbl else ''
                    cnt_summary = f"{len(q.get('count_items') or [])} counting rows" if q.get('count_items') else ''
                    pic_summary = f"{len(q.get('picture_options') or [])} pictures" if q.get('picture_options') else ''
                    sub_summary = f"{len(q.get('subquestions') or [])} parts" if q.get('subquestions') else ''
                    act_items = (q.get('activity_grid') or {}).get('items') if isinstance(q.get('activity_grid'), dict) else None
                    act_summary = f"{len(act_items)} tiles" if act_items else ''
                    summary = (
                        q.get('text') or q.get('passage') or q.get('equation')
                        or ', '.join(q.get('blank_items', []))
                        or ', '.join(q.get('tf_items', []))
                        or ', '.join(q.get('ct_items', []))
                        or ', '.join(q.get('order_items', []))
                        or ', '.join(q.get('trace_items', []))
                        or ', '.join(q.get('words', []))
                        or cnt_summary or pic_summary or sub_summary or act_summary or tbl_summary or ''
                    )
                    summary = summary.replace('\n', ' ').strip()
                    prefix_or = 'OR · ' if q.get('show_or') else ''
                    marks_tag = f" [{int(q.get('marks'))}]" if int(q.get('marks') or 0) > 0 else ''
                    display_type = normalize_question_type(q.get('type', 'Question'))
                    child = QTreeWidgetItem(item, [f"{prefix_or}{display_type}{marks_tag}: {summary[:65]}"])
                    child.setData(0, ITEM_DATA_ROLE, q)
                    child.setData(0, ITEM_KIND_ROLE, 'question')
                    child.setData(0, ITEM_PATH_ROLE, (path, q_idx))
                    child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
                add_section_nodes(sec.get('sections', []), item, path)
                item.setExpanded(True)

        add_section_nodes(self.exam['sections'], self.tree)
        self.outline_summary.setText(f"{section_count[0]} sections  ·  {question_count[0]} questions")
        if self._android:
            self.outline_hint.setText('Tap + Section to start building your paper.' if not self.exam['sections'] else 'Double-tap an item (or select and tap Edit) to modify it.')
        else:
            self.outline_hint.setText('Start by adding a section, then add your first question.' if not self.exam['sections'] else 'Drag to reorder, nest sections, or move questions. Double-click to edit.')
        self.header_title.setText(self.fields['test'].text().strip() or 'Untitled test')
        self.update_outline_actions(); self.loading=False

    def tree_moved(self,*args):
        # Sections may live at the root or nested inside other sections;
        # questions may only live inside sections and cannot hold children.
        edited = None
        if self.edit_item:
            old_path, old_q = self.edit_item
            edited = section_at(self.exam, old_path)['questions'][old_q]

        def extract_section(item):
            data = item.data(0, ITEM_DATA_ROLE)
            kind = item.data(0, ITEM_KIND_ROLE)
            if kind != 'section' or not isinstance(data, dict) or 'questions' not in data:
                return None
            sec = copy.deepcopy(data)
            sec['questions'] = []
            sec['sections'] = []
            for j in range(item.childCount()):
                child_item = item.child(j)
                child_kind = child_item.data(0, ITEM_KIND_ROLE)
                child_data = child_item.data(0, ITEM_DATA_ROLE)
                if child_kind == 'section':
                    sub = extract_section(child_item)
                    if sub is None:
                        return None
                    sec['sections'].append(sub)
                elif child_kind == 'question' and isinstance(child_data, dict) and 'questions' not in child_data and child_item.childCount() == 0:
                    sec['questions'].append(child_data)
                else:
                    return None
            if not sec['sections']:
                sec.pop('sections', None)
            return sec

        sections = []
        for i in range(self.tree.topLevelItemCount()):
            sec = extract_section(self.tree.topLevelItem(i))
            if sec is None:
                self.rebuild(); return
            sections.append(sec)

        self.exam['sections'] = sections
        self.invalidate_body_edits()
        if edited is not None:
            self.edit_item = next(
                ((path, j) for path, sec in iter_sections(sections) for j, q in enumerate(sec.get('questions', [])) if q == edited),
                None,
            )
        self.rebuild()
        if self.edit_item:
            self._select_section_path(self.edit_item[0])
        self.changed(); self.refresh_preview()

    def _create_section(self, default_parent=None):
        dlg = SectionDialog(self, parent_choices=self._parent_choices(), default_parent=default_parent)
        if not dlg.exec():
            return
        sec = dlg.result_data()
        sec['questions'] = []
        parent_path = dlg.parent_path()
        target = self._sections_list_for_parent(parent_path)
        target.append(sec)
        new_path = (parent_path or ()) + (len(target) - 1,)
        self.invalidate_body_edits()
        self.rebuild()
        self._select_section_path(new_path)
        self.changed(); self._mark_preview_dirty()

    def add_section(self):
        self._create_section(default_parent=None)

    def add_subsection(self):
        sec_path, _ = self.selected_indices()
        self._create_section(default_parent=sec_path)

    def selected_indices(self):
        item = self.tree.currentItem()
        if not item:
            return None, None
        kind = item.data(0, ITEM_KIND_ROLE)
        path_data = item.data(0, ITEM_PATH_ROLE)
        if kind == 'section' and path_data is not None:
            return _as_path(path_data), None
        if kind == 'question' and path_data is not None:
            return _as_path(path_data[0]), int(path_data[1])
        if item.parent():
            return (self.tree.indexOfTopLevelItem(item.parent()),), item.parent().indexOfChild(item)
        return (self.tree.indexOfTopLevelItem(item),), None

    def edit_section(self):
        sec_path, _ = self.selected_indices()
        if sec_path is None:
            return
        sec = section_at(self.exam, sec_path)
        old_parent = sec_path[:-1] or None
        dlg = SectionDialog(self, sec, parent_choices=self._parent_choices(exclude_path=sec_path), default_parent=old_parent)
        if not dlg.exec():
            return
        sec.update(dlg.result_data())
        new_parent = dlg.parent_path()
        if new_parent != old_parent:
            # Resolve destination list before detaching only if unaffected;
            # safer to track target dict reference first!
            dest_sec = section_at(self.exam, new_parent) if new_parent is not None else None
            moved = self._remove_section_at(sec_path)
            dest_list = self.exam['sections'] if dest_sec is None else dest_sec.setdefault('sections', [])
            dest_list.append(moved)
        self.invalidate_body_edits(); self.rebuild(); self.changed(); self._mark_preview_dirty()

    def delete_item(self):
        if not self.confirm_discard(): return
        sec_path, q_idx = self.selected_indices()
        if sec_path is None: return
        prompt = 'Delete the selected item?'
        if q_idx is None:
            sec = section_at(self.exam, sec_path)
            if sec.get('sections') or sec.get('questions'):
                prompt = 'Delete this section along with all of its subsections and questions?'
        if QMessageBox.question(self, 'Delete', prompt) != QMessageBox.StandardButton.Yes: return
        if q_idx is None:
            self._remove_section_at(sec_path)
        else:
            del section_at(self.exam, sec_path)['questions'][q_idx]
        self.invalidate_body_edits()
        self.clear_editor(); self.rebuild(); self.changed(); self._mark_preview_dirty()

    def select_item(self, item, column):
        sec_path, q_idx = self.selected_indices()
        if sec_path is None: return
        if q_idx is None: self.edit_section(); return
        if self.editor_has_content() and not self.confirm_discard(): return
        data = section_at(self.exam, sec_path)['questions'][q_idx]
        self.edit_item = (sec_path, q_idx)
        self._select_section_path(sec_path)
        self.set_equation(data.get('equation', ''), data.get('equation_image', ''))
        raw_kind = data.get('type', 'Short/Long Question')
        kind = normalize_question_type(raw_kind)
        self.kind.setCurrentText(kind)
        self.q_marks.setValue(max(0, min(100, int(data.get('marks') or 0))))
        self.q_show_or.setChecked(bool(data.get('show_or', False)))
        self.q_page_break.setChecked(bool(data.get('page_break_before', False)))
        self.q_answer_key.setText(str(data.get('answer_key') or ''))
        if data.get('text_html'):
            self.text.setHtml(data['text_html'])
        else:
            self.text.setPlainText(data.get('text', ''))
        # Legacy Clock question auto-migrates cleanly into a 1-column 1-tile clock in Activity / Clocks
        grid = data.get('activity_grid')
        outer_answer_style = data.get('answer_style', 'None')
        if kind == 'Activity / Clocks' and not (isinstance(grid, dict) and grid.get('items')) and (data.get('clock') or raw_kind == 'Clock'):
            if outer_answer_style in ('Box', 'Lines', 'Blank space', 'None'):
                tile_ans = outer_answer_style
                outer_answer_style = 'None'
            else:
                tile_ans = 'None'
            grid = {'columns': 1, 'items': [{'kind': 'clock', 'clock': str(data.get('clock') or ''), 'caption': '', 'answer': tile_ans}]}
        self.load_activity(grid)
        self.load_words(data)
        self.load_comprehension(data, raw_kind=raw_kind)
        self.load_picture_choice(data)
        self.load_counting(data)
        self.table_editor.set_data(data.get('table_data'))
        # MCQ & Match
        mcq_cols_val = int(data.get('mcq_columns') or 0)
        mcq_idx = self.mcq_cols.findData(mcq_cols_val if mcq_cols_val in (1, 2, 4) else 0)
        self.mcq_cols.setCurrentIndex(max(0, mcq_idx))
        self.match_col_a_title.setText(str(data.get('col_a_title') or ''))
        self.match_col_b_title.setText(str(data.get('col_b_title') or ''))
        if kind == 'Multiple choice':
            mcq_mode = str(data.get('mcq_mode') or '').strip().lower()
            has_text_opts = any(str(o).strip() for o in (data.get('options') or [])) or any(
                str(h).strip() for h in (data.get('options_html') or [])
            )
            is_pic_mcq = (
                mcq_mode == 'picture'
                or (not mcq_mode and raw_kind == 'Picture choice')
                or (not mcq_mode and bool(data.get('picture_options')) and not has_text_opts)
            )
            self.mcq_mode_combo.setCurrentIndex(1 if is_pic_mcq else 0)
            set_rich_lines(self.extra, data.get('options', []), data.get('options_html'))
            self.match.clear()
            self.update_mcq_mode()
        elif kind == 'Match Columns':
            self.mcq_mode_combo.setCurrentIndex(0)
            set_rich_lines(self.extra, data.get('col_a', []), data.get('col_a_html'))
            set_rich_lines(self.match, data.get('col_b', []), data.get('col_b_html'))
        else:
            self.mcq_mode_combo.setCurrentIndex(0)
            self.extra.clear()
            self.match.clear()
        # Fill in the blanks
        set_rich_lines(self.word_bank_input, data.get('word_bank', []), data.get('word_bank_html'))
        set_rich_lines(self.blank_items_input, data.get('blank_items', []), data.get('blank_items_html'))
        # True / False
        tf_idx = self.tf_style_combo.findData(str(data.get('tf_style') or 'boxes'))
        self.tf_style_combo.setCurrentIndex(max(0, tf_idx))
        set_rich_lines(self.tf_input, data.get('tf_items', []), data.get('tf_items_html'))
        # Circle / tick
        ct_idx = self.ct_mode_combo.findData(str(data.get('ct_mode') or 'circle'))
        self.ct_mode_combo.setCurrentIndex(max(0, ct_idx))
        set_rich_lines(self.ct_input, data.get('ct_items', []))
        # Ordering / sorting
        ord_idx = self.order_mode_combo.findData(str(data.get('order_mode') or 'boxes'))
        self.order_mode_combo.setCurrentIndex(max(0, ord_idx))
        self.sort_col_a_input.setText(str(data.get('sort_col_a') or ''))
        self.sort_col_b_input.setText(str(data.get('sort_col_b') or ''))
        set_rich_lines(self.order_input, data.get('order_items', []))
        self.update_order_mode()
        # Tracing / handwriting
        tr_style = str(data.get('trace_style') or 'Four-line English')
        self.trace_style_combo.setCurrentText(tr_style if tr_style in ('Four-line English', 'Lines') else 'Four-line English')
        self.trace_repeats_spin.setValue(max(1, min(8, int(data.get('trace_repeats') or 4))))
        set_rich_lines(self.trace_input, data.get('trace_items', []))
        # Draw / colour
        dr_idx = self.draw_size_combo.findData(str(data.get('draw_size') or 'medium'))
        self.draw_size_combo.setCurrentIndex(max(0, dr_idx))
        self.draw_boxes_spin.setValue(max(1, min(4, int(data.get('draw_boxes') or 1))))
        self.draw_labels_input.setText(' | '.join(str(x) for x in (data.get('draw_labels') or [])))
        self.image = data.get('image', '')
        try: img = QImage.fromData(base64.b64decode(self.image, validate=True))
        except (ValueError, TypeError): img = QImage()
        self.draft_layout.set_image(img, data.get('image_x', 0.), data.get('image_width', .45), data.get('image_y', 0.))
        self.image_label.setText('Image attached' if self.image else 'No image attached')
        self.answer_style.setCurrentText(outer_answer_style)
        self.answer_lines.setValue(int(data.get('answer_lines', 3)))
        self._sync_answer_area_visibility()
        self._sync_draft_layout_visibility()
        self._sync_all_structured_editors()
        self.save_q.setText('Update question'); self.editor_heading.setText('Edit question'); self.tabs.setCurrentIndex(1)
        if getattr(self, 'live_q_preview', None) is not None and self.live_q_preview.isVisible():
            self.live_q_preview.render_now()
        if self._android:
            self.editor_scroll.verticalScrollBar().setValue(0)

    def clear_editor(self):
        self.set_equation('')
        self.remove_image()
        self.load_activity()
        self.load_words()
        self.load_picture_choice()
        self.load_counting()
        self.table_editor.reset()
        self.edit_item = None
        self.text.clear()
        self.load_comprehension()
        self.extra.clear(); self.match.clear()
        self.mcq_mode_combo.setCurrentIndex(0)
        self.mcq_cols.setCurrentIndex(0)
        self.match_col_a_title.clear(); self.match_col_b_title.clear()
        self.word_bank_input.clear(); self.blank_items_input.clear()
        self.tf_style_combo.setCurrentIndex(0); self.tf_input.clear()
        self.ct_mode_combo.setCurrentIndex(0); self.ct_input.clear()
        self.order_mode_combo.setCurrentIndex(0); self.sort_col_a_input.clear(); self.sort_col_b_input.clear(); self.order_input.clear()
        self.trace_style_combo.setCurrentIndex(0); self.trace_repeats_spin.setValue(4); self.trace_input.clear()
        self.draw_size_combo.setCurrentIndex(1); self.draw_boxes_spin.setValue(1); self.draw_labels_input.clear()
        self.q_marks.setValue(0); self.q_show_or.setChecked(False); self.q_page_break.setChecked(False); self.q_answer_key.clear()
        self.image = ''; self.image_label.setText('No image attached')
        self.answer_style.setCurrentText('None'); self.answer_lines.setValue(3)
        self.save_q.setText('Add question'); self.editor_heading.setText('Create a question')
        for q_ed in self._rich_q_editors:
            q_ed.setCurrentCharFormat(QTextCharFormat())
        for w in (
            self.mcq_list_editor, self.match_pairs_editor, self.blank_statements_editor,
            self.tf_list_editor, self.ct_list_editor, self.order_list_editor,
            self.trace_rows_editor, self.words_list_editor,
        ):
            if hasattr(w, 'bulk_btn') and w.bulk_btn.isChecked():
                w.bulk_btn.setChecked(False)
        self._sync_all_structured_editors()
        self._active_q_editor = self.text; self._sync_question_format_buttons(self.text)
        self.update_type()
        if getattr(self, 'live_q_preview', None) is not None and self.live_q_preview.isVisible():
            self.live_q_preview.render_now()
    def attach_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Choose image','','Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if path:
            self.load_image_file(path)

    def load_image_file(self, path):
        try:
            data = read_file_bytes(path)
            img = QImage.fromData(data)
            if img.isNull():
                raise ValueError('Unsupported or invalid image')
            self.image = base64.b64encode(data).decode('ascii')
            self.image_label.setText('Image attached' if str(path).startswith('content://') else Path(path).name)
            self.draft_layout.set_image(img, 0., .45)
            self._sync_draft_layout_visibility()
            self._schedule_live_preview()
        except (ValueError, OSError) as exc:
            QMessageBox.critical(self, 'Image error', str(exc))

    def remove_image(self):
        self.image = ''
        self.image_label.setText('No image attached')
        self.draft_layout.set_image(QImage(), 0., .45)
        self._sync_draft_layout_visibility()
        self._schedule_live_preview()

    def save_question(self):
        sec_idx = self.section.currentIndex()
        sec_path = _as_path(self.section.currentData()) if sec_idx >= 0 else None
        if sec_path is None: QMessageBox.warning(self,'Section needed','Add a section first.'); return False
        kind = normalize_question_type(self.kind.currentText())
        words, words_html = [], []
        table_data = None
        comp_subs = []
        blank_items, blank_items_html = [], []
        wb_items, wb_html = [], []
        tf_items, tf_items_html = [], []
        ct_items, order_items, trace_items = [], [], []
        pic_opts = []
        mcq_mode = 'text'
        mcq_options, mcq_options_html = [], []
        count_rows = []
        if kind == 'Words / Sentences':
            words, words_html = extract_rich_lines(self.words_input, drop_empty=True)
            if not words and not any('<img' in h.lower() for h in words_html):
                QMessageBox.warning(self, 'Words needed', 'Enter at least one word or phrase.'); return False
        elif kind == 'Comprehension / Sub-questions':
            self.update_comp_question()
            if self.comp_has_passage.isChecked():
                if not self.comp_passage.toPlainText().strip() and '<img' not in self.comp_passage.toHtml().lower():
                    QMessageBox.warning(self, 'Passage needed', 'Enter the reading passage, or uncheck "Include reading passage".'); return False
            comp_subs = [
                copy.deepcopy(sq) for sq in self.comp_items
                if (sq.get('text') or '').strip()
                or sq.get('options')
                or any('<img' in str(h).lower() for h in sq.get('options_html', []))
                or '<img' in (sq.get('text_html') or '').lower()
            ]
            if not comp_subs:
                QMessageBox.warning(self, 'Parts needed', 'Add at least one sub-question part.'); return False
        elif kind == 'Multiple choice':
            mcq_mode = str(self.mcq_mode_combo.currentData() or 'text')
            if mcq_mode == 'picture':
                pic_opts = [
                    {'image': it.get('image', ''), 'label': str(it.get('label') or '').strip()}
                    for it in self.pic_choice_items
                    if it.get('image') or str(it.get('label') or '').strip()
                ]
                if not pic_opts:
                    QMessageBox.warning(self, 'Picture options needed', 'Add at least one picture option (image or label).'); return False
            else:
                mcq_options, mcq_options_html = extract_rich_lines(self.extra, drop_empty=True)
                if not self.text.toPlainText().strip() and not self.image and not self.equation and not mcq_options:
                    QMessageBox.warning(self, 'Question needed', 'Enter a question prompt or multiple choice options.'); return False
        elif kind == 'Fill in the blanks':
            wb_raw, wb_raw_html = extract_rich_lines(self.word_bank_input, drop_empty=True)
            for p_line, r_line in zip(wb_raw, wb_raw_html):
                if ',' in p_line and '<img' not in r_line.lower():
                    parts = [w.strip() for w in p_line.split(',') if w.strip()]
                    wb_items.extend(parts)
                    wb_html.extend([''] * len(parts))
                else:
                    wb_items.append(p_line)
                    wb_html.append(r_line)
            blank_items, blank_items_html = extract_rich_lines(self.blank_items_input, drop_empty=True)
            if not blank_items and not self.text.toPlainText().strip() and not wb_items:
                QMessageBox.warning(self, 'Blanks needed', 'Enter a prompt or at least one blank statement.'); return False
        elif kind == 'True / False':
            tf_items, tf_items_html = extract_rich_lines(self.tf_input, drop_empty=True)
            if not tf_items and not self.text.toPlainText().strip():
                QMessageBox.warning(self, 'Statements needed', 'Enter at least one True / False statement or prompt.'); return False
        elif kind == 'Circle / tick':
            ct_items, _ = extract_rich_lines(self.ct_input, drop_empty=True)
            if not ct_items:
                QMessageBox.warning(self, 'Choices needed', 'Enter at least one row of choices (e.g. Vowels: a / b / e).'); return False
        elif kind == 'Ordering / sorting':
            order_items, _ = extract_rich_lines(self.order_input, drop_empty=True)
            if not order_items:
                QMessageBox.warning(self, 'Items needed', 'Enter at least one item to order or sort.'); return False
        elif kind == 'Tracing / handwriting':
            trace_items, _ = extract_rich_lines(self.trace_input, drop_empty=True)
            if not trace_items:
                QMessageBox.warning(self, 'Tracing text needed', 'Enter at least one letter, word, or phrase to trace.'); return False
        elif kind == 'Draw / colour':
            if not self.text.toPlainText().strip() and not self.draw_labels_input.text().strip():
                QMessageBox.warning(self, 'Instruction needed', 'Enter a drawing instruction or box label.'); return False
        elif kind == 'Counting':
            count_rows = [dict(it) for it in self.count_items]
            if not count_rows:
                QMessageBox.warning(self, 'Shapes needed', 'Add at least one counting row.'); return False
        elif kind == 'Table':
            table_data = self.table_editor.get_data()
            if not table_data.get('rows'):
                QMessageBox.warning(self, 'Table needed', 'Add at least one row to the table.'); return False
        elif kind == 'Activity / Clocks':
            self.update_activity_tile()
            if not self.activity_items:
                QMessageBox.warning(self, 'Activity needed', 'Add at least one clock or activity tile.'); return False
            for item in self.activity_items:
                value = item.get('clock', '').strip()
                if item.get('kind') == 'clock' and value:
                    match = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', value)
                    if not match or not (1 <= int(match.group(1)) <= 12 and 0 <= int(match.group(2)) <= 59):
                        QMessageBox.warning(self, 'Invalid activity clock', 'Each clock must use 1:00 to 12:59, or be blank.'); return False
        elif not self.text.toPlainText().strip() and not self.image and not self.equation:
            QMessageBox.warning(self,'Question needed','Enter a question, equation, or image.'); return False
        # Migrate the old detached equation field on save. New equations are
        # already inline in `text_html` and carry their MathLive image/LaTeX
        # together as a normal rich-text object.
        if self.equation and 'Equation: ' not in self.text.toHtml():
            image = QImage()
            if self.equation_image:
                try: image = QImage.fromData(base64.b64decode(self.equation_image, validate=True))
                except (ValueError, TypeError): pass
            self.text.moveCursor(QTextCursor.MoveOperation.End)
            if self.text.toPlainText().strip(): self.text.insertPlainText(' ')
            self.text.insert_equation(self.equation, image)
        question_html = self.text.toHtml()
        question_text = self.text.toPlainText().replace('\ufffc', ' [equation] ')
        q = {
            'equation': self.equation,
            'equation_image': self.equation_image,
            'text_html': question_html,
            'image_x': self.draft_layout.x,
            'image_y': self.draft_layout.y,
            'image_width': self.draft_layout.width_ratio,
            'type': kind,
            'text': question_text,
            'image': self.image,
            'answer_style': self.answer_style.currentText(),
            'answer_lines': self.answer_lines.value(),
            'activity_grid': {'columns': self.activity_columns.value(), 'items': copy.deepcopy(self.activity_items)} if kind == 'Activity / Clocks' else {},
            'marks': self.q_marks.value(),
            'show_or': self.q_show_or.isChecked(),
            'page_break_before': self.q_page_break.isChecked(),
            'answer_key': self.q_answer_key.text().strip(),
        }
        if kind == 'Multiple choice':
            cols_val = int(self.mcq_cols.currentData() or 0)
            q['mcq_mode'] = mcq_mode
            q['mcq_columns'] = cols_val if cols_val in (1, 2, 4) else 0
            if mcq_mode == 'picture':
                q['picture_options'] = pic_opts
                q['options'], q['options_html'] = [], []
            else:
                q['options'], q['options_html'] = mcq_options, mcq_options_html
        if kind == 'Match Columns':
            q['col_a'], q['col_a_html'] = extract_rich_lines(self.extra, drop_empty=False)
            q['col_b'], q['col_b_html'] = extract_rich_lines(self.match, drop_empty=False)
            q['col_a_title'] = self.match_col_a_title.text().strip()
            q['col_b_title'] = self.match_col_b_title.text().strip()
        if kind == 'Fill in the blanks':
            q['word_bank'] = wb_items
            q['word_bank_html'] = wb_html
            q['blank_items'] = blank_items
            q['blank_items_html'] = blank_items_html
        if kind == 'True / False':
            q['tf_items'] = tf_items
            q['tf_items_html'] = tf_items_html
            q['tf_style'] = str(self.tf_style_combo.currentData() or 'boxes')
        if kind == 'Circle / tick':
            q['ct_items'] = ct_items
            q['ct_mode'] = str(self.ct_mode_combo.currentData() or 'circle')
        if kind == 'Ordering / sorting':
            q['order_items'] = order_items
            q['order_mode'] = str(self.order_mode_combo.currentData() or 'boxes')
            q['sort_col_a'] = self.sort_col_a_input.text().strip()
            q['sort_col_b'] = self.sort_col_b_input.text().strip()
        if kind == 'Tracing / handwriting':
            q['trace_items'] = trace_items
            q['trace_style'] = self.trace_style_combo.currentText()
            q['trace_repeats'] = self.trace_repeats_spin.value()
        if kind == 'Draw / colour':
            q['draw_size'] = str(self.draw_size_combo.currentData() or 'medium')
            q['draw_boxes'] = self.draw_boxes_spin.value()
            raw_lbls = self.draw_labels_input.text().strip()
            if '|' in raw_lbls:
                q['draw_labels'] = [s.strip() for s in raw_lbls.split('|')]
            elif ',' in raw_lbls:
                q['draw_labels'] = [s.strip() for s in raw_lbls.split(',')]
            else:
                q['draw_labels'] = [raw_lbls] if raw_lbls else []
        if kind == 'Counting':
            q['count_items'] = count_rows
        if kind == 'Words / Sentences':
            q['words'] = words
            q['words_html'] = words_html
            q['words_layout'] = 'columns' if self.words_layout.currentIndex() == 1 else 'word_lines'
            q['words_numbered'] = self.words_numbered.isChecked()
            q['words_line_style'] = self.words_line_style.currentText()
            q['words_lines_per_word'] = self.words_lines_per_word.value()
            q['words_columns'] = self.words_columns.value()
        if kind == 'Comprehension / Sub-questions':
            if self.comp_has_passage.isChecked():
                q['passage'] = self.comp_passage.toPlainText()
                q['passage_html'] = self.comp_passage.toHtml()
            else:
                q['passage'] = ''
                q['passage_html'] = ''
            q['subquestions'] = comp_subs
        if kind == 'Table' and table_data is not None:
            q['table_data'] = table_data
        target_questions = section_at(self.exam, sec_path).setdefault('questions', [])
        if self.edit_item:
            old_path, old_q = self.edit_item
            del section_at(self.exam, old_path)['questions'][old_q]
            if old_path == sec_path:
                target_questions.insert(old_q, q)
            else:
                target_questions.append(q)
        else:
            target_questions.append(q)
        self.invalidate_body_edits()
        self.clear_editor(); self.rebuild(); self._select_section_path(sec_path); self.changed(); self._mark_preview_dirty()
        if self._android:
            self.editor_scroll.verticalScrollBar().setValue(0)
        return True

    def paper_key(self):
        part = self.paper_part.currentData()
        if part == 'header' and not self._branding_locked:
            return 'header'
        if part == 'footer':
            return 'footer'
        if part == 'answer_key':
            return 'answer_key'
        return body_key(self.with_answers.isChecked())

    def update_paper_hint(self):
        key = self.paper_key()
        if key == 'answer_key':
            self.paper_hint.setText('Read-only Answer Key preview generated from question answer keys and marks. Export via File → Export Answer Key PDF…')
            return
        custom = key in self.exam.get('paper_edits', {}) or self._pending_paper_key == key
        if self._android:
            if key == 'footer':
                hint = 'Use {page} and {pages} for page numbers.'
            elif self.preview.isReadOnly():
                hint = 'Swipe to scroll paper · Tap "Edit text" to edit directly.'
            else:
                hint = 'Editing paper text · Tap "Done" when finished to scroll freely.'
            if custom:
                hint += ' (Custom layout)'
            self.paper_hint.setText(hint)
            return
        if key == 'header':
            hint = 'The running header appears from page two.'
        elif key == 'footer':
            hint = 'Use {page} and {pages} for automatic page numbers.'
        else:
            hint = 'Click an image to reveal its canvas frame. Drag the image to move it, or drag the teal corner handle to resize it. Drop image files directly onto the paper. Adding or changing questions regenerates this paper body automatically.'
        if custom:
            hint += ' This custom layout is saved separately from the outline.'
        else:
            hint += ' Editing saves a custom layout for this view.'
        self.paper_hint.setText(hint)

    def _flush_paper_edit(self):
        self._paper_edit_timer.stop()
        key = self._pending_paper_key
        if key is None:
            return
        self._pending_paper_key = None
        if not self.loading and key != 'answer_key':
            self.exam.setdefault('paper_edits', {})[key] = self.preview.toHtml()

    def paper_edited(self):
        if self.loading:
            return
        key = self.paper_key()
        if key == 'answer_key':
            return
        if self._android:
            # Debounce expensive full-document HTML serialization on mobile keystrokes.
            self._pending_paper_key = key
            self._paper_edit_timer.start()
        else:
            self._pending_paper_key = None
            self.exam.setdefault('paper_edits', {})[key] = self.preview.toHtml()
        self.update_paper_hint()
        self.placement_panel.hide()
        self.changed()

    def reset_paper_part(self):
        self._flush_paper_edit()
        edits = self.exam.get('paper_edits', {})
        key = self.paper_key()
        if key == 'answer_key':
            self.refresh_preview()
            return
        if key in edits and QMessageBox.question(self, 'Restore generated layout?',
                'Replace the edits in this view with the current generated layout?') == QMessageBox.StandardButton.Yes:
            del edits[key]
            self.refresh_preview()
            self.changed()

    def load_paper_part(self):
        self._flush_paper_edit()
        key = self.paper_key()
        is_answer_key = key == 'answer_key'
        if key in (body_key(True), body_key(False)) and self.discard_stale_body_edits():
            self.changed()
        if is_answer_key:
            doc = make_answer_key_document(self.exam)
        elif key in ('header', 'footer'):
            doc = running_document(self.exam, key)
        else:
            doc = make_document(self.exam, self.with_answers.isChecked(), portable=True)
        self.preview.blockSignals(True)
        doc.setParent(self.preview)
        self.preview.setDocument(doc)
        self.preview_doc = doc
        if is_answer_key:
            self.preview.setReadOnly(True)
        elif not self._android:
            self.preview.setReadOnly(False)
        else:
            self.preview.setReadOnly(not getattr(self, 'mobile_edit_paper_btn', None) or not self.mobile_edit_paper_btn.isChecked())
        self.preview.blockSignals(False)
        self._preview_dirty = False
        self.update_paper_hint()

    def refresh_preview(self):
        self._flush_paper_edit()
        for k,field in self.fields.items(): self.exam[k]=field.text()
        self._enforce_locked_branding()
        self.load_paper_part()
        raw_current = self.image_selector.currentData()
        current = (_as_path(raw_current[0]), int(raw_current[1])) if raw_current is not None else None
        self.image_selector.blockSignals(True); self.image_selector.clear()
        for sec_path, section in iter_sections(self.exam['sections']):
            sec_label = self._section_label(sec_path)
            for qi, q in enumerate(section.get('questions', [])):
                if q.get('image'):
                    label = q.get('text', '').replace('\n', ' ')[:35] or 'Image question'
                    self.image_selector.addItem(f"{sec_label} · {qi+1}. {label}", (sec_path, qi))
        if current is not None:
            for idx in range(self.image_selector.count()):
                raw = self.image_selector.itemData(idx)
                if raw is not None and (_as_path(raw[0]), int(raw[1])) == current:
                    self.image_selector.setCurrentIndex(idx)
                    break
        self.image_selector.blockSignals(False)
        is_ak = self.paper_part.currentData() == 'answer_key'
        if hasattr(self, 'preview_toolbar_widget'):
            self.preview_toolbar_widget.setVisible(not is_ak and (not self._android or getattr(self, 'mobile_edit_paper_btn', None) is not None and self.mobile_edit_paper_btn.isChecked()))
        self.placement_panel.setVisible(self.image_selector.count() > 0 and self.paper_part.currentData() == 'body' and self.paper_key() not in self.exam.get('paper_edits', {})); self.select_layout_image()
    def select_layout_image(self, *args):
        selected = self.image_selector.currentData()
        self.image_layout.setEnabled(selected is not None)
        self.layout_hint.setText('Drag the image or its lower-right handle. Changes save automatically.' if selected is not None else 'Add an image to a question to arrange it here.')
        if selected is None:
            self.image_layout.set_image(QImage(), 0., .45); return
        sec_path, qi = _as_path(selected[0]), int(selected[1]); q = section_at(self.exam, sec_path)['questions'][qi]
        try: img = QImage.fromData(base64.b64decode(q.get('image', ''), validate=True))
        except (ValueError, TypeError): img = QImage()
        self.image_layout.set_image(img, q.get('image_x', 0.), q.get('image_width', .45), q.get('image_y', 0.))
    def image_layout_changed(self, x, width, y):
        selected = self.image_selector.currentData()
        if selected is None: return
        sec_path, qi = _as_path(selected[0]), int(selected[1]); q = section_at(self.exam, sec_path)['questions'][qi]
        q['image_x'] = x; q['image_width'] = width; q['image_y'] = y
        if self.edit_item == (sec_path, qi) and self.image == q.get('image'):
            self.draft_layout.set_image(self.image_layout.image, x, width, y)
        item = self._find_question_tree_item(sec_path, qi)
        if item is not None:
            item.setData(0, ITEM_DATA_ROLE, q)
        self.invalidate_body_edits()
        self.changed()
        self.load_paper_part()
    def export(self):
        if self.editor_has_content() and QMessageBox.question(self, 'Question draft', 'The question in the editor has not been added or updated. Export the saved paper anyway?') != QMessageBox.StandardButton.Yes: return
        self.persist()
        if self._android:
            dlg = MobileExportDialog(self, self.exam, self.with_answers.isChecked())
            dlg.exec()
            self.with_answers.setChecked(dlg.answers_check.isChecked())
            return
        path,_=QFileDialog.getSaveFileName(self,'Export PDF',(self.exam.get('subject') or 'test')+'.pdf','PDF files (*.pdf)')
        if path:
            if not path.startswith('content://') and not path.lower().endswith('.pdf'): path += '.pdf'
            try: export_pdf(self.exam,path,self.with_answers.isChecked()); QMessageBox.information(self,'Exported',f'Saved to {path}')
            except Exception as exc: QMessageBox.critical(self,'Export failed',str(exc))
    def closeEvent(self,event):
        if not self.confirm_discard(): event.ignore(); return
        self.timer.stop()
        self._paper_edit_timer.stop()
        if not self.persist(): event.ignore(); return
        if self._android:
            self._disconnect_mobile_keyboard()
        self.library.db.close(); event.accept()

def _configure_runtime_env():
    if sys.platform.startswith('linux'):
        # Bundled offline MathLive editor loads local HTML; disable Chromium's
        # user-namespace sandbox when unprivileged namespaces are restricted
        # (Ubuntu 24.04 AppArmor, AppImage, containers).
        os.environ.setdefault('QTWEBENGINE_DISABLE_SANDBOX', '1')
    if getattr(sys, 'frozen', False):
        for var in ('QT_PLUGIN_PATH', 'QML2_IMPORT_PATH', 'QML_IMPORT_PATH'):
            os.environ.pop(var, None)


def _load_app_icon():
    icons_dir = Path(__file__).resolve().parent / 'assets' / 'icons'
    for filename in ('paperify.png', 'paperify.svg'):
        path = icons_dir / filename
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    return QIcon()


def _self_check():
    import tempfile
    from .equations import render_equation

    font_family = register_urdu_font()
    if not font_family:
        raise RuntimeError('Failed to register Urdu font')
    brand_font = register_brand_font()
    if not brand_font:
        raise RuntimeError('Failed to register bundled Revue brand font')
    school_logo = bundled_school_logo()
    if school_logo.isNull():
        raise RuntimeError('Failed to load bundled school logo')
    if not is_android():
        mathlive_html = Path(__file__).resolve().parent / 'assets' / 'mathlive' / 'editor.html'
        if not mathlive_html.is_file():
            raise RuntimeError(f'Missing MathLive asset: {mathlive_html}')
    eq_image = render_equation(r'\frac53+\frac48')
    if eq_image.isNull():
        raise RuntimeError('Equation renderer returned a null image')
    exam = {
        'school': 'Paperify Self Check',
        'test': 'Packaging Verification',
        'sections': [{'name': 'A', 'questions': [
            {'text': 'Verify Urdu: یہ ایک سوال ہے', 'equation': r'\frac53', 'answer_style': 'Lines', 'answer_lines': 1},
        ]}],
    }
    with tempfile.TemporaryDirectory() as tmp:
        pdf_path = Path(tmp) / 'check.pdf'
        export_pdf(exam, pdf_path)
        if not pdf_path.read_bytes().startswith(b'%PDF'):
            raise RuntimeError('PDF export did not produce a valid PDF header')
    print('Paperify self-check OK')
    return 0


def run():
    if '--version' in sys.argv[1:] or '-V' in sys.argv[1:]:
        from . import __version__
        print(f'Paperify {__version__}')
        return 0
    _configure_runtime_env()
    from . import __version__
    app=QApplication(sys.argv)
    if is_android():
        # Fusion renders custom touch stylesheets cleanly and avoids sluggish
        # Android native QStyle redraws on combos, spinboxes, and buttons.
        app.setStyle('Fusion')
    app.setApplicationName('Paperify')
    app.setApplicationVersion(__version__)
    app.setDesktopFileName('paperify')
    icon = _load_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    register_urdu_font()
    if '--check' in sys.argv[1:]:
        return _self_check()
    window=App()
    if not icon.isNull():
        window.setWindowIcon(icon)
    if is_android():
        window.showMaximized()
    else:
        window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(run())
