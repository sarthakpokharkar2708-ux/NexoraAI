import os
import sqlite3
import uuid
from datetime import datetime

DB_PATH = os.getenv('DB_PATH', os.path.join(os.path.dirname(__file__), 'ridzai.db'))


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH) or '.', exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        'CREATE TABLE IF NOT EXISTS chats (session TEXT PRIMARY KEY, title TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)'
    )
    c.execute(
        'CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, role TEXT, content TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)'
    )
    c.execute(
        'CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)'
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, plan_type TEXT DEFAULT 'free', daily_message_count INTEGER DEFAULT 0, last_reset_date TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.commit()
    conn.close()


def create_chat(title='New Smart Chat'):
    session = str(uuid.uuid4())
    conn = get_conn()
    conn.execute('INSERT INTO chats (session, title) VALUES (?, ?)', (session, title))
    conn.commit()
    conn.close()
    return session


def list_chats():
    conn = get_conn()
    rows = conn.execute(
        'SELECT session, title, created_at FROM chats ORDER BY created_at DESC'
    ).fetchall()
    conn.close()
    return [
        {'session': row['session'], 'title': row['title'], 'created_at': row['created_at']}
        for row in rows
    ]


def get_chat_messages(session, limit=None):
    conn = get_conn()
    if limit is None:
        rows = conn.execute(
            'SELECT role, content FROM messages WHERE session = ? ORDER BY id ASC',
            (session,),
        ).fetchall()
    else:
        rows = conn.execute(
            'SELECT role, content FROM messages WHERE session = ? ORDER BY id DESC LIMIT ?',
            (session, limit),
        ).fetchall()
        rows = list(reversed(rows))
    conn.close()
    return rows


def save_message(session, role, content):
    conn = get_conn()
    conn.execute(
        'INSERT INTO messages (session, role, content) VALUES (?, ?, ?)',
        (session, role, content),
    )
    conn.commit()
    conn.close()


def get_user(user_id):
    if not user_id:
        return None
    conn = get_conn()
    row = conn.execute(
        'SELECT user_id, plan_type, daily_message_count, last_reset_date, created_at FROM users WHERE user_id = ?',
        (user_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def create_user(user_id, plan_type='free'):
    if not user_id:
        return None
    today = datetime.utcnow().strftime('%Y-%m-%d')
    conn = get_conn()
    conn.execute(
        'INSERT OR IGNORE INTO users (user_id, plan_type, daily_message_count, last_reset_date) VALUES (?, ?, ?, ?)',
        (user_id, plan_type, 0, today),
    )
    conn.commit()
    conn.close()
    return get_user(user_id)


def get_or_create_user(user_id):
    user = get_user(user_id)
    return user if user else create_user(user_id)


def reset_user_usage_if_needed(user_id):
    user = get_user(user_id)
    if not user:
        return None
    today = datetime.utcnow().strftime('%Y-%m-%d')
    if user['last_reset_date'] != today:
        conn = get_conn()
        conn.execute(
            'UPDATE users SET daily_message_count = 0, last_reset_date = ? WHERE user_id = ?',
            (today, user_id),
        )
        conn.commit()
        conn.close()
        user['daily_message_count'] = 0
        user['last_reset_date'] = today
    return user


def increment_user_usage(user_id, amount=1):
    user = get_or_create_user(user_id)
    if not user:
        return None
    user = reset_user_usage_if_needed(user_id)
    conn = get_conn()
    conn.execute(
        'UPDATE users SET daily_message_count = daily_message_count + ? WHERE user_id = ?',
        (amount, user_id),
    )
    conn.commit()
    conn.close()
    return get_user(user_id)


def set_user_plan(user_id, plan_type):
    if not user_id or not plan_type:
        return None
    conn = get_conn()
    conn.execute(
        'INSERT INTO users (user_id, plan_type, daily_message_count, last_reset_date) VALUES (?, ?, 0, ?) '
        'ON CONFLICT(user_id) DO UPDATE SET plan_type = excluded.plan_type',
        (user_id, plan_type, datetime.utcnow().strftime('%Y-%m-%d')),
    )
    conn.commit()
    conn.close()
    return get_user(user_id)


def get_user_plan(user_id):
    user = get_or_create_user(user_id)
    return user


def get_messages_remaining(user_id, limit=100):
    user = reset_user_usage_if_needed(user_id)
    if not user:
        return {'plan_type': 'free', 'daily_message_count': 0, 'messages_remaining': None}
    return {'plan_type': user['plan_type'], 'daily_message_count': user['daily_message_count'], 'messages_remaining': None}


def is_free_limit_reached(user_id, limit=100):
    return False


def rename_chat(session, title):
    conn = get_conn()
    conn.execute('UPDATE chats SET title = ? WHERE session = ?', (title, session))
    conn.commit()
    conn.close()


def delete_chat(session):
    conn = get_conn()
    conn.execute('DELETE FROM messages WHERE session = ?', (session,))
    conn.execute('DELETE FROM chats WHERE session = ?', (session,))
    conn.commit()
    conn.close()


def get_chat_title(session):
    conn = get_conn()
    row = conn.execute('SELECT title FROM chats WHERE session = ?', (session,)).fetchone()
    conn.close()
    return row['title'] if row else 'New Smart Chat'


def set_setting(key, value):
    conn = get_conn()
    conn.execute(
        'INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value',
        (key, value),
    )
    conn.commit()
    conn.close()


def get_setting(key):
    conn = get_conn()
    row = conn.execute('SELECT value FROM settings WHERE key = ?', (key,)).fetchone()
    conn.close()
    return row['value'] if row else None
