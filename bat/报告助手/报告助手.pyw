from pathlib import Path
import os
import sys
from PyQt6.QtCore import QDate, QThread, Qt
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QHeaderView,
    QAbstractItemView,
)
from openpyxl import load_workbook
import 生成报告 as report

ROOT = report.ROOT
STYLE = """
QWidget {font: 14px 'Microsoft YaHei UI'; color:#172b39; background:#f1f5f9;}
QLabel#title {font: bold 22px 'Microsoft YaHei UI';}
QLabel#section {font-weight:bold; font-size:16px;}
QLabel#muted {color:#465d6e;}
QPushButton,QLineEdit,QDateEdit {background:white;border:1px solid #c8d4df;border-radius:6px;min-height:42px;padding:0 12px;}
QDateEdit::drop-down {border:0;width:28px;}
QPushButton:hover {background:#e5f1f0;border-color:#70a6a1;}
QPushButton:pressed {background:#cde5e2;}
QPushButton#primary {background:#0f766e;color:white;font-weight:bold;border-color:#0f766e;padding:0 22px;}
QPushButton#primary:hover {background:#115e59;}
QPushButton:disabled {color:#758594;background:#e2e8ef;border-color:#d6dee6;}
QTableWidget {background:white;alternate-background-color:#f8fafc;border:1px solid #ced9e3;selection-background-color:#d5efeb;selection-color:#123e3b;outline:none;}
QTableWidget::item {padding:0 8px;border-bottom:1px solid #e6edf2;}
QTableWidget QLineEdit {min-height:0px;padding:0 6px;}
QHeaderView::section {background:#e6edf3;color:#364e60;border:0;padding:0 8px;font-weight:bold;}
QComboBox {background:transparent;border:1px solid transparent;padding:0 6px;}
QComboBox QAbstractItemView {background:white;selection-background-color:#0f766e;selection-color:white;}
QPushButton:focus,QLineEdit:focus,QComboBox:focus,QDateEdit:focus,QTableWidget:focus {border:1px solid #0f766e;}
"""


