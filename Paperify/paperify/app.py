"""Paperify: an offline, printable test builder."""
import base64
import copy
import os
import re
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QIcon, QImage, QPixmap, QShortcut, QKeySequence, QTextCursor
from PySide6.QtWidgets import (QApplication, QWidget, QMainWindow, QVBoxLayout, QHBoxLayout,
    QLabel, QTextEdit, QPushButton, QComboBox, QTreeWidget, QTreeWidgetItem, QMessageBox,
    QLineEdit, QSpinBox, QFormLayout, QGroupBox, QFileDialog, QDialog, QDialogButtonBox,
    QAbstractItemView, QSplitter, QListWidget, QCheckBox, QInputDialog,
    QStackedWidget, QButtonGroup, QGridLayout, QFrame, QScrollArea, QSizePolicy, QMenu)
from .storage import Library, import_csv
from .document import body_edit_matches_outline, export_pdf, make_document, register_urdu_font
from .paper_editor import PaperEditor
from .document import body_key, running_document
from .layout_editor import ImageLayout
from .activity_layout import ActivityGridCanvas
from .equations import EquationDialog, image_to_base64

TYPES = ['Short/Long Question', 'Multiple choice', 'Fill in the blanks', 'True / False', 'Match Columns', 'Picture prompt', 'Picture choice', 'Clock', 'Multi-column activity', 'Tracing / handwriting', 'Draw / colour', 'Ordering / sorting', 'Circle / tick', 'Counting', 'Sentence completion']
STYLES = ['None', 'Lines', 'Four-line English', 'Blank space', 'Box']

def blank_exam():
    return {'school':'', 'test':'Untitled test', 'code':'', 'session':'', 'paper_date':'', 'syllabus':'', 'class':'', 'subject':'', 'time':'', 'marks':'', 'sections':[]}

class SectionDialog(QDialog):
    def __init__(self, parent, section=None):
        super().__init__(parent); self.setWindowTitle('Section details')
        section = section or {}; layout = QVBoxLayout(self); form = QFormLayout(); layout.addLayout(form)
        self.name = QLineEdit(section.get('name','')); self.desc = QLineEdit(section.get('desc',''))
        self.marks = QSpinBox(); self.marks.setRange(0,1000); self.marks.setValue(int(section.get('marks_per_q',1)))
        self.count = QSpinBox(); self.count.setRange(0,1000); self.count.setValue(int(section.get('attempt_count',1)))
        for label, widget in [('Title',self.name),('Instructions',self.desc),('Marks per question',self.marks),('Questions to attempt',self.count)]: form.addRow(label,widget)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
    def result_data(self):
        return {'name':self.name.text().strip() or 'Section', 'desc':self.desc.text(), 'marks_per_q':self.marks.value(), 'attempt_count':self.count.value()}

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
            data = Path(path).read_bytes()
            if QImage.fromData(data).isNull(): raise ValueError('Unsupported or invalid image')
            self.logo = base64.b64encode(data).decode('ascii'); self.update_preview()
        except (OSError, ValueError) as exc: QMessageBox.critical(self, 'Could not load logo', str(exc))

    def remove_logo(self): self.logo = ''; self.update_preview()
    def branding(self): return {'school': self.name.text().strip(), 'school_logo': self.logo}

