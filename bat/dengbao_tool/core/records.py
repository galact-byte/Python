"""当前 Windows 用户的填写记录，与项目状态文件分开保存。"""
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, request

records = Blueprint('records', __name__, url_prefix='/api/records')


@contextmanager
def database():
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'dengbao_tool'
    path = Path(current_app.config.get('RECORD_DB', base / 'records.db'))
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('''CREATE TABLE IF NOT EXISTS records (
            id TEXT PRIMARY KEY, revision INTEGER, writer TEXT, seq INTEGER,
            updated TEXT, status TEXT, unit TEXT, name TEXT, project TEXT, system TEXT,
            data TEXT, completed TEXT)''')
        yield db


@records.before_request
def check_local():
    if request.host.split(':')[0] not in ('127.0.0.1', 'localhost'):
        abort(403)
    if request.origin and request.origin != request.host_url.rstrip('/'):
        abort(403)


@records.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


def visible_status(row):
    # 兼容旧记录的“修改中”，无需改写历史快照。
    return '已完成' if row['status'] == '已完成' else '草稿'


@records.get('')
def listing():
    with database() as db:
        rows = db.execute('''SELECT id,revision,updated,status,unit,name,project,system
                             FROM records ORDER BY updated DESC, rowid DESC''')
        return jsonify([dict(row, status=visible_status(row)) for row in rows])


@records.route('/<key>', methods=['GET', 'POST'])
def record(key):
    if not re.fullmatch('[a-f0-9]{32}', key):
        abort(400)
    with database() as db:
        if request.method == 'POST':
            db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM records WHERE id=?', (key,)).fetchone()
        if request.method == 'GET':
            if not row:
                abort(404)
            status = visible_status(row)
            return jsonify(data=json.loads(row['data']), revision=row['revision'], status=status,
                           can_discard=status == '草稿' and bool(row['completed']))
        body = request.get_json()
        if not isinstance(body, dict):
            abort(400)
        action, writer, seq = (body.get(k) for k in ('action', 'writer', 'seq'))
        if action not in ('save', 'complete', 'discard', 'delete') or not isinstance(writer, str) or not writer or not isinstance(seq, int):
            abort(400)
        revision = row['revision'] if row else 0
        # 同一页面的关页补存可能先于普通请求抵达；其他页面须持有最新版本。
        if row and writer == row['writer']:
            if seq <= row['seq']:
                abort(409)
        elif revision != body.get('revision'):
            abort(409)
        if action == 'delete':
            db.execute('DELETE FROM records WHERE id=?', (key,))
            return jsonify(success=True)
        completed = row['completed'] if row else None
        data = body.get('data')
        if action == 'discard':
            if not completed:
                abort(409)
            data = json.loads(completed)
        if not isinstance(data, dict) or not all(isinstance(data.get(k), dict) for k in ('ui', 'paths')):
            abort(400)
        raw = json.dumps(data, ensure_ascii=False)
        if action == 'complete':
            completed = raw
        status = '草稿'
        if completed:
            old = json.loads(completed)
            if all(old.get(k) == data.get(k) for k in ('ui', 'paths')):
                status = '已完成'
        ui, paths = data['ui'], data['paths']
        form = data.get('form') or {}
        if not isinstance(form, dict) or not all(isinstance(form.get(k, {}), dict) for k in ('target', 'unit')):
            abort(400)
        labels = (ui.get('unit_name', form.get('unit', {}).get('unit_name', '')),
                  ui.get('target_name') or form.get('target', {}).get('name') or paths.get('project_name', ''),
                  data.get('project', ''), data.get('system', ''))
        if not all(isinstance(x, str) for x in labels):
            abort(400)
        db.execute('''INSERT OR REPLACE INTO records VALUES
            (?,?,?,?,strftime('%Y-%m-%d %H:%M:%f','now','localtime'),?,?,?,?,?,?,?)''',
            (key, revision + 1, writer, seq, status, *labels, raw, completed))
        return jsonify(revision=revision + 1, status=status,
                       can_discard=status == '草稿' and bool(completed))
