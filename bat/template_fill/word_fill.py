"""按设备小节、题注和空表三者的对应关系补写说明。"""
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from lxml import etree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
PART = 'word/document.xml'
PRODUCT = '密码产品'
CATEGORIES = ('网络设备', '安全设备', '终端设备', '其他系统或设备', PRODUCT)


def text(node):
    return ''.join(t.text or '' for t in node.iter(W + 't')).strip()


def compact(node):
    return ''.join(text(node).split())


def deployment(body):
    names = set()
    for i, p in enumerate(body):
        if p.tag != W + 'p' or compact(p) != '网络结构':
            continue
        for para in body[i + 1:i + 9]:
            if para.tag != W + 'p' or compact(para) in ('系统构成', '测评指标'):
                break
            for name in re.findall(r'部署[于在]([^，。；、,;\n]{2,60})', text(para)):
                name = name.strip().rstrip('上')
                if '云' in name and not re.search(r'以及|和|与|并|通过|部署|^(该|本)?云平台$', name):
                    names.add(name)
    return next(iter(names)) if len(names) == 1 else ''


def empty_table(table):
    rows = table.findall(W + 'tr')[1:]
    return bool(rows) and all(not compact(row).strip('/／') for row in rows) and not any(
        next(table.iter(W + tag), None) is not None for tag in ('drawing', 'object', 'pict', 'del')
    )


def paragraph(category, cloud, report):
    p = ET.Element(W + 'p')
    if report:
        props = ET.SubElement(p, W + 'pPr')
        ET.SubElement(props, W + 'ind', {W + 'firstLine': '480', W + 'firstLineChars': '200'})
    run = ET.SubElement(p, W + 'r')
    props = ET.SubElement(run, W + 'rPr')
    ET.SubElement(props, W + 'rFonts', {W + key: '华文仿宋' for key in ('ascii', 'hAnsi', 'eastAsia', 'cs')})
    for key, value in [('color', '000000'), ('sz', '24'), ('szCs', '24')]:
        ET.SubElement(props, W + key, {W + 'val': value})
    prefix = '' if category == PRODUCT else f'部署在{cloud}上，'
    ET.SubElement(run, W + 't').text = f'该系统{prefix}不涉及{category}。'
    return p


def schedule_changes(body):
    """只记录重复项和文本修改，预览时不改变原始名单。"""
    active = False
    stage = '进度安排'
    duplicates, edits = [], []
    for p in body:
        if p.tag != W + 'p':
            active = False
            continue
        if compact(p) in ('进度安排', '8.3进度安排'):
            active = True
            continue
        if not active:
            continue
        if compact(p).startswith(('表8', '附录', '8.4')):
            break
        nodes = list(p.iter(W + 't'))
        line = ''.join(node.text or '' for node in nodes)
        prefix = re.match(r'\s*人员\s*[:：]\s*', line)
        if not prefix:
            match = re.search(r'(测评准备|方案编制|现场实施|报告编制)[。.]?\s*$', line)
            if match:
                stage = match[1]
            continue
        seen = set()
        cuts = []
        for item in re.finditer(r'(?:\A|[、，,])\s*([^、，,。；;]+)', line[prefix.end():]):
            name = re.sub(r'[（(][^（）()]*[）)]\s*$', '', item[1]).strip()
            if name and name in seen:
                duplicates.append(f'{stage}：{item[1].strip()}')
                cuts.append((prefix.end() + item.start(), prefix.end() + item.end()))
            seen.add(name)
        if not cuts:
            continue
        edits.extend(text_cuts(nodes, cuts))
    return duplicates, edits


def text_cuts(nodes, cuts):
    """将段落字符区间映射回原有文本节点，保留编号和格式。"""
    offset = 0
    for node in nodes:
        value = node.text or ''
        end = offset + len(value)
        for left, right in reversed(cuts):
            if left < end and right > offset:
                value = value[:max(0, left - offset)] + value[right - offset:]
        if value != node.text:
            yield node, node.text, value
        offset = end


def room_changes(body):
    # 方案使用自动编号，报告可能将（1）直接写在正文中。
    for i, heading in enumerate(body):
        if heading.tag != W + 'p' or not re.fullmatch(r'(?:\d+(?:\.\d+)*、?)?测评对象选择方法', compact(heading)):
            continue
        for p in body[i + 1:i + 6]:
            if p.tag != W + 'p':
                break
            nodes = list(p.iter(W + 't'))
            line = ''.join(node.text or '' for node in nodes)
            match = re.fullmatch(r'\s*(?:[（(]1[）)]\s*)?主机房（包括其环境、设备和设施等）(和灾备机房)[；;]\s*', line)
            if match:
                return list(text_cuts(nodes, [match.span(1)]))
            if '主机房' in line or re.match(r'\s*[（(]\d+[）)]', line):
                break
    return []


