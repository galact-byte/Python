"""本地提取等保表格，填入空白导入模板。"""
import argparse
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
import sys
import warnings

ALIASES = {'服务器名称':'设备名称', '主机名':'设备名称', 'IP':'IP地址', '服务器IP':'IP地址',
           '岗位/角色':'岗位角色', '岗位':'岗位角色', '角色':'岗位角色', '电话':'联系方式',
           '手机号码':'联系方式', '联系电话':'联系方式', '单位':'所属单位', '文件名称':'文档名称',
           '所属业务应用软件':'所属业务应用系统', '操作系统':'操作系统及版本'}


def check_python():
    if sys.version_info < (3, 8):
        raise RuntimeError('需要 Python 3.8 或以上版本')
    print('[OK] Python', sys.version.split()[0])


def check_dependencies(paths):
    packages = {'openpyxl':'openpyxl'}
    for p in paths:
        ext = p.suffix.lower()
        if ext in ('.doc', '.docx'):
            packages['docx'] = 'python-docx'
            if ext == '.doc':
                packages['win32com.client'] = 'pywin32'
        elif ext == '.xls':
            packages['xlrd'] = 'xlrd'
        elif ext in ('.png', '.jpg', '.jpeg', '.bmp'):
            packages.update(cv2='opencv-python', rapidocr_onnxruntime='rapidocr-onnxruntime')
        elif ext != '.xlsx':
            raise ValueError(f'不支持的资料格式：{ext}')
    for module, package in packages.items():
        try:
            __import__(module)
        except ImportError as exc:
            raise RuntimeError(f'{exc}，请检查依赖：python -m pip install {package}') from exc


@lru_cache(maxsize=1)
def recognizer():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1).text_recognizer


class ClipboardImage(BytesIO):
    name = '剪贴板.png'
    suffix = '.png'


def image_table(path):
    import cv2 as cv
    import numpy as np
    data = (np.frombuffer(path.getvalue(), np.uint8) if isinstance(path, ClipboardImage)
            else np.fromfile(path, np.uint8))
    gray = cv.imdecode(data, cv.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError(f'无法读取图片：{path.name}')
    mask = cv.threshold(gray, 205, 255, cv.THRESH_BINARY_INV)[1]
    grid = cv.bitwise_or(*(cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones(size, np.uint8))
                           for size in [(25, 1), (1, 45)]))
    contours, _ = cv.findContours(grid, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)
    groups = {}
    for x, y, w, h in map(cv.boundingRect, contours):
        if w >= 25 and h >= 18:
            top = next((t for t in groups if abs(t-y) <= 3), y)
            groups.setdefault(top, []).append((x, y, w, h))
    lines, rows = [], []
    for top, boxes in sorted(groups.items()):
        if len(boxes) < 2:
            continue
        row = []
        for x, y, w, h in sorted(boxes):
            # 外框可能与首行同高起始，只保留独立单元格。
            if any(x <= a and a+c <= x+w and c < w for a, _, c, _ in boxes):
                continue
            crop = gray[y+3:y+h-3, x+3:x+w-3]
            # 仅用深色笔画定位正文，避开 Word 的浅灰换行符；识别仍用原始灰度。
            ink = crop < 128
            if not ink.any():
                ink = crop < 195
            active = np.flatnonzero(ink.any(axis=1))
            start = len(lines)
            for band in np.split(active, np.where(np.diff(active)>3)[0]+1):
                if len(band) < 5:
                    continue
                cols = np.flatnonzero(ink[band].any(axis=0))
                line = crop[band[0]:band[-1]+1, cols[0]:cols[-1]+1]
                margin = max(3, round(len(band) * 0.45))
                line = np.pad(line, margin, constant_values=255)
                lines.append(cv.cvtColor(cv.resize(line, None, fx=3, fy=3, interpolation=cv.INTER_CUBIC), cv.COLOR_GRAY2BGR))
            row.append((start, len(lines)))
        if len(row) >= 2:
            rows.append(row)
    if not lines:
        raise ValueError(f'{path.name} 未找到清晰的有框表格')
    result, _ = recognizer()(lines)
    return [[''.join(t.strip() for t, score in result[a:b]) for a,b in row] for row in rows]


