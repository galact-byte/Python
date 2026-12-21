"""报告生成公共接口回归：模板明细、配置、导入及输入保护。"""
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import 生成报告 as report


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def config(self, entries, settings=None):
        book = report.make_book()
        book['项目']['B2'] = '测试单位'
        book['项目']['B3'] = '测试系统'
        book['项目']['B4'] = date(2025, 1, 2)
        for row in book['项目'].iter_rows(min_row=6):
            if settings and row[0].value in settings:
                row[1].value = settings[row[0].value]
        for entry in entries:
            book['资产'].append(entry)
        path = self.directory / '配置.xlsx'
        book.save(path)
        return path

    def generate(self, entries, settings=None):
        path = self.config(entries, settings)
        output = self.directory / '报告.docx'
        report.generate(path, output)
        return path, output, report.body(report.load(output))

    def test_manual_host_has_complete_template_and_merged_empty_tables(self):
        _, _, body = self.generate([
            ['网络设备', '测试交换机', '192.0.2.10', '', report.MANUAL_ZERO],
        ], {'主机扫描起始时间': '2025-01-02 09:00:00',
            '主机扫描结束时间': '2025-01-02 09:03:00'})
        self.assertIn('扫描起始时间2025-01-02 09:00:00', report.text(body))
        self.assertIn('6.3', report.text(body))
        self.assertIn('全部漏洞扫描', report.text(body))
        self.assertIn('主机风险评估分0', report.text(body))
        tables = [x for x in body if x.tag == report.W + 'tbl']
        self.assertEqual(report.cells(report.rows(tables[0])[1])[2:5], ['0']*3)
        for header in [['端口', '协议', '服务', '漏洞'], ['软件名称', '版本号']]:
            table, = [t for t in tables if report.cells(report.rows(t)[0]) == header]
            self.assertEqual(report.cells(report.rows(table)[1]), ['/'])
            cell = report.rows(table)[1].find(report.W+'tc')
            self.assertEqual(cell.find(report.W+'tcPr/'+report.W+'gridSpan').get(report.W+'val'), str(len(header)))
        self.assertNotIn('手工填报', report.text(body))

    def test_manual_web_uses_own_time_and_complete_site_chapters(self):
        _, _, body = self.generate([
            ['业务应用系统', '测试站点', '192.0.2.20', 'https://example.net', report.MANUAL_ZERO],
        ], {'主机扫描起始时间': '2025-01-02 09:00:00',
            '主机扫描结束时间': '2025-01-02 09:03:00',
            'Web扫描起始时间': '2025-01-02 14:00:00',
            'Web扫描结束时间': '2025-01-02 14:05:00'})
        text = report.text(body)
        self.assertIn('2025-01-02 14:00:00', text)
        self.assertNotIn('2025-01-02 09:00:00', text)
        self.assertIn('站点名称https://example.net', text)
        self.assertIn('外部链接列表', text)
        self.assertIn('安全建议', text)
        self.assertNotIn('192.0.2.1系统版本', text)

    def test_unlinked_host_has_details_but_is_not_reported_as_measured_zero(self):
        _, _, body = self.generate([['安全设备', '测试防火墙', '192.0.2.30', '', '']])
        self.assertIn('1主机概况', report.text(body).replace(' ', ''))
        row = report.rows(body[0])[1]
        self.assertEqual(report.cells(row)[2:5], ['—']*3)
        self.assertIn('主机风险评估分/', report.text(body))

    def test_exported_report_can_be_reimported_without_losing_reference_sections(self):
        _, output, body = self.generate([
            ['网络设备', '测试交换机', '192.0.2.10', '', report.MANUAL_ZERO],
            ['安全设备', '测试防火墙', '192.0.2.11', '', report.MANUAL_ZERO],
            ['业务应用系统', '测试站点', '192.0.2.20', 'https://example.net', report.MANUAL_ZERO],
        ])
        self.assertEqual(len(report.word_assets(output)), 3)
        path = self.directory / '再次导入.xlsx'
        book = report.make_book()
        for row in report.word_assets(output):
            book['资产'].append(row+[output.name])
        book.save(path)
        second = self.directory / '再次生成.docx'
        report.generate(path, second)
        text = report.text(report.body(report.load(second)))
        self.assertEqual(text.count('6.3'), report.text(body).count('6.3'))
        self.assertIn('安全建议', text)
        original_package, exported_package = report.load(output), report.load(second)
        self.assertEqual(set(original_package), set(exported_package))
        for part in original_package:
            if part != 'docProps/core.xml':
                self.assertEqual(original_package[part], exported_package[part], part)
        from lxml import etree as ET
        core = ET.fromstring(exported_package['docProps/core.xml'])
        self.assertEqual(core.findtext('{http://purl.org/dc/elements/1.1/}title'), '示例单位（示例系统）')
        self.assertIn('报告日期：', core.findtext('{http://purl.org/dc/elements/1.1/}description'))
        self.assertIn(str(date.today()), core.findtext('{http://purl.org/dc/elements/1.1/}description'))
        self.assertIn('手工填报', core.findtext('{http://purl.org/dc/elements/1.1/}description'))

    def test_web_without_known_ip_can_be_generated_and_reimported(self):
        _, output, _ = self.generate([
            ['业务应用系统', '未知解析地址的站点', '', 'https://example.net', report.MANUAL_ZERO],
        ])
        # 未知地址不触发网络解析；导入时也不把域名当成 IP。
        self.assertEqual(report.word_assets(output)[0][3], 'https://example.net')

    def test_sample_config_uses_only_portable_example_assets(self):
        path = self.directory / '示例配置.xlsx'
        report.init(path, sample=True)
        template, _, _, _, assets = report.read_config(path)
        self.assertTrue(template.is_file())
        self.assertEqual(len(assets), 4)
        self.assertTrue(all(info[2] is None and not info[3] for info in assets.values()))
        output = self.directory / '示例报告.docx'
        report.generate(path, output)
        text = report.text(report.body(report.load(output)))
        self.assertIn('https://example.org', text)
        self.assertNotIn('手工填报', text)

    def test_invalid_time_is_rejected_without_output(self):
        path = self.config([['网络设备', '设备', '192.0.2.10', '', report.MANUAL_ZERO]], {
            '主机扫描起始时间': '2025-01-02 10:00:00',
            '主机扫描结束时间': '2025-01-02 09:00:00'})
        with self.assertRaisesRegex(ValueError, '时间'):
            report.generate(path, self.directory/'不应生成.docx')
        self.assertFalse((self.directory/'不应生成.docx').exists())

    def test_duplicate_asset_and_existing_output_are_protected(self):
        path, output, _ = self.generate([['网络设备', '设备', '192.0.2.10', '', report.MANUAL_ZERO]])
        original = output.read_bytes()
        with self.assertRaises(FileExistsError):
            report.generate(path, output)
        self.assertEqual(output.read_bytes(), original)
        path = self.config([['网络设备', '设备', '192.0.2.10', '', '']]*2)
        with self.assertRaisesRegex(ValueError, '重复'):
            report.read_config(path)


class LauncherTests(unittest.TestCase):
    def test_missing_dependencies_exits_with_manual_command(self):
        result = subprocess.run(
            [sys.executable, '-B', '-S', '-X', 'utf8', str(report.ROOT / 'launch.py')],
            cwd=tempfile.gettempdir(), capture_output=True, text=True, encoding='utf-8',
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn('缺少依赖', result.stdout)
        self.assertIn('-m pip install PyQt6 openpyxl lxml', result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_bat_is_ascii_crlf_and_uses_own_directory(self):
        content = (report.ROOT / 'start.bat').read_bytes()
        content.decode('ascii')
        self.assertIn(b'"%~dp0launch.py"', content)
        self.assertNotIn(b'\n', content.replace(b'\r\n', b''))
        self.assertNotIn(b'/dev/null', content)


if __name__ == '__main__':
    unittest.main()
