"""后台：登录会话 / 文章·分类·页面 CRUD / 外观配置 / 音乐上传"""
import json
import os
import re
import secrets

from .server import route, Response
from . import db, render
from .charts import render_chart

SESSIONS = set()  # 内存会话；重启失效（可扩展为签名cookie/持久化）
ALLOWED_AUDIO = {".mp3", ".wav", ".ogg", ".m4a"}


def logged_in(req):
    return req.cookies.get("session") in SESSIONS


def login_required(func):
    def wrapper(req, **kw):
        if not logged_in(req):
            return Response.redirect("/admin")
        return func(req, **kw)
    return wrapper


def admin_page(title, body):
    nav = ('<a href="/admin/dashboard">概览</a><a href="/admin/posts">文章</a>'
           '<a href="/admin/categories">分类</a><a href="/admin/pages">页面</a>'
           '<a href="/admin/appearance">外观</a><a href="/admin/music">音乐</a>'
           '<a href="/admin/logout">退出</a>')
    return render.layout(title, body, db.get_json("theme", {}),
                         db.get_setting("site_title", "PurePy Blog"), "", nav)


# ---------------- 登录 ----------------
@route("/admin", methods=("GET", "POST"))
def login(req):
    error = ""
    if req.method == "POST":
        # compare_digest 防时序攻击
        if secrets.compare_digest(req.form.get("password", ""),
                                  db.get_setting("admin_password", "admin123")):
            token = secrets.token_hex(16)
            SESSIONS.add(token)
            resp = Response.redirect("/admin/dashboard")
            resp.headers.append(("Set-Cookie", f"session={token}; Path=/; HttpOnly"))
            return resp
        error = '<p style="color:#e53e3e;">密码错误</p>'
    body = f"""<div class="card" style="max-width:400px;margin:60px auto;"><h1>🔐 后台登录</h1>{error}
    <form method="post"><input type="password" name="password" placeholder="密码（默认 admin123）">
    <button class="btn" type="submit">登录</button></form></div>"""
    return Response.html(render.layout("登录", body, db.get_json("theme", {}),
                                       db.get_setting("site_title", "")))


@route("/admin/logout")
def logout(req):
    SESSIONS.discard(req.cookies.get("session"))
    resp = Response.redirect("/")
    resp.headers.append(("Set-Cookie", "session=; Path=/; Max-Age=0"))
    return resp


# ---------------- 概览 ----------------
@route("/admin/dashboard")
@login_required
def dashboard(req):
    s = db.query("""SELECT (SELECT COUNT(*) FROM posts) AS posts,
                           (SELECT COUNT(*) FROM categories) AS cats,
                           (SELECT COUNT(*) FROM pages) AS pages""", one=True)
    top = db.query("SELECT title AS label, views AS value FROM posts ORDER BY views DESC LIMIT 5")
    chart = render_chart(top, db.get_json("theme", {}).get("chart_type", "bar"))
    body = (f'<div class="card"><h1>📈 站点概览</h1>'
            f'<p class="meta">文章 {s["posts"]} 篇 · 分类 {s["cats"]} 个 · 自定义页面 {s["pages"]} 个</p>'
            f'<h1 style="margin-top:14px;">🔥 热门文章 Top5</h1>{chart}</div>')
    return Response.html(admin_page("概览", body))


# ---------------- 文章 CRUD ----------------
@route("/admin/posts")
@login_required
def posts(req):
    rows = "".join(
        f"""<tr><td>{p['id']}</td><td>{render.esc(p['title'])}</td><td>{render.esc(p['category'] or '-')}</td>
        <td><a class="btn gray" href="/admin/post/{p['id']}">编辑</a>
        <form method="post" action="/admin/post/{p['id']}/delete" style="display:inline;">
        <button class="btn gray">删除</button></form></td></tr>"""
        for p in db.list_posts())
    body = f"""<div class="card"><h1>📝 文章管理
    <a class="btn" href="/admin/post/new" style="float:right;">+ 写文章</a></h1>
    <table><tr><th>ID</th><th>标题</th><th>分类</th><th>操作</th></tr>{rows}</table></div>"""
    return Response.html(admin_page("文章", body))


