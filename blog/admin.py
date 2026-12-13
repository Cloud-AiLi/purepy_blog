"""后台：登录会话 / 文章·分类·页面 CRUD / 外观配置 / 音乐上传"""
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading

from .server import route, Response
from . import ai, db, render, site_pages, styles
from .charts import render_chart

SESSIONS = set()  # 内存会话；重启失效（可扩展为签名cookie/持久化）
ALLOWED_AUDIO = {".mp3", ".wav", ".ogg", ".m4a"}


def logged_in(req):
    return req.cookies.get("ppb_session") in SESSIONS


def login_required(func):
    def wrapper(req, **kw):
        if not logged_in(req):
            return Response.redirect("/admin")
        return func(req, **kw)
    return wrapper


def admin_page(title, body):
    nav = ('<a data-style="nav-edit-home" href="/admin/home">首页</a>'
           '<a data-style="nav-edit-archive" href="/admin/archive">归档</a>'
           '<a data-style="nav-dashboard" href="/admin/dashboard">概览</a><a data-style="nav-posts" href="/admin/posts">文章</a>'
           '<a data-style="nav-categories" href="/admin/categories">分类</a><a data-style="nav-pages" href="/admin/pages">页面</a>'
           '<a data-style="nav-appearance" href="/admin/appearance">外观</a><a data-style="nav-music" href="/admin/music">音乐</a>'
           '<a data-style="nav-components" href="/admin/components">组件样式</a><a href="/admin/members">会员</a><a data-style="nav-ai" href="/admin/ai">AI助手</a><a data-style="nav-password" href="/admin/password">修改密码</a><a data-style="nav-logout" href="/admin/logout">退出管理</a>')
    return render.layout(title, body, db.get_json("theme", {}),
                         db.get_setting("site_title", "PurePy Blog"), "", nav,
                         show_background_video=False, admin_interface=True)


PASSWORD_LOCK = threading.Lock()
PASSWORD_ITERATIONS = 600000
PASSWORD_PREFIX = "pbkdf2-sha256$"


def password_matches(password, stored):
    if stored.startswith(PASSWORD_PREFIX):
        try:
            _, rounds, salt, digest = stored.split("$")
            calculated = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
            return secrets.compare_digest(calculated.hex(), digest)
        except ValueError:
            return False
    return secrets.compare_digest(password.encode(), stored.encode())


def csrf_token(req, purpose):
    return hmac.new(req.cookies.get("ppb_session", "").encode(), purpose.encode(), hashlib.sha256).hexdigest()


@route("/admin/home", methods=("GET", "POST"))
@login_required
def edit_home(req):
    return page_editor(req, "home")


@route("/admin/archive", methods=("GET", "POST"))
@login_required
def edit_archive(req):
    return page_editor(req, "archive")


def editor_select(name, choices, selected):
    options = "".join(
        f'<option value="{render.esc(value)}"{" selected" if selected == value else ""}>{render.esc(label)}</option>'
        for value, label in choices
    )
    return f'<select name="{name}">{options}</select>'


def editor_field(config, name, label, limit=100):
    return f'<label>{label}<input name="{name}" maxlength="{limit}" value="{render.esc(config[name])}"></label>'


