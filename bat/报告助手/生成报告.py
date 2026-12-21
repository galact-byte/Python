"""本地汇总已有 Word 报告。依赖 openpyxl、lxml。"""

import argparse
import re
import sys
from copy import deepcopy
from datetime import date, datetime
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile

from lxml import etree as ET
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DOC, REL, STY = "word/document.xml", "word/_rels/document.xml.rels", "word/styles.xml"
KINDS = ["网络设备", "安全设备", "服务器", "业务应用系统"]
LEVELS = ["高危", "中危", "低危"]
TITLE = "15网络安全设备服务器业务应用系统工具测试报告"
SETTINGS = {
    "主机扫描起始时间": "",
    "主机扫描结束时间": "",
    "主机报表生成时间": "",
    "主机系统版本": "V6.0R04F04SP10",
    "主机插件版本": "V6.0R02F01.4408",
    "主机扫描策略": "全部漏洞扫描",
    "Web扫描起始时间": "",
    "Web扫描结束时间": "",
    "Web报表生成时间": "",
    "Web系统版本": "V6.0R04F04SP08",
    "Web插件版本": "V6.0R02F00.3801",
    "Web扫描策略": "可验证漏洞扫描",
}


def default_template():
    neutral = ROOT / "模板" / "汇总模板.docx"
    return neutral if neutral.is_file() else next(ROOT.glob("15服务器业务应用系统工具测试报告*.docx"))


def project_settings(path=None, book=None):
    settings = dict(SETTINGS)
    owned = book is None and path is not None and path.is_file()
    if owned:
        book = load_workbook(path, read_only=True)
    try:
        if book is not None:
            for key, value, *_ in book["项目"].iter_rows(min_row=6, values_only=True):
                if key in settings:
                    settings[key] = value.strftime("%Y-%m-%d %H:%M:%S") if isinstance(value, datetime) else str(value or "").strip()
        for key, value in settings.items():
            if value.startswith("="):
                raise ValueError(f"{key}请使用纯文本")
            if "时间" in key and value:
                try:
                    settings[key] = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
                except ValueError as exc:
                    raise ValueError(f"{key}格式应为 YYYY-MM-DD HH:MM:SS") from exc
        for kind in ("主机", "Web"):
            start, end = [settings[kind + "扫描" + key + "时间"] for key in ("起始", "结束")]
            if bool(start) != bool(end) or start and end < start:
                raise ValueError(f"{kind}扫描起止时间应成对填写，结束时间不能早于开始时间")
        return settings
    finally:
        if owned:
            book.close()


def load(path):
    with ZipFile(path) as z:
        if sum(x.file_size for x in z.infolist()) > 128 * 1024 * 1024:
            raise ValueError(f"文件展开超过 128 MB：{path.name}")
        return {name: z.read(name) for name in z.namelist()}


def body(pkg):
    return ET.fromstring(pkg[DOC]).find(W + "body")


def text(node):
    return "".join(x.text or "" for x in node.iter(W + "t")).strip()


def cells(row):
    return [text(c) for c in row.findall(W + "tc")]


def rows(table):
    return table.findall(W + "tr")


def put(node, value):
    runs = list(node.iter(W + "t"))
    if not runs:
        if not value:
            return
        runs = [ET.SubElement(ET.SubElement(node.find(W + "p"), W + "r"), W + "t")]
    runs[0].text = value
    for item in runs[1:]:
        item.text = ""