def _post_form(req, pid=None):
    p = db.get_post(pid, inc_views=False) if pid else None
    if req.method == "POST":
        cid = int(req.form.get("category_id") or 0) or None
        db.save_post(req.form.get("title", "").strip(), req.form.get("content", ""),
                     cid, req.form.get("tags", "").strip(), pid)
        return Response.redirect("/admin/posts")
    opts = "".join(f"<option value='{c['id']}'"
                   f"{' selected' if p and p['category_id'] == c['id'] else ''}>"
                   f"{render.esc(c['name'])}</option>" for c in db.list_categories())
    body = f"""<div class="card"><h1>{'✏️ 编辑文章' if pid else '🖋 写新文章'}</h1>
    <form method="post">
      标题<input name="title" required value="{render.esc(p['title'] if p else '')}">
      分类<select name="category_id"><option value="">（未分类）</option>{opts}</select>
      标签（逗号分隔）<input name="tags" value="{render.esc(p['tags'] if p else '')}">
      内容（支持极简 Markdown）<textarea name="content" required>{render.esc(p['content'] if p else '')}</textarea>
      <button class="btn" type="submit">保存</button></form></div>"""
    return Response.html(admin_page("编辑文章", body))


route("/admin/post/new", methods=("GET", "POST"))(login_required(_post_form))
route("/admin/post/<pid>", methods=("GET", "POST"))(login_required(_post_form))


@route("/admin/post/<pid>/delete", methods=("POST",))
@login_required
def post_delete(req, pid):
    db.delete_post(int(pid))
    return Response.redirect("/admin/posts")


# ---------------- 分类 ----------------
@route("/admin/categories", methods=("GET", "POST"))
@login_required
def categories(req):
    if req.method == "POST" and req.form.get("name", "").strip():
        db.save_category(req.form["name"].strip())
        return Response.redirect("/admin/categories")
    rows = "".join(
        f"""<tr><td>{c['id']}</td><td>{render.esc(c['name'])}</td><td>{c['count']}</td>
        <td><form method="post" action="/admin/category/{c['id']}/delete">
        <button class="btn gray">删除</button></form></td></tr>""" for c in db.list_categories())
    body = f"""<div class="card"><h1>🏷 分类管理</h1>
    <form method="post" style="margin-bottom:16px;">新分类名
    <input name="name" style="max-width:240px;"><button class="btn">添加</button></form>
    <table><tr><th>ID</th><th>名称</th><th>文章数</th><th>操作</th></tr>{rows}</table></div>"""
    return Response.html(admin_page("分类", body))


@route("/admin/category/<cid>/delete", methods=("POST",))
@login_required
def category_delete(req, cid):
    db.delete_category(int(cid))
    return Response.redirect("/admin/categories")


# ---------------- 页面管理 ----------------
@route("/admin/pages", methods=("GET", "POST"))
@login_required
def pages(req):
    if req.method == "POST":
        db.save_page(req.form.get("title", "").strip(), req.form.get("slug", "").strip(),
                     req.form.get("content", ""), int(req.form.get("sort") or 0))
        return Response.redirect("/admin/pages")
    items = "".join(
        f"""<tr><td>{p['id']}</td><td>{render.esc(p['title'])}</td><td>/page/{render.esc(p['slug'])}</td>
        <td><a class="btn gray" href="/admin/page/{p['id']}">编辑</a></td>
        <td><form method="post" action="/admin/page/{p['id']}/delete">
        <button class="btn gray">删除</button></form></td></tr>""" for p in db.list_pages())
    body = f"""<div class="card"><h1>📄 页面管理（显示于导航栏）</h1>
    <table><tr><th>ID</th><th>标题</th><th>路径</th><th>编辑</th><th>删除</th></tr>{items}</table>
    <h1 style="margin-top:20px;">＋ 新建页面</h1>
    <form method="post">标题<input name="title" required>
      路径slug（英文）<input name="slug" required placeholder="about">
      内容（支持极简 Markdown）<textarea name="content"></textarea>
      <button class="btn">创建</button></form></div>"""
    return Response.html(admin_page("页面", body))


def _page_form(req, pid):
    p = db.query("SELECT * FROM pages WHERE id=?", (pid,), one=True)
    if req.method == "POST":
        db.save_page(req.form.get("title", "").strip(), req.form.get("slug", "").strip(),
                     req.form.get("content", ""), int(req.form.get("sort") or 0), int(pid))
        return Response.redirect("/admin/pages")
    body = f"""<div class="card"><h1>✏️ 编辑页面</h1><form method="post">
      标题<input name="title" value="{render.esc(p['title'])}">
      slug<input name="slug" value="{render.esc(p['slug'])}">
      内容<textarea name="content">{render.esc(p['content'])}</textarea>
      <button class="btn">保存</button></form></div>"""
    return Response.html(admin_page("编辑页面", body))


