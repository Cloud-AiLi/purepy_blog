"""前台：首页/文章/分类/归档/自定义页面/静态资源(含HTTP Range支持)/favicon"""
import mimetypes
import os
import re
import time
from urllib.parse import unquote

from .server import route, Response, FileResponse
from . import ai, db, members, render, site_pages
from .admin import logged_in


def _page(req, title, body):
    config = ai.settings()
    administrator = logged_in(req)
    account = members.member(req)
    can_chat = administrator or (account and config["audience"] == "everyone")
    ai_html = ai.widget(config) if config["enabled"] and can_chat else ""
    pages = db.list_pages()
    nav_extra = "".join(f'<a data-style="nav-page-{p["id"]}" href="/page/{render.esc(p["slug"])}">{render.esc(p["title"])}</a>'
                        for p in pages)
    if account:
        nav_extra += ('<form method="post" action="/member/logout" style="display:inline">'
                      '<button class="btn gray" type="submit">退出登录</button></form>')
    return render.layout(title, body, db.get_json("theme", {}),
                         db.get_setting("site_title", "PurePy Blog"),
                         render.music_player(db.get_json("music", {})), nav_extra, ai_html=ai_html)


@route("/")
def index(req):
    config = site_pages.settings("home")
    return Response.html(_page(req, config["title"], site_pages.home_content(config)))


@route("/post/<pid>")
def post_detail(req, pid):
    p = db.get_post(int(pid))
    if not p:
        return Response.html(_page(req, "404", "<div class='card'><h1>文章不存在</h1></div>"), status=404)
    tags = "".join(f'<span class="tag">{render.esc(t.strip())}</span>'
                   for t in (p["tags"] or "").split(",") if t.strip())
    date = time.strftime("%Y-%m-%d %H:%M", time.localtime(p["created_at"]))
    body = f"""<div class="card" data-style="post-card"><h1>{render.esc(p['title'])}</h1>
      <p class="meta">{date} · {render.esc(p['category'] or '未分类')} · 👁 {p['views']} 次浏览</p>
      <div style="margin:8px 0 16px;">{tags}</div>
      <div style="line-height:1.9;">{render.md(p['content'])}</div></div>"""
    return Response.html(_page(req, p["title"], body))


@route("/category/<cid>")
def category(req, cid):
    posts = db.list_posts(category_id=int(cid))
    items = "".join(render.post_item(p) for p in posts) or '<p class="meta">该分类暂无文章</p>'
    return Response.html(_page(req, "分类", f'<div class="card" data-style="category-card"><h1>🏷 分类文章</h1>{items}</div>'))


@route("/archive")
def archive(req):
    config = site_pages.settings("archive")
    return Response.html(_page(req, config["title"], site_pages.archive_content(config)))


@route("/page/<slug>")
def custom_page(req, slug):
    p = db.get_page(slug)
    if not p:
        return Response.html(_page(req, "404", "<div class='card'><h1>页面不存在</h1></div>"), status=404)
    body = (f'<div class="card" data-style="page-card-{p["id"]}"><h1>{render.esc(p["title"])}</h1>'
            f'<div style="line-height:1.9;">{render.md(p["content"])}</div></div>')
    return Response.html(_page(req, p["title"], body))


@route("/uploads/<name>")
def uploads(req, name):
    """音频等上传文件服务，支持 HTTP Range（音频进度条可拖动）"""
    name = unquote(name)
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
        return Response.html("not found", status=404)
    path = os.path.join(db.UPLOAD_DIR, name)
    if not os.path.isfile(path):
        return Response.html("not found", status=404)
    suffix = os.path.splitext(name)[1].lower()
    media_types = {".webp": "image/webp", ".mp4": "video/mp4", ".webm": "video/webm"}
    ctype = media_types.get(suffix) or mimetypes.guess_type(path)[0] or "application/octet-stream"
    headers = [("Accept-Ranges", "bytes")]
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", req.headers.get("Range", ""))
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        if not match or not any(match.groups()):
            if ctype.startswith("video/"):
                return FileResponse(path, 0, size, content_type=ctype, headers=headers)
            return Response(f.read(), content_type=ctype, headers=headers)
        first, last = match.groups()
        if first:
            start = int(first)
            end = min(int(last), size - 1) if last else size - 1
        else:
            start = max(size - int(last), 0)
            end = size - 1

        if start > end:
            return Response(status=416, content_type=ctype,
                            headers=headers + [("Content-Range", f"bytes */{size}")])

        headers.append(("Content-Range", f"bytes {start}-{end}/{size}"))
        length = end - start + 1
        if ctype.startswith("video/"):
            return FileResponse(path, start, length, status=206, content_type=ctype, headers=headers)
        f.seek(start)
        return Response(f.read(length), status=206, content_type=ctype, headers=headers)


@route("/favicon.ico")
def favicon(req):
    """连 favicon 都由 Python 生成（emoji SVG）"""
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
           "<text y='.9em' font-size='90'>🐍</text></svg>")
    return Response(svg, content_type="image/svg+xml")
