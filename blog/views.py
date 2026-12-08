"""前台：首页/文章/分类/归档/自定义页面/静态资源(含HTTP Range支持)/favicon"""
import mimetypes
import os
import re
import time

from .server import route, Response
from . import db, render
from .charts import render_chart


def _page(title, body):
    pages = db.list_pages()
    nav_extra = "".join(f'<a href="/page/{render.esc(p["slug"])}">{render.esc(p["title"])}</a>'
                        for p in pages)
    return render.layout(title, body, db.get_json("theme", {}),
                         db.get_setting("site_title", "PurePy Blog"),
                         render.music_player(db.get_json("music", {})), nav_extra)


@route("/")
def index(req):
    posts = db.list_posts()[:8]
    cats = db.list_categories()
    chart = render_chart([{"label": c["name"], "value": c["count"]} for c in cats],
                         db.get_json("theme", {}).get("chart_type", "bar"))
    items = "".join(render.post_item(p) for p in posts) or \
        '<p class="meta">还没有文章，去后台发布第一篇吧。</p>'
    body = (f'<div class="card"><h1>📊 各分类文章数</h1>{chart}</div>'
            f'<div class="card"><h1>📝 最新文章</h1>{items}</div>')
    return Response.html(_page("首页", body))


@route("/post/<pid>")
def post_detail(req, pid):
    p = db.get_post(int(pid))
    if not p:
        return Response.html(_page("404", "<div class='card'><h1>文章不存在</h1></div>"), status=404)
    tags = "".join(f'<span class="tag">{render.esc(t.strip())}</span>'
                   for t in (p["tags"] or "").split(",") if t.strip())
    date = time.strftime("%Y-%m-%d %H:%M", time.localtime(p["created_at"]))
    body = f"""<div class="card"><h1>{render.esc(p['title'])}</h1>
      <p class="meta">{date} · {render.esc(p['category'] or '未分类')} · 👁 {p['views']} 次浏览</p>
      <div style="margin:8px 0 16px;">{tags}</div>
      <div style="line-height:1.9;">{render.md(p['content'])}</div></div>"""
    return Response.html(_page(p["title"], body))


@route("/category/<cid>")
def category(req, cid):
    posts = db.list_posts(category_id=int(cid))
    items = "".join(render.post_item(p) for p in posts) or '<p class="meta">该分类暂无文章</p>'
    return Response.html(_page("分类", f'<div class="card"><h1>🏷 分类文章</h1>{items}</div>'))


@route("/archive")
def archive(req):
    groups = {}
    for p in db.list_posts():
        ym = time.strftime("%Y年%m月", time.localtime(p["created_at"]))
        groups.setdefault(ym, []).append(p)
    body = "".join(f'<div class="card"><h1>{ym}</h1>{"".join(render.post_item(p) for p in ps)}</div>'
                   for ym, ps in groups.items()) or '<div class="card"><p class="meta">暂无文章</p></div>'
    return Response.html(_page("归档", body))


@route("/page/<slug>")
def custom_page(req, slug):
    p = db.get_page(slug)
    if not p:
        return Response.html(_page("404", "<div class='card'><h1>页面不存在</h1></div>"), status=404)
    body = (f'<div class="card"><h1>{render.esc(p["title"])}</h1>'
            f'<div style="line-height:1.9;">{render.md(p["content"])}</div></div>')
    return Response.html(_page(p["title"], body))


@route("/uploads/<name>")
def uploads(req, name):
    """音频等上传文件服务，支持 HTTP Range（音频进度条可拖动）"""
    path = os.path.join(db.UPLOAD_DIR, os.path.basename(name))  # basename 防目录穿越
    if not os.path.isfile(path):
        return Response.html("not found", status=404)
    size = os.path.getsize(path)
    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
    rng = req.headers.get("Range")
    if rng:
        m = re.match(r"bytes=(\d*)-(\d*)", rng)
        start = int(m.group(1) or 0)
        end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
        with open(path, "rb") as f:
            f.seek(start)
            chunk = f.read(end - start + 1)
        return Response(chunk, status=206, content_type=ctype,
                        headers=[("Content-Range", f"bytes {start}-{end}/{size}"),
                                 ("Accept-Ranges", "bytes")])
    with open(path, "rb") as f:
        return Response(f.read(), content_type=ctype, headers=[("Accept-Ranges", "bytes")])


@route("/favicon.ico")
def favicon(req):
    """连 favicon 都由 Python 生成（emoji SVG）"""
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
           "<text y='.9em' font-size='90'>🐍</text></svg>")
    return Response(svg, content_type="image/svg+xml")
