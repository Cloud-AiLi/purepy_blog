"""Editable appearance settings for individual blog components."""
import re

from . import db

IMAGE_NAME = re.compile(r"background-[0-9a-f]{32}\.(?:png|jpg|webp|gif)")
TARGETS = {
    "site-background": ("全站背景取景", False),
    "site-header": ("站点页眉", False),
    "card-default": ("通用内容卡片", False),
    "home-intro": ("首页介绍卡片", False),
    "archive-intro": ("归档介绍卡片", False),
    "nav-edit-home": ("后台导航 · 首页", True),
    "nav-edit-archive": ("后台导航 · 归档", True),
    "home-chart": ("首页分类图表卡片", False),
    "home-posts": ("首页最新文章卡片", False),
    "post-card": ("文章详情卡片", False),
    "category-card": ("分类页卡片", False),
    "archive-card": ("归档页卡片", False),
    "music-player": ("音乐播放器外框", False),
    "post-link": ("文章标题链接", False),
    "nav-home": ("导航 · 首页", True),
    "nav-archive": ("导航 · 归档", True),
    "nav-admin": ("导航 · 管理", True),
    "nav-dashboard": ("后台导航 · 概览", True),
    "nav-posts": ("后台导航 · 文章", True),
    "nav-categories": ("后台导航 · 分类", True),
    "nav-pages": ("后台导航 · 页面", True),
    "nav-appearance": ("后台导航 · 外观", True),
    "nav-components": ("后台导航 · 组件样式", True),
    "nav-ai": ("AI 助手", True),
    "ai-save": ("AI 保存", True),
    "nav-music": ("后台导航 · 音乐", True),
    "nav-password": ("后台导航 · 修改密码", True),
    "nav-logout": ("后台导航 · 退出", True),
    "login": ("按钮 · 登录", True),
    "post-new": ("按钮 · 写文章", True),
    "post-edit": ("按钮 · 编辑文章", True),
    "post-delete": ("按钮 · 删除文章", True),
    "post-save": ("按钮 · 保存文章", True),
    "category-add": ("按钮 · 添加分类", True),
    "category-delete": ("按钮 · 删除分类", True),
    "page-new": ("按钮 · 创建页面", True),
    "page-edit": ("按钮 · 编辑页面", True),
    "page-delete": ("按钮 · 删除页面", True),
    "page-save": ("按钮 · 保存页面", True),
    "background-upload": ("按钮 · 上传背景", True),
    "appearance-save": ("按钮 · 保存外观", True),
    "components-open": ("按钮 · 编辑各组件", True),
    "component-save": ("按钮 · 保存组件样式", True),
    "component-reset": ("按钮 · 恢复组件默认样式", True),
    "music-save": ("按钮 · 保存音乐", True),
    "password-save": ("按钮 · 更新密码", True),
}
PRESETS = {"classic": "经典紫", "ocean": "海岸蓝", "forest": "松林绿", "sunset": "落日橙"}


def targets():
    result = dict(TARGETS, **{
        "preset-" + name: ("主题预设 · " + label, True) for name, label in PRESETS.items()
    })
    for page in db.list_pages():
        result["nav-page-{}".format(page["id"])] = ("导航 · " + page["title"], True)
        result["page-card-{}".format(page["id"])] = ("页面卡片 · " + page["title"], False)
    return result


def number(raw, default, minimum=0, maximum=100):
    value = str(raw)
    if not re.fullmatch(r"[0-9]{1,3}", value):
        return default
    return min(max(int(value), minimum), maximum)


def color(raw):
    return raw if re.fullmatch(r"#[0-9a-fA-F]{6}", raw or "") else ""


def framing(style):
    return number(style.get("x"), 50), number(style.get("y"), 50), number(style.get("zoom"), 100, 100, 300)


def image_settings(style):
    if style.get("fit") == "contain":
        return "contain"
    return "cover"


def css(settings, admin_interface=False):
    rules = []
    for key, style in settings.items():
        if not re.fullmatch(r"[a-z][a-z0-9-]*", key) or key == "site-background":
            continue
        selector = '[data-style="{}"]'.format(key)
        if key == "card-default":
            selector = ".card"
        is_card = key == "card-default" or key == "site-header" or key.endswith("-card") or key.startswith("page-card-") or key in ("home-intro", "home-chart", "home-posts", "archive-intro")
        if admin_interface and is_card:
            continue
        properties = []
        for name, field in (("background-color", "background"), ("color", "text")):
            value = color(style.get(field))
            if value:
                properties.append("{}:{} !important".format(name, value))
        radius = number(style.get("radius"), None, 0, 60)
        if radius is not None:
            properties.append("border-radius:{}px !important".format(radius))
        filename = style.get("image", "")
        if IMAGE_NAME.fullmatch(filename):
            x, y, _ = framing(style)
            overlay = "linear-gradient(#ffffffd9,#ffffffd9)," if is_card else ""
            properties.extend(("background-image:{}url('/uploads/{}') !important".format(overlay, filename),
                               "background-position:{}% {}% !important".format(x, y),
                               "background-size:{} !important".format(image_settings(style)),
                               "background-repeat:no-repeat"))
        if is_card:
            properties = [prop for prop in properties if not prop.startswith("color:")]
        if key.startswith("nav-") and properties:
            properties.append("display:inline-block;padding:6px 12px")
        if properties:
            rules.append((key != "card-default", "{}{{{};}}".format(selector, ";".join(properties))))
    return "\n".join(rule for _, rule in sorted(rules, key=lambda item: item[0]))