def legacy_word(path):
    import pythoncom
    from win32com.client import DispatchEx
    from tempfile import TemporaryDirectory
    from docx import Document

    pythoncom.CoInitialize()
    try:
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'converted.docx'
            word = DispatchEx('Word.Application')
            try:
                word.DisplayAlerts = 0
                word.AutomationSecurity = 3  # 禁用文档宏
                doc = word.Documents.Open(str(path.resolve()), ReadOnly=True, Visible=False,
                                          AddToRecentFiles=False, PasswordDocument='')
                try:
                    doc.SaveAs2(str(target), FileFormat=12, AddToRecentFiles=False)
                finally:
                    doc.Close(False)
            finally:
                word.Quit(False)
            return Document(target)
    except pythoncom.com_error as exc:
        raise ValueError(f'无法读取 {path.name}，请确认已安装桌面版 Word 且文档未加密、未损坏') from exc
    finally:
        pythoncom.CoUninitialize()


def tables(path):
    ext = path.suffix.lower()
    if ext in ('.doc', '.docx'):
        from docx import Document
        document = legacy_word(path) if ext == '.doc' else Document(path)
        for table in document.tables:
            yield [[c.text for c in row.cells] for row in table.rows]
    elif ext == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in book:
                if sheet.sheet_state == 'visible':
                    yield sheet.values
        finally:
            book.close()
    elif ext == '.xls':
        import xlrd
        with xlrd.open_workbook(str(path)) as book:
            for sheet in book.sheets():
                if not sheet.visibility:
                    yield (sheet.row_values(i) for i in range(sheet.nrows))
    else:
        print('[..] 本地识别：', path.name)
        yield image_table(path)


def clean(v):
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return '' if v is None else str(v).strip().replace('\n','').replace('\r','')


def records(paths, headers, generic=False):
    key = next((x for x in ('IP地址','姓名','文档名称') if x in headers), headers[0])
    def normalized(name):
        return re.sub(r'[\s*＊]', '', name).replace('／','/')
    lookup = {normalized(h):h for h in headers}
    found = []
    for path in paths:
        before = len(found)
        for table in tables(path):
            mapping = None
            for raw in table:
                values = list(map(clean, raw))
                names = [normalized(v) for v in values]
                names = [lookup.get(v, lookup.get(ALIASES.get(v), v)) for v in names]
                matches = len(set(headers).intersection(names))
                if (generic or key in names) and matches >= min(2, len(headers), len(names)) and matches:
                    mapping = names
                    continue
                if mapping and mapping[0] == '序号' and names and names[0] in ('统计', '合计', '总计'):
                    continue
                if mapping is None:
                    if generic or path.suffix.lower() in ('.doc','.docx','.xlsx','.xls'):
                        continue
                    base = {'文档名称':['文档名称','主要内容'], '姓名':['姓名','岗位角色','联系方式','所属单位'],
                            'IP地址':['设备名称','IP地址']}.get(key, [])
                    if len(values) == len(base)+1:
                        if not (values[0].isdigit() or not values[0]):
                            continue
                        values = values[1:]
                    if not base or len(values) != len(base):
                        continue
                    cols = base
                else:
                    cols = mapping
                row = {k:v for k,v in zip(cols, values) if k in headers and v}
                if generic:
                    if row:
                        found.append(row)
                    continue
                if key == '文档名称' and row.get(key):
                    title = row[key].replace('(', '（').replace(')', '）')
                    row[key] = title
                    previous = found[-1][key] if found else ''
                    if (previous.startswith('《') and not previous.endswith('》')
                            and title.endswith('》') and not title.startswith('《')):
                        for k,v in row.items():
                            found[-1][k] = found[-1].get(k,'') + v
                        continue
                if row.get(key) and row not in found:
                    found.append(row)
        if len(found) == before:
            print('[!] 未增加新记录：', path.name)
    if not found:
        raise ValueError('未匹配到表格，请检查模板、来源表头和图片边框')
    return found


SERVER_DEFAULTS = {
    '是否虚拟设备': '是', '数据库管理系统及版本': '/', '中间件及版本': '/',
    '重要程度': '关键', '区域类型': '云服务器区', '备注': '/', '测评对象选择': '是',
    '用途': '/', '数量': '1', '是否热备': '是', '作业指导书': '/',
}


