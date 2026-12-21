from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, g, jsonify, make_response, request

DEMO_USER_ID = 'USR-DEMO'
DEMO_USERNAME = 'teacher'
DEMO_PASSWORD_DEFAULT = 'teacher123'
SESSION_COOKIE = 'jyt_session'
SESSION_TTL_DAYS = 14


def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 120_000).hex()
    return f'pbkdf2_sha256${salt}${digest}'


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, expected = stored.split('$', 2)
        if scheme != 'pbkdf2_sha256':
            return False
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 120_000).hex()
    return hmac.compare_digest(actual, expected)


def init_auth(db) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS ws_users (
        id TEXT PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        display_name TEXT NOT NULL,
        department TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL DEFAULT 'teacher',
        default_course_id TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS ws_sessions (
        token TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_ws_sessions_user ON ws_sessions(user_id)')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(ws_users)').fetchall()}
    if 'email' not in columns:
        db.execute("ALTER TABLE ws_users ADD COLUMN email TEXT NOT NULL DEFAULT ''")

    existing = db.execute('SELECT id FROM ws_users WHERE id=?', (DEMO_USER_ID,)).fetchone()
    if not existing:
        now = datetime.now(timezone.utc).isoformat()
        db.execute(
            '''INSERT OR IGNORE INTO ws_users
               (id, username, password_hash, display_name, department, role, default_course_id, created_at)
               VALUES (?,?,?,?,?,?,?,?)''',
            (
                DEMO_USER_ID,
                DEMO_USERNAME,
                _hash_password(DEMO_PASSWORD_DEFAULT),
                '教研示范教师',
                '计算机公共教学部',
                'admin',
                'CRS-DEMO',
                now,
            ),
        )


def _public_user(row) -> dict:
    return {
        'id': row['id'],
        'username': row['username'],
        'display_name': row['display_name'],
        'department': row['department'],
        'role': row['role'],
        'default_course_id': row['default_course_id'],
        'email': row['email'] if 'email' in row.keys() else '',
        'is_demo_account': row['id'] == DEMO_USER_ID,
        'created_at': row['created_at'],
    }


def _extract_token() -> str:
    auth = request.headers.get('Authorization', '').strip()
    if auth.lower().startswith('bearer '):
        return auth[7:].strip()
    return (request.cookies.get(SESSION_COOKIE) or '').strip()


def resolve_user(db):
    init_auth(db)
    token = _extract_token()
    if not token:
        return None
    row = db.execute(
        '''SELECT u.*, s.expires_at FROM ws_sessions s
           JOIN ws_users u ON u.id = s.user_id
           WHERE s.token = ?''',
        (token,),
    ).fetchone()
    if not row:
        return None
    if row['expires_at'] < datetime.now(timezone.utc).isoformat():
        db.execute('DELETE FROM ws_sessions WHERE token=?', (token,))
        return None
    return _public_user(row)


def require_teacher(db_session):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            with db_session() as db:
                user = resolve_user(db)
            if not user:
                return jsonify(error='请先登录教师账户。', code='AUTH_REQUIRED'), 401
            g.teacher = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def _create_session(db, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=SESSION_TTL_DAYS)
    db.execute(
        'INSERT INTO ws_sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)',
        (token, user_id, now.isoformat(), expires.isoformat()),
    )
    return token


