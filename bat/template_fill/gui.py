"""等保模板桌面编辑器。"""

from collections import Counter
from ipaddress import ip_interface
from pathlib import Path
import re
import warnings
import json
from io import BytesIO

from openpyxl import load_workbook
from PyQt6.QtCore import QBuffer, QIODevice, Qt, QThread, pyqtSignal, QSize
from PyQt6.QtGui import QColor, QIcon, QPixmap, QShortcut, QFont
from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTabBar,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QLabel,
    QFileDialog,
    QMessageBox,
    QDialog,
    QFormLayout,
    QScrollArea,
    QComboBox,
    QListView,
    QLineEdit,
    QDialogButtonBox,
    QCheckBox,
    QMenu,
    QAbstractItemView,
    QStackedWidget,
    QFrame,
)
from launch import ClipboardImage, SERVER_DEFAULTS, check_dependencies, records, export_rows

ROOT = Path(__file__).resolve().parent
BUILTINS = ("服务器", "安全相关人员", "安全管理文档")


def template_name(path):
    name = path.stem
    return name[:-2] if name.endswith("模板") and len(name) > 2 else name


def inspect_template(data):
    book = load_workbook(BytesIO(data))
    sheet = book.worksheets[0]
    if sheet.sheet_state != "visible" or sheet.merged_cells.ranges:
        raise ValueError("第一张工作表必须可见，且不能有合并单元格。")
    headers = [c.value for c in sheet[1]]
    if not all(isinstance(h, str) and h.strip() == h and h for h in headers) or len(
        set(headers)
    ) != len(headers):
        raise ValueError("首行必须是非空、不重复的文本列名，请检查空列和首尾空格。")
    if any(c.data_type == "f" for c in sheet[1]) or any(
        c.value is not None for row in sheet.iter_rows(min_row=2) for c in row
    ):
        raise ValueError("请选择只有首行表头的空白模板，不能包含数据或公式。")
    return book


FILES = "资料 (*.xlsx *.xls *.doc *.docx *.png *.jpg *.jpeg *.bmp)"
CHOICES = {k: ["是", "否"] for k in ("是否虚拟设备", "测评对象选择", "是否热备")}
CHOICES["重要程度"] = ["一般", "重要", "关键"]
WIDTHS = {
    "设备名称": 130,
    "所属业务应用系统": 210,
    "操作系统及版本": 165,
    "数据库管理系统及版本": 185,
    "中间件及版本": 150,
    "IP地址": 155,
    "区域类型": 136,
    "姓名": 164,
    "联系方式": 206,
    "所属单位": 260,
    "岗位角色": 175,
    "文档名称": 430,
    "主要内容": 550,
    "作业指导书": 170,
}
ICONS = {
    "导入资料": "M4 15v5h16v-5 M12 3v12 M7 10l5 5 5-5",
    "导出 Excel": "M4 15v5h16v-5 M12 15V3 M7 8l5-5 5 5",
    "新增行": "M12 4v16 M4 12h16",
    "删除行": "M3 6h18 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7",
    "批量填充": "M3 4h18v16H3z M3 10h18 M9 10v10 M15 10v10 M3 15h18",
    "默认值": "M3 7h5m4 0h9 M3 17h10m4 0h4 M8 4h4v6H8z M13 14h4v6h-4z",
    "撤销": "M9 5L3 11l6 6 M3 11h12q6 0 6 7",
    "重做": "M15 5l6 6-6 6 M21 11H9q-6 0-6 7",
}
STYLE = """
QWidget {color:#203143; font-size:14px; background:white;}
QTabBar {background:#f1f5f9;}
QTabBar::tab {background:#f1f5f9; padding:0 22px; height:44px; color:#475569; border-bottom:2px solid #e1e7ee;}
QTabBar::tab:selected {color:#0f766e; background:white; border-bottom:2px solid #0f766e; font-weight:600;}
QTabBar::tab:hover:!selected {background:#e6edf2;}
QPushButton {padding:7px 10px; border-radius:5px; border:1px solid transparent;}
QPushButton:hover {background:#eef3f6;}
QPushButton:focus, QComboBox:focus, QLineEdit:focus {border:1px solid #0f766e;}
QPushButton:disabled {color:#97a5b3;}
QPushButton#primary {background:#0f766e;color:white;padding:7px 15px;}
QPushButton#primary:hover {background:#115e59;}
QPushButton#primary:disabled {background:#819b99;}
QPushButton#import {color:#0f766e;border:1px solid #afcec9;background:#f3faf8;}
QPushButton#import:hover {background:#d7f0eb;}
QTableWidget {border:0; border-top:1px solid #dae1e9; gridline-color:#e3e9ee; selection-background-color:#ccece6;selection-color:#103d38;}
QTableWidget::item {padding:0 7px;}
QTableWidget::item:focus {border:1px solid #0f766e;}
QHeaderView::section,QTableCornerButton::section {background:#f4f7fa;color:#42556b;border:0;border-right:1px solid #dde4eb;border-bottom:1px solid #dde4eb;padding:6px;}
QHeaderView::section:checked {color:#0f766e;background:#e1f1ef;}
QLabel#status {background:#f1f5f9;color:#415466;border-top:1px solid #dae1e9;padding:8px 16px;font-size:13px;}
QLabel#empty {font-size:18px;font-weight:600;color:#34495c;}
QLabel#muted {font-size:13px;color:#607186;}
QComboBox,QLineEdit {border:1px solid #c8d3dc;border-radius:5px;padding:6px 9px;min-height:20px;}
QComboBox {padding-right:32px;combobox-popup:0;}
QComboBox:hover, QLineEdit:hover {border-color:#91a7b7;}
QComboBox:focus, QComboBox:on, QLineEdit:focus {border-color:#0f766e;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:center right;width:32px;border:0;background:transparent;}
QComboBox::down-arrow {image:url("__CHEVRON__");width:16px;height:16px;}
QComboBox QListView {border:1px solid #c8d3dc;padding:3px;outline:0;}
QComboBox QListView::item {min-height:30px;padding:0 7px;border-radius:3px;}
QComboBox QListView::item:selected {background:#dbf2ee;color:#115e59;}
QMenu {border:1px solid #cfdae3;padding:4px;} QMenu::item {padding:7px 24px;} QMenu::item:selected {background:#dbf2ee;}
"""


