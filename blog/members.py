"""QQ email membership and owner controls."""
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import time
from contextlib import contextmanager
from email.message import EmailMessage
from urllib.parse import unquote, urlencode

from . import db, render
from .admin import admin_page, csrf_token, logged_in, login_required
from .server import Response, route

OPEN = {"/login", "/register", "/reset", "/favicon.ico"}
EMAIL = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}@qq\.com")


@contextmanager
def database():
    connection = db.connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init():
    with database() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS members (
            id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
            state TEXT NOT NULL, created INTEGER NOT NULL, last_login INTEGER, expires INTEGER
        );
        CREATE TABLE IF NOT EXISTS member_sessions (
            token TEXT PRIMARY KEY, member_id INTEGER NOT NULL, expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS member_codes (
            email TEXT NOT NULL, purpose TEXT NOT NULL, digest TEXT NOT NULL,
            expires INTEGER NOT NULL, tries INTEGER NOT NULL, PRIMARY KEY(email,purpose)
        );
        CREATE TABLE IF NOT EXISTS member_limits (
            bucket TEXT NOT NULL, slot INTEGER NOT NULL, count INTEGER NOT NULL,
            PRIMARY KEY(bucket,slot)
        );
        """)


def settings():
    return dict({"private": True, "registration": True, "approval": False}, **db.get_json("membership", {}))


def secret(name):
    path = os.path.join(db.DATA_DIR, name + ".secret")
    try:
        with open(path, encoding="utf-8") as file:
            return file.read()
    except FileNotFoundError:
        return ""


def save_secret(name, value):
    import tempfile
    fd, path = tempfile.mkstemp(dir=db.DATA_DIR, prefix=".private-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(value)
        os.replace(path, os.path.join(db.DATA_DIR, name + ".secret"))
    finally:
        if os.path.exists(path):
            os.unlink(path)


def hash_password(password, salt=None):
    salt = bytes.fromhex(salt) if salt else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)
    return salt.hex() + "$" + digest.hex()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def member(req):
    token = req.cookies.get("ppb_member")
    if not token:
        return None
    now = int(time.time())
    return db.query("""SELECT m.* FROM members m JOIN member_sessions s ON m.id=s.member_id
                       WHERE s.token=? AND s.expires>? AND m.state='active'
                       AND (m.expires IS NULL OR m.expires>?)""", (digest(token), now, now), one=True)


def gate(req):
    if (req.path in OPEN or req.path == "/admin" or req.path.startswith("/admin/")
            or req.path == "/api/ai" or not settings()["private"] or logged_in(req) or member(req)):
        return None
    if req.path.startswith("/uploads/"):
        return Response.html("Unauthorized", status=401)
    return Response.redirect("/login?" + urlencode({"next": req.path}))


def limit(bucket, maximum, seconds):
    slot = int(time.time()) // seconds
    with database() as conn:
        conn.execute("INSERT OR IGNORE INTO member_limits VALUES(?,?,0)", (bucket, slot))
        changed = conn.execute("""UPDATE member_limits SET count=count+1
                                  WHERE bucket=? AND slot=? AND count<?""", (bucket, slot, maximum))
        return changed.rowcount == 1


def safe_next(value):
    return value if re.fullmatch(r"/(?:[a-zA-Z0-9_./%~-]*)", value or "") and not unquote(value).startswith("//") and chr(92) not in unquote(value) and not any(ord(ch) < 32 for ch in unquote(value)) else "/"


def public_page(title, form, notice=""):
    status = f'<p role="status">{render.esc(notice)}</p>' if notice else ""
    return Response.html(render.layout(title, f"""<div class="card" style="max-width:500px;margin:auto">
    <h1>{title}</h1>{status}{form}
    <p><a href="/login">登录</a> · <a href="/register">注册</a> · <a href="/reset">找回密码</a> · <a href="/admin">站主管理</a></p>
    </div>""", {}, db.get_setting("site_title", "PurePy Blog"), admin_interface=True, show_background_video=False))


@route("/login", methods=("GET","POST"))
def login(req):
    destination = safe_next((req.form if req.method == "POST" else req.query).get("next"))
    error = ""
    if req.method == "POST":
        email = req.form.get("email", "").strip().lower()
        password = req.form.get("password", "")
        ip = visitor_ip(req)
        if limit("login:" + ip, 30, 600) and len(password) <= 256:
            account = db.query("SELECT * FROM members WHERE email=?", (email,), one=True)
            now = int(time.time())
            if account and account["state"] == "active" and (not account["expires"] or account["expires"] > now):
                computed = hash_password(password, account["password"].split("$")[0])
                if hmac.compare_digest(computed, account["password"]):
                    token = secrets.token_urlsafe(32)
                    with database() as conn:
                        result = conn.execute("UPDATE members SET last_login=? WHERE id=? AND state='active' AND password=?",
                                              (now, account["id"], account["password"]))
                        if result.rowcount:
                            conn.execute("INSERT INTO member_sessions VALUES(?,?,?)", (digest(token), account["id"], now+86400*7))
                            response = Response.redirect(destination)
                            response.headers.append(("Set-Cookie", "ppb_member={}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800".format(token)))
                            return response
        error = "邮箱或密码有误，账号尚未开通，或尝试次数过多。"
    if req.method == "GET" and req.query.get("registered") == "1":
        error = "注册成功，请登录。"
    return public_page("会员登录", f"""<form method="post"><input type="hidden" name="next" value="{render.esc(destination)}">
      <label>QQ 邮箱<input name="email" type="email" required autocomplete="username"></label>
      <label>密码<input name="password" type="password" required autocomplete="current-password"></label>
      <button class="btn">登录</button></form>""", error)


@route("/member/logout", methods=("POST",))
def logout(req):
    db.query("DELETE FROM member_sessions WHERE token=?", (digest(req.cookies.get("ppb_member", "")),))
    response = Response.redirect("/login")
    response.headers.append(("Set-Cookie","ppb_member=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"))
    return response


def mail(address, text):
    sender = db.get_setting("qq_sender", "")
    auth = secret("qq-smtp")
    if not sender or not auth:
        raise ValueError("站点暂未配置邮件，请联系管理员。")
    message = EmailMessage()
    message["Subject"] = "PurePyBlog 邮箱验证"
    message["From"], message["To"] = sender, address
    message.set_content(text)
    with smtplib.SMTP_SSL("smtp.qq.com", 465, context=ssl.create_default_context(), timeout=8) as smtp:
        smtp.login(sender, auth)
        smtp.send_message(message)


def issue(req, email, purpose):
    ip = visitor_ip(req)
    if not limit("mail-ip:" + ip, 12, 3600) or not limit("mail:" + email, 2, 600):
        return "发送过于频繁，请稍后重试。"
    exists = db.query("SELECT id FROM members WHERE email=?", (email,), one=True)
    if (purpose == "register" and exists) or (purpose == "reset" and not exists):
        return "如该邮箱符合条件，验证码会发送至邮箱。"
    code = "{:06d}".format(secrets.randbelow(1000000))
    try:
        mail(email, "验证码为 {}，10 分钟内有效。".format(code))
    except ValueError as err:
        return str(err)
    except (OSError, smtplib.SMTPException):
        return "邮件发送失败，请稍后重试或联系管理员。"
    nonce = secrets.token_hex(16)
    db.query("INSERT OR REPLACE INTO member_codes VALUES(?,?,?,?,?)",
             (email, purpose, nonce+"$"+digest(nonce+code), int(time.time())+600, 0))
    return "如该邮箱符合条件，验证码会发送至邮箱。"


def confirm(email, purpose, code, password, approval):
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM member_codes WHERE email=? AND purpose=?", (email,purpose)).fetchone()
        if not row or row["tries"] >= 5 or row["expires"] < time.time():
            return "验证码失效，请重新发送。"
        nonce, expected = row["digest"].split("$")
        if not hmac.compare_digest(digest(nonce+code), expected):
            conn.execute("UPDATE member_codes SET tries=tries+1 WHERE email=? AND purpose=?", (email,purpose))
            return "验证码错误。"
        conn.execute("DELETE FROM member_codes WHERE email=? AND purpose=?", (email,purpose))
        if purpose == "register":
            inserted = conn.execute("INSERT OR IGNORE INTO members(email,password,state,created) VALUES(?,?,?,?)",
                         (email,hash_password(password),"pending" if approval else "active",int(time.time())))
            if not inserted.rowcount:
                return "该邮箱已注册，请登录或找回密码。"
            if approval:
                return "邮箱验证完成，请等待管理员审核。"
            return None
        conn.execute("UPDATE members SET password=? WHERE email=?", (hash_password(password),email))
        conn.execute("DELETE FROM member_sessions WHERE member_id=(SELECT id FROM members WHERE email=?)",(email,))
        return "密码已重置，可以登录。"


@route("/register", methods=("GET","POST"))
def register(req):
    return verify_form(req, "register")


@route("/reset", methods=("GET","POST"))
def reset(req):
    return verify_form(req, "reset")


def verify_form(req, purpose):
    config = settings()
    title = "注册会员" if purpose == "register" else "找回密码"
    if purpose == "register" and not config["registration"]:
        return public_page(title, "", "当前暂停注册。")
    email = req.form.get("email", "").strip().lower()
    notice = ""
    if req.method == "POST":
        password, code = req.form.get("password",""), req.form.get("code","").strip()
        if not EMAIL.fullmatch(email):
            notice = "请输入 @qq.com 邮箱。"
        elif req.form.get("action") == "send":
            notice = issue(req, email, purpose)
        elif not re.fullmatch(r"[0-9]{6}",code) or not 8 <= len(password) <= 256:
            notice = "请输入 6 位验证码和至少 8 位的会员密码。"
        else:
            notice = confirm(email, purpose, code, password, config["approval"])
            if notice is None:
                return Response(b"", status=303, headers=[("Location", "/login?registered=1")])
    return public_page(title, f"""<form method="post">
      <label>QQ 邮箱<input type="email" name="email" value="{render.esc(email)}" required></label>
      <button class="btn gray" name="action" value="send" formnovalidate>发送验证码</button>
      <label>验证码<input name="code" inputmode="numeric" maxlength="6"></label>
      <label>密码<input name="password" type="password" autocomplete="new-password" minlength="8"></label>
      <button class="btn" name="action" value="verify">提交验证</button></form>""", notice)

def visitor_ip(req):
    peer = req.handler.client_address[0]
    if peer in ("127.0.0.1", "::1"):
        return req.headers.get("X-Real-IP", peer)
    return peer


def secure_config(req):
    return req.handler.client_address[0] in ("127.0.0.1", "::1") and not req.headers.get("X-Real-IP")


def create_test():
    email = "trial-" + secrets.token_hex(6) + "@qq.com"
    password = secrets.token_urlsafe(15)
    now = int(time.time())
    db.query("INSERT INTO members(email,password,state,created,expires) VALUES(?,?,?,?,?)",
             (email, hash_password(password), "active", now, now+86400))
    return email, password


@route("/admin/members", methods=("GET","POST"))
@login_required
def manage(req):
    config = settings()
    notice = ""
    if req.method == "POST":
        if not hmac.compare_digest(req.form.get("csrf","").encode(),csrf_token(req,"members").encode()):
            return Response.html("Forbidden",status=403)
        action = req.form.get("action","")
        if action == "settings":
            config = {key:req.form.get(key)=="on" for key in ("private","registration","approval")}
            db.set_setting("membership", json.dumps(config))
        elif action == "smtp":
            address = req.form.get("sender","").strip().lower()
            auth = req.form.get("authorization","").strip()
            if len(auth)>256:
                auth = ""
            if not secure_config(req) or not EMAIL.fullmatch(address):
                notice = "请通过本机 SSH 隧道配置，并输入有效 QQ 发件邮箱。"
            else:
                if auth:
                    save_secret("qq-smtp",auth)
                db.set_setting("qq_sender",address)
        elif action == "mail_test":
            recipient = req.form.get("recipient","").strip().lower()
            if not EMAIL.fullmatch(recipient):
                notice = "请输入你的测试 QQ 邮箱。"
            else:
                try:
                    mail(recipient,"PurePyBlog 测试邮件。")
                    notice = "邮件已提交给 QQ 邮箱，请检查收件箱。"
                except (ValueError, OSError, smtplib.SMTPException):
                    notice = "发送失败，请检查授权码和 SMTP 连通性。"
        elif action == "password":
            password = req.form.get("new_password", "")
            target = req.form.get("id", "")
            if not re.fullmatch(r"[0-9]{1,18}", target):
                notice = "会员编号无效。"
            elif not 1 <= len(password) <= 256 or password != req.form.get("confirm_password"):
                notice = "请填写两次一致的新密码（1 至 256 个字符）。"
            else:
                hashed = hash_password(password)
                with database() as conn:
                    changed = conn.execute("UPDATE members SET password=? WHERE id=?", (hashed, target))
                    if changed.rowcount:
                        conn.execute("DELETE FROM member_sessions WHERE member_id=?", (target,))
                        conn.execute("DELETE FROM member_codes WHERE purpose='reset' AND email=(SELECT email FROM members WHERE id=?)", (target,))
                        return Response.redirect("/admin/members?changed=" + target)
                    notice = "未找到该会员。"
        elif action == "trial":
            email,password = create_test()
            notice = "24 小时测试账号 {}，密码 {}。".format(email,password)
        elif action in ("activate","disable","revoke") and req.form.get("id","").isdigit():
            identifier = req.form["id"]
            with database() as conn:
                if action != "revoke":
                    conn.execute("UPDATE members SET state=? WHERE id=?",("active" if action=="activate" else "disabled",identifier))
                if action != "activate":
                    conn.execute("DELETE FROM member_sessions WHERE member_id=?",(identifier,))
    if req.method == "GET" and req.query.get("changed","").isdigit():
        notice = "会员密码已更新，原有登录会话已退出。"
    csrf = csrf_token(req,"members")
    search = req.query.get("q","")[:100]
    rows = db.query("""SELECT m.*, (SELECT COUNT(*) FROM member_sessions s WHERE s.member_id=m.id
                       AND s.expires>?) AS sessions FROM members m WHERE m.email LIKE ? ORDER BY m.id DESC LIMIT 100""",
                    (int(time.time()),"%"+search+"%"))
    table = ""
    for row in rows:
        date = time.strftime("%Y-%m-%d %H:%M",time.localtime(row["last_login"])) if row["last_login"] else "—"
        state = {"active":"已开通","pending":"待审核","disabled":"已停用"}[row["state"]]
        if row["expires"]:
            state += "（测试）" if row["expires"]>time.time() else "（已过期）"
        table += f"""<tr><td>{render.esc(row['email'])}</td><td>{state}</td><td>{date}</td><td>{row['sessions']}</td>
        <td><form method="post"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{row['id']}">
          <button name="action" value="activate">开通</button><button name="action" value="disable">停用</button>
          <button name="action" value="revoke">强制退出</button></form>
          <details><summary style="cursor:pointer;color:#3348a0">修改密码</summary>
          <form method="post" style="min-width:210px">
          <input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{row['id']}">
          <input type="hidden" name="action" value="password">
          <strong>{render.esc(row['email'])}</strong>
          <label>新密码<input type="password" name="new_password" autocomplete="new-password" maxlength="256" required></label>
          <label>确认新密码<input type="password" name="confirm_password" autocomplete="new-password" maxlength="256" required></label>
          <button class="btn">保存并退出该会员的所有会话</button></form></details></td></tr>"""
    checks = "".join(f'<label><input style="width:auto" type="checkbox" name="{key}" {"checked" if config[key] else ""}> {label}</label> '
                     for key,label in (("private","全站会员访问"),("registration","开放注册"),("approval","人工审核")))
    secured = secure_config(req)
    locked = "" if secured else " disabled"
    credential_note = ('<p role="status">当前通过 SSH 隧道访问，可以输入授权码。</p>' if secured else
        '<p role="status">公网 HTTP 页面上的 SMTP 授权码输入框已锁定。'
        '打开 <a href="http://127.0.0.1:18080/admin/members">本机加密配置入口</a>（需先建立 SSH 隧道）。</p>')
    status = "已配置" if secret("qq-smtp") else "待配置"
    form = f"""<div class="card"><h1>会员管理</h1><p role="status">{render.esc(notice)}</p>
    <form method="post"><input type="hidden" name="csrf" value="{csrf}">{checks}<button class="btn" name="action" value="settings">保存</button>
    <button class="btn gray" name="action" value="trial">生成 24 小时测试账号</button></form>
    <form method="get"><label>搜索邮件<input name="q" value="{render.esc(search)}"></label><button class="btn">搜索</button></form>
    <div style="overflow:auto"><table><tr><th>邮箱</th><th>状态</th><th>最近登录</th><th>会话</th><th>操作</th></tr>{table}</table></div></div>
    <div class="card"><h2>QQ 邮件</h2>{credential_note}<p>SMTP 授权码：{status}</p>
    <form method="post"><input type="hidden" name="csrf" value="{csrf}"><label>发件邮箱<input name="sender" type="email" value="{render.esc(db.get_setting('qq_sender',''))}"></label>
      <label>SMTP 授权码<input name="authorization"{locked} type="password" autocomplete="off" placeholder="留空保留当前授权码"></label>
      <button class="btn" name="action" value="smtp">保存邮件配置</button></form>
    <form method="post"><input type="hidden" name="csrf" value="{csrf}"><label>测试收件邮箱<input name="recipient" type="email" required></label>
      <button class="btn" name="action" value="mail_test">发送测试邮件</button></form></div>"""
    response = Response.html(admin_page("会员管理",form))
    response.headers.append(("Cache-Control","no-store"))
    return response
