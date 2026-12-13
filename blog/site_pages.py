"""Homepage and archive content shared by the public site and editor."""
import time

from . import db, render
from .charts import render_chart

HOME = {
    "title": "首页", "intro_title": "欢迎", "intro": "", "chart_title": "📊 各分类文章数",
    "posts_title": "📝 最新文章", "empty": "还没有文章，去后台发布第一篇吧。",
    "limit": 8, "chart": True, "posts": True, "order": "chart", "pin": "",
}
ARCHIVE = {"title": "归档", "intro": "", "list_title": "全部文章", "empty": "暂无文章",
           "group": "month", "order": "newest"}


def settings(name):
    defaults = HOME if name == "home" else ARCHIVE
    return dict(defaults, **db.get_json(name + "_page", {}))


def card(key, title, content):
    return f'<section class="card" data-style="{key}"><h1>{render.esc(title)}</h1>{content}</section>'


def post_items(posts, editing=False):
    return "".join(render.post_item(post, editing=editing) for post in posts)


def home_content(config, editing=False):
    sections = []
    if config["intro"]:
        sections.append(card("home-intro", config["intro_title"], render.md(config["intro"])))
    blocks = {}
    if config["chart"]:
        data = [{"label": category["name"], "value": category["count"]} for category in db.list_categories()]
        chart = render_chart(data, db.get_json("theme", {}).get("chart_type", "bar"))
        blocks["chart"] = card("home-chart", config["chart_title"], chart)
    if config["posts"]:
        posts = db.list_posts()
        pinned = config["pin"]
        if pinned:
            posts.sort(key=lambda post: str(post["id"]) != pinned)
        items = post_items(posts[:config["limit"]], editing) or f'<p class="meta">{render.esc(config["empty"])}</p>'
        blocks["posts"] = card("home-posts", config["posts_title"], items)
    order = ("posts", "chart") if config["order"] == "posts" else ("chart", "posts")
    return "".join(sections + [blocks[key] for key in order if key in blocks])


def archive_content(config, editing=False):
    result = []
    if config["intro"]:
        result.append(card("archive-intro", config["title"], render.md(config["intro"])))
    posts = db.list_posts()
    if config["order"] == "oldest":
        posts.reverse()
    groups = {}
    date_format = "%Y年" if config["group"] == "year" else "%Y年%m月"
    for post in posts:
        if config["group"] == "flat":
            heading = config["list_title"]
        elif config["group"] == "category":
            heading = post["category"] or "未分类"
        else:
            heading = time.strftime(date_format, time.localtime(post["created_at"]))
        groups.setdefault(heading, []).append(post)
    if not groups:
        result.append(card("archive-card", config["list_title"], f'<p class="meta">{render.esc(config["empty"])}</p>'))
    result.extend(card("archive-card", heading, post_items(items, editing)) for heading, items in groups.items())
    return "".join(result)
