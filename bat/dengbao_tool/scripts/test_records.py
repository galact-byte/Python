import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import app


class RecordsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = patch.dict(app.config, RECORD_DB=Path(folder.name) / 'records.db')
        config.start()
        self.addCleanup(config.stop)
        self.client = app.test_client()
        self.url = '/api/records/' + 'a' * 32

    def save(self, seq, name, action='save', writer='one', revision=0):
        return self.client.post(self.url, json=dict(action=action, writer=writer, seq=seq,
            revision=revision, data=dict(ui=dict(unit_name=name), paths={}, step=1)))

    def test_lifecycle(self):
        self.assertEqual(self.save(1, '甲').json['status'], '草稿')
        self.assertEqual(self.save(2, '甲', 'complete').json['status'], '已完成')
        draft = self.save(3, '乙').json
        self.assertEqual(draft['status'], '草稿')
        self.assertTrue(draft['can_discard'])
        self.assertTrue(self.client.get(self.url).json['can_discard'])
        self.assertEqual(self.save(4, '', 'discard').json['status'], '已完成')
        self.assertEqual(self.client.get(self.url).json['data']['ui']['unit_name'], '甲')
        self.assertEqual(self.save(5, '', 'delete').status_code, 200)
        self.assertEqual(self.client.get('/api/records').json, [])

    def test_completed_navigation_and_revert(self):
        self.save(1, '甲', 'complete')
        self.assertEqual(self.save(2, '甲').json['status'], '已完成')
        self.save(3, '乙')
        self.assertEqual(self.save(4, '甲').json['status'], '已完成')
        rows = self.client.get('/api/records').json
        self.assertEqual(len(rows), 1)
        self.assertNotIn('data', rows[0])
        self.assertNotIn('completed', rows[0])

    def test_invalid_request_keeps_record(self):
        self.save(1, '甲')
        self.assertEqual(self.client.post(self.url, json={'action': 'delete'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, headers={'Origin': 'https://example.org'}).status_code, 403)
        self.assertEqual(self.client.get(self.url).json['data']['ui']['unit_name'], '甲')

    def test_legacy_edit_is_recoverable_draft(self):
        import sqlite3
        self.assertFalse(self.save(1, '甲').json['can_discard'])
        self.save(2, '甲', 'complete')
        self.save(3, '乙')
        with sqlite3.connect(app.config['RECORD_DB']) as db:
            db.execute("UPDATE records SET status='修改中'")
        db.close()
        self.assertEqual(self.client.get('/api/records').json[0]['status'], '草稿')
        detail = self.client.get(self.url).json
        self.assertEqual(detail['status'], '草稿')
        self.assertTrue(detail['can_discard'])
        self.assertEqual(self.save(4, '', 'discard').json['status'], '已完成')
        self.assertEqual(self.client.get(self.url).json['data']['ui']['unit_name'], '甲')

    def test_late_write(self):
        self.save(2, '新')
        self.assertEqual(self.save(1, '旧').status_code, 409)
        self.assertEqual(self.save(3, '旧', writer='other').status_code, 409)
        self.assertEqual(self.client.get(self.url).json['data']['ui']['unit_name'], '新')