class Export(QThread):
    error = ""

    def run(self):
        try:
            report.generate(self.path, self.output, self.config, self.settings)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("报告助手")
        self.setMinimumSize(800, 540)
        self.resize(1120, 740)
        self.job = None
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(24, 16, 24, 20)
        self.layout_box.setSpacing(14)
        top = self.bar()
        self.label(top, "报告助手", "title")
        top.addStretch()
        self.button(top, "新建项目", self.new)
        self.button(top, "打开 Excel", self.open_book)
        self.button(top, "另存配置", self.save)
        form = self.bar()
        self.company = QLineEdit()
        self.system = QLineEdit()
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setMinimumWidth(156)
        for name, field in [
            ("单位名称", self.company),
            ("系统名称", self.system),
            ("报告日期", self.date),
        ]:
            field.setAccessibleName(name)
            self.label(form, name).setBuddy(field)
            form.addWidget(field, 0 if field is self.date else 1)
        self.company.textChanged.connect(self.changed)
        self.system.textChanged.connect(self.changed)
        self.date.dateChanged.connect(self.changed)
        tools = self.bar()
        self.label(tools, "资产清单", "section")
        self.count = self.label(tools, "", "muted")
        tools.addStretch()
        self.button(tools, "从 Word 导入", self.import_word)
        self.button(tools, "添加资产", self.add)
        self.remove = self.button(tools, "移除选中", self.delete_rows)
        self.pick = self.button(tools, "选择原始报告", self.choose)
        self.table = t = QTableWidget(0, 5)
        t.setHorizontalHeaderLabels(
            ["资产类型", "资产名称", "IP 地址", "域名或完整网址", "统计来源"]
        )
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.setWordWrap(False)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(44)
        h = t.horizontalHeader()
        h.setFixedHeight(40)
        h.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        h.setMinimumSectionSize(132)
        for i, size in enumerate([150, 178, 156, 220, 200]):
            t.setColumnWidth(i, size)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        t.itemChanged.connect(self.changed)
        t.itemSelectionChanged.connect(self.refresh)
        self.layout_box.addWidget(t, 1)
        bottom = self.bar()
        self.status = self.label(bottom, "", "muted")
        self.status.setWordWrap(True)
        bottom.setStretch(0, 1)
        self.view = self.button(bottom, "打开报告", self.view_file)
        self.export = self.button(bottom, "生成 Word", self.generate)
        self.export.setObjectName("primary")
        self.reset()
        default = ROOT / "项目配置.xlsx"
        if default.is_file():
            self.load(default)

    def bar(self):
        row = QHBoxLayout()
        row.setSpacing(10)
        self.layout_box.addLayout(row)
        return row

    def label(self, row, text, style=""):
        widget = QLabel(text)
        widget.setTextFormat(Qt.TextFormat.PlainText)
        widget.setObjectName(style)
        row.addWidget(widget)
        return widget

    def button(self, row, text, fn):
        button = QPushButton(text)
        button.clicked.connect(fn)
        row.addWidget(button)
        return button

    def refresh(self):
        t = self.table
        n = t.rowCount()
        missing = sum(
            not (t.item(i, 4) and t.item(i, 4).text().strip()) for i in range(n)
        )
        self.count.setText(f"{n} 项   ·   {missing} 项未关联")
        self.pick.setEnabled(len(t.selectionModel().selectedRows()) == 1)
        self.remove.setEnabled(bool(t.selectionModel().selectedRows()))
        self.export.setEnabled(n > 0)

    def changed(self):
        self.dirty = True
        self.view.hide()
        self.refresh()
        self.status.setText("配置有修改，请另存后再切换项目。")

    def reset(self):
        self.path = ROOT / "新项目.xlsx"
        self.template = None
        self.scan_settings = dict(report.SETTINGS)
        self.company.clear()
        self.system.clear()
        self.date.setDate(QDate.currentDate())
        self.table.setRowCount(0)
        self.ready()

    def ready(self):
        self.dirty = False
        self.refresh()
        self.view.hide()
        self.status.setText(
            f"{self.path.name}    双击编辑，未关联的资产不计入漏洞统计。"
        )
        self.status.setToolTip(str(self.path))

    def discard(self):
        return (
            not self.dirty
            or QMessageBox.question(
                self,
                "未保存的配置",
                "放弃尚未另存的修改？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        )

    def new(self):
        if self.discard():
            self.reset()
            self.company.setFocus()

    def closeEvent(self, event):
        if (self.job and self.job.isRunning()) or not self.discard():
            event.ignore()

    def add_row(self, values):
        t = self.table
        i = t.rowCount()
        t.insertRow(i)
        kind = QComboBox()
        kind.addItems(report.KINDS)
        kind.setCurrentText(values[0])
        kind.currentIndexChanged.connect(self.changed)
        t.setCellWidget(i, 0, kind)
        for j, v in enumerate(values[1:], 1):
            t.setItem(i, j, QTableWidgetItem(v))

    def add(self):
        self.add_row([report.KINDS[0], "", "", "", ""])
        self.table.setCurrentCell(self.table.rowCount() - 1, 1)
        self.table.setFocus()
        self.table.editItem(self.table.currentItem())

    def delete_rows(self):
        for i in sorted(
            [x.row() for x in self.table.selectionModel().selectedRows()], reverse=True
        ):
            self.table.removeRow(i)
        self.changed()

    def choose(self):
        i = self.table.selectionModel().selectedRows()[0].row()
        name, _ = QFileDialog.getOpenFileName(
            self, "选择原始报告", str(self.path.parent), "Word 报告 (*.doc *.docx)"
        )
        if name:
            self.table.item(i, 4).setText(relative(Path(name), self.path.parent))

    def import_word(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "导入资产及关联报告",
            str(self.path.parent),
            "Word 报告 (*.doc *.docx)",
        )
        if not files:
            return
        known = {
            self.table.item(i, 3).text().strip() or self.table.item(i, 2).text().strip()
            for i in range(self.table.rowCount())
        }
        added = skipped = 0
        errors = []
        for file in files:
            path = Path(file)
            try:
                records = report.word_assets(path)
            except Exception as exc:
                errors.append(f"{path.name}：{exc}")
                continue
            for row in records:
                key = row[3] or row[2]
                if key in known:
                    skipped += 1
                    continue
                known.add(key)
                self.add_row(row + [relative(path, self.path.parent)])
                added += 1
        self.status.setText(
            f"已导入 {added} 项，跳过重复地址 {skipped} 项。请核对资产类型。"
        )
        if errors:
            self.warn("\n".join(errors))

    def open_book(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "打开项目", str(self.path.parent), "Excel 配置 (*.xlsx)"
        )
        if name and self.discard():
            self.load(Path(name))

    def load(self, path):
        try:
            book = load_workbook(path, read_only=True)
            try:
                company, system, stamp, template = [
                    book["项目"][f"B{i}"].value for i in range(2, 6)
                ]
                day = QDate.fromString(str(stamp)[:10], "yyyy-MM-dd")
                data = [row for row in report.asset_rows(book, path) if any(row)]
                settings = report.project_settings(book=book)
                if (
                    not day.isValid()
                    or not template
                    or any(r[0] not in report.KINDS for r in data)
                ):
                    raise ValueError("请检查日期、模板和资产类型")
            finally:
                book.close()
        except Exception as exc:
            QMessageBox.warning(self, "无法打开配置", str(exc))
            return
        self.reset()
        self.path = path
        self.template = str(template)
        self.scan_settings = settings
        self.company.setText(str(company or ""))
        self.system.setText(str(system or ""))
        self.date.setDate(day)
        for r in data:
            self.add_row(r)
        self.ready()

    def book(self, directory):
        if any(
            field.text().strip().startswith("=")
            for field in (self.company, self.system)
        ):
            raise ValueError("项目名称请使用纯文本")
        book = report.make_book(template=self.template)
        for row in book["项目"].iter_rows(min_row=6):
            if row[0].value in self.scan_settings:
                row[1].value = self.scan_settings[row[0].value]
        for i, v in enumerate(
            [
                self.company.text().strip(),
                self.system.text().strip(),
                self.date.date().toPyDate(),
            ],
            2,
        ):
            book["项目"][f"B{i}"] = v
        for i in range(self.table.rowCount()):
            values = [self.table.cellWidget(i, 0).currentText()] + [
                self.table.item(i, j).text().strip() for j in range(1, 5)
            ]
            if values[4] and values[4] != report.MANUAL_ZERO:
                values[4] = relative(self.path.parent / values[4], directory)
            if any(v.startswith("=") for v in values):
                raise ValueError("资产字段请使用纯文本")
            book["资产"].append(values)
        return book

    def save(self):
        name, _ = QFileDialog.getSaveFileName(
            self,
            "另存为新配置",
            str(self.path.with_stem(self.path.stem + "-副本")),
            "Excel 配置 (*.xlsx)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not name:
            return
        try:
            path = Path(name)
            book = self.book(path.parent)
            report.read_config(path, book)
            with path.open("xb") as f:
                book.save(f)
            self.load(path)
        except Exception as exc:
            self.warn(exc)

    def warn(self, exc):
        msg = (
            "文件已存在，请另取文件名。"
            if isinstance(exc, FileExistsError)
            else str(exc) or "未找到汇总模板，请检查脚本目录。"
        )
        QMessageBox.warning(self, "请检查项目", msg)

    def generate(self):
        try:
            book = self.book(self.path.parent)
            settings = report.project_settings(book=book)
            config = report.read_config(self.path, book)
            template, company, system, when, assets = config
            if not template.is_file():
                raise ValueError(f"找不到模板：{template}")

            target = (
                self.path.parent / f"{report.TITLE}-{company}（{system}）{when}.docx"
            )
            if target.exists():
                target = target.with_stem(target.stem + "-副本")
            name, _ = QFileDialog.getSaveFileName(
                self,
                "生成新报告",
                str(target),
                "Word 文档 (*.docx)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if not name:
                return
            output = Path(name)
            if output.exists():
                raise FileExistsError(name)
        except Exception as exc:
            self.warn(exc)
            return
        self.job = Export(self)
        self.job.config = config
        self.job.settings = settings
        self.job.path = self.path
        self.job.output = output
        self.job.finished.connect(self.finished)
        self.view.hide()
        self.status.setText("正在整理原始报告…")
        self.setEnabled(False)
        self.job.start()

    def finished(self):
        self.setEnabled(True)
        job = self.job
        self.job = None
        job.deleteLater()
        if job.error:
            self.status.setText("生成失败，请检查原始报告。")
            self.warn(job.error)
        else:
            self.output = job.output
            self.status.setText("已生成：" + self.output.name)
            self.status.setToolTip(str(self.output))
            self.view.show()

    def view_file(self):
        try:
            os.startfile(self.output)
        except OSError as exc:
            self.warn(exc)


def relative(path, directory):
    try:
        return os.path.relpath(path, directory)
    except ValueError:
        return str(path)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Window()
    window.show()
    sys.exit(app.exec())