def auth_api(db_session):
    api = Blueprint('auth', __name__, url_prefix='/api/auth')

    @api.post('/login')
    def login():
        data = request.get_json(silent=True) or {}
        username = (data.get('username') or '').strip()
        password = str(data.get('password') or '')
        if not username or not password:
            return jsonify(error='请输入用户名和密码。'), 400
        with db_session() as db:
            init_auth(db)
            row = db.execute('SELECT * FROM ws_users WHERE username=?', (username,)).fetchone()
            if not row or not verify_password(password, row['password_hash']):
                return jsonify(error='用户名或密码错误。'), 401
            token = _create_session(db, row['id'])
            user = _public_user(row)
        resp = make_response(jsonify(user=user, token=token))
        resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite='Lax', max_age=SESSION_TTL_DAYS * 86400)
        return resp

    @api.post('/register')
    def register():
        data = request.get_json(silent=True) or {}
        username = (data.get('username') or '').strip()
        password = str(data.get('password') or '')
        display_name = (data.get('display_name') or '').strip() or username
        department = (data.get('department') or '').strip()
        if len(username) < 3 or len(username) > 32 or not all(c.isalnum() or c in '._-' for c in username):
            return jsonify(error='用户名须为 3–32 位字母、数字或 ._- 字符。'), 400
        if len(password) < 6:
            return jsonify(error='密码长度至少 6 位。'), 400
        uid = 'USR-' + uuid.uuid4().hex[:8].upper()
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            init_auth(db)
            if db.execute('SELECT 1 FROM ws_users WHERE username=?', (username,)).fetchone():
                return jsonify(error='该用户名已被使用。'), 409
            db.execute(
                '''INSERT INTO ws_users
                   (id, username, password_hash, display_name, department, role, default_course_id, created_at)
                   VALUES (?,?,?,?,?,?,?,?)''',
                (uid, username, _hash_password(password), display_name, department, 'teacher', '', now),
            )
            token = _create_session(db, uid)
            row = db.execute('SELECT * FROM ws_users WHERE id=?', (uid,)).fetchone()
            user = _public_user(row)
        resp = make_response(jsonify(user=user, token=token), 201)
        resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite='Lax', max_age=SESSION_TTL_DAYS * 86400)
        return resp

    @api.post('/logout')
    def logout():
        token = _extract_token()
        if token:
            with db_session() as db:
                init_auth(db)
                db.execute('DELETE FROM ws_sessions WHERE token=?', (token,))
        resp = make_response(jsonify(ok=True))
        resp.delete_cookie(SESSION_COOKIE)
        return resp

    @api.get('/me')
    def me():
        with db_session() as db:
            user = resolve_user(db)
        if not user:
            return jsonify(authenticated=False, user=None), 401
        return jsonify(authenticated=True, user=user)

    @api.put('/profile')
    @require_teacher(db_session)
    def update_profile():
        data = request.get_json(silent=True) or {}
        display_name = (data.get('display_name') or '').strip()
        department = (data.get('department') or '').strip()
        default_course_id = (data.get('default_course_id') or '').strip()
        email = (data.get('email') or '').strip()
        if not display_name:
            return jsonify(error='教师姓名不能为空。'), 400
        with db_session() as db:
            if default_course_id:
                ok = db.execute(
                    'SELECT 1 FROM ws_courses WHERE id=? AND teacher_id=?',
                    (default_course_id, g.teacher['id']),
                ).fetchone()
                if not ok:
                    return jsonify(error='默认课程不存在或无访问权限。'), 403
            db.execute(
                'UPDATE ws_users SET display_name=?, department=?, default_course_id=?, email=? WHERE id=?',
                (display_name, department, default_course_id, email, g.teacher['id']),
            )
            row = db.execute('SELECT * FROM ws_users WHERE id=?', (g.teacher['id'],)).fetchone()
        return jsonify(user=_public_user(row))

    @api.put('/password')
    @require_teacher(db_session)
    def change_password():
        data = request.get_json(silent=True) or {}
        old_pw = str(data.get('old_password') or data.get('current_password') or '')
        new_pw = str(data.get('new_password') or '')
        if len(new_pw) < 6:
            return jsonify(error='新密码长度至少 6 位。'), 400
        with db_session() as db:
            row = db.execute('SELECT * FROM ws_users WHERE id=?', (g.teacher['id'],)).fetchone()
            if not row or not verify_password(old_pw, row['password_hash']):
                return jsonify(error='原密码不正确。'), 400
            db.execute('UPDATE ws_users SET password_hash=? WHERE id=?', (_hash_password(new_pw), g.teacher['id']))
        return jsonify(ok=True)

    return api