def page_editor(req, area):
    home = area == "home"
    path = "/admin/" + area
    label = "编辑首页" if home else "编辑归档"
    config = site_pages.settings(area)
    site_title = db.get_setting("site_title", "PurePy Blog")
    posts = [("", "不置顶")] + [(str(post["id"]), post["title"]) for post in db.list_posts()] if home else []
    notice = ""
    if req.method == "POST":
        if not secrets.compare_digest(req.form.get("csrf", "").encode(), csrf_token(req, area).encode()):
            return Response.html(admin_page(label, '<div class="card">页面已过期，请刷新后重试。</div>'), status=403)
        form = req.form
        defaults = site_pages.HOME if home else site_pages.ARCHIVE
        config.update(title=form.get("title", "").strip()[:100] or defaults["title"],
                      intro=form.get("intro", "")[:8000],
                      empty=form.get("empty", "").strip()[:180] or defaults["empty"])
        if home:
            site_title = form.get("site_title", "").strip()[:100] or site_title
            for name in ("intro_title", "chart_title", "posts_title"):
                config[name] = form.get(name, "").strip()[:100] or defaults[name]
            pin = form.get("pin", "")
            config.update(limit=styles.number(form.get("limit"), 8, 1, 100),
                          chart=form.get("chart") == "on", posts=form.get("posts") == "on",
                          pin=pin if any(pin == value for value, _ in posts) else "",
                          order="posts" if form.get("order") == "posts" else "chart")
        else:
            grouping = form.get("group")
            config.update(group=grouping if grouping in ("month", "year", "category", "flat") else "month",
                          list_title=form.get("list_title", "").strip()[:100] or defaults["list_title"],
                          order="oldest" if form.get("order") == "oldest" else "newest")
        if form.get("action") == "preview":
            notice = '<p role="status" class="settings-saved">正在查看草稿预览。点击发布后访客才会看到这些内容。</p>'
        else:
            values = [(area + "_page", json.dumps(config, ensure_ascii=False))]
            if home:
                values.append(("site_title", site_title))
            conn = db.connect()
            try:
                with conn:
                    conn.executemany("INSERT OR REPLACE INTO settings VALUES(?,?)", values)
            finally:
                conn.close()
            return Response.redirect(path + "?saved=1")
    elif req.query.get("saved") == "1":
        notice = '<p role="status" class="settings-saved">已发布。</p>'

    title = editor_field(config, "title", "页面标题")
    empty = editor_field(config, "empty", "无文章时的提示", 180)
    intro = f'<label>介绍内容（支持简易 Markdown）<textarea name="intro" maxlength="8000">{render.esc(config["intro"])}</textarea></label>'
    if home:
        main = editor_field({"site_title": site_title}, "site_title", "全站名称") + title
        main += editor_field(config, "intro_title", "介绍区标题") + intro
        options = (
            f'<label>模块顺序{editor_select("order", [("chart", "图表在前"), ("posts", "文章在前")], config["order"])}</label>'
            f'<label>置顶文章{editor_select("pin", posts, config["pin"])}</label>'
            f'<label>首页文章数量<input type="number" name="limit" min="1" max="100" value="{config["limit"]}"></label>'
        )
        for key, text in (("chart", "显示分类图表"), ("posts", "显示文章列表")):
            checked = " checked" if config[key] else ""
            options += f'<label class="editor-check"><input type="checkbox" name="{key}"{checked}> {text}</label>'
            options += editor_field(config, key + "_title", "图表标题" if key == "chart" else "文章区标题")
        preview = site_pages.home_content(config, editing=True)
        style_links = (("home-intro", "介绍区图片"), ("home-chart", "图表区图片"), ("home-posts", "文章区图片"))
    else:
        main = title + intro
        options = editor_field(config, "list_title", "平铺列表标题")
        options += f'<label>分组方式{editor_select("group", [("month", "按月"), ("year", "按年"), ("category", "按分类"), ("flat", "不分组")], config["group"])}</label>'
        options += f'<label>文章排序{editor_select("order", [("newest", "由新到旧"), ("oldest", "由旧到新")], config["order"])}</label>'
        preview = site_pages.archive_content(config, editing=True)
        style_links = (("archive-intro", "介绍区图片"), ("archive-card", "归档卡片图片"))
    shortcuts = "".join(f'<a href="/admin/components?target={key}">{text}</a>' for key, text in style_links)
    body = f"""<div class="card"><h1>{label}</h1>{notice}
      <div class="editor-links"><a href="/admin/posts">管理文章</a><a href="/admin/categories">管理分类</a>
        <a href="/admin/appearance">全站背景与图表样式</a>{shortcuts}
        <a href="/admin/music">播放器</a><a href="/admin/ai">AI 悬浮球</a></div>
      <form method="post">
        <input type="hidden" name="csrf" value="{csrf_token(req, area)}">
        {main}<div class="edit-grid">{options}</div>{empty}
        <button class="btn" type="submit" name="action" value="publish">发布修改</button>
        <button class="btn gray" type="submit" name="action" value="preview">预览草稿</button>
      </form></div>
      <div class="card"><h2>页面内容预览</h2><p class="meta">{render.esc(site_title)} · {render.esc(config["title"])}</p></div>
      {preview or '<p class="card">当前未显示内容模块。</p>'}"""
    return Response.html(admin_page(label, body))


