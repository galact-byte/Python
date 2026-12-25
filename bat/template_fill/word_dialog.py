"""测评文档批量修整窗口。"""
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)


def label(value, role='muted'):
    widget = QLabel(value)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(role)
    widget.setWordWrap(True)
    return widget


class FileLabel(QLabel):
    def __init__(self, path):
        super().__init__(path.name)
        self.setObjectName('filename')
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setToolTip(str(path))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.filename = path.name

    def resizeEvent(self, event):
        self.setText(self.fontMetrics().elidedText(self.filename, Qt.TextElideMode.ElideMiddle, self.width()))
        super().resizeEvent(event)


class DocumentRow(QFrame):
    def __init__(self, path, dialog):
        super().__init__()
        self.setObjectName('document')
        self.doc = None
        self.saved = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 12, 12)
        title = QHBoxLayout()
        title.addWidget(FileLabel(path), 1)
        remove = QPushButton('移除')
        remove.setAutoDefault(False)
        remove.clicked.connect(lambda: dialog.remove(path))
        title.addWidget(remove)
        layout.addLayout(title)
        self.status = label('')
        layout.addWidget(self.status)
        try:
            if path.suffix.lower() != '.docx' or path.name.startswith('~$'):
                raise ValueError('请选择 .docx 格式的测评方案或报告')
            from word_fill import inspect_doc

            self.doc = inspect_doc(path)
        except Exception as exc:
            self.warn(str(exc))
            return
        self.details = label('')
        layout.addWidget(self.details)
        self.platform = QWidget()
        line = QHBoxLayout(self.platform)
        line.setContentsMargins(0, 3, 0, 0)
        line.addWidget(QLabel('部署平台'))
        self.cloud = QLineEdit(self.doc.cloud)
        self.cloud.setAccessibleName('部署平台')
        self.cloud.setPlaceholderText('未能确定云平台，请核实后填写')
        self.cloud.textChanged.connect(dialog.refresh)
        line.addWidget(self.cloud)
        layout.addWidget(self.platform)
        self.warning = label('已有说明与网络结构中的云名称不一致，请核对。', 'warning')
        layout.addWidget(self.warning)

    def warn(self, message):
        self.status.setText(message)
        self.status.setStyleSheet('color:#a34818;')

    def preview(self, notes, dedup, room, schedule):
        doc = self.doc
        if self.saved or not doc:
            return False
        self.warning.setVisible(notes and doc.conflict)
        summary = []
        if notes and doc.missing:
            summary.append(f'待补充说明 {len(doc.missing)} 处')
        if dedup and doc.removed:
            summary.append(f'重复人员 {doc.removed} 人次')
        if room and doc.room_edits:
            summary.append('待删除“和灾备机房”')
        if schedule and doc.schedule:
            summary.append('待删除表 8-2')
        self.details.setVisible(dedup and bool(doc.duplicates))
        self.details.setText('；'.join(doc.duplicates))
        self.platform.setVisible(notes and any(category != '密码产品' for _, category in doc.missing))
        state = '    ·    '.join(summary) or '无需修整'
        if not notes and not room and doc.kind == '测评报告':
            state = '所选项目仅适用于方案'
        if not (notes or dedup or room or schedule):
            state = '未选择修整项目'
        self.status.setText(f'{doc.kind}    ·    {state}')
        self.status.setStyleSheet('color:#0f766e;' if summary else '')
        return bool(summary)