STYLE = STYLE.replace("__CHEVRON__", (ROOT / "chevron.svg").as_posix())


def icon(name, color="#415466"):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24"><path d="{ICONS[name]}" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>'
    pix = QPixmap()
    pix.loadFromData(svg.encode(), "SVG")
    return QIcon(pix)


class Reader(QThread):
    loaded = pyqtSignal(list)
    failed = pyqtSignal(str)

    def run(self):
        try:
            check_dependencies(self.paths)
            self.loaded.emit(records(self.paths, self.headers, generic=self.generic))
        except Exception as exc:
            self.failed.emit(str(exc))


class WrappedText(QStyledItemDelegate):
    def displayText(self, value, locale):
        # 只在绘制时提供断行机会，连续的主机名和编号也能按列宽折行。
        text = super().displayText(value, locale)
        return re.sub(r"(?<=[!-~])(?=[!-~])", "\u200b", text)


class Sheet(QTableWidget):
    def __init__(self, path, data=None):
        super().__init__()
        self.path = path
        self.custom = path.parent != ROOT / "模板"
        self.template = data if data is not None else path.read_bytes()
        sheet = inspect_template(self.template).worksheets[0]
        self.headers = [c.value for c in sheet[1]]
        self.server = not self.custom and template_name(path) == "服务器"
        self.choices = {} if self.custom else CHOICES.copy()
        for rule in sheet.data_validations.dataValidation:
            formula = rule.formula1 or ""
            if (
                rule.type == "list"
                and formula.startswith('"')
                and formula.endswith('"')
            ):
                for cell in sheet[1]:
                    if f"{cell.column_letter}2" in rule.sqref:
                        self.choices[cell.value] = formula[1:-1].split(",")
        self.defaults = SERVER_DEFAULTS.copy() if self.server else {}
        self.numbered = self.server
        self.settings = ROOT / "本地配置" / (path.stem + ".json")
        if self.settings.exists():
            try:
                config = json.loads(self.settings.read_text(encoding="utf-8"))
                if config["headers"] == self.headers:
                    values = config["defaults"]
                    if not isinstance(values, dict) or not all(
                        isinstance(v, str) for v in values.values()
                    ):
                        raise ValueError("默认值格式错误")
                    self.defaults.update(values)
                    self.numbered = self.server and config.get("numbered", True)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                QMessageBox.warning(
                    self, "默认值读取失败", f"{path.name}：{exc}，本次使用初始值。"
                )
        self.history = [[]]
        self.index = 0
        self.saved = []
        self.setColumnCount(len(self.headers))
        self.setHorizontalHeaderLabels(self.headers)
        self.verticalHeader().setMinimumSectionSize(36)
        self.verticalHeader().setDefaultSectionSize(36)
        self.verticalHeader().setMinimumWidth(44)
        self.horizontalHeader().setMinimumHeight(40)
        self.horizontalHeader().setStretchLastSection(True)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setItemDelegate(WrappedText(self))
        self.setWordWrap(True)
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setAcceptDrops(False)
        for i, h in enumerate(self.headers):
            self.setColumnWidth(i, WIDTHS.get(h, 120))
        if self.server:
            self.horizontalHeader().moveSection(self.headers.index("IP地址"), 1)
        self.horizontalHeader().sectionResized.connect(self.resizeRowsToContents)
        self.cellChanged.connect(self.resizeRowToContents)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def rows(self):
        return [
            [
                self.item(r, c).text() if self.item(r, c) else ""
                for c in range(self.columnCount())
            ]
            for r in range(self.rowCount())
        ]

    def remember(self):
        rows = self.rows()
        if rows != self.history[self.index]:
            self.history = self.history[: self.index + 1] + [rows]
            self.history = self.history[-51:]
            self.index = len(self.history) - 1

    def display(self, rows, save=True):
        self.blockSignals(True)
        self.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                self.setItem(r, c, QTableWidgetItem(text))
        self.blockSignals(False)
        self.resizeRowsToContents()
        if save:
            self.remember()
        self.itemSelectionChanged.emit()

    def append_rows(self, source):
        rows = self.rows()
        used = {row[0] for row in rows}
        n = len(rows) + 1
        for data in source:
            row = [data.get(h, self.defaults.get(h, "")) for h in self.headers]
            if self.numbered:
                while f"服务器{n}" in used:
                    n += 1
                row[0] = f"服务器{n}"
                n += 1
            rows.append(row)
        self.display(rows)

    def selected(self):
        return sorted({i.row() for i in self.selectedIndexes()})

    def visual_columns(self):
        return [
            self.horizontalHeader().logicalIndex(i) for i in range(self.columnCount())
        ]

    def validate(self):
        self.blockSignals(True)
        rows = self.history[self.index]
        required = {
            "设备名称",
            "是否虚拟设备",
            "操作系统及版本",
            "数据库管理系统及版本",
            "中间件及版本",
            "重要程度",
            "测评对象选择",
            "姓名",
            "文档名称",
        }
        addresses = []
        ips = Counter()
        if "IP地址" in self.headers:
            column = self.headers.index("IP地址")
            for row in rows:
                value = row[column].strip()
                try:
                    parts = [] if value in ("", "/") else value.split("、")
                    parsed = [ip_interface(part.strip()).ip for part in parts]
                    ips.update(parsed)
                    addresses.append(parsed)
                except ValueError:
                    addresses.append(None)
        issues = 0
        for r, row in enumerate(rows):
            for c, (h, v) in enumerate(zip(self.headers, row)):
                error = ""
                if (
                    h.startswith(("*", "＊")) or (not self.custom and h in required)
                ) and not v.strip():
                    error = "待填写：" + h
                elif h in self.choices and v and v not in self.choices[h]:
                    error = "可选值：" + "、".join(self.choices[h])
                elif h == "IP地址" and v:
                    if addresses[r] is None:
                        error = "请检查 IP 地址格式，多个地址用顿号分隔"
                    elif any(ips[ip] > 1 for ip in addresses[r]):
                        error = "IP 地址重复"
                elif (
                    h == "数量"
                    and (v or self.server)
                    and (not v.isdecimal() or not v.strip("0"))
                ):
                    error = "数量应为正整数"
                item = self.item(r, c)
                item.setToolTip(error or v)
                item.setBackground(QColor("#fff2d9" if error else "#ffffff"))
                issues += bool(error)
        self.blockSignals(False)
        self.issues = issues


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("等保模板填充工具")
        self.setWindowIcon(icon("批量填充", "#0f766e"))
        self.setMinimumSize(880, 480)
        area = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1260, area.width() - 40), min(760, area.height() - 70))
        self.setAcceptDrops(True)
        self.worker = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        strip = QHBoxLayout()
        strip.setSpacing(0)
        strip.addWidget(self.tabs, 1)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.add_button = QPushButton(icon("新增行", "#0f766e"), "添加模板")
        self.add_button.setFixedHeight(46)
        self.add_button.setStyleSheet(
            "QPushButton{background:#f1f5f9;color:#0f766e;padding:0 18px;border-radius:0;} QPushButton:hover{background:#dbeeea;}"
        )
        self.add_button.clicked.connect(self.add_template)
        word_button = QPushButton("Word 修整")
        word_button.setFixedHeight(46)
        word_button.setStyleSheet(self.add_button.styleSheet())
        word_button.setToolTip("补充空设备表说明、按阶段去重人员、删除表 8-2、修整主机房条目")
        word_button.clicked.connect(self.fill_word)
        strip.addWidget(word_button)
        strip.addWidget(self.add_button)
        layout.addLayout(strip)
        bar = QHBoxLayout()
        bar.setContentsMargins(14, 9, 14, 9)
        bar.setSpacing(4)
        layout.addLayout(bar)
        self.buttons = {}
        for name, fn in [
            ("导入资料", self.choose),
            ("新增行", self.add),
            ("删除行", self.remove),
            ("批量填充", self.fill),
            ("默认值", self.defaults),
            ("撤销", lambda: self.undo(-1)),
            ("重做", lambda: self.undo(1)),
            ("导出 Excel", self.export),
        ]:
            if name == "导出 Excel":
                bar.addStretch()
            if name in ("批量填充", "撤销"):
                line = QFrame()
                line.setFixedSize(1, 20)
                line.setStyleSheet("background:#dbe3ea")
                bar.addWidget(line)
            role = {"导入资料": "import", "导出 Excel": "primary"}.get(name, "")
            button = QPushButton(
                icon(
                    name, {"import": "#0f766e", "primary": "white"}.get(role, "#40556a")
                ),
                "" if name in ("撤销", "重做") else name,
            )
            button.setIconSize(QSize(18, 18))
            button.setObjectName(role)
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.clicked.connect(fn)
            bar.addWidget(button)
            self.buttons[name] = button
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.status = QLabel()
        self.status.setObjectName("status")
        layout.addWidget(self.status)
        self.sheets = []
        self.custom_dir = ROOT / "本地配置" / "模板"
        for name in BUILTINS:
            self.register(Sheet(ROOT / "模板" / f"{name}模板.xlsx"))
        for path in sorted(self.custom_dir.glob("*.xlsx")):
            if not path.name.startswith("~$"):
                try:
                    self.register(Sheet(path))
                except Exception as exc:
                    QMessageBox.warning(self, "无法加载模板", f"{path.name}：{exc}")
        self.empty = QWidget()
        empty = QVBoxLayout(self.empty)
        for text, role in [
            ("拖入资料，开始填表", "empty"),
            ("支持 Excel、Word 表格和带网格线的图片", "muted"),
        ]:
            label = QLabel(text)
            label.setObjectName(role)
            empty.addWidget(label, alignment=Qt.AlignmentFlag.AlignCenter)
        pick = QPushButton("选择文件")
        pick.setObjectName("import")
        pick.clicked.connect(self.choose)
        empty.addWidget(pick, alignment=Qt.AlignmentFlag.AlignCenter)
        self.empty.setParent(self.stack)
        self.empty.setFixedSize(420, 138)
        self.tabs.currentChanged.connect(self.switch)
        for key, fn in [
            ("Ctrl+Z", lambda: self.undo(-1)),
            ("Ctrl+Y", lambda: self.undo(1)),
            ("Ctrl+V", self.paste),
            ("Ctrl+C", self.copy),
            ("Ctrl+O", self.choose),
            ("Ctrl+S", self.export),
            ("Ctrl+Enter", self.fill),
        ]:
            QShortcut(key, self, activated=fn)
        self.switch(0)

    def register(self, sheet):
        self.sheets.append(sheet)
        self.stack.addWidget(sheet)
        sheet.cellChanged.connect(self.edited)
        sheet.itemSelectionChanged.connect(self.refresh)
        sheet.customContextMenuRequested.connect(self.menu)
        sheet.validate()
        i = self.tabs.addTab(template_name(sheet.path))
        self.tabs.setTabToolTip(i, sheet.path.name)

    def fill_word(self):
        from word_dialog import WordDialog

        dialog = WordDialog(self, ROOT / "输出")
        dialog.exec()
        dialog.deleteLater()

    def add_template(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "添加空白模板（首行为列名）", "", "Excel (*.xlsx)"
        )
        if not filename:
            return
        try:
            source = Path(filename)
            if source.suffix.lower() != ".xlsx" or source.name.startswith("~$"):
                raise ValueError("请选择有效的 .xlsx 模板。")
            target = self.custom_dir / source.name
            data = source.read_bytes()
            for i, other in enumerate(self.sheets):
                if other.template == data:
                    self.tabs.setCurrentIndex(i)
                    self.status.setText("该模板已存在，已切换到对应标签。")
                    return
                if (
                    template_name(other.path).casefold()
                    == template_name(target).casefold()
                ):
                    raise ValueError("存在同名模板，请先重命名新文件。")
            sheet = Sheet(target, data)
            self.custom_dir.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as file:
                file.write(data)
            self.register(sheet)
            self.tabs.setCurrentIndex(len(self.sheets) - 1)
            self.empty.raise_()
        except Exception as exc:
            QMessageBox.warning(self, "添加模板失败", str(exc))

    @property
    def sheet(self):
        return self.sheets[self.tabs.currentIndex()]

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.empty.move(
            (self.stack.width() - 420) // 2, (self.stack.height() - 138) // 2
        )

    def switch(self, i):
        self.stack.setCurrentIndex(i)
        self.empty.raise_()
        self.refresh()

    def edited(self):
        self.sheet.remember()
        self.refresh()

    def refresh(self):
        s = self.sheet
        if getattr(s, "checked", None) is not s.history[s.index]:
            s.validate()
            s.checked = s.history[s.index]
        count = s.rowCount()
        selected = len(s.selected())
        self.empty.setVisible(not count)
        self.status.setText(
            f"共 {count} 条      已选 {selected} 行      待检查 {s.issues} 项"
            + ("      ·      尚未导出" if s.saved != s.history[s.index] else "")
        )
        for name, enabled in [
            ("撤销", s.index > 0),
            ("重做", s.index + 1 < len(s.history)),
            ("删除行", selected),
            ("批量填充", count),
            ("导出 Excel", count),
        ]:
            self.buttons[name].setEnabled(bool(enabled))

    def choose(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择资料", "", FILES)
        if files:
            self.read_files([Path(f) for f in sorted(files)])

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and not self.worker:
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.read_files(
            sorted(
                Path(u.toLocalFile())
                for u in event.mimeData().urls()
                if u.isLocalFile()
            )
        )

    def read_files(self, paths):
        if self.worker or not paths:
            return
        self.setEnabled(False)
        self.status.setText("正在本地提取表格…")
        self.worker = Reader(self)
        self.worker.paths = paths
        self.worker.headers = self.sheet.headers
        self.worker.generic = self.sheet.custom
        self.worker.loaded.connect(self.imported)
        self.worker.failed.connect(self.failed)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def imported(self, rows):
        self.sheet.append_rows(rows)

    def failed(self, message):
        QMessageBox.warning(self, "导入失败", message)

    def finished(self):
        self.worker.deleteLater()
        self.worker = None
        self.setEnabled(True)
        self.refresh()

    def add(self):
        s = self.sheet
        s.append_rows([{}])
        s.setCurrentCell(s.rowCount() - 1, 0)
        s.scrollToBottom()
        s.setFocus()

    def remove(self):
        s = self.sheet
        selected = set(s.selected())
        s.clearSelection()
        s.display([row for i, row in enumerate(s.rows()) if i not in selected])

    def undo(self, delta):
        s = self.sheet
        if 0 <= s.index + delta < len(s.history):
            s.index += delta
            s.display(s.history[s.index], False)

    def menu(self, pos):
        menu = QMenu(self)
        for text, fn in [
            ("批量填充", self.fill),
            ("复制", self.copy),
            ("粘贴", self.paste),
            ("删除所选行", self.remove),
        ]:
            menu.addAction(text, fn)
        menu.exec(self.sheet.viewport().mapToGlobal(pos))

    def copy(self):
        s = self.sheet
        indexes = {(i.row(), i.column()) for i in s.selectedIndexes()}
        cols = [c for c in s.visual_columns() if any(j == c for _, j in indexes)]
        if indexes:
            QApplication.clipboard().setText(
                "\n".join(
                    "\t".join(
                        s.item(r, c).text() if (r, c) in indexes else "" for c in cols
                    )
                    for r in s.selected()
                )
            )

    def paste(self):
        s = self.sheet
        mime = QApplication.clipboard().mimeData()
        if mime is None:
            return
        if mime.hasUrls():
            files = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
            if files:
                self.read_files(files)
                return
        text = mime.text()
        # Excel 复制区域同时提供文字和位图，优先保留原始单元格。
        if mime.hasImage() and not text:
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            if not QApplication.clipboard().image().save(buffer, "PNG"):
                QMessageBox.warning(self, "无法粘贴", "剪贴板图片读取失败，请重新复制。")
                return
            self.read_files([ClipboardImage(bytes(buffer.data()))])
            return
        if not text:
            return
        block = [line.split("\t") for line in text.splitlines()]
        rows = s.rows()
        start = max(s.currentRow(), 0)
        columns = s.visual_columns()[
            max(s.horizontalHeader().visualIndex(s.currentColumn()), 0) :
        ]
        if any(len(line) > len(columns) for line in block):
            QMessageBox.warning(self, "无法粘贴", "目标列不足，请重新选择起始单元格。")
            return
        for r, line in enumerate(block, start):
            if r >= len(rows):
                rows.append([s.defaults.get(h, "") for h in s.headers])
            for c, value in zip(columns, line):
                rows[r][c] = value
        s.display(rows)

    def fill(self):
        s = self.sheet
        if not s.rowCount():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("批量填充")
        dialog.setMinimumWidth(390)
        form = QFormLayout(dialog)
        scope = QComboBox()
        selected = s.selected()
        if selected:
            scope.addItem(f"所选 {len(selected)} 行", True)
        scope.addItem(f"全部 {s.rowCount()} 行", False)
        field = QComboBox()
        field.addItems(s.headers)
        field.setCurrentIndex(max(0, s.currentColumn()))
        value = QStackedWidget()
        text = QLineEdit()
        text.setPlaceholderText("输入填充值")
        choices = QComboBox()
        choices.setPlaceholderText("选择填充值")
        for combo in (scope, field, choices):
            combo.setView(QListView())
        value.addWidget(text)
        value.addWidget(choices)
        value.setFixedHeight(field.sizeHint().height())

        def options():
            items = s.choices.get(field.currentText(), [])
            text.clear()
            choices.clear()
            choices.addItems(items)
            choices.setCurrentIndex(-1)
            value.setCurrentWidget(choices if items else text)

        def content():
            return (
                text.text() if value.currentWidget() is text else choices.currentText()
            ).strip()

        field.currentIndexChanged.connect(options)
        options()
        blank = QCheckBox("仅填充空白单元格")
        for name, widget in [
            ("范围", scope),
            ("字段", field),
            ("填充值", value),
            ("", blank),
        ]:
            form.addRow(name, widget)
        self.actions(dialog, form, "填充")
        value.currentWidget().setFocus()
        confirm = dialog.findChild(QDialogButtonBox).findChild(QPushButton, "primary")
        confirm.setEnabled(False)
        for signal in (
            text.textChanged,
            choices.currentTextChanged,
            value.currentChanged,
        ):
            signal.connect(lambda: confirm.setEnabled(bool(content())))
        if dialog.exec() and content():
            rows = s.rows()
            c = field.currentIndex()
            for r in selected if scope.currentData() else range(len(rows)):
                if not blank.isChecked() or not rows[r][c].strip():
                    rows[r][c] = content()
            s.display(rows)

    def actions(self, dialog, form, label):
        box = QDialogButtonBox()
        box.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        ok = box.addButton(label, QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("primary")
        ok.setDefault(True)
        box.accepted.connect(dialog.accept)
        box.rejected.connect(dialog.reject)
        form.addRow(box)

    def defaults(self):
        s = self.sheet
        dialog = QDialog(self)
        dialog.setWindowTitle("默认值 · " + template_name(s.path))
        dialog.setMinimumWidth(460)
        form = QFormLayout(dialog)
        form.addRow(QLabel("按模板保存在本机，仅补充后续导入和新增行的空值。"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        fields = QFormLayout(content)
        fields.setContentsMargins(0, 0, 10, 0)
        fields.setVerticalSpacing(5)
        scroll.setWidget(content)
        form.addRow(scroll)
        numbered = QCheckBox("按服务器1、服务器2依次命名，替代来源名称")
        numbered.setChecked(s.numbered)
        if s.server:
            fields.addRow(numbered)
        edits = {}
        for h in s.headers:
            if s.custom or h not in ("IP地址", "设备名称", "姓名", "文档名称"):
                edits[h] = QLineEdit(s.defaults.get(h, ""))
                edits[h].setAccessibleName(h)
                fields.addRow(h, edits[h])
        scroll.setFixedHeight(
            min(
                content.sizeHint().height() + 6,
                int(self.screen().availableGeometry().height() * 0.65),
            )
        )
        self.actions(dialog, form, "保存")
        if dialog.exec():
            defaults = {k: e.text().strip() for k, e in edits.items()}
            config = dict(
                headers=s.headers, defaults=defaults, numbered=numbered.isChecked()
            )
            try:
                s.settings.parent.mkdir(parents=True, exist_ok=True)
                temp = s.settings.with_suffix(".json.tmp")
                temp.write_text(
                    json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                temp.replace(s.settings)
            except OSError as exc:
                QMessageBox.warning(self, "保存失败", str(exc))
                return
            s.defaults = defaults
            s.numbered = numbered.isChecked()

    def export(self):
        s = self.sheet
        if not s.rowCount():
            return
        if (
            s.issues
            and QMessageBox.question(
                self, "导出前检查", f"还有 {s.issues} 项待检查，仍要导出吗？"
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            folder = ROOT / "输出"
            folder.mkdir(exist_ok=True)
            path, _ = QFileDialog.getSaveFileName(
                self,
                "导出 Excel",
                str(folder / (s.path.stem + "_已填充.xlsx")),
                "Excel (*.xlsx)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if not path:
                return
            out = Path(path).with_suffix(".xlsx")
            overwrite = out.is_file()
            if overwrite:
                prompt = QMessageBox(
                    QMessageBox.Icon.Question, "确认覆盖",
                    f"“{out.name}”已存在，是否覆盖？", parent=self,
                )
                confirm = QPushButton("覆盖", objectName="primary")
                cancel = QPushButton("取消", objectName="import")
                prompt.addButton(confirm, QMessageBox.ButtonRole.AcceptRole)
                prompt.addButton(cancel, QMessageBox.ButtonRole.RejectRole)
                prompt.setDefaultButton(cancel)
                prompt.exec()
                if prompt.clickedButton() != confirm:
                    return
            rows = s.rows()
            if any(not any(v.strip() for v in row) for row in rows):
                raise ValueError("存在整行空白，请填写或删除后再导出。")
            export_rows(
                load_workbook(BytesIO(s.template)),
                [dict(zip(s.headers, row)) for row in rows],
                out,
                overwrite=overwrite,
            )
            s.saved = rows
            self.refresh()
            self.status.setText(f"已导出 {len(rows)} 条    {out}")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def closeEvent(self, event):
        if self.worker:
            event.ignore()
        elif any(s.history[s.index] != s.saved for s in self.sheets):
            if (
                QMessageBox.question(
                    self,
                    "尚未导出",
                    "关闭将丢弃未导出的修改，确定关闭？",
                    defaultButton=QMessageBox.StandardButton.No,
                )
                != QMessageBox.StandardButton.Yes
            ):
                event.ignore()


def run():
    warnings.filterwarnings("ignore", message="Workbook contains no default style.*")
    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(STYLE)
    window = Window()
    window.show()
    app.exec()