@route("/admin/ai", methods=("GET", "POST"))
@login_required
def ai_settings(req):
    from . import members
    secured = members.secure_config(req)
    credential_note = ('<p role="status">当前通过 SSH 隧道访问，可以输入 API Key。</p>' if secured else
        '<p role="status">公网 HTTP 页面上的 API Key 输入框已锁定。'
        '打开 <a href="http://127.0.0.1:18080/admin/ai">本机加密配置入口</a>（需先建立 SSH 隧道）。</p>')
    locked = "" if secured else " disabled"
    config = ai.settings()
    if req.method == "POST":
        if not secrets.compare_digest(req.form.get("csrf", "").encode(), csrf_token(req, "ai").encode()):
            return Response.html(admin_page("AI 助手", '<div class="card">请刷新页面后重试。</div>'), status=403)
        previous = config
        config = {
            "legacy_key_provider": previous.get("legacy_key_provider", previous.get("provider", "deepseek")),
            "operator": req.form.get("operator", "").strip()[:80],
            "instructions": req.form.get("instructions", "").strip()[:5000],
            "welcome": req.form.get("welcome", "").strip()[:180],
            "starters": "\n".join(line.strip()[:100] for line in req.form.get("starters","").splitlines() if line.strip())[:403],
            "enabled": req.form.get("enabled") == "on",
            "audience": "admins" if req.form.get("audience") == "admins" else "everyone",
            "name": req.form.get("name", "").strip()[:24] or ai.DEFAULTS["name"],
            "side": "left" if req.form.get("side") == "left" else "right",
            "color": styles.color(req.form.get("color")) or ai.DEFAULTS["color"],
        }

        config.update(provider=req.form.get("provider") if req.form.get("provider") in ("deepseek", "bailian", "custom", "flash-relay") else "deepseek",
                      model=req.form.get("model","").strip()[:120],
                      quota=styles.number(req.form.get("quota"),20,1,999),
                      global_quota=styles.number(req.form.get("global_quota"),200,1,999))
        if config["provider"] == "custom":
            try:
                config["base_url"] = ai.custom_endpoint(req.form.get("base_url",""))
            except ValueError:
                return Response.html(admin_page("AI", '<div class="card">请填写公网 HTTPS API 基础地址。 <a href="/admin/ai">返回</a></div>'), status=400)
        else:
            config["base_url"] = ai.settings().get("base_url","")
        key = req.form.get("api_key","").strip()
        if key and (not members.secure_config(req) or not re.fullmatch(r"[!-~]{1,512}",key)):
            return Response.html(admin_page("AI 助手", '<div class="card">请通过本机 SSH 隧道配置 API Key。</div>'),status=403)
        if key:
            members.save_secret(ai.key_name(config), key)
        db.set_setting("ai_widget", json.dumps(config, ensure_ascii=False))
        if req.form.get("action") == "test":
            try:
                ai.completion([{"role":"user","content":"Reply OK."}])
                return Response.redirect("/admin/ai?tested=1")
            except ValueError as error:
                return Response.html(admin_page("AI", '<div class="card">'+render.esc(str(error))+' <a href="/admin/ai">返回 AI 设置</a></div>'),status=502)
        return Response.redirect("/admin/ai?saved=1")
    message = '<p role="status" class="settings-saved">设置已保存。</p>' if req.query.get("saved") == "1" else ""
    if req.query.get("tested") == "1":
        message = '<p role="status">模型连接成功。</p>'
    body = f"""<div class="card"><h1>AI 悬浮球</h1>{message}
      <form method="post">
        <input type="hidden" name="csrf" value="{csrf_token(req, 'ai')}">
        <label><input type="checkbox" name="enabled" style="width:auto" {'checked' if config['enabled'] else ''}> 启用 AI 悬浮球</label>
        <label>可见范围<select name="audience">
          <option value="everyone" {'selected' if config['audience'] == 'everyone' else ''}>所有访客</option>
          <option value="admins" {'selected' if config['audience'] == 'admins' else ''}>仅登录的管理员</option>
        </select></label>
        <label>显示名称<input name="name" value="{render.esc(config['name'])}" maxlength="24"></label>
        <h2>回答定向</h2>
        <label>站长或运营者显示名称<input name="operator" maxlength="80" value="{render.esc(config.get('operator',''))}"></label>
        <label>定向指令（任务、语气、回答范围）<textarea name="instructions" maxlength="5000" placeholder="例如：优先回答 PurePyBlog 部署与使用，先给结论，再列步骤。">{render.esc(config.get('instructions',''))}</textarea></label>
        <label>开场白<input name="welcome" maxlength="180" value="{render.esc(config.get('welcome','你好，我可以帮你使用博客或解答技术问题。'))}"></label>
        <label>快捷提问（每行一条，前 4 条显示）<textarea name="starters" maxlength="403">{render.esc(config.get('starters',''))}</textarea></label>
        <label>悬浮位置<select name="side">
          <option value="right" {'selected' if config['side'] == 'right' else ''}>右下角</option>
          <option value="left" {'selected' if config['side'] == 'left' else ''}>左下角</option>
        </select></label>
        <label>悬浮球颜色<input type="color" name="color" value="{render.esc(config['color'])}"></label>

        <label>服务商<select name="provider">
          <option value="deepseek" {'selected' if config.get('provider','deepseek') == 'deepseek' else ''}>DeepSeek</option>
          <option value="bailian" {'selected' if config.get('provider') == 'bailian' else ''}>阿里云百炼</option>
          <option value="flash-relay" {'selected' if config.get('provider') == 'flash-relay' else ''}>闪传 API（HTTP）</option>
          <option value="custom" {'selected' if config.get('provider') == 'custom' else ''}>自定义兼容接口</option>
        </select></label>
        <p class="meta">闪传 API：使用 http://111.170.164.178:9001/v1，请填写中转站模型广场中的模型 ID。服务器到中转站的连接为 HTTP。</p>
        <label>API Base URL（自定义接口）<input name="base_url" type="url" value="{render.esc(config.get('base_url',''))}" placeholder="https://api.example.com/v1"></label>
        <label>模型名称<input name="model" value="{render.esc(config.get('model',''))}" placeholder="deepseek-flash 或 qwen-plus"></label>
        {credential_note}
        <label>API Key<input type="password" name="api_key"{locked} autocomplete="off" placeholder="留空保留当前密钥"></label>
        <label>单账号每日额度<input type="number" name="quota" min="1" max="999" value="{config.get('quota',20)}"></label>
        <label>全站每日额度<input type="number" name="global_quota" min="1" max="999" value="{config.get('global_quota',200)}"></label>
        <button class="btn" type="submit" data-style="ai-save">保存 AI 设置</button><button class="btn gray" name="action" value="test">保存并测试</button>
      </form></div>"""
    return Response.html(admin_page("AI 助手", body))