def select_rows(text, count):
    if text.strip() in ('全部', '*'):
        return set(range(1, count + 1))
    selected = set()
    for part in re.split('[,，、]', text):
        match = re.fullmatch(r'\s*(\d+)(?:\s*-\s*(\d+))?\s*', part)
        if not match:
            raise ValueError('请输入序号，例如 1-5,8,12 或全部')
        first, last = match.groups()
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= count:
            raise ValueError(f'序号应在 1 到 {count} 之间，起始不能大于结束')
        selected.update(range(start, end + 1))
    return selected


def fill_servers(rows, headers, defaults, numbered, interactive, batches):
    fields = [h for h in headers if h not in ('设备名称', 'IP地址')]
    presets = {**SERVER_DEFAULTS, **defaults}
    if interactive:
        numbered = input('按服务器1、服务器2依次命名？[Y/n] ').strip().lower() != 'n'
        for i, row in enumerate(rows, 1):
            print(f"{i:>3}  {row.get('IP地址', ''):<16} {row.get('设备名称', '')}")
        print('空值采用以下默认值，原始资料有值时保留：')
        for i, field in enumerate(fields, 1):
            print(f"{i:>2}. {field}：{presets.get(field) or '留空'}")
        print('批量填充只修改所选服务器的空字段，可重复分组，后一次设置优先。')
    overrides = [{} for _ in rows]

    def apply(field, selection, value):
        if field not in fields or not value:
            raise ValueError('字段或填充值无效')
        if field in ('是否虚拟设备', '测评对象选择', '是否热备') and value not in ('是', '否', '-'):
            raise ValueError('请输入是、否或 -')
        if field == '重要程度' and value not in ('一般', '重要', '关键', '-'):
            raise ValueError('请输入一般、重要、关键或 -')
        if field == '数量' and value != '-' and not re.fullmatch('[1-9][0-9]*', value):
            raise ValueError('数量应为正整数')
        chosen = select_rows(selection, len(rows))
        changed = 0
        for i in chosen:
            if not rows[i-1].get(field):
                overrides[i-1][field] = '' if value == '-' else value
                changed += 1
        print(f'[OK] {field}：设置 {changed} 台，保留原值 {len(chosen)-changed} 台')

    for spec in batches:
        field, selection, value = spec.split(':', 2)
        apply(field, selection, value)
    while interactive:
        choice = input('字段编号或名称（回车导出）：').strip()
        if not choice:
            break
        if choice.isdecimal() and 1 <= int(choice) <= len(fields):
            choice = fields[int(choice)-1]
        if choice not in fields:
            print('[!] 请选择列表中的字段')
            continue
        selection = input('服务器序号（如 1-5,8,12 或全部）：').strip()
        try:
            select_rows(selection, len(rows))
            apply(choice, selection, input(f'{choice}（输入 - 留空）：').strip())
        except ValueError as exc:
            print('[!]', exc)
    for i, row in enumerate(rows):
        for field in fields:
            row.setdefault(field, overrides[i].get(field, presets.get(field)))
    return numbered


def convert(template, paths, defaults, numbered, out, interactive=False, batches=()):
    from openpyxl import load_workbook
    warnings.filterwarnings('ignore', message='Workbook contains no default style.*')
    book = load_workbook(template)
    sheet = book.worksheets[0]
    headers = [clean(c.value) for c in sheet[1]]
    if not all(headers) or len(set(headers)) != len(headers) or any(c.value is not None for r in sheet.iter_rows(min_row=2) for c in r):
        raise ValueError('请选择首行为唯一列名、下方无数据的空白模板')
    if defaults.keys() - set(headers):
        raise ValueError('模板不存在列：' + '、'.join(defaults.keys()-set(headers)))
    rows = records(paths, headers)
    if '设备名称' in headers and 'IP地址' in headers:
        numbered = fill_servers(rows, headers, defaults, numbered, interactive, batches)
    elif batches:
        raise ValueError('分组填充仅适用于服务器模板')
    export_rows(book, rows, out, numbered, defaults)