def make_book(sample=False, template=None):
    book = Workbook()
    info = book.active
    info.title = "项目"
    info.append(["项目字段", "填写内容", "说明"])
    info.append(["单位名称", "示例单位", "用于输出文件名"])
    info.append(["系统名称", "示例系统", "用于输出文件名"])
    info.append(["报告日期", date.today(), "编制日期，不改动原始扫描时间"])
    info.append(
        [
            "汇总模板",
            str(template or default_template().relative_to(ROOT)),
            "相对脚本目录，保留原件",
        ]
    )
    for key, value in SETTINGS.items():
        info.append([key, value, "仅用于未关联明细的模板填报；时间可留空，格式 YYYY-MM-DD HH:MM:SS"])
    sheet = book.create_sheet("资产")
    sheet.append(
        [
            "资产类型",
            "资产名称",
            "IP地址",
            "域名或完整网址",
            "原始报告文件名（相对配置表目录，空白不计入统计）",
        ]
    )
    if sample:
        for kind, name, ip, url in [
            (KINDS[0], "示例交换机", "192.0.2.10", ""),
            (KINDS[1], "示例防火墙", "192.0.2.11", ""),
            (KINDS[2], "示例服务器", "192.0.2.12", ""),
            (KINDS[3], "示例业务系统", "192.0.2.20", "https://example.org"),
        ]:
            sheet.append([kind, name, ip, url, ""])

    dv = DataValidation(
        type="list", formula1='"' + ",".join(KINDS) + '"', showErrorMessage=True
    )
    sheet.add_data_validation(dv)
    dv.add("A2:A10000")
    for tab, widths in [(info, [20, 75, 42]), (sheet, [20, 32, 24, 50, 75])]:
        tab.freeze_panes = "A2"
        for c, width in zip(tab[1], widths):
            tab.column_dimensions[c.column_letter].width = width
            c.fill = PatternFill("solid", fgColor="234765")
            c.font = Font(bold=True, color="FFFFFF")
    return book


def init(path, sample):
    book = make_book(sample)
    with path.open("xb") as f:
        book.save(f)


MANUAL_ZERO = "手工填报：0/0/0"


def asset_rows(book, path):
    # 兼容旧版随工具生成的配置，不写回用户工作簿。
    legacy = (
        path.resolve() == ROOT / "项目配置.xlsx"
        and book["项目"]["B2"].value == "示例单位"
        and book["项目"]["B3"].value == "示例系统"
    )
    for values in book["资产"].iter_rows(min_row=2, max_col=5, values_only=True):
        row = [str(v or "").strip() for v in values]
        if legacy and row[1] in ("应用服务器1", "Web站点") and row[4].lower().endswith(".doc"):
            continue
        yield row


def read_config(path, book=None):
    if book is None:
        book = load_workbook(path, read_only=True)
    try:
        project_settings(book=book)
        company, system, when, template = [
            book["项目"][f"B{i}"].value for i in range(2, 6)
        ]
        if not all(
            isinstance(x, str)
            and x.strip()
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]', x)
            for x in (company, system)
        ):
            raise ValueError("请填写有效单位名称和系统名称")
        if isinstance(when, datetime):
            when = when.date()
        when = date.fromisoformat(str(when))
        assets = {}
        order = {}
        for i, (kind, name, ip, url, source) in enumerate(asset_rows(book, path), 2):
            if not any((kind, name, ip, url, source)):
                continue
            if (
                kind not in KINDS
                or not name
                or any(s.startswith("=") for s in (name, source))
            ):
                raise ValueError(f"资产第 {i} 行：类型或名称不正确，请使用纯文本")
            if ip or kind != KINDS[3]:
                ip = str(ip_address(ip))
            if kind == KINDS[3]:
                if "://" not in url:
                    url = "https://" + url
                u = urlsplit(url)
                if (
                    not u.hostname
                    or u.scheme not in ("http", "https")
                    or u.username is not None
                    or re.search(r"\s", url)
                    or u.port == 0
                ):
                    raise ValueError(f"资产第 {i} 行：网址无效")
            elif url:
                raise ValueError(f"资产第 {i} 行：仅业务应用系统填写网址")
            address = url or ip
            if address in assets:
                raise ValueError(f"资产第 {i} 行地址重复：{address}")
            order[address] = ["服务器", "业务应用系统", "网络设备", "安全设备"].index(kind)
            manual = source == MANUAL_ZERO
            assets[address] = (
                name,
                ip,
                path.parent / source if source and not manual else None,
                manual,
            )
        if any(not item[2] for item in assets.values()):
            assets = dict(sorted(assets.items(), key=lambda pair: order[pair[0]]))
        if not assets:
            raise ValueError("资产清单为空")
        return ROOT / template, company, system, when, assets
    finally:
        book.close()