def password_form(req, error=""):
    message = f'<p role="alert" style="color:#a61b1b">{render.esc(error)}</p>' if error else ""
    return f"""<div class="card"><h1>修改后台密码</h1>{message}
    <form method="post" action="/admin/password">
      <input type="hidden" name="csrf" value="{csrf_token(req, 'password')}">
      <label>当前密码<input type="password" name="current_password" autocomplete="current-password" required></label>
      <label>新密码<input type="password" name="new_password" autocomplete="new-password" required></label>
      <label>确认新密码<input type="password" name="confirm_password" autocomplete="new-password" required></label>
      <p class="meta">保存后所有后台会话都会退出，请使用新密码重新登录。</p>
      <button type="submit" class="btn" data-style="password-save">更新密码</button>
    </form></div>"""


@route("/admin/password", methods=("GET", "POST"))
@login_required
def change_password(req):
    error = ""
    if req.method == "POST":
        current = req.form.get("current_password", "")
        password = req.form.get("new_password", "")
        confirmation = req.form.get("confirm_password", "")
        if not secrets.compare_digest(req.form.get("csrf", "").encode(), csrf_token(req, "password").encode()):
            error = "页面已过期，请刷新后再试。"
        elif password != confirmation:
            error = "两次输入的新密码不一致。"
        elif not password:
            error = "请输入新密码。"
        elif current == password:
            error = "新密码需与当前密码不同。"
        else:
            with PASSWORD_LOCK:
                stored = db.get_setting("admin_password", "admin123")
                if not logged_in(req) or not password_matches(current, stored):
                    error = "当前密码有误，请重新输入。"
                else:
                    salt = secrets.token_bytes(16)
                    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
                    db.set_setting("admin_password", f"{PASSWORD_PREFIX}{PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}")
                    SESSIONS.clear()
                    response = Response.redirect("/admin?password_changed=1")
                    response.headers.append(("Set-Cookie", "ppb_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"))
                    return response
    body = password_form(req, error)
    response = Response.html(admin_page("修改后台密码", body), status=400 if error else 200)
    response.headers.append(("Cache-Control", "no-store"))
    return response


# ---------------- 登录 ----------------
@route("/admin", methods=("GET", "POST"))
def login(req):
    error = ('<p role="status">密码已更新，请重新登录。</p>'
             if req.query.get("password_changed") == "1" else "")
    if req.method == "POST":
        with PASSWORD_LOCK:
            stored = db.get_setting("admin_password", "admin123")
            if password_matches(req.form.get("password", ""), stored):
                token = secrets.token_hex(16)
                SESSIONS.add(token)
                resp = Response.redirect("/admin/dashboard")
                resp.headers.append(("Set-Cookie", f"ppb_session={token}; Path=/; HttpOnly; SameSite=Lax"))
                return resp
        error = '<p role="alert" style="color:#e53e3e;">密码错误</p>'
    body = f"""<div class="card" style="max-width:400px;margin:60px auto;"><h1>🔐 后台登录</h1>{error}
    <form method="post"><input type="password" name="password" placeholder="后台密码" autocomplete="current-password" aria-label="后台密码" required>
    <button data-style="login" class="btn" type="submit">登录</button></form></div>"""
    return Response.html(render.layout("登录", body, db.get_json("theme", {}),
                                       db.get_setting("site_title", ""), show_background_video=False, admin_interface=True))