class App(QMainWindow):
    def __init__(self):
        super().__init__(); self.library = Library(); self.exam = blank_exam(); self.exam_id = None; self.loading = False; self.edit_item = None; self.image = ''
        self.urdu_ui_font = QFont(register_urdu_font(), 13)
        self.setWindowTitle('Paperify'); self.resize(1280, 850)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(500); self.timer.timeout.connect(self.persist)
        self.build_ui(); self.restore_last_exam()
    def build_ui(self):
        root = QWidget(); root.setObjectName('appRoot'); self.setCentralWidget(root)
        outer = QVBoxLayout(root); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)

        header = QFrame(); header.setObjectName('header'); top = QHBoxLayout(header)
        top.setContentsMargins(24, 14, 24, 14); top.setSpacing(12)
        brand = QLabel('PAPERIFY'); brand.setObjectName('brand'); top.addWidget(brand)
        divider = QLabel(' / '); divider.setObjectName('mutedHeader'); top.addWidget(divider)
        self.header_title = QLabel('Untitled test'); self.header_title.setObjectName('headerTitle'); top.addWidget(self.header_title, 1)
        self.status = QLabel('Saved locally'); self.status.setObjectName('saveStatus'); top.addWidget(self.status)
        file_button = QPushButton('File')
        file_button.setObjectName('headerButton')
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
        file_menu.addAction('Import CSV…', self.import_old)
        top.insertWidget(1, file_button)
        export_button = QPushButton('Export PDF'); export_button.setObjectName('primaryButton'); export_button.clicked.connect(self.export); top.addWidget(export_button)
        outer.addWidget(header)

        split = QSplitter(Qt.Orientation.Horizontal); split.setChildrenCollapsible(False); outer.addWidget(split, 1)
        sidebar = QFrame(); sidebar.setObjectName('sidebar'); side = QVBoxLayout(sidebar)
        side.setContentsMargins(20, 22, 20, 20); side.setSpacing(10); split.addWidget(sidebar)
        self.navigation = QButtonGroup(self)
        for index, label in enumerate(('Paper details', 'Question editor', 'Paper editor')):
            button = QPushButton(label)
            button.setObjectName('navigation')
            button.setCheckable(True)
            self.navigation.addButton(button, index)
            side.addWidget(button)
        self.navigation.button(0).setChecked(True)
        side.addSpacing(14)
        title = QLabel('Paper outline'); title.setObjectName('sectionHeading'); side.addWidget(title)
        self.outline_summary = QLabel(); self.outline_summary.setObjectName('subtle'); side.addWidget(self.outline_summary)
        self.tree = QTreeWidget(); self.tree.setFont(self.urdu_ui_font); self.tree.setHeaderHidden(True); self.tree.setIndentation(18)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove); self.tree.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.tree.model().rowsMoved.connect(self.tree_moved); self.tree.itemDoubleClicked.connect(self.select_item)
        self.tree.itemSelectionChanged.connect(self.update_outline_actions); side.addWidget(self.tree, 1)
        self.outline_hint = QLabel(); self.outline_hint.setWordWrap(True); self.outline_hint.setObjectName('subtle'); side.addWidget(self.outline_hint)
        actions = QHBoxLayout(); side.addLayout(actions)
        add = QPushButton('+ Section'); add.clicked.connect(self.add_section); actions.addWidget(add)
        self.edit_outline = QPushButton('Edit'); self.edit_outline.clicked.connect(self.edit_selected); actions.addWidget(self.edit_outline)
        self.delete_outline = QPushButton('Delete'); self.delete_outline.clicked.connect(self.delete_item); actions.addWidget(self.delete_outline)
        new_question = QPushButton('+ New question'); new_question.setObjectName('secondaryButton'); new_question.clicked.connect(self.start_question); side.addWidget(new_question)

        workspace = QWidget(); work = QVBoxLayout(workspace); work.setContentsMargins(28, 22, 28, 20); split.addWidget(workspace); split.setSizes([340, 860])
        self.tabs = QStackedWidget()
        self.navigation.idClicked.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(lambda index: self.navigation.button(index).setChecked(True))
        work.addWidget(self.tabs)

        details = QWidget(); details_layout = QVBoxLayout(details); details_layout.setContentsMargins(18, 22, 18, 18)
        heading = QLabel('Paper details')
        heading.setObjectName('pageHeading')
        details_layout.addWidget(heading)
        self.fields = {}
        groups = (
            ('School and paper identity', [('school', 'School'), ('test', 'Test title'), ('code', 'Paper code'), ('session', 'Academic session')]),
            ('Exam details', [('class', 'Class'), ('subject', 'Subject'), ('time', 'Duration'), ('marks', 'Total marks'), ('paper_date', 'Paper date'), ('syllabus', 'Syllabus / coverage')]),
        )
        for group_title, fields in groups:
            card = QGroupBox(group_title)
            grid = QGridLayout(card)
            grid.setContentsMargins(16, 18, 16, 14)
            for i, (key, label) in enumerate(fields):
                field = QLineEdit()
                field.setFont(self.urdu_ui_font)
                field.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
                field.textChanged.connect(self.paper_details_changed)
                self.fields[key] = field
                caption = QLabel(label)
                caption.setBuddy(field)
                row, col = divmod(i, 2)
                grid.addWidget(caption, row * 2, col)
                grid.addWidget(field, row * 2 + 1, col)
                grid.setColumnStretch(col, 1)
            if fields[0][0] == 'school':
                branding = QPushButton('School name and logo…')
                branding.clicked.connect(self.edit_branding)
                grid.addWidget(branding, ((len(fields) + 1) // 2) * 2, 0, 1, 2, Qt.AlignmentFlag.AlignLeft)
            details_layout.addWidget(card)
        details_layout.addStretch()
        self.tabs.addWidget(details)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        editor = QWidget(); ql = QVBoxLayout(editor); ql.setContentsMargins(18, 22, 18, 18); ql.setSpacing(10)
        self.editor_heading = QLabel('Create a question'); self.editor_heading.setObjectName('pageHeading'); ql.addWidget(self.editor_heading)
        editor_help = QLabel('Choose a format, write the prompt, then add it to a section.'); editor_help.setObjectName('subtle'); editor_help.setWordWrap(True); ql.addWidget(editor_help)
        qform = QFormLayout(); qform.setVerticalSpacing(12); qform.setHorizontalSpacing(22); ql.addSpacing(8); ql.addLayout(qform)
        self.section = QComboBox(); self.kind = QComboBox(); self.kind.addItems(TYPES); self.kind.currentTextChanged.connect(self.update_type)
        qform.addRow('Section', self.section); qform.addRow('Question type', self.kind)
        label = QLabel('Question or instruction'); label.setObjectName('fieldLabel'); ql.addWidget(label)
        self.text = PaperEditor(); self.text.setFont(self.urdu_ui_font); self.text.setPlaceholderText('Write your question here — English, اردو, or both'); self.text.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.text.setMinimumHeight(105); self.text.setMaximumHeight(150); ql.addWidget(self.text)
        self.equation = ''
        self.equation_image = ''
        self.equation_button = QPushButton('Insert maths equation…')
        self.equation_button.clicked.connect(self.edit_equation)
        self.equation_button.setToolTip('Insert a MathLive equation exactly where the text cursor is.')
        ql.addWidget(self.equation_button)
        self.extra_label = QLabel(); self.extra_label.setObjectName('fieldLabel'); ql.addWidget(self.extra_label)
        self.extra = QTextEdit(); self.extra.setFont(self.urdu_ui_font); self.extra.setPlaceholderText('One item per line'); self.extra.setMinimumHeight(90); self.extra.setMaximumHeight(140); self.extra.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); ql.addWidget(self.extra)
        self.match_label = QLabel('Column B · one item per line'); self.match_label.setObjectName('fieldLabel'); ql.addWidget(self.match_label)
        self.match = QTextEdit(); self.match.setFont(self.urdu_ui_font); self.match.setPlaceholderText('One item per line'); self.match.setMinimumHeight(90); self.match.setMaximumHeight(140); self.match.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); ql.addWidget(self.match)
        row = QHBoxLayout(); ql.addLayout(row); self.image_label = QLabel('No image attached'); self.image_label.setObjectName('subtle'); row.addWidget(self.image_label, 1)
        button = QPushButton('Attach image'); button.clicked.connect(self.attach_image); row.addWidget(button)
        button = QPushButton('Remove'); button.clicked.connect(self.remove_image); row.addWidget(button)
        self.draft_layout = ImageLayout()
        self.draft_layout.setAcceptDrops(True)
        self.draft_layout.setToolTip('Drop an image, drag to position it, or drag its lower-right corner to resize.')
        self.draft_layout.fileDropped.connect(self.load_image_file)
        ql.addWidget(self.draft_layout)
        self.clock = QLineEdit(); self.clock.setFont(self.urdu_ui_font); self.clock.setPlaceholderText('Clock hands: HH:MM, or leave empty for a blank clock'); ql.addWidget(self.clock)
        self.activity_items, self.activity_selected, self._updating_activity = [], -1, False
        self.activity_group = QGroupBox('Multi-column activity designer')
        activity_layout = QVBoxLayout(self.activity_group)
        activity_help = QLabel('Build repeatable tiles—clocks, images, prompts and answer areas. Drag tiles in the canvas to reorder them.')
        activity_help.setObjectName('subtle'); activity_help.setWordWrap(True); activity_layout.addWidget(activity_help)
        activity_bar = QHBoxLayout(); activity_layout.addLayout(activity_bar)
        activity_bar.addWidget(QLabel('Columns'))
        self.activity_columns = QSpinBox(); self.activity_columns.setRange(1, 4); self.activity_columns.setValue(3); self.activity_columns.valueChanged.connect(self.activity_columns_changed); activity_bar.addWidget(self.activity_columns)
        preset = QPushButton('3 clocks + boxes'); preset.clicked.connect(self.activity_clock_preset); activity_bar.addWidget(preset)
        add_clock = QPushButton('+ Clock'); add_clock.clicked.connect(lambda: self.add_activity_tile('clock')); activity_bar.addWidget(add_clock)
        add_image = QPushButton('+ Image'); add_image.clicked.connect(self.add_activity_image); activity_bar.addWidget(add_image)
        add_prompt = QPushButton('+ Prompt'); add_prompt.clicked.connect(lambda: self.add_activity_tile('prompt')); activity_bar.addWidget(add_prompt)
        remove_tile = QPushButton('Remove selected'); remove_tile.clicked.connect(self.remove_activity_tile); activity_bar.addWidget(remove_tile); activity_bar.addStretch()
        self.activity_canvas = ActivityGridCanvas(); self.activity_canvas.itemsChanged.connect(self.activity_tiles_reordered); self.activity_canvas.selectionChanged.connect(self.activity_tile_selected); self.activity_canvas.fileDropped.connect(self.activity_image_dropped); activity_layout.addWidget(self.activity_canvas)
        activity_form = QFormLayout(); activity_layout.addLayout(activity_form)
        self.activity_caption = QLineEdit(); self.activity_caption.setFont(self.urdu_ui_font); self.activity_caption.setPlaceholderText('Optional label below the tile'); self.activity_caption.editingFinished.connect(self.update_activity_tile); activity_form.addRow('Tile label', self.activity_caption)
        self.activity_clock = QLineEdit(); self.activity_clock.setFont(self.urdu_ui_font); self.activity_clock.setPlaceholderText('HH:MM, or blank'); self.activity_clock.editingFinished.connect(self.update_activity_tile); activity_form.addRow('Clock time', self.activity_clock)
        self.activity_answer = QComboBox(); self.activity_answer.addItems(['Box', 'Lines', 'Blank space', 'None']); self.activity_answer.currentTextChanged.connect(self.update_activity_tile); activity_form.addRow('Answer area', self.activity_answer)
        ql.addWidget(self.activity_group)
        answer_label = QLabel('Student answer area'); answer_label.setObjectName('fieldLabel'); ql.addWidget(answer_label)
        ans = QHBoxLayout(); ql.addLayout(ans); self.answer_style = QComboBox(); self.answer_style.addItems(STYLES); ans.addWidget(self.answer_style, 1)
        ans.addWidget(QLabel('Size')); self.answer_lines = QSpinBox(); self.answer_lines.setRange(1, 20); self.answer_lines.setValue(3); ans.addWidget(self.answer_lines)
        answer_hint = QLabel('Choose lines, handwriting guides, a box, or blank space.'); answer_hint.setObjectName('subtle'); answer_hint.setWordWrap(True); ql.addWidget(answer_hint)
        editor_page = QWidget()
        editor_page_layout = QVBoxLayout(editor_page)
        editor_page_layout.addWidget(scroll, 1)
        buttons = QHBoxLayout()
        editor_page_layout.addLayout(buttons)
        self.save_q = QPushButton('Add question'); self.save_q.setObjectName('primaryButton'); self.save_q.clicked.connect(self.save_question); buttons.addWidget(self.save_q)
        button = QPushButton('Clear editor'); button.clicked.connect(self.clear_editor); buttons.addWidget(button); buttons.addStretch()
        ql.addStretch(); scroll.setWidget(editor); self.tabs.addWidget(editor_page)

        preview_page = QWidget(); pv = QVBoxLayout(preview_page); pv.setContentsMargins(18, 22, 18, 18)
        preview_bar = QHBoxLayout(); pv.addLayout(preview_bar)
        preview_title = QLabel('Paper editor'); preview_title.setObjectName('pageHeading'); preview_bar.addWidget(preview_title, 1)
        self.with_answers = QCheckBox('Include answer space'); self.with_answers.setChecked(True); self.with_answers.toggled.connect(self.refresh_preview); preview_bar.addWidget(self.with_answers)
        self.paper_part = QComboBox()
        self.paper_part.addItems(['Paper body', 'Running header', 'Footer'])
        self.paper_part.currentIndexChanged.connect(self.refresh_preview)
        preview_bar.addWidget(self.paper_part)
        self.paper_hint = QLabel()
        self.paper_hint.setObjectName('subtle')
        self.paper_hint.setWordWrap(True)
        pv.addWidget(self.paper_hint)
        toolbar = QHBoxLayout()
        pv.addLayout(toolbar)
        preview_split = QSplitter(Qt.Orientation.Horizontal); preview_split.setChildrenCollapsible(False); pv.addWidget(preview_split, 1)
        self.preview = PaperEditor(); self.preview.setObjectName('paperPreview'); self.preview.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth); self.preview.setLineWrapColumnOrWidth(680); preview_split.addWidget(self.preview)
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
        bold = QPushButton('Bold')
        bold.clicked.connect(lambda: self.preview.setFontWeight(400 if self.preview.fontWeight() >= 700 else 700))
        toolbar.addWidget(bold)
        italic = QPushButton('Italic')
        italic.clicked.connect(lambda: self.preview.setFontItalic(not self.preview.fontItalic()))
        toolbar.addWidget(italic)
        for label, align in [('Left', Qt.AlignmentFlag.AlignLeft), ('Center', Qt.AlignmentFlag.AlignHCenter),
                             ('Right', Qt.AlignmentFlag.AlignRight)]:
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, alignment=align: self.preview.setAlignment(alignment))
            toolbar.addWidget(button)
        toolbar.addStretch()
        placement = self.placement_panel = QWidget(); place_layout = QVBoxLayout(placement); place_layout.setContentsMargins(14, 0, 0, 0)
        heading = QLabel('Image placement'); heading.setObjectName('sectionHeading'); place_layout.addWidget(heading)
        tip = QLabel('Select an image below. Drag it across the paper and drag the corner to resize. Text flows above and below it.'); tip.setObjectName('subtle'); tip.setWordWrap(True); place_layout.addWidget(tip)
        self.image_selector = QComboBox(); self.image_selector.currentIndexChanged.connect(self.select_layout_image); place_layout.addWidget(self.image_selector)
        self.image_layout = ImageLayout(); self.image_layout.layoutChanged.connect(self.image_layout_changed); place_layout.addWidget(self.image_layout)
        self.layout_hint = QLabel('Add an image to a question to arrange it here.'); self.layout_hint.setObjectName('subtle'); self.layout_hint.setWordWrap(True); place_layout.addWidget(self.layout_hint); place_layout.addStretch()
        preview_split.addWidget(placement); preview_split.setSizes([600, 300])
        self.tabs.addWidget(preview_page); self.tabs.currentChanged.connect(self.tab_changed)
        self.update_type(); self.update_outline_actions()
        self.setStyleSheet("""
            QMainWindow, QWidget#appRoot { background: #f4f6f9; color: #202b3b; }
            QWidget { font-size: 13px; color: #202b3b; }
            QFrame#header { background: #172a3e; }
            QLabel#brand { color: #f0cf71; font-weight: 800; letter-spacing: 2px; font-size: 15px; }
            QLabel#headerTitle { color: white; font-weight: 600; font-size: 14px; }
            QLabel#mutedHeader, QLabel#saveStatus { color: #b6c8d5; }
            QFrame#sidebar { background: #eaf0f4; border-right: 1px solid #d7e1e8; }
            QLabel#sectionHeading { font-size: 18px; font-weight: 700; color: #172a3e; }
            QLabel#pageHeading { font-size: 23px; font-weight: 700; color: #172a3e; }
            QLabel#subtle { color: #617486; font-size: 12px; }
            QLabel#fieldLabel { font-weight: 600; }
            QLineEdit, QTextEdit, QComboBox, QSpinBox, QTreeWidget, QListWidget { background: white; border: 1px solid #cbd7e0; border-radius: 6px; padding: 7px; selection-background-color: #c8e9e0; selection-color: #152d39; }
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QTreeWidget:focus { border: 1px solid #168979; }
            QTreeWidget::item { padding: 7px 4px; border-radius: 4px; }
            QPushButton { background: white; border: 1px solid #bfced8; border-radius: 6px; padding: 8px 13px; font-weight: 600; }
            QPushButton:hover { background: #e5f3f0; border-color: #7abeb1; }
            QPushButton:disabled { color: #a0aeba; background: #f2f4f6; border-color: #dbe3e9; }
            QPushButton#headerButton { background: #263d52; color: white; border-color: #496074; }
            QPushButton#headerButton:hover { background: #35566c; }
            QPushButton#primaryButton { background: #214c79; color: white; border-color: #214c79; }
            QPushButton#primaryButton:hover { background: #096c61; }
            QPushButton#secondaryButton { background: #d9eee9; color: #116c60; border-color: #a6d6cc; }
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
        """)
    def update_outline_actions(self):
        selected = self.tree.currentItem() is not None
        self.edit_outline.setEnabled(selected); self.delete_outline.setEnabled(selected)
    def edit_selected(self):
        item = self.tree.currentItem()
        if item: self.select_item(item, 0)
    def start_question(self):
        if self.editor_has_content() and QMessageBox.question(self, 'Discard draft?', 'Discard the question currently in the editor?') != QMessageBox.StandardButton.Yes: return
        s, _ = self.selected_indices(); self.clear_editor()
        if s is not None: self.section.setCurrentIndex(s)
        self.tabs.setCurrentIndex(1); self.text.setFocus()
    def edit_equation(self):
        # PaperEditor owns MathLive and inserts the rendered equation at the
        # current cursor, so maths is part of the sentence rather than a
        # detached field below the question.
        self.text.edit_equation()
        self.equation = ''
        self.equation_image = ''
        self.equation_button.setText('Insert maths equation…')

    def set_equation(self, source, image=''):
        """Compatibility bridge for papers saved before inline equations."""
        self.equation = source
        self.equation_image = image
        self.equation_button.setText('Insert maths equation…')
        self.equation_button.setToolTip(source)

    def editor_has_content(self):
        return bool(self.equation or self.text.toPlainText().strip() or self.extra.toPlainText().strip() or self.match.toPlainText().strip() or self.image or self.clock.text().strip() or self.activity_items)
    def tab_changed(self, index):
        if index == 2: self.refresh_preview()

    def refresh_activity_canvas(self):
        self.activity_canvas.set_activity(self.activity_items, self.activity_columns.value(), self.activity_selected)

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
        self.activity_caption.setText(item.get('caption', ''))
        self.activity_clock.setText(item.get('clock', ''))
        self.activity_clock.setEnabled(item.get('kind') == 'clock')
        self.activity_answer.setCurrentText(item.get('answer', 'Box'))
        self.activity_caption.setEnabled(bool(item))
        self.activity_answer.setEnabled(bool(item))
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

    def activity_clock_preset(self):
        self._updating_activity = True; self.activity_columns.setValue(3); self._updating_activity = False
        self.activity_items = [{'kind': 'clock', 'clock': '', 'caption': '', 'answer': 'Box'} for _ in range(3)]
        self.activity_tile_selected(0)

    def add_activity_image(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Choose tile image', '', 'Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if path: self.activity_image_dropped(path, -1)

    def activity_image_dropped(self, path, index):
        try:
            data = Path(path).read_bytes()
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

    def update_type(self):
        kind = self.kind.currentText(); options = kind in ('MCQ','Multiple choice','Picture choice'); matching = kind == 'Match Columns'
        self.extra_label.setVisible(options or matching); self.extra.setVisible(options or matching)
        self.extra_label.setText('Options: one per line' if options else 'Column A: one item per line')
        self.match_label.setVisible(matching); self.match.setVisible(matching); self.clock.setVisible(kind == 'Clock'); self.activity_group.setVisible(kind == 'Multi-column activity')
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

    def paper_details_changed(self, *args):
        if self.loading:
            return
        self.invalidate_body_edits()
        self.invalidate_chrome_edits()
        self.changed()
        if self.tabs.currentIndex() == 2 and self.paper_part.currentIndex() == 0:
            self.refresh_preview()
    def persist(self):
        if self.loading: return False
        try:
            for k, field in self.fields.items(): self.exam[k] = field.text()
            self.exam_id = self.library.save(self.exam, self.exam_id); self.status.setText('Saved locally'); self.timer.stop(); return True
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
        self.loading=True; self.exam=exam; self.exam.setdefault('sections',[]); self.exam_id=exam_id
        for k,field in self.fields.items(): field.setText(str(exam.get(k,'')))
        self.clear_editor(); self.rebuild(); self.loading=False
        self.discard_stale_body_edits()
        self.persist(); self.refresh_preview()
    def confirm_discard(self):
        return not self.editor_has_content() or QMessageBox.question(self, 'Discard draft?', 'The question in the editor has not been added or updated. Discard it?') == QMessageBox.StandardButton.Yes
    def new_exam(self):
        if not self.confirm_discard(): return
        if self.exam_id is not None and not self.persist(): return
        exam = blank_exam(); exam.update(self.library.get_branding()); self.set_exam(exam)
    def edit_branding(self):
        dialog = SchoolBrandingDialog(self, self.library.get_branding())
        if not dialog.exec(): return
        branding = dialog.branding()
        try:
            self.library.save_branding(branding)
            self.fields['school'].setText(branding['school'])
            self.exam['school_logo'] = branding['school_logo']
            self.invalidate_body_edits()
            self.invalidate_chrome_edits()
            self.persist(); self.refresh_preview()
        except Exception as exc: QMessageBox.critical(self, 'Could not save school branding', str(exc))
    def open_library(self):
        if not self.confirm_discard(): return
        if not self.persist(): return
        dlg=QDialog(self); dlg.setWindowTitle('Test library'); dlg.resize(480,400); layout=QVBoxLayout(dlg); listing=QListWidget(); layout.addWidget(listing)
        for ident,title,updated in self.library.list():
            listing.addItem(f'{title}  —  {updated[:10]}'); listing.item(listing.count()-1).setData(Qt.ItemDataRole.UserRole,ident)
        row=QHBoxLayout(); layout.addLayout(row); op=QPushButton('Open'); delete=QPushButton('Delete'); row.addWidget(op); row.addWidget(delete)
        op.clicked.connect(dlg.accept); listing.itemDoubleClicked.connect(lambda _: dlg.accept())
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
            exam = blank_exam(); exam.update(self.library.get_branding()); self.set_exam(exam)
    def import_old(self):
        if not self.confirm_discard(): return
        path,_=QFileDialog.getOpenFileName(self,'Import old CSV','','CSV files (*.csv)')
        if path:
            try:
                imported = import_csv(path)
                if self.persist(): self.set_exam(imported)
            except Exception as exc: QMessageBox.critical(self,'Import failed',str(exc))
    def rebuild(self):
        self.loading=True; self.tree.clear(); self.section.clear()
        for sec in self.exam['sections']:
            self.section.addItem(sec.get('name','Section'))
            item=QTreeWidgetItem(self.tree,[sec.get('name','Section')]); item.setData(0,Qt.ItemDataRole.UserRole,sec); item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDropEnabled)
            for q in sec.get('questions',[]):
                child=QTreeWidgetItem(item,[f"{q.get('type','Question')}: {(q.get('text') or q.get('equation', ''))[:70]}"]); child.setData(0,Qt.ItemDataRole.UserRole,q); child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            item.setExpanded(True)
        count = sum(len(sec.get('questions', [])) for sec in self.exam['sections'])
        self.outline_summary.setText(f"{len(self.exam['sections'])} sections  ·  {count} questions")
        self.outline_hint.setText('Start by adding a section, then add your first question.' if not self.exam['sections'] else 'Drag to reorder or move questions. Double-click to edit.')
        self.header_title.setText(self.fields['test'].text().strip() or 'Untitled test')
        self.update_outline_actions(); self.loading=False
    def tree_moved(self,*args):
        # A section may only live at the root; questions may only live inside sections.
        edited = None
        if self.edit_item:
            old_s, old_q = self.edit_item
            edited = self.exam['sections'][old_s]['questions'][old_q]
        sections=[]
        for i in range(self.tree.topLevelItemCount()):
            item=self.tree.topLevelItem(i); data=item.data(0,Qt.ItemDataRole.UserRole)
            if not isinstance(data,dict) or 'questions' not in data: self.rebuild(); return
            sec=copy.deepcopy(data); sec['questions']=[]
            for j in range(item.childCount()):
                child=item.child(j).data(0,Qt.ItemDataRole.UserRole)
                if not isinstance(child,dict) or 'questions' in child: self.rebuild(); return
                sec['questions'].append(child)
            sections.append(sec)
        self.exam['sections']=sections
        self.invalidate_body_edits()
        if edited is not None:
            self.edit_item = next(((i, j) for i, sec in enumerate(sections) for j, q in enumerate(sec['questions']) if q == edited), None)
        self.rebuild()
        if self.edit_item: self.section.setCurrentIndex(self.edit_item[0])
        self.changed(); self.refresh_preview()
    def add_section(self):
        dlg=SectionDialog(self)
        if dlg.exec():
            sec=dlg.result_data(); sec['questions']=[]; self.exam['sections'].append(sec); self.invalidate_body_edits(); self.rebuild(); self.section.setCurrentIndex(len(self.exam['sections'])-1); self.changed(); self.refresh_preview()
    def selected_indices(self):
        item=self.tree.currentItem()
        if not item: return None,None
        if item.parent(): return self.tree.indexOfTopLevelItem(item.parent()),item.parent().indexOfChild(item)
        return self.tree.indexOfTopLevelItem(item),None
    def edit_section(self):
        s,_=self.selected_indices()
        if s is None: return
        dlg=SectionDialog(self,self.exam['sections'][s])
        if dlg.exec(): self.exam['sections'][s].update(dlg.result_data()); self.invalidate_body_edits(); self.rebuild(); self.changed(); self.refresh_preview()
    def delete_item(self):
        if not self.confirm_discard(): return
        s,q=self.selected_indices()
        if s is None: return
        if QMessageBox.question(self,'Delete','Delete the selected item?') != QMessageBox.StandardButton.Yes: return
        if q is None: del self.exam['sections'][s]
        else: del self.exam['sections'][s]['questions'][q]
        self.invalidate_body_edits()
        self.clear_editor(); self.rebuild(); self.changed(); self.refresh_preview()
    def select_item(self,item,column):
        s,q=self.selected_indices()
        if q is None: self.edit_section(); return
        if self.editor_has_content() and not self.confirm_discard(): return
        data=self.exam['sections'][s]['questions'][q]; self.edit_item=(s,q); self.section.setCurrentIndex(s)
        self.set_equation(data.get('equation', ''), data.get('equation_image', ''))
        kind=data.get('type','Short/Long Question'); self.kind.setCurrentText('Multiple choice' if kind=='MCQ' else kind)
        if data.get('text_html'):
            self.text.setHtml(data['text_html'])
        else:
            self.text.setPlainText(data.get('text',''))
        self.load_activity(data.get('activity_grid'))
        self.extra.setPlainText('\n'.join(data.get('options',[]) if kind in ('MCQ','Multiple choice','Picture choice') else data.get('col_a',[]))); self.match.setPlainText('\n'.join(data.get('col_b',[])))
        self.image=data.get('image','')
        try: img = QImage.fromData(base64.b64decode(self.image, validate=True))
        except (ValueError, TypeError): img = QImage()
        self.draft_layout.set_image(img, data.get('image_x', 0.), data.get('image_width', .45), data.get('image_y', 0.))
        self.image_label.setText('Image attached' if self.image else 'No image'); self.clock.setText(data.get('clock','')); self.answer_style.setCurrentText(data.get('answer_style','None')); self.answer_lines.setValue(int(data.get('answer_lines',3))); self.save_q.setText('Update question'); self.editor_heading.setText('Edit question'); self.tabs.setCurrentIndex(1)
    def clear_editor(self):
        self.set_equation('')
        self.remove_image()
        self.load_activity()
        self.edit_item=None; self.text.clear(); self.extra.clear(); self.match.clear(); self.image=''; self.image_label.setText('No image'); self.clock.clear(); self.answer_style.setCurrentText('None'); self.answer_lines.setValue(3); self.save_q.setText('Add question'); self.editor_heading.setText('Create a question')
    def attach_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Choose image','','Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if path:
            self.load_image_file(path)

    def load_image_file(self, path):
        try:
            data = Path(path).read_bytes()
            img = QImage.fromData(data)
            if img.isNull():
                raise ValueError('Unsupported or invalid image')
            self.image = base64.b64encode(data).decode('ascii')
            self.image_label.setText(Path(path).name)
            self.draft_layout.set_image(img, 0., .45)
        except (ValueError, OSError) as exc:
            QMessageBox.critical(self, 'Image error', str(exc))

    def remove_image(self):
        self.image = ''
        self.image_label.setText('No image attached')
        self.draft_layout.set_image(QImage(), 0., .45)

    def save_question(self):
        s=self.section.currentIndex()
        if s<0: QMessageBox.warning(self,'Section needed','Add a section first.'); return False
        if not self.text.toPlainText().strip() and not self.image and not self.equation and not self.activity_items: QMessageBox.warning(self,'Question needed','Enter a question, equation, image, or activity tiles.'); return False
        if self.kind.currentText() == 'Clock' and self.clock.text().strip():
            match = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', self.clock.text())
            if not match or not (1 <= int(match.group(1)) <= 12 and 0 <= int(match.group(2)) <= 59):
                QMessageBox.warning(self, 'Invalid time', 'Enter a time from 1:00 to 12:59, or leave it empty for a blank clock.'); return False
        if self.kind.currentText() == 'Multi-column activity':
            if not self.activity_items:
                QMessageBox.warning(self, 'Activity needed', 'Add at least one activity tile.'); return False
            for item in self.activity_items:
                value = item.get('clock', '').strip()
                if item.get('kind') == 'clock' and value:
                    match = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', value)
                    if not match or not (1 <= int(match.group(1)) <= 12 and 0 <= int(match.group(2)) <= 59):
                        QMessageBox.warning(self, 'Invalid activity clock', 'Each clock must use 1:00 to 12:59, or be blank.'); return False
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
        kind=self.kind.currentText(); q={'equation': self.equation, 'equation_image': self.equation_image, 'text_html': question_html, 'image_x': self.draft_layout.x, 'image_y': self.draft_layout.y, 'image_width': self.draft_layout.width_ratio, 'type':kind,'text':question_text,'image':self.image,'answer_style':self.answer_style.currentText(),'answer_lines':self.answer_lines.value(),'clock':self.clock.text(),'activity_grid': {'columns': self.activity_columns.value(), 'items': copy.deepcopy(self.activity_items)}}
        if kind in ('Multiple choice','Picture choice'): q['options']=[x for x in self.extra.toPlainText().splitlines() if x.strip()]
        if kind=='Match Columns': q['col_a']=self.extra.toPlainText().splitlines(); q['col_b']=self.match.toPlainText().splitlines()
        if self.edit_item:
            old_s,old_q=self.edit_item; del self.exam['sections'][old_s]['questions'][old_q]
            if old_s==s: self.exam['sections'][s]['questions'].insert(old_q,q)
            else: self.exam['sections'][s]['questions'].append(q)
        else: self.exam['sections'][s]['questions'].append(q)
        self.invalidate_body_edits()
        self.clear_editor(); self.rebuild(); self.section.setCurrentIndex(s); self.changed(); self.refresh_preview(); return True
    def paper_key(self):
        return (body_key(self.with_answers.isChecked()), 'header', 'footer')[self.paper_part.currentIndex()]

    def update_paper_hint(self):
        key = self.paper_key()
        custom = key in self.exam.get('paper_edits', {})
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

    def paper_edited(self):
        if self.loading:
            return
        self.exam.setdefault('paper_edits', {})[self.paper_key()] = self.preview.toHtml()
        self.update_paper_hint()
        self.placement_panel.hide()
        self.changed()

    def reset_paper_part(self):
        edits = self.exam.get('paper_edits', {})
        key = self.paper_key()
        if key in edits and QMessageBox.question(self, 'Restore generated layout?',
                'Replace the edits in this view with the current generated layout?') == QMessageBox.StandardButton.Yes:
            del edits[key]
            self.refresh_preview()
            self.changed()

    def load_paper_part(self):
        key = self.paper_key()
        if key in (body_key(True), body_key(False)) and self.discard_stale_body_edits():
            self.changed()
        doc = (running_document(self.exam, key) if key in ('header', 'footer')
               else make_document(self.exam, self.with_answers.isChecked(), portable=True))
        self.preview.blockSignals(True)
        doc.setParent(self.preview)
        self.preview.setDocument(doc)
        self.preview_doc = doc
        self.preview.blockSignals(False)
        self.update_paper_hint()

    def refresh_preview(self):
        for k,field in self.fields.items(): self.exam[k]=field.text()
        self.load_paper_part()
        current = self.image_selector.currentData()
        self.image_selector.blockSignals(True); self.image_selector.clear()
        for si, section in enumerate(self.exam['sections']):
            for qi, q in enumerate(section.get('questions', [])):
                if q.get('image'):
                    label = q.get('text', '').replace('\n', ' ')[:35] or 'Image question'
                    self.image_selector.addItem(f"{section.get('name', 'Section')} · {qi+1}. {label}", (si, qi))
        if current is not None:
            found = self.image_selector.findData(current)
            if found >= 0: self.image_selector.setCurrentIndex(found)
        self.image_selector.blockSignals(False); self.placement_panel.setVisible(self.image_selector.count() > 0 and self.paper_part.currentIndex() == 0 and self.paper_key() not in self.exam.get('paper_edits', {})); self.select_layout_image()
    def select_layout_image(self, *args):
        selected = self.image_selector.currentData()
        self.image_layout.setEnabled(selected is not None)
        self.layout_hint.setText('Drag the image or its lower-right handle. Changes save automatically.' if selected is not None else 'Add an image to a question to arrange it here.')
        if selected is None:
            self.image_layout.set_image(QImage(), 0., .45); return
        si, qi = selected; q = self.exam['sections'][si]['questions'][qi]
        try: img = QImage.fromData(base64.b64decode(q.get('image', ''), validate=True))
        except (ValueError, TypeError): img = QImage()
        self.image_layout.set_image(img, q.get('image_x', 0.), q.get('image_width', .45), q.get('image_y', 0.))
    def image_layout_changed(self, x, width, y):
        selected = self.image_selector.currentData()
        if selected is None: return
        si, qi = selected; q = self.exam['sections'][si]['questions'][qi]
        q['image_x'] = x; q['image_width'] = width; q['image_y'] = y
        if self.edit_item == (si, qi) and self.image == q.get('image'):
            self.draft_layout.set_image(self.image_layout.image, x, width, y)
        item = self.tree.topLevelItem(si).child(qi)
        item.setData(0, Qt.ItemDataRole.UserRole, q)
        self.invalidate_body_edits()
        self.changed()
        self.load_paper_part()
    def export(self):
        if self.editor_has_content() and QMessageBox.question(self, 'Question draft', 'The question in the editor has not been added or updated. Export the saved paper anyway?') != QMessageBox.StandardButton.Yes: return
        self.persist(); path,_=QFileDialog.getSaveFileName(self,'Export PDF',self.exam.get('subject','test')+'.pdf','PDF files (*.pdf)')
        if path:
            if not path.lower().endswith('.pdf'): path += '.pdf'
            try: export_pdf(self.exam,path,self.with_answers.isChecked()); QMessageBox.information(self,'Exported',f'Saved to {path}')
            except Exception as exc: QMessageBox.critical(self,'Export failed',str(exc))
    def closeEvent(self,event):
        if not self.confirm_discard(): event.ignore(); return
        self.timer.stop()
        if not self.persist(): event.ignore(); return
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
    _configure_runtime_env()
    app=QApplication(sys.argv)
    app.setApplicationName('Paperify')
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
    window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(run())