def word_assets(path):
    tables = body(load(path)).findall(W + "tbl")
    if not tables:
        raise ValueError("未找到资产表")
    sites = {}
    hosts = []
    for table in tables:
        fields = [text(c) for c in table.iter(W + "tc")]

        def after(label):
            return fields[fields.index(label) + 1] if label in fields[:-1] else ""

        if after("站点名称") and "站点IP地址" in fields:
            value = after("站点IP地址")
            sites[after("站点名称")] = "" if value in ("/", "—") else value
        if after("IP地址") and "主机风险" in text(table)[:10]:
            hosts.append(after("IP地址"))
    if cells(rows(tables[0])[0])[:2] == ["地址", "名称"]:
        entries = [cells(r)[:2] for r in rows(tables[0])[1:]]
    else:
        entries = [(ip, "服务器") for ip in hosts] + [
            (url, urlsplit(url).hostname) for url in sites
        ]
    if not entries:
        raise ValueError("未找到可识别的地址字段")
    result = []
    for address, name in entries:
        url = address if address.startswith(("http://", "https://")) else ""
        ip = sites.get(address, urlsplit(url).hostname if url else address)
        if ip:
            try:
                ip = str(ip_address(ip))
            except ValueError:
                if not url or sites.get(address):
                    raise ValueError(f"原始报告中的 IP 无效：{ip}")
                ip = ""
        kind = (
            KINDS[3]
            if url
            else KINDS[0]
            if re.search("交换机|路由器", name)
            else KINDS[1]
            if re.search("防火墙|审计|堡垒机|杀毒|安全|IPS", name, re.I)
            else KINDS[2]
        )
        result.append([kind, name, ip, url])
    return result


def extract(pkg, address, ip, base):
    b = body(pkg)
    tables = b.findall(W + "tbl")
    if len(tables) >= 2 and cells(rows(tables[0])[0])[:5] == ["地址", "名称", *LEVELS]:
        # 只取选中地址的原始行及对应章节，避免夹带其他资产。
        matched = [r for r in rows(tables[0])[1:] if cells(r)[0] == address]
        if len(matched) != 1 or not all(n.isdigit() for n in cells(matched[0])[2:5]):
            raise ValueError("未找到唯一且有统计值的资产行")
        if cells(rows(tables[1])[0]) != ["序号", "危险程度", "漏洞名称", "影响IP"]:
            raise ValueError("不支持的漏洞汇总表结构")
        findings = []
        for r in rows(tables[1])[1:]:
            _, level, title, targets = cells(r)
            if address in [s.strip() for s in targets.split("、")]:
                if level not in LEVELS or not title:
                    raise ValueError("漏洞等级或名称缺失")
                findings.append((level, title))
        addresses = {cells(r)[0] for r in rows(tables[0])[1:]}
        headings = [i for i, x in enumerate(b) if x.tag == W + "p" and text(x) in addresses]
        starts = [i - 2 if i >= 2 and not text(b[i-1]) and not text(b[i-2]) else i for i in headings]
        sections = [b[i:j] for i, j in zip(starts, starts[1:] + [len(b)-1]) if address in [text(x) for x in b[i:i+3]]]
        if len(sections) != 1:
            raise ValueError("无法定位对应明细章节")
        detail = sections[0]
        check_identity(detail, address, ip)
        return deepcopy(matched[0]), findings, detail
    # 独立报表仅接受能从正文确认的空结果。不能用风险分推算漏洞数。
    site = address != ip
    label = "1  站点概况" if site else "1  主机概况"
    (idx,) = [i for i, x in enumerate(b) if text(x) == label]
    check_identity(b[idx:], address, ip)
    overview = text(b[idx + 1])
    if site:
        if (
            not re.search(r"高风险:\s*0 个中风险:\s*0 个低风险:\s*0 个", overview)
            or "扫描完成" not in overview
        ):
            raise ValueError("站点非空或扫描未完成，请使用带统计表的汇总报告")
    else:
        (left,) = [i for i, x in enumerate(b) if text(x) == "2.1.1  漏洞概况"]
        (right,) = [i for i, x in enumerate(b) if text(x) == "3  配置合规信息"]
        if (
            not idx < left < right
            or "漏洞风险评估分0漏洞扫描检查模板" not in overview
            or [text(x) for x in b[left + 1 : right] if text(x) or x.tag == W + "tbl"]
            != ["2.1.2  漏洞详情"]
        ):
            raise ValueError("无法确认主机空结果，请使用带统计表的汇总报告")
    detail = deepcopy(list(b[:9]) + list(b[idx:-1]))
    heading = ET.Element(W + "p")
    props = ET.SubElement(heading, W + "pPr")
    ET.SubElement(props, W + "pageBreakBefore")
    ET.SubElement(props, W + "outlineLvl").set(W + "val", "0")
    ET.SubElement(ET.SubElement(heading, W + "r"), W + "t").text = address
    for node in detail:
        if node.tag == W + "p":
            props = node.find(W + "pPr")
            if props is None:
                props = ET.Element(W + "pPr")
                node.insert(0, props)
            for e in props.findall(W + "outlineLvl"):
                props.remove(e)
            ET.SubElement(props, W + "outlineLvl").set(W + "val", "9")
    return None, [], [heading] + detail