@route("/admin/logout")
def logout(req):
    SESSIONS.discard(req.cookies.get("ppb_session"))
    resp = Response.redirect("/")
    resp.headers.append(("Set-Cookie", "ppb_session=; Path=/; Max-Age=0"))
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
    body += password_form(req)
    return Response.html(admin_page("概览", body))


# ---------------- 文章 CRUD ----------------
@route("/admin/posts")
@login_required
def posts(req):
    rows = "".join(
        f"""<tr><td>{p['id']}</td><td>{render.esc(p['title'])}</td><td>{render.esc(p['category'] or '-')}</td>
        <td><a data-style="post-edit" class="btn gray" href="/admin/post/{p['id']}">编辑</a>
        <form method="post" action="/admin/post/{p['id']}/delete" style="display:inline;">
        <button data-style="post-delete" class="btn gray">删除</button></form></td></tr>"""
        for p in db.list_posts())
    body = f"""<div class="card"><h1>📝 文章管理
    <a data-style="post-new" class="btn" href="/admin/post/new" style="float:right;">+ 写文章</a></h1>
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
      <button data-style="post-save" class="btn" type="submit">保存</button></form></div>"""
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
        <button data-style="category-delete" class="btn gray">删除</button></form></td></tr>""" for c in db.list_categories())
    body = f"""<div class="card"><h1>🏷 分类管理</h1>
    <form method="post" style="margin-bottom:16px;">新分类名
    <input name="name" style="max-width:240px;"><button data-style="category-add" class="btn">添加</button></form>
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
        <td><a data-style="page-edit" class="btn gray" href="/admin/page/{p['id']}">编辑</a></td>
        <td><form method="post" action="/admin/page/{p['id']}/delete">
        <button data-style="page-delete" class="btn gray">删除</button></form></td></tr>""" for p in db.list_pages())
    body = f"""<div class="card"><h1>📄 页面管理（显示于导航栏）</h1>
    <table><tr><th>ID</th><th>标题</th><th>路径</th><th>编辑</th><th>删除</th></tr>{items}</table>
    <h1 style="margin-top:20px;">＋ 新建页面</h1>
    <form method="post">标题<input name="title" required>
      路径slug（英文）<input name="slug" required placeholder="about">
      内容（支持极简 Markdown）<textarea name="content"></textarea>
      <button data-style="page-new" class="btn">创建</button></form></div>"""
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
      <button data-style="page-save" class="btn">保存</button></form></div>"""
    return Response.html(admin_page("编辑页面", body))


route("/admin/page/<pid>", methods=("GET", "POST"))(login_required(_page_form))


@route("/admin/page/<pid>/delete", methods=("POST",))
@login_required
def page_delete(req, pid):
    db.delete_page(int(pid))
    return Response.redirect("/admin/pages")


# ---------------- 外观配置 ----------------
THEME_PRESETS = {
    "classic": ("经典紫", "linear-gradient(135deg,#667eea,#764ba2)", "#4c51bf", "8"),
    "ocean": ("海岸蓝", "linear-gradient(135deg,#cce8fa,#3177a0)", "#125e84", "12"),
    "forest": ("松林绿", "linear-gradient(135deg,#d0e6d7,#4e8062)", "#265940", "16"),
    "sunset": ("落日橙", "linear-gradient(135deg,#ffe0bf,#d58b80)", "#983d31", "24"),
}


def save_background_upload(upload, image_only=False):
    content = upload["content"]
    if content.startswith(b"\x89PNG\r\n\x1a\n") and content[12:16] == b"IHDR":
        suffix = "png"
    elif content.startswith(b"\xff\xd8\xff") and content.endswith(b"\xff\xd9"):
        suffix = "jpg"
    elif content.startswith(b"RIFF") and content[8:16] in (b"WEBPVP8 ", b"WEBPVP8L", b"WEBPVP8X"):
        suffix = "webp"
    elif content.startswith((b"GIF87a", b"GIF89a")) and len(content) >= 14 and content.endswith(b";"):
        suffix = "gif"
    elif content[4:8] == b"ftyp" and len(content) >= 16:
        suffix = "mp4"
    elif content.startswith(b"\x1a\x45\xdf\xa3") and b"\x42\x82\x84webm" in content[:4096]:
        suffix = "webm"
    else:
        raise ValueError("请选择有效的 PNG、JPEG、GIF、WebP、MP4 或 WebM 文件。")
    if image_only and suffix in ("mp4", "webm"):
        raise ValueError("组件图片请使用 PNG、JPEG、GIF 或 WebP。")
    limit_mb = 45 if suffix in ("mp4", "webm") else 10
    if len(content) > limit_mb * 1024 * 1024:
        raise ValueError(f"所选背景文件不能超过 {limit_mb} MB。")
    filename = "background-" + hashlib.sha256(content).hexdigest()[:32] + "." + suffix
    with tempfile.NamedTemporaryFile(dir=db.UPLOAD_DIR, prefix=".background-", delete=False) as output:
        temporary_path = output.name
        try:
            output.write(content)
            output.close()
            os.replace(temporary_path, os.path.join(db.UPLOAD_DIR, filename))
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)
    return filename