route("/admin/page/<pid>", methods=("GET", "POST"))(login_required(_page_form))


@route("/admin/page/<pid>/delete", methods=("POST",))
@login_required
def page_delete(req, pid):
    db.delete_page(int(pid))
    return Response.redirect("/admin/pages")


# ---------------- 外观配置 ----------------
@route("/admin/appearance", methods=("GET", "POST"))
@login_required
def appearance(req):
    if req.method == "POST":
        theme = {"bg_type": req.form.get("bg_type", "gradient"),
                 "bg_value": req.form.get("bg_value", "").strip(),
                 "chart_type": req.form.get("chart_type", "bar")}
        db.set_setting("theme", json.dumps(theme, ensure_ascii=False))
        return Response.redirect("/admin/appearance")
    theme = db.get_json("theme", {})

    def opt(v, label):
        return f"<option value='{v}'{' selected' if theme.get('bg_type') == v else ''}>{label}</option>"

    chart = render_chart([{"label": "Python", "value": 12}, {"label": "Go", "value": 7},
                          {"label": "Rust", "value": 9}], theme.get("chart_type", "bar"))
    body = f"""<div class="card"><h1>🎨 外观配置</h1>
    <form method="post">
      背景类型<select name="bg_type">{opt('color', '纯色')}{opt('gradient', '渐变')}{opt('image', '图片URL')}</select>
      背景值（如 #f0f4f8 或 linear-gradient(135deg,#667eea,#764ba2) 或图片URL）
      <input name="bg_value" value="{render.esc(theme.get('bg_value', ''))}">
      图表类型<select name="chart_type">
        <option value="bar"{' selected' if theme.get('chart_type') == 'bar' else ''}>柱状图</option>
        <option value="line"{' selected' if theme.get('chart_type') == 'line' else ''}>折线图</option>
        <option value="pie"{' selected' if theme.get('chart_type') == 'pie' else ''}>饼图</option>
      </select>
      <button class="btn">保存配置</button></form>
    <h1 style="margin-top:16px;">实时预览</h1>
    <div style="{render.background_css(theme)}height:120px;border-radius:10px;margin:10px 0;"></div>
    {chart}</div>"""
    return Response.html(admin_page("外观", body))


# ---------------- 音乐管理 ----------------
def secure_filename(name):
    name = os.path.basename(name.replace("\\", "/"))
    return re.sub(r"[^\w.\-]", "_", name) or "upload.bin"


@route("/admin/music", methods=("GET", "POST"))
@login_required
def music(req):
    cfg = db.get_json("music", {})
    if req.method == "POST":
        upload = req.files.get("file")
        if upload and upload["content"]:
            fname = secure_filename(upload["filename"])
            if os.path.splitext(fname)[1].lower() in ALLOWED_AUDIO:
                with open(os.path.join(db.UPLOAD_DIR, fname), "wb") as f:
                    f.write(upload["content"])
                cfg["file"], cfg["title"] = fname, os.path.splitext(fname)[0]
        cfg["enabled"] = req.form.get("enabled") == "on"
        if req.form.get("title"):
            cfg["title"] = req.form["title"]
        db.set_setting("music", json.dumps(cfg, ensure_ascii=False))
        return Response.redirect("/admin/music")
    body = f"""<div class="card"><h1>🎵 音乐管理</h1>
    <p class="meta">当前文件：{render.esc(cfg.get('file') or '未上传')}</p>
    <form method="post" enctype="multipart/form-data">
      <label><input type="checkbox" name="enabled"{' checked' if cfg.get('enabled') else ''}
        style="width:auto;"> 开启背景音乐（前台右下角播放器）</label><br><br>
      显示名称<input name="title" value="{render.esc(cfg.get('title', ''))}" placeholder="歌曲名">
      更换音频文件（mp3/wav/ogg/m4a）
      <input type="file" name="file" accept="audio/*" style="margin:10px 0;">
      <button class="btn">保存</button></form>
    <h1 style="margin-top:16px;">试听</h1>
    <audio controls src="/uploads/{render.esc(cfg.get('file', ''))}" style="width:100%;"></audio></div>"""
    return Response.html(admin_page("音乐", body))