def check_identity(detail, address, ip):
    fields = [text(c) for el in detail for c in el.iter(W + "tc")]
    for label, expected in (
        [("IP地址", ip)]
        if address == ip
        else [("站点名称", address), ("站点IP地址", ip)]
    ):
        actual = fields[fields.index(label)+1:fields.index(label)+2] if label in fields else []
        if label == "站点IP地址" and not expected and actual in ([""], ["/"], ["—"]):
            continue
        if actual != [expected]:
            raise ValueError(f"原始明细的{label}不匹配")


def attach(pkg, parts, key, styles, rels, out):
    nodes = deepcopy(parts)
    incoming = ET.fromstring(pkg[STY]).findall(W + "style")
    existing = {s.get(W + "styleId") for s in styles.findall(W + "style")}
    ids = {s.get(W + "styleId"): key + s.get(W + "styleId") for s in incoming}
    for s in incoming:
        s.set(W + "styleId", ids[s.get(W + "styleId")])
        s.attrib.pop(W + "default", None)
        name = s.find(W + "name")
        name.set(W + "val", key + " " + name.get(W + "val"))
        if s.get(W + "styleId") not in existing:
            styles.append(s)
    for block in incoming + nodes:
        for tag in ("pStyle", "rStyle", "tblStyle", "basedOn", "next", "link"):
            for el in block.iter(W + tag):
                val = el.get(W + "val")
                if val in ids:
                    el.set(W + "val", ids[val])
    images = {r.get("Id"): r for r in ET.fromstring(pkg[REL])}
    for block in nodes:
        for el in block.iter():
            for attr in (R + "embed", R + "id"):
                rid = el.get(attr)
                if not rid:
                    continue
                rel = images[rid]
                old = rel.get("Target")
                if not re.fullmatch(r"media/[\w.-]+\.(png|gif)", old):
                    raise ValueError("明细中含有不支持的外部链接或嵌入对象")
                target = "media/" + key + rid + Path(old).suffix
                el.set(attr, key + rid)
                if "word/" + target not in out:
                    out["word/" + target] = pkg["word/" + old]
                    new = deepcopy(rel)
                    new.set("Id", key + rid)
                    new.set("Target", target)
                    rels.append(new)
    return nodes


