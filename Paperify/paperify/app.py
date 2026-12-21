"""Paperify: an offline, printable test builder."""
import base64
import copy
import os
import re
import sys
from pathlib import Path
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import (
    QFont, QGuiApplication, QIcon, QImage, QKeySequence, QPixmap,
    QShortcut, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (QApplication, QWidget, QMainWindow, QVBoxLayout, QHBoxLayout,
    QLabel, QTextEdit, QPushButton, QComboBox, QTreeWidget, QTreeWidgetItem, QMessageBox,
    QLineEdit, QSpinBox, QFormLayout, QGroupBox, QFileDialog, QDialog, QDialogButtonBox,
    QAbstractItemView, QSplitter, QListWidget, QCheckBox, QInputDialog,
    QStackedWidget, QButtonGroup, QGridLayout, QFrame, QScrollArea, QSizePolicy, QMenu,
    QSpacerItem, QToolButton)
from .storage import Library, import_csv
from .document import (
    FIXED_SCHOOL_NAME,
    body_edit_matches_outline,
    body_key,
    bundled_school_logo,
    export_pdf,
    extract_rich_lines,
    is_android,
    is_branding_locked,
    iter_sections,
    make_document,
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
    bind_auto_grow_editor,
    configure_mobile_combo,
    enable_touch_scroll,
    fit_mobile_dialog,
    make_mobile_card,
    make_nav_icon,
)
from .table_editor import TableQuestionEditor

TYPES = ['Short/Long Question', 'Multiple choice', 'Fill in the blanks', 'True / False', 'Match Columns', 'Table', 'Words / Sentences', 'Comprehension passage', 'Picture prompt', 'Picture choice', 'Clock', 'Multi-column activity', 'Tracing / handwriting', 'Draw / colour', 'Ordering / sorting', 'Circle / tick', 'Counting', 'Sentence completion']
STYLES = ['None', 'Lines', 'Four-line English', 'Blank space', 'Box']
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
    return {'school':'', 'test':'Untitled test', 'code':'', 'session':'', 'paper_date':'', 'syllabus':'', 'class':'', 'subject':'', 'time':'', 'marks':'', 'sections':[]}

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
        else:
            form.addRow('', self.is_subject)
            form.addRow('', self.page_break)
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
        file_menu.addAction('Import CSV…', self.import_old)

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
        self.outline_hint = QLabel(); self.outline_hint.setWordWrap(True); self.outline_hint.setObjectName('subtle')
        add = QPushButton('+ Section'); add.clicked.connect(self.add_section)
        self.add_subsection_btn = QPushButton('+ Sub' if self._android else '+ Subsection'); self.add_subsection_btn.clicked.connect(self.add_subsection)
        self.edit_outline = QPushButton('Edit'); self.edit_outline.clicked.connect(self.edit_selected)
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
            actions_grid.addWidget(self.delete_outline, 1, 1)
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
            actions2.addWidget(self.delete_outline)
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
            ('Exam details', [('class', 'Class'), ('subject', 'Subject'), ('time', 'Duration'), ('marks', 'Total marks'), ('paper_date', 'Paper date'), ('syllabus', 'Syllabus / coverage')]),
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
                field.textChanged.connect(self.paper_details_changed)
                self.fields[key] = field
                caption = QLabel(label)
                caption.setObjectName('fieldLabel')
                caption.setBuddy(field)
                if self._android and key == 'school' and self._branding_locked:
                    caption.hide()
                    field.hide()
                    continue
                row, col = divmod(i, grid_cols)
                grid.addWidget(caption, row * 2, col)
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

        scroll = self.editor_scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        editor = QWidget(); ql = QVBoxLayout(editor)
        if self._android:
            ql.setContentsMargins(12, 12, 12, 18); ql.setSpacing(12)
        else:
            ql.setContentsMargins(18, 22, 18, 18); ql.setSpacing(10)
        self.editor_heading = QLabel('Create a question'); self.editor_heading.setObjectName('pageHeading'); ql.addWidget(self.editor_heading)
        editor_help = QLabel('Choose a format, write the prompt, then add it to a section.'); editor_help.setObjectName('subtle'); editor_help.setWordWrap(True); ql.addWidget(editor_help)

        qform = QFormLayout()
        if self._android:
            qform.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            qform.setVerticalSpacing(6)
        else:
            qform.setVerticalSpacing(12); qform.setHorizontalSpacing(22); ql.addSpacing(8)
        self.section = QComboBox(); self.kind = QComboBox(); self.kind.addItems(TYPES); self.kind.currentTextChanged.connect(self.update_type)
        if self._android:
            configure_mobile_combo(self.section)
            configure_mobile_combo(self.kind)
        qform.addRow('Section', self.section); qform.addRow('Question type', self.kind)

        text_header = QHBoxLayout()
        label = QLabel('Question or instruction'); label.setObjectName('fieldLabel'); text_header.addWidget(label, 1)
        fmt_w = 40 if self._android else 34
        self.q_bold_btn = QPushButton('B'); self.q_bold_btn.setObjectName('formatButton'); self.q_bold_btn.setCheckable(True); self.q_bold_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus); self.q_bold_btn.setToolTip('Bold (Ctrl+B)'); self.q_bold_btn.setFixedWidth(fmt_w)
        self.q_italic_btn = QPushButton('I'); self.q_italic_btn.setObjectName('formatButton'); self.q_italic_btn.setCheckable(True); self.q_italic_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus); self.q_italic_btn.setToolTip('Italic (Ctrl+I)'); self.q_italic_btn.setFixedWidth(fmt_w)
        self.q_underline_btn = QPushButton('U'); self.q_underline_btn.setObjectName('formatButton'); self.q_underline_btn.setCheckable(True); self.q_underline_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus); self.q_underline_btn.setToolTip('Underline (Ctrl+U)'); self.q_underline_btn.setFixedWidth(fmt_w)
        self.q_bold_btn.setStyleSheet('font-weight: bold;')
        self.q_italic_btn.setStyleSheet('font-style: italic;')
        self.q_underline_btn.setStyleSheet('text-decoration: underline;')
        self.q_bold_btn.clicked.connect(lambda: self._apply_question_format('bold'))
        self.q_italic_btn.clicked.connect(lambda: self._apply_question_format('italic'))
        self.q_underline_btn.clicked.connect(lambda: self._apply_question_format('underline'))
        text_header.addWidget(self.q_bold_btn); text_header.addWidget(self.q_italic_btn); text_header.addWidget(self.q_underline_btn)

        self.text = PaperEditor(); self.text.setFont(self.urdu_ui_font); self.text.setPlaceholderText('Write your question here — English, اردو, or both'); self.text.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.text.setMinimumHeight(105); self.text.setMaximumHeight(150)
        self._active_q_editor = self.text
        self.equation = ''
        self.equation_image = ''
        self.equation_button = QPushButton('Insert maths equation…')
        self.equation_button.setObjectName('secondaryButton' if self._android else '')
        self.equation_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.equation_button.clicked.connect(self.edit_equation)
        self.equation_button.setToolTip('Insert a maths equation at the cursor (works in questions, MCQ options, matching columns, and comprehension).')

        if self._android:
            setup_card, setup_v = make_mobile_card('Question setup')
            setup_v.addLayout(qform)
            ql.addWidget(setup_card)

            prompt_card, prompt_v = make_mobile_card('Prompt & formatting')
            prompt_v.addLayout(text_header)
            prompt_v.addWidget(self.text)
            prompt_v.addWidget(self.equation_button)
            ql.addWidget(prompt_card)
        else:
            ql.addLayout(qform)
            ql.addLayout(text_header)
            ql.addWidget(self.text)
            ql.addWidget(self.equation_button)

        self.extra_label = QLabel(); self.extra_label.setObjectName('fieldLabel')
        self.extra = PaperEditor(); self.extra.setFont(self.urdu_ui_font); self.extra.setPlaceholderText('One item per line — supports Insert maths equation… or inline $LaTeX$'); self.extra.setMinimumHeight(90); self.extra.setMaximumHeight(140); self.extra.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.match_label = QLabel('Column B · one item per line'); self.match_label.setObjectName('fieldLabel')
        self.match = PaperEditor(); self.match.setFont(self.urdu_ui_font); self.match.setPlaceholderText('One item per line — supports Insert maths equation… or inline $LaTeX$'); self.match.setMinimumHeight(90); self.match.setMaximumHeight(140); self.match.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        if self._android:
            self.options_card, opt_v = make_mobile_card('Options / columns')
            opt_v.addWidget(self.extra_label)
            opt_v.addWidget(self.extra)
            opt_v.addWidget(self.match_label)
            opt_v.addWidget(self.match)
            ql.addWidget(self.options_card)
        else:
            self.options_card = None
            ql.addWidget(self.extra_label)
            ql.addWidget(self.extra)
            ql.addWidget(self.match_label)
            ql.addWidget(self.match)

        # Resizable & editable Table question card
        self.table_editor = TableQuestionEditor(urdu_font=self.urdu_ui_font, mobile=self._android)
        if self._android:
            self.table_group, table_v = make_mobile_card('Table builder')
            table_v.addWidget(self.table_editor)
        else:
            self.table_group = QGroupBox('Table builder (resizable & editable)')
            table_v = QVBoxLayout(self.table_group)
            table_v.addWidget(self.table_editor)
        ql.addWidget(self.table_group)

        if self._android:
            self.words_group, words_layout = make_mobile_card('Words / Sentences')
        else:
            self.words_group = QGroupBox('Words / Sentences')
            words_layout = QVBoxLayout(self.words_group)
        words_help = QLabel('Enter one word or phrase per line. Choose lines beside each word or a compact multi-column word list.')
        words_help.setObjectName('subtle'); words_help.setWordWrap(True); words_layout.addWidget(words_help)
        self.words_input = PaperEditor(); self.words_input.setFont(self.urdu_ui_font); self.words_input.setPlaceholderText('One word or phrase per line'); self.words_input.setMinimumHeight(85); self.words_input.setMaximumHeight(140); self.words_input.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); words_layout.addWidget(self.words_input)
        self.words_layout = QComboBox(); self.words_layout.addItems(['Word + sentence lines', 'Multi-column word list']); self.words_layout.currentIndexChanged.connect(self.update_words_mode)
        self.words_numbered = QCheckBox('Number words'); self.words_numbered.setChecked(True)
        self.words_style_label = QLabel('Line style')
        self.words_line_style = QComboBox(); self.words_line_style.addItems(['Lines', 'Four-line English'])
        self.words_lines_label = QLabel('Lines per word')
        self.words_lines_per_word = QSpinBox(); self.words_lines_per_word.setRange(1, 6); self.words_lines_per_word.setValue(2)
        self.words_cols_label = QLabel('Columns')
        self.words_columns = QSpinBox(); self.words_columns.setRange(2, 6); self.words_columns.setValue(4)
        if self._android:
            configure_mobile_combo(self.words_layout)
            configure_mobile_combo(self.words_line_style)
            words_form = QFormLayout(); words_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows); words_form.setVerticalSpacing(6)
            words_form.addRow('Layout', self.words_layout)
            words_layout.addLayout(words_form)
            words_layout.addWidget(self.words_numbered)
            words_grid = QGridLayout(); words_grid.setSpacing(6)
            words_grid.addWidget(self.words_style_label, 0, 0); words_grid.addWidget(self.words_line_style, 1, 0)
            words_grid.addWidget(self.words_lines_label, 0, 1); words_grid.addWidget(self.words_lines_per_word, 1, 1)
            words_grid.addWidget(self.words_cols_label, 2, 0); words_grid.addWidget(self.words_columns, 2, 1)
            words_grid.setColumnStretch(0, 2); words_grid.setColumnStretch(1, 1)
            words_layout.addLayout(words_grid)
        else:
            words_opts = QHBoxLayout(); words_layout.addLayout(words_opts)
            words_opts.addWidget(QLabel('Layout'))
            words_opts.addWidget(self.words_layout, 1)
            words_opts.addWidget(self.words_numbered)
            words_detail = QHBoxLayout(); words_layout.addLayout(words_detail)
            words_detail.addWidget(self.words_style_label)
            words_detail.addWidget(self.words_line_style)
            words_detail.addWidget(self.words_lines_label)
            words_detail.addWidget(self.words_lines_per_word)
            words_detail.addWidget(self.words_cols_label)
            words_detail.addWidget(self.words_columns)
            words_detail.addStretch()
        ql.addWidget(self.words_group)

        self.comp_items, self.comp_selected, self._updating_comp = [], -1, False
        if self._android:
            self.comp_group, comp_layout = make_mobile_card('Comprehension passage & questions')
        else:
            self.comp_group = QGroupBox('Comprehension passage and questions')
            comp_layout = QVBoxLayout(self.comp_group)
        comp_layout.addWidget(QLabel('Passage'))
        self.comp_passage = PaperEditor(); self.comp_passage.setFont(self.urdu_ui_font); self.comp_passage.setPlaceholderText('Enter or paste the reading passage here (supports Bold, Italic, Underline and English/Urdu)'); self.comp_passage.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.comp_passage.setMinimumHeight(115); self.comp_passage.setMaximumHeight(210); comp_layout.addWidget(self.comp_passage)
        comp_add = QPushButton('+ Q' if self._android else '+ Question'); comp_add.clicked.connect(self.add_comp_question)
        comp_up = QPushButton('↑' if self._android else 'Up'); comp_up.clicked.connect(lambda: self.move_comp_question(-1))
        comp_down = QPushButton('↓' if self._android else 'Down'); comp_down.clicked.connect(lambda: self.move_comp_question(1))
        comp_remove = QPushButton('Remove'); comp_remove.clicked.connect(self.remove_comp_question)
        if self._android:
            comp_layout.addWidget(QLabel('Questions on passage'))
            comp_btns = QHBoxLayout(); comp_btns.setSpacing(6)
            for b in (comp_add, comp_up, comp_down, comp_remove):
                comp_btns.addWidget(b, 1)
            comp_layout.addLayout(comp_btns)
        else:
            comp_q_header = QHBoxLayout(); comp_layout.addLayout(comp_q_header)
            comp_q_header.addWidget(QLabel('Questions on passage'), 1)
            for b in (comp_add, comp_up, comp_down, comp_remove):
                comp_q_header.addWidget(b)
        self.comp_list = QListWidget(); self.comp_list.setMaximumHeight(120); self.comp_list.currentRowChanged.connect(self.comp_question_selected); comp_layout.addWidget(self.comp_list)
        if self._android:
            enable_touch_scroll(self.comp_list)
        comp_layout.addWidget(QLabel('Selected sub-question'))
        self.comp_q_text = PaperEditor(); self.comp_q_text.setFont(self.urdu_ui_font); self.comp_q_text.setPlaceholderText('Type the sub-question prompt here (supports Bold, Italic, Underline)'); self.comp_q_text.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.comp_q_text.setMinimumHeight(68); self.comp_q_text.setMaximumHeight(110); self.comp_q_text.textChanged.connect(self.update_comp_question); comp_layout.addWidget(self.comp_q_text)
        comp_layout.addWidget(QLabel('MCQ options (optional · one per line)'))
        self.comp_q_options = PaperEditor(); self.comp_q_options.setFont(self.urdu_ui_font); self.comp_q_options.setPlaceholderText('Leave blank for an open-ended question, or enter options one per line (supports equations & $LaTeX$)'); self.comp_q_options.setMinimumHeight(54); self.comp_q_options.setMaximumHeight(85); self.comp_q_options.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto); self.comp_q_options.textChanged.connect(self.update_comp_question); comp_layout.addWidget(self.comp_q_options)
        comp_ans = QHBoxLayout(); comp_layout.addLayout(comp_ans)
        comp_ans.addWidget(QLabel('Answer'))
        self.comp_q_answer_style = QComboBox(); self.comp_q_answer_style.addItems(STYLES); self.comp_q_answer_style.currentTextChanged.connect(self.update_comp_question); comp_ans.addWidget(self.comp_q_answer_style, 1)
        comp_ans.addWidget(QLabel('Size'))
        self.comp_q_answer_lines = QSpinBox(); self.comp_q_answer_lines.setRange(1, 20); self.comp_q_answer_lines.setValue(2); self.comp_q_answer_lines.valueChanged.connect(self.update_comp_question); comp_ans.addWidget(self.comp_q_answer_lines)
        if self._android:
            configure_mobile_combo(self.comp_q_answer_style)
        ql.addWidget(self.comp_group)

        self._rich_q_editors = (
            self.text, self.extra, self.match, self.words_input,
            self.comp_passage, self.comp_q_text, self.comp_q_options,
        )
        for q_ed in self._rich_q_editors:
            q_ed.installEventFilter(self)
            q_ed.currentCharFormatChanged.connect(lambda _fmt, ed=q_ed: self._sync_question_format_buttons(ed))
        if self._android:
            for q_ed, min_h in (
                (self.text, 92), (self.extra, 88), (self.match, 88), (self.words_input, 84),
                (self.comp_passage, 110), (self.comp_q_text, 72), (self.comp_q_options, 68),
            ):
                bind_auto_grow_editor(q_ed, min_height=min_h)

        self.clock = QLineEdit(); self.clock.setFont(self.urdu_ui_font); self.clock.setPlaceholderText('Clock hands: HH:MM, or leave empty for a blank clock')
        if self._android:
            self.clock_card, clock_v = make_mobile_card('Clock time')
            clock_v.addWidget(self.clock)
            ql.addWidget(self.clock_card)
        else:
            self.clock_card = None
            ql.addWidget(self.clock)

        self.activity_items, self.activity_selected, self._updating_activity = [], -1, False
        if self._android:
            self.activity_group, activity_layout = make_mobile_card('Multi-column activity designer')
        else:
            self.activity_group = QGroupBox('Multi-column activity designer')
            activity_layout = QVBoxLayout(self.activity_group)
        activity_help = QLabel('Build repeatable tiles—clocks, images, prompts and answer areas. Drag tiles in the canvas to reorder them.')
        activity_help.setObjectName('subtle'); activity_help.setWordWrap(True); activity_layout.addWidget(activity_help)
        self.activity_columns = QSpinBox(); self.activity_columns.setRange(1, 4); self.activity_columns.setValue(3); self.activity_columns.valueChanged.connect(self.activity_columns_changed)
        preset = QPushButton('3 clocks + boxes'); preset.clicked.connect(self.activity_clock_preset)
        add_clock = QPushButton('+ Clock'); add_clock.clicked.connect(lambda: self.add_activity_tile('clock'))
        add_image = QPushButton('+ Image'); add_image.clicked.connect(self.add_activity_image)
        add_prompt = QPushButton('+ Prompt'); add_prompt.clicked.connect(lambda: self.add_activity_tile('prompt'))
        remove_tile = QPushButton('Remove tile' if self._android else 'Remove selected'); remove_tile.clicked.connect(self.remove_activity_tile)
        if self._android:
            cols_row = QHBoxLayout()
            cols_row.addWidget(QLabel('Columns')); cols_row.addWidget(self.activity_columns); cols_row.addStretch()
            activity_layout.addLayout(cols_row)
            act_grid = QGridLayout(); act_grid.setSpacing(6)
            for idx, btn in enumerate((preset, add_clock, add_image, add_prompt, remove_tile)):
                act_grid.addWidget(btn, idx // 2, idx % 2)
            activity_layout.addLayout(act_grid)
        else:
            activity_bar = QHBoxLayout(); activity_layout.addLayout(activity_bar)
            activity_bar.addWidget(QLabel('Columns'))
            activity_bar.addWidget(self.activity_columns)
            for btn in (preset, add_clock, add_image, add_prompt, remove_tile):
                activity_bar.addWidget(btn)
            activity_bar.addStretch()
        self.activity_canvas = ActivityGridCanvas(); self.activity_canvas.itemsChanged.connect(self.activity_tiles_reordered); self.activity_canvas.selectionChanged.connect(self.activity_tile_selected); self.activity_canvas.fileDropped.connect(self.activity_image_dropped); activity_layout.addWidget(self.activity_canvas)
        activity_form = QFormLayout()
        if self._android:
            activity_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        activity_layout.addLayout(activity_form)
        self.activity_caption = QLineEdit(); self.activity_caption.setFont(self.urdu_ui_font); self.activity_caption.setPlaceholderText('Optional label below the tile'); self.activity_caption.editingFinished.connect(self.update_activity_tile); activity_form.addRow('Tile label', self.activity_caption)
        self.activity_clock = QLineEdit(); self.activity_clock.setFont(self.urdu_ui_font); self.activity_clock.setPlaceholderText('HH:MM, or blank'); self.activity_clock.editingFinished.connect(self.update_activity_tile); activity_form.addRow('Clock time', self.activity_clock)
        self.activity_answer = QComboBox(); self.activity_answer.addItems(['Box', 'Lines', 'Blank space', 'None']); self.activity_answer.currentTextChanged.connect(self.update_activity_tile)
        if self._android:
            configure_mobile_combo(self.activity_answer)
        activity_form.addRow('Answer area', self.activity_answer)
        ql.addWidget(self.activity_group)

        row = QHBoxLayout(); self.image_label = QLabel('No image attached'); self.image_label.setObjectName('subtle'); self.image_label.setWordWrap(True); row.addWidget(self.image_label, 1)
        img_attach_btn = QPushButton('Attach image'); img_attach_btn.clicked.connect(self.attach_image); row.addWidget(img_attach_btn)
        img_remove_btn = QPushButton('Remove'); img_remove_btn.clicked.connect(self.remove_image); row.addWidget(img_remove_btn)
        self.draft_layout = ImageLayout()
        self.draft_layout.setAcceptDrops(True)
        self.draft_layout.setToolTip('Drop an image, drag to position it, or drag its lower-right corner to resize.')
        self.draft_layout.fileDropped.connect(self.load_image_file)
        if self._android:
            self.draft_layout.hide()

        answer_label = QLabel('Student answer area'); answer_label.setObjectName('fieldLabel')
        ans = QHBoxLayout(); self.answer_style = QComboBox(); self.answer_style.addItems(STYLES)
        if self._android:
            configure_mobile_combo(self.answer_style)
        ans.addWidget(self.answer_style, 1)
        ans.addWidget(QLabel('Size')); self.answer_lines = QSpinBox(); self.answer_lines.setRange(1, 20); self.answer_lines.setValue(3); ans.addWidget(self.answer_lines)
        answer_hint = QLabel('Choose lines, handwriting guides, a box, or blank space.'); answer_hint.setObjectName('subtle'); answer_hint.setWordWrap(True)

        if self._android:
            media_card, media_v = make_mobile_card('Image & answer space')
            media_v.addLayout(row)
            media_v.addWidget(self.draft_layout)
            sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine); sep.setObjectName('cardDivider')
            media_v.addWidget(sep)
            media_v.addWidget(answer_label)
            media_v.addLayout(ans)
            media_v.addWidget(answer_hint)
            ql.addWidget(media_card)
        else:
            ql.addLayout(row)
            ql.addWidget(self.draft_layout)
            ql.addWidget(answer_label)
            ql.addLayout(ans)
            ql.addWidget(answer_hint)

        ql.addStretch()
        if self._android:
            kb_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            ql.addItem(kb_spacer)
            self._kb_spacers.append((kb_spacer, ql))
            enable_touch_scroll(scroll)
            self._mobile_scroll_areas.append(scroll)
        editor_page = QWidget()
        editor_page_layout = QVBoxLayout(editor_page)
        if self._android:
            editor_page_layout.setContentsMargins(0, 0, 0, 0); editor_page_layout.setSpacing(0)
        editor_page_layout.addWidget(scroll, 1)
        action_bar = QFrame()
        if self._android:
            action_bar.setObjectName('mobileActionBar')
        buttons = QHBoxLayout(action_bar)
        if self._android:
            buttons.setContentsMargins(12, 8, 12, 8); buttons.setSpacing(10)
        else:
            buttons.setContentsMargins(0, 6, 0, 0)
        self.save_q = QPushButton('Add question'); self.save_q.setObjectName('primaryButton'); self.save_q.clicked.connect(self.save_question)
        clear_btn = QPushButton('Clear' if self._android else 'Clear editor'); clear_btn.clicked.connect(self.clear_editor)
        if self._android:
            self.save_q.setIcon(make_nav_icon('check', '#ffffff', 17))
            buttons.addWidget(self.save_q, 2)
            buttons.addWidget(clear_btn, 1)
        else:
            buttons.addWidget(self.save_q); buttons.addWidget(clear_btn); buttons.addStretch()
        editor_page_layout.addWidget(action_bar)
        scroll.setWidget(editor); self.tabs.addWidget(editor_page)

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
                QPushButton#secondaryButton { background: #e6f4f1; color: #0f766e; border: 1px solid #99d5cc; border-radius: 11px; }
                QPushButton#secondaryButton:pressed { background: #ccebe5; }
                QPushButton#dangerButton { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; border-radius: 11px; }
                QPushButton#dangerButton:pressed { background: #fee2e2; }
                QPushButton#formatButton { min-height: 36px; min-width: 34px; padding: 4px 8px; border-radius: 9px; }
                QPushButton#formatButton:checked { background: #143c79; color: #ffffff; border-color: #143c79; }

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
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FocusIn and obj in self._rich_q_editors:
            self._active_q_editor = obj
            self._sync_question_format_buttons(obj)
        return super().eventFilter(obj, event)
    def _apply_question_format(self, mode):
        editor = self._active_q_editor or self.text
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
    def update_outline_actions(self):
        selected = self.tree.currentItem() is not None
        self.add_subsection_btn.setEnabled(selected)
        self.edit_outline.setEnabled(selected); self.delete_outline.setEnabled(selected)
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
        editor = self._active_q_editor if self._active_q_editor in self._rich_q_editors else self.text
        editor.edit_equation()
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
        has_comp_q = any(
            (sq.get('text') or '').strip()
            or '<img' in (sq.get('text_html') or '').lower()
            or any(str(o).strip() for o in sq.get('options', []))
            or any('<img' in str(h).lower() for h in sq.get('options_html', []))
            for sq in self.comp_items
        )
        return bool(
            self.equation or self.text.toPlainText().strip() or self.extra.toPlainText().strip()
            or self.match.toPlainText().strip() or self.words_input.toPlainText().strip()
            or self.comp_passage.toPlainText().strip() or has_comp_q
            or (self.kind.currentText() == 'Table' and self.table_editor.has_content())
            or self.image or self.clock.text().strip() or self.activity_items
        )
    def _mark_preview_dirty(self, refresh_desktop=True):
        self._preview_dirty = True
        if self.tabs.currentIndex() == 2 or (not self._android and refresh_desktop):
            self.refresh_preview()

    def tab_changed(self, index):
        if index != 2:
            self._flush_paper_edit()
        if index == 2 and (self._preview_dirty or not self._android):
            self.refresh_preview()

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
        self.words_line_style.setVisible(word_lines)
        self.words_lines_label.setVisible(word_lines)
        self.words_lines_per_word.setVisible(word_lines)
        self.words_cols_label.setVisible(not word_lines)
        self.words_columns.setVisible(not word_lines)

    def load_words(self, data=None):
        data = data or {}
        set_rich_lines(self.words_input, data.get('words', []), data.get('words_html'))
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

    def load_comprehension(self, data=None):
        data = data or {}
        self._updating_comp = True
        if data.get('passage_html'):
            self.comp_passage.setHtml(data['passage_html'])
        else:
            self.comp_passage.setPlainText(data.get('passage', ''))
        subs = [copy.deepcopy(sq) for sq in (data.get('subquestions') or []) if isinstance(sq, dict)]
        if not subs and self.kind.currentText() == 'Comprehension passage':
            subs = [{'text': '', 'text_html': '', 'options': [], 'options_html': [], 'answer_style': 'None', 'answer_lines': 2}]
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
        self.comp_q_text.setEnabled(enabled)
        self.comp_q_options.setEnabled(enabled)
        self.comp_q_answer_style.setEnabled(enabled)
        self.comp_q_answer_lines.setEnabled(enabled)
        if item is not None:
            if item.get('text_html'):
                self.comp_q_text.setHtml(item['text_html'])
            else:
                self.comp_q_text.setPlainText(item.get('text', ''))
            set_rich_lines(self.comp_q_options, item.get('options', []), item.get('options_html'))
            self.comp_q_answer_style.setCurrentText(item.get('answer_style', 'None'))
            self.comp_q_answer_lines.setValue(max(1, min(20, int(item.get('answer_lines', 2)))))
        else:
            self.comp_q_text.clear()
            self.comp_q_options.clear()
            self.comp_q_answer_style.setCurrentText('None')
            self.comp_q_answer_lines.setValue(2)
        self._updating_comp = False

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
        list_item = self.comp_list.item(self.comp_selected)
        if list_item is not None:
            list_item.setText(self._comp_item_label(self.comp_selected, item))

    def add_comp_question(self):
        default_style = self.comp_q_answer_style.currentText() if self.comp_items else 'None'
        default_lines = self.comp_q_answer_lines.value() if self.comp_items else 2
        self.comp_items.append({'text': '', 'text_html': '', 'options': [], 'options_html': [], 'answer_style': default_style, 'answer_lines': default_lines})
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

    def update_type(self):
        kind = self.kind.currentText(); options = kind in ('MCQ','Multiple choice','Picture choice'); matching = kind == 'Match Columns'
        show_extra = options or matching
        self.extra_label.setVisible(show_extra); self.extra.setVisible(show_extra)
        self.extra_label.setText('Options: one per line' if options else 'Column A: one item per line')
        self.match_label.setVisible(matching); self.match.setVisible(matching)
        if self.options_card is not None:
            self.options_card.setVisible(show_extra)
        is_clock = kind == 'Clock'
        self.clock.setVisible(is_clock)
        if self.clock_card is not None:
            self.clock_card.setVisible(is_clock)
        self.table_group.setVisible(kind == 'Table')
        self.activity_group.setVisible(kind == 'Multi-column activity')
        self.words_group.setVisible(kind == 'Words / Sentences')
        is_comp = kind == 'Comprehension passage'
        if is_comp and not self.comp_items:
            self.comp_items = [{'text': '', 'text_html': '', 'options': [], 'answer_style': 'None', 'answer_lines': 2}]
            self._refresh_comp_list(0)
        self.comp_group.setVisible(is_comp)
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
        row=QHBoxLayout(); layout.addLayout(row); op=QPushButton('Open'); op.setObjectName('primaryButton'); delete=QPushButton('Delete'); row.addWidget(op, 1); row.addWidget(delete, 1)
        if self._android:
            close_btn = QPushButton('Close'); close_btn.clicked.connect(dlg.reject); row.addWidget(close_btn, 1)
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
                    summary = (q.get('text') or q.get('passage') or q.get('equation') or ', '.join(q.get('words', [])) or tbl_summary or '')
                    child = QTreeWidgetItem(item, [f"{q.get('type', 'Question')}: {summary[:70]}"])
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
        kind=data.get('type','Short/Long Question'); self.kind.setCurrentText('Multiple choice' if kind=='MCQ' else kind)
        if data.get('text_html'):
            self.text.setHtml(data['text_html'])
        else:
            self.text.setPlainText(data.get('text',''))
        self.load_activity(data.get('activity_grid'))
        self.load_words(data)
        self.load_comprehension(data)
        self.table_editor.set_data(data.get('table_data'))
        if kind in ('MCQ', 'Multiple choice', 'Picture choice'):
            set_rich_lines(self.extra, data.get('options', []), data.get('options_html'))
            self.match.clear()
        else:
            set_rich_lines(self.extra, data.get('col_a', []), data.get('col_a_html'))
            set_rich_lines(self.match, data.get('col_b', []), data.get('col_b_html'))
        self.image=data.get('image','')
        try: img = QImage.fromData(base64.b64decode(self.image, validate=True))
        except (ValueError, TypeError): img = QImage()
        self.draft_layout.set_image(img, data.get('image_x', 0.), data.get('image_width', .45), data.get('image_y', 0.))
        if self._android:
            self.draft_layout.setVisible(bool(self.image))
        self.image_label.setText('Image attached' if self.image else 'No image'); self.clock.setText(data.get('clock','')); self.answer_style.setCurrentText(data.get('answer_style','None')); self.answer_lines.setValue(int(data.get('answer_lines',3))); self.save_q.setText('Update question'); self.editor_heading.setText('Edit question'); self.tabs.setCurrentIndex(1)
        if self._android:
            self.editor_scroll.verticalScrollBar().setValue(0)
    def clear_editor(self):
        self.set_equation('')
        self.remove_image()
        self.load_activity()
        self.load_words()
        self.table_editor.reset()
        self.edit_item=None; self.text.clear(); self.load_comprehension(); self.extra.clear(); self.match.clear(); self.image=''; self.image_label.setText('No image'); self.clock.clear(); self.answer_style.setCurrentText('None'); self.answer_lines.setValue(3); self.save_q.setText('Add question'); self.editor_heading.setText('Create a question')
        for q_ed in self._rich_q_editors:
            q_ed.setCurrentCharFormat(QTextCharFormat())
        self._active_q_editor = self.text; self._sync_question_format_buttons(self.text)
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
            if self._android:
                self.draft_layout.show()
        except (ValueError, OSError) as exc:
            QMessageBox.critical(self, 'Image error', str(exc))

    def remove_image(self):
        self.image = ''
        self.image_label.setText('No image attached')
        self.draft_layout.set_image(QImage(), 0., .45)
        if self._android:
            self.draft_layout.hide()

    def save_question(self):
        sec_idx = self.section.currentIndex()
        sec_path = _as_path(self.section.currentData()) if sec_idx >= 0 else None
        if sec_path is None: QMessageBox.warning(self,'Section needed','Add a section first.'); return False
        kind=self.kind.currentText()
        words, words_html = [], []
        table_data = None
        if kind == 'Words / Sentences':
            words, words_html = extract_rich_lines(self.words_input, drop_empty=True)
            if not words and not any('<img' in h.lower() for h in words_html):
                QMessageBox.warning(self, 'Words needed', 'Enter at least one word or phrase.'); return False
        elif kind == 'Comprehension passage':
            self.update_comp_question()
            if not self.comp_passage.toPlainText().strip() and '<img' not in self.comp_passage.toHtml().lower():
                QMessageBox.warning(self, 'Passage needed', 'Enter the reading passage for this comprehension question.'); return False
            comp_subs = [
                copy.deepcopy(sq) for sq in self.comp_items
                if (sq.get('text') or '').strip()
                or sq.get('options')
                or any('<img' in str(h).lower() for h in sq.get('options_html', []))
                or '<img' in (sq.get('text_html') or '').lower()
            ]
            if not comp_subs:
                QMessageBox.warning(self, 'Questions needed', 'Add at least one sub-question for the passage.'); return False
        elif kind == 'Table':
            table_data = self.table_editor.get_data()
            if not table_data.get('rows'):
                QMessageBox.warning(self, 'Table needed', 'Add at least one row to the table.'); return False
        elif not self.text.toPlainText().strip() and not self.image and not self.equation and not self.activity_items:
            QMessageBox.warning(self,'Question needed','Enter a question, equation, image, or activity tiles.'); return False
        if kind == 'Clock' and self.clock.text().strip():
            match = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', self.clock.text())
            if not match or not (1 <= int(match.group(1)) <= 12 and 0 <= int(match.group(2)) <= 59):
                QMessageBox.warning(self, 'Invalid time', 'Enter a time from 1:00 to 12:59, or leave it empty for a blank clock.'); return False
        if kind == 'Multi-column activity':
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
        q={'equation': self.equation, 'equation_image': self.equation_image, 'text_html': question_html, 'image_x': self.draft_layout.x, 'image_y': self.draft_layout.y, 'image_width': self.draft_layout.width_ratio, 'type':kind,'text':question_text,'image':self.image,'answer_style':self.answer_style.currentText(),'answer_lines':self.answer_lines.value(),'clock':self.clock.text(),'activity_grid': {'columns': self.activity_columns.value(), 'items': copy.deepcopy(self.activity_items)}}
        if kind in ('Multiple choice','Picture choice'):
            q['options'], q['options_html'] = extract_rich_lines(self.extra, drop_empty=True)
        if kind=='Match Columns':
            q['col_a'], q['col_a_html'] = extract_rich_lines(self.extra, drop_empty=False)
            q['col_b'], q['col_b_html'] = extract_rich_lines(self.match, drop_empty=False)
        if kind == 'Words / Sentences':
            q['words'] = words
            q['words_html'] = words_html
            q['words_layout'] = 'columns' if self.words_layout.currentIndex() == 1 else 'word_lines'
            q['words_numbered'] = self.words_numbered.isChecked()
            q['words_line_style'] = self.words_line_style.currentText()
            q['words_lines_per_word'] = self.words_lines_per_word.value()
            q['words_columns'] = self.words_columns.value()
        if kind == 'Comprehension passage':
            q['passage'] = self.comp_passage.toPlainText()
            q['passage_html'] = self.comp_passage.toHtml()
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
        return body_key(self.with_answers.isChecked())

    def update_paper_hint(self):
        key = self.paper_key()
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
        if not self.loading:
            self.exam.setdefault('paper_edits', {})[key] = self.preview.toHtml()

    def paper_edited(self):
        if self.loading:
            return
        key = self.paper_key()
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
        if key in edits and QMessageBox.question(self, 'Restore generated layout?',
                'Replace the edits in this view with the current generated layout?') == QMessageBox.StandardButton.Yes:
            del edits[key]
            self.refresh_preview()
            self.changed()

    def load_paper_part(self):
        self._flush_paper_edit()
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
        self.image_selector.blockSignals(False); self.placement_panel.setVisible(self.image_selector.count() > 0 and self.paper_part.currentData() == 'body' and self.paper_key() not in self.exam.get('paper_edits', {})); self.select_layout_image()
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