@route("/admin/appearance", methods=("GET", "POST"))
@login_required
def appearance(req):
    theme = db.get_json("theme", {})
    error = ""
    if req.method == "POST":
        updated = theme.copy()
        try:
            preset = THEME_PRESETS.get(req.form.get("preset"))
            if preset:
                _, gradient, color, radius = preset
                updated.update(render.BUTTON_DEFAULTS, bg_type="gradient", bg_value=gradient,
                               button_bg=color, button_radius=radius)
            elif req.form.get("action") == "upload" or "background_file" in req.files:
                upload = req.files.get("background_file")
                if not upload or not upload["content"]:
                    raise ValueError("请先选择图片、动图或视频。")
                updated.update(bg_type="upload", bg_upload=save_background_upload(upload))
            else:
                kind = req.form.get("bg_type", theme.get("bg_type", "gradient"))
                if kind == "upload":
                    if not theme.get("bg_upload"):
                        raise ValueError("请先上传背景文件。")
                    value = theme.get("bg_value", "")
                else:
                    value = render.background_value(kind, req.form.get("bg_value", theme.get("bg_value", render.DEFAULT_BACKGROUND)).strip())
                    if not value:
                        raise ValueError("请输入与背景类型匹配的颜色、渐变或图片地址。")
                chart_type = req.form.get("chart_type", theme.get("chart_type", "bar"))
                updated.update(render.button_options({**theme, **req.form}),
                               bg_type=kind, bg_value=value, nav_buttons=req.form.get("nav_buttons") == "on",
                               chart_type=chart_type if chart_type in ("bar", "line", "pie") else "bar")
        except ValueError as exc:
            error = str(exc)
        else:
            db.set_setting("theme", json.dumps(updated, ensure_ascii=False))
            return Response.redirect("/admin/appearance?saved=1")
    return appearance_form(theme, error, req.query.get("saved") == "1")