def template_detail(address, ip, manual, settings):
    site = address != ip
    kind = "Web" if site else "主机"
    pkg = load(ROOT / "模板" / ("Web模板.docx" if site else "主机模板.docx"))
    root = ET.fromstring(pkg[DOC])
    b = root.find(W + "body")
    for el in b.iter(W + "t"):
        if el.text:
            el.text = el.text.replace("https://example.org", address).replace("192.0.2.1", ip)
    for node in b:
        if text(node).startswith("报表生成时间"):
            list(node.iter(W + "t"))[-1].text = settings[kind + "报表生成时间"] or "/"
        if node.tag != W + "tbl":
            continue
        mapping = dict((cells(r)[0], r) for r in rows(node) if len(cells(r)) == 2)
        if ("站点名称" if site else "IP地址") not in mapping:
            continue
        values = ({
            "站点IP地址": ip or "/",
            "风险等级": "非常安全" if manual else "/",
            "风险值": "0" if manual else "/",
            "漏洞模板": settings["Web扫描策略"],
            "当前状态": "/",
            "漏洞信息": "高风险：0个 中风险：0个 低风险：0个" if manual else "/",
            "扫描链接数": "/",
            "版本信息": f"系统版本：{settings['Web系统版本']}；Web插件版本：{settings['Web插件版本']}",
            "时间统计": f"开始时间：{settings['Web扫描起始时间'] or '/'}；结束时间：{settings['Web扫描结束时间'] or '/'}",
        } if site else {
            "主机风险": "非常安全" if manual else "/",
            "系统版本": settings["主机系统版本"],
            "扫描起始时间": settings["主机扫描起始时间"] or "/",
            "扫描结束时间": settings["主机扫描结束时间"] or "/",
            "资产所属组织": "未分组",
            "主机风险评估分": "0" if manual else "/",
            "插件版本": settings["主机插件版本"],
            "漏洞风险评估分": "0" if manual else "/",
            "漏洞扫描检查模板": settings["主机扫描策略"],
        })
        for key, value in values.items():
            cell = mapping[key].findall(W + "tc")[1]
            put(cell, value or "/")
            if key in ("主机风险", "风险等级") and not manual:
                for image in list(cell.iter(W + "drawing")):
                    image.getparent().remove(image)
    pkg[DOC] = ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)
    return pkg, list(b[:-1])