def export_rows(book, rows, out, numbered=False, defaults=None, *, overwrite=False):
    from tempfile import NamedTemporaryFile
    from openpyxl import load_workbook
    sheet = book.worksheets[0]
    headers = [clean(c.value) for c in sheet[1]]
    defaults = defaults or {}
    expected = []
    for i,row in enumerate(rows, 1):
        if numbered and '设备名称' in headers:
            row['设备名称'] = f'服务器{i}'
        values = []
        for col, name in enumerate(headers, 1):
            value = row.get(name, defaults.get(name)) or None
            if name == '数量' and value and value.isdigit():
                value = int(value)
            cell = sheet.cell(i+1, col, value)
            if isinstance(value, str):
                cell.data_type = 's'
            values.append(value)
        expected.append(tuple(values))
    data = BytesIO()
    book.save(data)
    check = load_workbook(data)
    result = check.worksheets[0]
    if (list(result.values)[1:] != expected or check.sheetnames != book.sheetnames
            or result.data_validations != sheet.data_validations):
        raise ValueError('导出回读不一致，未写入文件')
    if overwrite:
        # 同目录写完再替换，避免写入失败时截断原文件。
        f = NamedTemporaryFile(dir=out.parent, delete=False)
        temp = Path(f.name)
        try:
            with f:
                f.write(data.getbuffer())
            temp.replace(out)
        finally:
            temp.unlink(missing_ok=True)
    else:
        with out.open('xb') as f:
            f.write(data.getbuffer())
    if sys.stdout:
        print(f'[OK] {len(rows)} 条：{out}')


def start_app():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', action='store_true', help='使用原交互式命令行')
    parser.add_argument('template', nargs='?', type=Path)
    parser.add_argument('sources', nargs='*', type=Path)
    parser.add_argument('--default', action='append', default=[], metavar='列名=值')
    parser.add_argument('--numbered', action='store_true', help='按顺序命名服务器')
    parser.add_argument('--batch', action='append', default=[], metavar='字段:序号:值', help='例如 操作系统及版本:1-5,8:Kylin V10，可重复')
    parser.add_argument('-o', type=Path)
    args = parser.parse_args()
    if not args.template and not args.cli:
        check_dependencies([])
        try:
            from gui import run
        except ImportError as exc:
            raise RuntimeError(f'{exc}，请检查依赖：python -m pip install PyQt6') from exc
        return run()
    interactive = not args.template
    if interactive:
        from tkinter import Tk, filedialog
        root = Tk()
        root.withdraw()
        template_dir = Path(__file__).resolve().parent / '模板'
        name = filedialog.askopenfilename(title='选择空白导入模板', initialdir=str(template_dir), filetypes=[('Excel','*.xlsx')])
        if not name:
            return
        args.template = Path(name)
        args.sources = list(map(Path, filedialog.askopenfilenames(title='选择资料（可多选，截图按文件名排序）', filetypes=[('表格资料','*.xlsx *.xls *.doc *.docx *.png *.jpg *.jpeg *.bmp')])))
        root.destroy()
        if not args.sources:
            return
        args.sources.sort(key=lambda p:p.name)
    if not args.sources or args.template.suffix.lower() != '.xlsx':
        parser.error('需要空白 xlsx 模板和至少一份资料')
    check_dependencies(args.sources)
    defaults = dict(item.split('=',1) for item in args.default)
    output_dir = args.template.parent
    if not args.o and output_dir.resolve() == Path(__file__).resolve().parent / '模板':
        output_dir = output_dir.parent / '输出'
        output_dir.mkdir(exist_ok=True)
    out = args.o or output_dir / f'{args.template.stem}_已填充.xlsx'
    if not args.o:
        n = 1
        while out.exists():
            n += 1
            out = output_dir / f'{args.template.stem}_已填充_{n}.xlsx'
    if out.suffix.lower() != '.xlsx' or out.exists():
        raise ValueError('输出必须为尚不存在的 xlsx 文件')
    convert(args.template, args.sources, defaults, args.numbered, out, interactive, args.batch)
    if interactive:
        input('请复核识别内容，按回车退出。')


if __name__ == '__main__':
    try:
        check_python()
        start_app()
    except Exception as exc:
        print('[X]', exc)
        sys.exit(1)