def appearance_form(theme, error, saved):
    kind = theme.get("bg_type", "gradient")
    chart_type = theme.get("chart_type", "bar")
    options = render.button_options(theme)
    presets = "".join(
        f'<button data-style="preset-{key}" type="submit" class="btn" name="preset" value="{key}" '
        f'style="background:{color};border-radius:{radius}px">{label}</button>'
        for key, (label, _, color, radius) in THEME_PRESETS.items()
    )
    backgrounds = [("color", "纯色"), ("gradient", "渐变"), ("image", "图片链接")]
    if theme.get("bg_upload"):
        backgrounds.append(("upload", "已上传媒体"))
    background_options = "".join(
        f'<option value="{key}"{" selected" if kind == key else ""}>{label}</option>'
        for key, label in backgrounds
    )
    chart_options = "".join(
        f'<option value="{key}"{" selected" if chart_type == key else ""}>{label}</option>'
        for key, label in (("bar", "柱状图"), ("line", "折线图"), ("pie", "饼图"))
    )
    colors = "".join(
        f'<label>{label}<input type="color" name="{key}" value="{options[key]}"></label>'
        for key, label in (("button_bg", "主按钮"), ("button_secondary", "次要按钮"), ("button_text", "按钮文字"))
    )
    status = f'<p role="alert" style="color:#a61b1b">{render.esc(error)}</p>' if error else (
        '<p role="status" style="color:#24663e">外观已保存。</p>' if saved else ""
    )
    sample_chart = render_chart([{"label": "Python", "value": 12}, {"label": "Go", "value": 7},
                                 {"label": "Rust", "value": 9}], chart_type)
    current_upload = ""
    if theme.get("bg_upload"):
        url = render.upload_url(theme["bg_upload"])
        current_upload = f'<a href="{url}" target="_blank" rel="noopener">打开已上传文件</a>'
    video_preview = render.background_video(theme, preview=True)
    value = render.esc(theme.get("bg_value") or render.DEFAULT_BACKGROUND)
    checked = " checked" if theme.get("nav_buttons") else ""
    body = f"""<div class="card">
    <h1>外观设置</h1>{status}
    <p><a class="btn" data-style="components-open" href="/admin/components">编辑各组件与背景取景</a></p>
    <form method="post" style="margin-top:16px">
      <h2>主题预设</h2>
      <p class="meta">点击即可应用背景和按钮配色。</p>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">{presets}</div>
    </form></div>
    <div class="card"><h2>上传背景媒体</h2>
      <form method="post" enctype="multipart/form-data" style="margin-top:10px">
        <label for="background-file">选择本地图片、动图或视频</label>
        <input id="background-file" type="file" name="background_file" accept="image/png,image/jpeg,image/webp,image/gif,video/mp4,video/webm" required>
        <p class="meta">图片和动图支持 PNG、JPEG、GIF、WebP，最大 10 MB。视频支持 MP4、WebM，最大 45 MB。上传后立即设为背景。</p>
        <button data-style="background-upload" class="btn" type="submit" name="action" value="upload">上传并应用</button> {current_upload}
      </form>
    </div>
    <div class="card">
    <form method="post">
      <h2>自定义外观</h2>
      <label for="bg-type">背景类型</label><select id="bg-type" name="bg_type">{background_options}</select>
      <label for="bg-value">背景值</label>
      <input id="bg-value" name="bg_value" value="{value}" aria-describedby="bg-help">
      <p class="meta" id="bg-help">可输入 #f0f4f8、linear-gradient(135deg,#667eea,#764ba2) 或 http(s) 图片链接。已上传的背景文件可在上方更换。</p>
      <h3 style="margin-top:18px">按钮</h3>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:14px;margin-top:10px">{colors}</div>
      <label for="button-radius">圆角（0–32 像素）</label>
      <input id="button-radius" name="button_radius" type="number" min="0" max="32" value="{options['button_radius']}">
      <label><input name="nav_buttons" type="checkbox" style="width:auto"{checked}> 导航链接使用按钮样式</label>
      <h3 style="margin-top:16px"><label for="chart-type">图表类型</label></h3>
      <select id="chart-type" name="chart_type">{chart_options}</select>
      <button data-style="appearance-save" class="btn" type="submit">保存配置</button>
    </form></div>
    <div class="card"><h2>当前外观预览</h2>{video_preview}
      <div style="{render.esc(render.background_css(theme))}background-attachment:scroll;min-height:128px;border-radius:10px;margin:12px 0;padding:18px;display:flex;align-items:center;gap:10px;flex-wrap:wrap">
        <span class="btn">主按钮</span><span class="btn gray">次要按钮</span>
      </div>
      {sample_chart}
    </div>"""
    return Response.html(admin_page("外观", body), status=400 if error else 200)


STYLE_LOCK = threading.Lock()


@route("/admin/components", methods=("GET", "POST"))
@login_required
def components(req):
    choices = styles.targets()
    target = (req.form if req.method == "POST" else req.query).get("target", "site-background")
    if target not in choices:
        return Response.redirect("/admin/components")
    error = ""
    if req.method == "POST":
        try:
            if not secrets.compare_digest(req.form.get("csrf", "").encode(), csrf_token(req, "components").encode()):
                raise ValueError("页面已过期，请刷新后再试。")
            with STYLE_LOCK:
                settings = db.get_json("component_styles", {})
                if req.form.get("action") == "reset":
                    settings.pop(target, None)
                else:
                    settings[target] = save_component(req, settings.get(target, {}), choices[target][1])
                db.set_setting("component_styles", json.dumps(settings, ensure_ascii=False))
        except ValueError as exc:
            error = str(exc)
        else:
            return Response.redirect("/admin/components?target=" + target + "&saved=1")
    settings = db.get_json("component_styles", {})
    return components_form(req, choices, target, settings.get(target, {}), error)


def save_component(req, previous, can_rename):
    form = req.form
    x, y, zoom = styles.framing(form)
    configured = {"x": x, "y": y, "zoom": zoom, "fit": styles.image_settings(form)}
    if can_rename:
        configured["label"] = form.get("label", "").strip()[:40]
    for key in ("background", "text"):
        configured[key] = styles.color(form.get(key))
    radius = styles.number(form.get("radius"), None, 0, 60)
    if radius is not None:
        configured["radius"] = radius
    image = "" if form.get("remove_image") == "on" else previous.get("image", "")
    upload = req.files.get("component_file")
    if upload and upload["content"]:
        image = save_background_upload(upload, image_only=True)
    if image:
        configured["image"] = image
    return configured