class WordDialog(QDialog):
    def __init__(self, parent, folder):
        super().__init__(parent)
        self.folder = folder
        self.rows = {}
        self.setWindowTitle('Word 修整')
        self.setAcceptDrops(True)
        self.setMinimumSize(580, 420)
        self.resize(720, min(730, self.screen().availableGeometry().height() - 80))
        self.setStyleSheet('''
            QLabel#heading {font-size:16px;font-weight:600;}
            QLabel#filename {font-weight:600;}
            QLabel#warning {color:#a34818;}
            QFrame#document {border:1px solid #dce5eb;border-radius:6px;}
            QCheckBox {spacing:8px;}
            QScrollArea {border:0;}
        ''')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 18)
        layout.setSpacing(14)
        top = QHBoxLayout()
        self.heading = label('待处理文档', 'heading')
        top.addWidget(self.heading, 1)
        add = QPushButton('＋ 添加文档')
        add.setObjectName('import')
        add.setAutoDefault(False)
        add.clicked.connect(self.choose)
        top.addWidget(add)
        layout.addLayout(top)
        area = QScrollArea()
        area.setWidgetResizable(True)
        content = QWidget()
        self.listing = QVBoxLayout(content)
        self.listing.setContentsMargins(0, 0, 5, 0)
        self.listing.setSpacing(10)
        self.empty = label('拖入测评方案或报告，或点击「添加文档」\n支持一次选择多个 .docx 文件')
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet('border:1px dashed #a9bec9;border-radius:7px;background:#f7fafc;')
        self.listing.addWidget(self.empty, 1)
        self.listing.addStretch()
        area.setWidget(content)
        layout.addWidget(area, 1)
        layout.addWidget(label('修整项目', 'heading'))
        self.notes = QCheckBox('补充空设备表说明')
        self.dedup = QCheckBox('进度安排人员去重')
        self.room = QCheckBox('删除“和灾备机房”')
        self.schedule = QCheckBox('删除表 8-2 进度安排表')
        for option, hint in [(self.notes, '识别云平台，为方案和报告中的空设备表补充说明。'),
                             (self.dedup, '仅处理方案 8.3，同一阶段内的重复姓名保留第一次。'),
                             (self.schedule, '仅删除方案 8.3 的表格和题注，保留各阶段安排、人员及注释。'),
                             (self.room, '仅修改方案和报告中“测评对象选择方法”的主机房条目。')]:
            group = QVBoxLayout()
            group.setSpacing(3)
            option.setChecked(True)
            option.toggled.connect(self.refresh)
            group.addWidget(option)
            desc = label(hint)
            desc.setIndent(23)
            group.addWidget(desc)
            layout.addLayout(group)
        footer = QHBoxLayout()
        self.hint = label('另存到「输出」目录，原文件不变。')
        footer.addWidget(self.hint, 1)
        self.open = QPushButton('打开输出目录')
        self.open.clicked.connect(self.open_folder)
        self.open.hide()
        self.cancel = QPushButton('取消')
        self.cancel.clicked.connect(self.reject)
        self.start = QPushButton('开始修整')
        self.start.setObjectName('primary')
        self.start.clicked.connect(self.run)
        for button in (self.open, self.cancel, self.start):
            button.setAutoDefault(False)
            footer.addWidget(button)
        layout.addLayout(footer)
        self.refresh()

    def choose(self):
        files, _ = QFileDialog.getOpenFileNames(self, '选择测评方案或报告', '', 'Word 文档 (*.docx)')
        self.add_files(files)

    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.add_files(url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile())
        event.acceptProposedAction()

    def add_files(self, files):
        for filename in files:
            path = Path(filename).resolve()
            if path not in self.rows:
                row = DocumentRow(path, self)
                self.rows[path] = row
                self.listing.insertWidget(self.listing.count() - 1, row)
        self.refresh()

    def remove(self, path):
        row = self.rows.pop(path)
        row.hide()
        self.listing.removeWidget(row)
        row.deleteLater()
        self.refresh()

    def refresh(self):
        self.empty.setVisible(not self.rows)
        self.heading.setText(f'文档  ({len(self.rows)})' if self.rows else '待处理文档')
        notes, dedup = self.notes.isChecked(), self.dedup.isChecked()
        room = self.room.isChecked()
        schedule = self.schedule.isChecked()
        self.pending = [row for row in self.rows.values() if row.preview(notes, dedup, room, schedule)]
        missing = any(not row.platform.isHidden() and not row.cloud.text().strip() for row in self.pending)
        self.start.setEnabled(bool(self.pending) and not missing)
        if missing:
            self.hint.setText('请先填写缺失的部署平台。')
        elif not (notes or dedup or room or schedule):
            self.hint.setText('请选择修整项目。')
        else:
            self.hint.setText('另存到「输出」目录，原文件不变。')

    def confirm_overwrite(self, target):
        prompt = QMessageBox(QMessageBox.Icon.Question, '确认覆盖',
                             f'输出目录中已存在“{target.name}”，是否覆盖？', parent=self)
        prompt.setInformativeText('取消只跳过当前文档，不影响其他文档。')
        confirm = QPushButton('覆盖', objectName='primary')
        cancel = QPushButton('取消', objectName='import')
        prompt.addButton(confirm, QMessageBox.ButtonRole.AcceptRole)
        prompt.addButton(cancel, QMessageBox.ButtonRole.RejectRole)
        prompt.setDefaultButton(cancel)
        prompt.exec()
        return prompt.clickedButton() == confirm

    def run(self):
        failures = []
        for row in self.pending:
            try:
                target = row.doc.output_path(self.folder)
                overwrite = target.is_file()
                if overwrite and target.resolve() in self.rows:
                    failures.append((row, '目标文件也是本批输入文档，已跳过以保护原件。'))
                    continue
                if overwrite and not self.confirm_overwrite(target):
                    failures.append((row, '已取消覆盖，保留原输出文件。'))
                    continue
                row.doc.save(self.folder, row.cloud.text(), notes=self.notes.isChecked(),
                             dedup=self.dedup.isChecked(), room=self.room.isChecked(),
                             schedule=self.schedule.isChecked(), overwrite=overwrite)
            except FileExistsError:
                failures.append((row, '保存时出现同名文件，请重新点击开始修整。'))
            except PermissionError:
                failures.append((row, '无法写入，请关闭占用文件的程序并检查目录权限后重试。'))
            except Exception as exc:
                failures.append((row, str(exc)))
            else:
                row.saved = True
                row.platform.hide()
                row.details.hide()
                row.status.setText('已保存到「输出」目录')
                row.status.setToolTip(str(target))
                self.open.show()
                self.cancel.setText('关闭')
        self.refresh()
        for row, message in failures:
            row.warn(message)
        if failures:
            self.hint.setText(f'{len(failures)} 份未保存，请查看文档提示。')

    def open_folder(self):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder))):
            QMessageBox.warning(self, '无法打开输出目录', str(self.folder))