def generate(path, output, config=None, settings=None):
    settings = settings if settings is not None else project_settings(path)
    template, company, system, when, assets = config or read_config(path)
    out = load(template)
    root, styles, rels = [ET.fromstring(out[n]) for n in (DOC, STY, REL)]
    b = root.find(W + "body")
    base = list(b)
    first, second = base[0], base[2]
    if cells(rows(first)[0]) != ["地址", "名称", *LEVELS, "高危端口", "高危详情"]:
        raise ValueError("汇总模板不匹配")
    sample = rows(first)[1]
    prototypes = {cells(r)[1]: r for r in rows(second)[1:]}
    for table in (first, second):
        for row in rows(table)[1:]:
            table.remove(row)
    b[:] = base[:3]
    findings = {}
    pending = 0
    source_ids = {}
    manual_addresses = []
    for address, (name, ip, source, manual) in assets.items():
        row = None
        if source:
            if source.suffix.lower() not in (".doc", ".docx"):
                raise ValueError("仅支持 Word 报告")
            try:
                pkg = load(source)
                row, items, detail = extract(pkg, address, ip, base)
                key = source_ids.setdefault(source, f"S{len(source_ids)}_")
                b.extend(attach(pkg, detail, key, styles, rels, out))
                for item in items:
                    findings.setdefault(item, {})[address] = None
            except (ValueError, KeyError, IndexError, BadZipFile) as exc:
                raise ValueError(f"{source.name} / {address}：{exc}") from exc
        else:
            if manual:
                manual_addresses.append(address)
            else:
                pending += 1
            pkg, detail = template_detail(address, ip, manual, settings)
            key = "TWeb_" if address != ip else "THost_"
            b.extend(attach(pkg, detail, key, styles, rels, out))

        if row is None:
            row = deepcopy(sample)
            for c in row.findall(W + "tc")[2:5]:
                put(c, "0" if source or manual else "—")
        for c, v in zip(row.findall(W + "tc"), [address, name]):
            put(c, v)
        first.append(row)
    for i, (level, title) in enumerate(
        sorted(findings, key=lambda k: LEVELS.index(k[0])), 1
    ):
        row = deepcopy(prototypes[level])
        for c, v in zip(
            row.findall(W + "tc"),
            [str(i), level, title, "、".join(findings[level, title])],
        ):
            put(c, v)
        second.append(row)
    b.append(base[-1])
    for i, el in enumerate(root.iter("{*}docPr"), 1):
        el.set("id", str(i))
    core = ET.fromstring(out["docProps/core.xml"])
    for el in list(core):
        core.remove(el)
    ET.SubElement(
        core, "{http://purl.org/dc/elements/1.1/}title"
    ).text = f"{company}（{system}）"
    ET.SubElement(
        core, "{http://purl.org/dc/elements/1.1/}description"
    ).text = f"报告日期：{when}"
    if manual_addresses:
        core.find("{http://purl.org/dc/elements/1.1/}description").text += (
            "\n手工填报（高、中、低危均为 0，非原始明细提取）："
            + "、".join(manual_addresses)
        )
    for n, x in [(DOC, root), (STY, styles), (REL, rels), ("docProps/core.xml", core)]:
        out[n] = ET.tostring(x, encoding="UTF-8", xml_declaration=True, standalone=True)
    # 完整导入原汇总且未改资产时保留原包，避免重排影响节属性和分页。
    sources = {item[2] for item in assets.values()}
    if len(sources) == 1 and None not in sources:
        original = load(next(iter(sources)))
        original_body = body(original)
        table = original_body[0]
        if table.tag == W + "tbl" and cells(rows(table)[0])[:2] == ["地址", "名称"]:
            original_assets = [(cells(r)[0], cells(r)[1]) for r in rows(table)[1:]]
            if [(a, info[0]) for a, info in assets.items()] == original_assets:
                description_tag = "{http://purl.org/dc/elements/1.1/}description"
                old_description = ET.fromstring(original["docProps/core.xml"]).findtext(description_tag, "")
                notes = "\n".join(line for line in old_description.splitlines() if not line.startswith("报告日期："))
                if notes.strip():
                    core.find(description_tag).text += "\n" + notes
                original["docProps/core.xml"] = ET.tostring(core, encoding="UTF-8", xml_declaration=True, standalone=True)
                out = original
    target = output or path.parent / f"{TITLE}-{company}（{system}）{when}.docx"
    if target.suffix.lower() != ".docx":
        raise ValueError("输出须为 .docx")
    with ZipFile(target, "x", ZIP_DEFLATED) as z:
        for n, data in out.items():
            z.writestr(n, data)
    print(
        f"{target.resolve()}\n资产 {len(assets)}，未关联 {pending}，合并后漏洞 {len(findings)}"
    )


def main():
    p = argparse.ArgumentParser(
        description="本地按 Excel 清单汇总 Word 明细，已有文件不覆盖"
    )
    p.add_argument("config", nargs="?", type=Path, default=ROOT / "项目配置.xlsx")
    p.add_argument("--init", action="store_true", help="创建空白项目配置表")
    p.add_argument("--sample", action="store_true", help="创建当前样例配置表")
    p.add_argument("-o", "--output", type=Path, help="输出 Word 路径")
    args = p.parse_args()
    try:
        if args.init or args.sample:
            init(args.config, args.sample)
        else:
            generate(args.config, args.output)
    except FileExistsError as exc:
        p.error(f"文件已存在，请另取文件名：{exc.filename}")
    except (
        ValueError,
        KeyError,
        OSError,
        BadZipFile,
        ET.XMLSyntaxError,
        IndexError,
        StopIteration,
    ) as exc:
        p.error(f"请检查配置表、模板和原始报告：{exc}")


if __name__ == "__main__":
    main()
