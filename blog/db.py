"""SQLite 数据层：文章/分类/自定义页面/系统设置，单文件存储"""
import json
import os
import sqlite3
import time

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DB_PATH = os.path.join(DATA_DIR, "blog.db")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def query(sql, args=(), one=False):
    conn = connect()
    try:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
        if one:
            return dict(rows[0]) if rows else None
        return [dict(r) for r in rows]
    finally:
        conn.close()


def init_db():
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    query("""CREATE TABLE IF NOT EXISTS categories(
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL)""")
    query("""CREATE TABLE IF NOT EXISTS posts(
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, content TEXT NOT NULL,
                category_id INTEGER, tags TEXT DEFAULT '', created_at REAL, updated_at REAL,
                views INTEGER DEFAULT 0)""")
    query("""CREATE TABLE IF NOT EXISTS pages(
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                slug TEXT UNIQUE NOT NULL, content TEXT NOT NULL, sort INTEGER DEFAULT 0)""")
    query("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
    defaults = {
        "site_title": "PurePy Blog",
        "admin_password": "admin123",
        "theme": json.dumps({"bg_type": "gradient",
                             "bg_value": "linear-gradient(135deg,#667eea,#764ba2)",
                             "chart_type": "bar"}),
        "music": json.dumps({"enabled": False, "file": "", "title": ""}),
    }
    for k, v in defaults.items():
        query("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))


# ---------------- 设置 ----------------
def get_setting(key, default=None):
    row = query("SELECT value FROM settings WHERE key=?", (key,), one=True)
    return row["value"] if row else default


def set_setting(key, value):
    query("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, value))


def get_json(key, default=None):
    raw = get_setting(key)
    return json.loads(raw) if raw else default


# ---------------- 文章 ----------------
def list_posts(category_id=None, keyword=None):
    sql = """SELECT p.*, c.name AS category FROM posts p
             LEFT JOIN categories c ON p.category_id=c.id WHERE 1=1"""
    args = []
    if category_id:
        sql += " AND p.category_id=?"
        args.append(category_id)
    if keyword:
        sql += " AND (p.title LIKE ? OR p.content LIKE ?)"
        args += [f"%{keyword}%"] * 2
    sql += " ORDER BY p.created_at DESC"
    return query(sql, args)


def get_post(pid, inc_views=True):
    if inc_views:
        query("UPDATE posts SET views=views+1 WHERE id=?", (pid,))
    return query("""SELECT p.*, c.name AS category FROM posts p
                    LEFT JOIN categories c ON p.category_id=c.id WHERE p.id=?""", (pid,), one=True)


def save_post(title, content, category_id, tags, pid=None):
    now = time.time()
    if pid:
        query("UPDATE posts SET title=?,content=?,category_id=?,tags=?,updated_at=? WHERE id=?",
              (title, content, category_id, tags, now, pid))
    else:
        query("""INSERT INTO posts(title,content,category_id,tags,created_at,updated_at)
                 VALUES(?,?,?,?,?,?)""", (title, content, category_id, tags, now, now))


def delete_post(pid):
    query("DELETE FROM posts WHERE id=?", (pid,))


# ---------------- 分类 ----------------
def list_categories():
    return query("""SELECT c.id, c.name, COUNT(p.id) AS count FROM categories c
                    LEFT JOIN posts p ON p.category_id=c.id
                    GROUP BY c.id ORDER BY c.name""")


def save_category(name):
    query("INSERT OR IGNORE INTO categories(name) VALUES(?)", (name,))


def delete_category(cid):
    query("UPDATE posts SET category_id=NULL WHERE category_id=?", (cid,))
    query("DELETE FROM categories WHERE id=?", (cid,))


# ---------------- 自定义页面 ----------------
def list_pages():
    return query("SELECT * FROM pages ORDER BY sort, id")


def get_page(slug):
    return query("SELECT * FROM pages WHERE slug=?", (slug,), one=True)


def save_page(title, slug, content, sort=0, pid=None):
    if pid:
        query("UPDATE pages SET title=?,slug=?,content=?,sort=? WHERE id=?",
              (title, slug, content, sort, pid))
    else:
        query("INSERT INTO pages(title,slug,content,sort) VALUES(?,?,?,?)",
              (title, slug, content, sort))


def delete_page(pid):
    query("DELETE FROM pages WHERE id=?", (pid,))