def schedule_table(body):
    active = False
    for p in body:
        if p.tag != W + 'p':
            active = False
            continue
        title = compact(p)
        if title in ('进度安排', '8.3进度安排'):
            active = True
        elif title.startswith(('附录', '8.4')):
            active = False
        elif active and re.fullmatch(r'表8[-－—.]2进度安排表', title):
            table = p.getnext()
            if table is None or table.tag != W + 'tbl' or p.find('.//' + W + 'sectPr') is not None:
                continue
            header = table.find(W + 'tr')
            if header is not None and compact(header).startswith('实施项目实施细目测评周期'):
                return p, table
    return ()


class EquipmentDoc:
    def __init__(self, path, root):
        self.path = path
        self.root = root
        body = root.find(W + 'body')
        cover = ''.join(map(compact, body[:14]))
        if '调查表' in cover or '调研表' in cover:
            raise ValueError('已跳过调研表')
        if '测评方案' in cover:
            self.kind = '测评方案'
        elif '等级测评报告' in cover or '等级保护测评报告' in cover:
            self.kind = '测评报告'
        else:
            raise ValueError('未识别为测评方案或等级测评报告')
        self.duplicates, self.edits = schedule_changes(body) if self.kind == '测评方案' else ([], [])
        self.removed = len(self.duplicates)
        self.room_edits = room_changes(body)
        self.schedule = schedule_table(body) if self.kind == '测评方案' else ()
        self.cloud = deployment(body)
        self.missing = []
        self.conflict = False
        for i, heading in enumerate(body):
            if heading.tag != W + 'p' or compact(heading) not in CATEGORIES:
                continue
            category = compact(heading)
            section = [node for node in body[i + 1:i + 6] if node.tag == W + 'tbl' or compact(node)]
            if not section:
                continue
            if '不涉及' in text(section[0]):
                if self.cloud and '部署' in text(section[0]) and self.cloud not in text(section[0]):
                    self.conflict = True
                continue
            if len(section) < 2:
                continue
            caption, table = section[:2]
            if (caption.tag == W + 'p' and table.tag == W + 'tbl'
                    and re.fullmatch(r'(?:附录A)?表[\d.\-－—]+' + category, compact(caption))
                    and empty_table(table)):
                self.missing.append((caption, category))

    def output_path(self, folder):
        return folder / (self.path.stem + '-已修整.docx')

    def save(self, folder, cloud, *, notes=True, dedup=True, room=True, schedule=True, overwrite=False):
        missing = self.missing if notes else []
        edits = (self.edits if dedup else []) + (self.room_edits if room else [])
        removed = self.schedule if schedule else ()
        if not missing and not edits and not removed:
            raise ValueError('没有需要处理的内容')
        cloud = cloud.strip()
        if not cloud and any(name != PRODUCT for _, name in missing):
            raise ValueError('请先确认云平台名称')
        folder.mkdir(parents=True, exist_ok=True)
        output = self.output_path(folder)
        with ZipFile(self.path) as src:
            if src.read(PART) != self.original:
                raise ValueError('原文档已变化，请重新选择')
            inserted = []
            body = self.root.find(W + 'body')
            if removed:
                index = body.index(removed[0])
                del body[index:index + len(removed)]
            try:
                for node, _, value in edits:
                    node.text = value
                for caption, category in missing:
                    note = paragraph(category, cloud, self.kind == '测评报告')
                    caption.addprevious(note)
                    inserted.append(note)
                data = ET.tostring(self.root, encoding='UTF-8', xml_declaration=True, standalone=True)
            finally:
                for node, original, _ in edits:
                    node.text = original
                for note in inserted:
                    note.getparent().remove(note)
                if removed:
                    body[index:index] = removed
            stream = (NamedTemporaryFile(dir=folder, suffix='.tmp', delete=False)
                      if overwrite else output.open('xb'))
            written = Path(stream.name)
            try:
                with stream, ZipFile(stream, 'w') as dst:
                    for entry in src.infolist():
                        dst.writestr(entry, data if entry.filename == PART else src.read(entry))
                if overwrite:
                    written.replace(output)
            except Exception:
                written.unlink(missing_ok=True)
                raise
        return output


def inspect_doc(path):
    with ZipFile(path) as src:
        data = src.read(PART)
    doc = EquipmentDoc(path, ET.fromstring(data, ET.XMLParser(resolve_entities=False)))
    doc.original = data
    return doc