def components_form(req, choices, target, style, error):
    framing_only = target == "site-background"
    options = "".join(
        f'<option value="{key}"{" selected" if key == target else ""}>{render.esc(label)}</option>'
        for key, (label, _) in choices.items()
    )
    x, y, zoom = styles.framing(style)
    fit = styles.image_settings(style)
    label = render.esc(style.get("label") or "")
    image = render.upload_url(style["image"]) if styles.IMAGE_NAME.fullmatch(style.get("image", "")) else ""
    if framing_only and not image:
        image = render.site_image_url(db.get_json("theme", {}))
    preview_label = "" if framing_only else (label or "组件预览")
    message = f'<p role="alert" style="color:#a61b1b">{render.esc(error)}</p>' if error else ""
    if req.query.get("saved") == "1" and not error:
        message = '<p role="status" style="color:#24663e">样式已保存。</p>'
    label_field = (f'<label>显示文字<input name="label" maxlength="40" value="{label}" placeholder="沿用原文字"></label>'
                   if choices[target][1] else "")
    fields = ""
    if not framing_only:
        fields = f"""<div class="edit-grid">
        <label>背景颜色<input name="background" value="{render.esc(style.get('background'))}" placeholder="#4c51bf"></label>
        <label>文字颜色<input name="text" value="{render.esc(style.get('text'))}" placeholder="#ffffff"></label>
        <label>圆角（像素）<input type="number" name="radius" min="0" max="60" value="{render.esc(str(style.get('radius', '')))}"></label>
      </div>"""
    zoom_field = (f'<label>放大比例<input type="range" name="zoom" min="100" max="300" value="{zoom}"></label>' if framing_only else "")
    fit_field = "" if framing_only else f"""<label>显示方式<select name="fit">
    <option value="cover"{" selected" if fit == "cover" else ""}>铺满并裁切</option>
    <option value="contain"{" selected" if fit == "contain" else ""}>完整显示</option></select></label>"""
    remove = '<label><input type="checkbox" name="remove_image" style="width:auto"> 移除这个组件的自定义图片</label>' if style.get("image") else ""
    body = f"""<div class="card"><h1>组件样式</h1>{message}
      <form method="get">
        <label>选择要编辑的组件<select name="target" onchange="this.form.submit()">{options}</select></label>
        <noscript><button type="submit" class="btn">打开组件</button></noscript>
      </form>
      <form method="post" enctype="multipart/form-data" id="style-editor">
        <input type="hidden" name="target" value="{target}">
        <input type="hidden" name="csrf" value="{csrf_token(req, 'components')}">
        {label_field}{fields}
        <label>上传图片或动图<input name="component_file" type="file" accept="image/png,image/jpeg,image/webp,image/gif"></label>
        {remove}{fit_field}
        <div class="edit-grid">
          <label>水平取景<input type="range" name="x" min="0" max="100" value="{x}"></label>
          <label>垂直取景<input type="range" name="y" min="0" max="100" value="{y}"></label>
          {zoom_field}
        </div>
        <div class="component-preview" id="component-preview" data-image="{render.esc(image)}"
             data-label="{preview_label}" data-target="{target}" aria-label="样式预览">
          <img alt="" hidden><span>{preview_label}</span>
        </div>
        <button class="btn" type="submit" data-style="component-save">保存样式</button>
        <button class="btn gray" type="submit" name="action" value="reset" formnovalidate data-style="component-reset">恢复默认</button>
      </form>
    </div>
    <script>
    (() => {{
      const form = document.getElementById('style-editor');
      const preview = document.getElementById('component-preview');
      const image = preview.querySelector('img');
      const label = preview.querySelector('span');
      let selected = '';
      function draw() {{
        const value = name => form.elements[name]?.value;
        const source = selected || (!form.elements.remove_image?.checked && preview.dataset.image);
        const position = value('x') + '% ' + value('y') + '%';
        preview.style.backgroundColor = value('background') || '';
        preview.style.color = value('text') || '';
        preview.style.borderRadius = value('radius') ? value('radius') + 'px' : '';
        label.textContent = value('label') || preview.dataset.label;
        image.hidden = !source;
        if (source && image.getAttribute('src') !== source) image.src = source;
        image.style.objectFit = value('fit') || 'cover';
        image.style.objectPosition = position;
        image.style.transformOrigin = position;
        image.style.transform = 'scale(' + (Number(value('zoom') || 100) / 100) + ')';
        preview.classList.toggle('with-card-image', Boolean(source && preview.dataset.target.includes('card')));
      }}
      form.elements.component_file.addEventListener('change', event => {{
        if (selected) URL.revokeObjectURL(selected);
        selected = event.target.files.length ? URL.createObjectURL(event.target.files[0]) : '';
        draw();
      }});
      form.addEventListener('input', draw);
      draw();
    }})();
    </script>"""
    return Response.html(admin_page("组件样式", body), status=400 if error else 200)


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
      <button data-style="music-save" class="btn">保存</button></form>
    <h1 style="margin-top:16px;">试听</h1>
    <audio controls src="{render.upload_url(cfg.get('file') or '')}" style="width:100%;"></audio></div>"""
    return Response.html(admin_page("音乐", body))
