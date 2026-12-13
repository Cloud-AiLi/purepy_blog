"""渲染引擎：全站无 .html/.css/.js 文件，所有标记与样式由 Python 字符串运行时生成。
自带极简 Markdown 渲染器（先 html.escape 转义再替换，天然防 XSS）。"""
import html
import json
import re
from urllib.parse import quote, urlsplit

from . import db, styles


def esc(s):
    return html.escape(str(s or ""))


def md(text):
    """极简 Markdown：# 标题 / **粗体** / `代码` / - 列表"""
    text = esc(text)
    blocks = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if line.startswith("### "):
            blocks.append(f"<h3>{line[4:]}</h3>")
        elif line.startswith("## "):
            blocks.append(f"<h2>{line[3:]}</h2>")
        elif line.startswith("# "):
            blocks.append(f"<h1>{line[2:]}</h1>")
        elif line.startswith("- "):
            blocks.append(f"<li style='margin-left:20px;'>{line[2:]}</li>")
        else:
            blocks.append(f"<p style='margin:8px 0;'>{line}</p>")
    out = "\n".join(blocks)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"`(.+?)`",
                 r"<code style='background:#edf2f7;padding:2px 6px;border-radius:4px;'>\1</code>", out)
    return out


DEFAULT_BACKGROUND = "linear-gradient(135deg,#667eea,#764ba2)"
BUTTON_DEFAULTS = {
    "button_bg": "#4c51bf", "button_text": "#ffffff", "button_secondary": "#526177",
    "button_radius": "8",
}


def button_options(theme):
    options = {}
    for key in ("button_bg", "button_text", "button_secondary"):
        color = theme.get(key, "")
        options[key] = color if re.fullmatch(r"#[0-9a-fA-F]{6}", str(color)) else BUTTON_DEFAULTS[key]
    radius = str(theme.get("button_radius", "8"))
    options["button_radius"] = radius if re.fullmatch(r"[0-9]{1,2}", radius) and int(radius) <= 32 else "8"
    return options


def background_value(kind, value):
    if not value or len(value) > 2048:
        return ""
    if kind == "color" and re.fullmatch(r"(?:#[0-9a-fA-F]{3,8}|[a-zA-Z]+|(?:rgb|hsl)a?\([0-9.,% /+-]+\))", value):
        return value
    if kind == "gradient" and re.fullmatch(r"(?:repeating-)?(?:linear|radial|conic)-gradient\([a-zA-Z0-9#(),.% /+-]+\)", value):
        return value
    if kind == "image":
        try:
            url = urlsplit(value)
        except ValueError:
            return ""
        if ((url.scheme in ("https", "http") and url.netloc) or
                (not url.scheme and not url.netloc and value.startswith("/") and not value.startswith("//"))):
            return value
    return ""


def site_image_url(theme):
    kind = theme.get("bg_type")
    if kind == "upload" and styles.IMAGE_NAME.fullmatch(theme.get("bg_upload", "")):
        return upload_url(theme["bg_upload"])
    if kind == "image":
        return background_value(kind, theme.get("bg_value", ""))
    return ""


def cropped_background(theme, settings):
    if not settings:
        return ""
    filename = settings.get("image", "")
    source = upload_url(filename) if styles.IMAGE_NAME.fullmatch(filename) else site_image_url(theme)
    if not source:
        return ""
    x, y, zoom = styles.framing(settings)
    position = f"{x}% {y}%"
    return (f'<div class="cropped-background" aria-hidden="true"><img src="{esc(source)}" alt="" '
            f'style="object-position:{position};transform-origin:{position};transform:scale({zoom / 100})"></div>')


def background_css(theme):
    kind = theme.get("bg_type")
    if kind == "upload" and re.fullmatch(r"background-[0-9a-f]{32}\.(?:png|jpg|webp|gif)", theme.get("bg_upload", "")):
        return f"background:#e2e8f0 url('{upload_url(theme['bg_upload'])}') center/cover no-repeat fixed;"
    value = background_value(kind, theme.get("bg_value", ""))
    if kind == "color" and value:
        return f"background-color:{value};"
    if kind == "image" and value:
        url = quote(value, safe=":/?#[]@!$&*+,;=%-._~")
        return f"background:#e2e8f0 url('{url}') center/cover no-repeat fixed;"
    return f"background:{value or DEFAULT_BACKGROUND};background-attachment:fixed;"


def background_video(theme, preview=False):
    filename = theme.get("bg_upload", "")
    if theme.get("bg_type") != "upload" or not re.fullmatch(r"background-[0-9a-f]{32}\.(?:mp4|webm)", filename):
        return ""
    url = upload_url(filename)
    if preview:
        return (f'<video class="background-preview" controls muted playsinline preload="metadata" '
                f'aria-label="背景视频预览" src="{url}"></video>')
    return (f'<video class="background-video" muted loop playsinline preload="none" '
            f'aria-hidden="true" data-src="{url}"></video>'
            '<script>(()=>{'
            'const video=document.currentScript.previousElementSibling;'
            'const reduce=matchMedia("(prefers-reduced-motion: reduce)");'
            'function update(){'
            'if(reduce.matches){video.pause();return;}'
            'if(!video.src)video.src=video.dataset.src;'
            'video.play().catch(()=>{});'
            '}'
            'if(reduce.addEventListener)reduce.addEventListener("change",update);'
            'update();'
            '})();</script>')


def build_css(theme):
    """整站 CSS 由 Python f-string 生成"""
    bg = background_css(theme)
    buttons = button_options(theme)
    return f"""
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    body {{ {bg} color:#2d3748; font-family:"PingFang SC","Microsoft YaHei",sans-serif; min-height:100vh; }}
    .background-video {{ position:fixed;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none; }}
    .cropped-background {{ position:fixed;inset:0;overflow:hidden;pointer-events:none; }}
    .cropped-background img {{ width:100%;height:100%;object-fit:cover; }}
    .edit-grid {{ display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px; }}
    .component-preview {{ display:grid;place-items:center;position:relative;overflow:hidden;
                         min-height:120px;margin:12px 0;background:#edf2f7;border-radius:10px; }}
    .component-preview img {{ position:absolute;inset:0;width:100%;height:100%; }}
    .component-preview span {{ position:relative;z-index:1; }}
    .component-preview.with-card-image::after {{ content:"";position:absolute;inset:0;background:#ffffffd9; }}
    .admin-interface .wrap {{ max-width:960px; }}
    .admin-interface .card {{ background:#fff;color:#172033; }}
    .admin-interface label {{ color:#26354e; }}
    .admin-interface input,.admin-interface select,.admin-interface textarea {{ background-color:#fff;color:#172033; }}
    .admin-interface input[type="range"] {{ padding:0; }}
    .admin-interface .meta {{ color:#475569; }}
    .admin-interface nav {{ display:flex;flex-wrap:wrap;align-items:center;gap:7px; }}
    .admin-interface nav a {{ margin:0;padding:5px 8px; }}
    .admin-interface nav a[data-style="nav-logout"] {{ margin-left:auto; }}
    .editor-links {{ display:flex;flex-wrap:wrap;gap:8px 14px;margin:10px 0 18px;font-size:14px; }}
    .editor-check input {{ width:auto;margin:0 4px 0 0; }}
    .settings-saved {{ color:#24663e;margin:10px 0; }}
    .background-preview {{ display:block;width:100%;max-height:360px;background:#1a202c;border-radius:10px;margin:12px 0; }}
    @media (prefers-reduced-motion: reduce) {{ .background-video {{ display:none; }} }}
    .wrap {{ position:relative;max-width:860px; margin:0 auto; padding:24px 16px; }}
    .card {{ background:rgba(255,255,255,.92); border-radius:14px; padding:24px 28px; margin-bottom:20px;
             box-shadow:0 8px 24px rgba(0,0,0,.15); }}
    nav a {{ color:{buttons['button_bg']}; text-decoration:none; margin-right:14px; font-weight:600; font-size:14px; }}
    nav.nav-buttons {{ display:flex;flex-wrap:wrap;gap:8px; }}
    nav.nav-buttons a {{ background:{buttons['button_bg']};color:{buttons['button_text']};
                         border-radius:{buttons['button_radius']}px;padding:6px 12px;margin:0; }}
    h1 {{ font-size:24px; margin-bottom:12px; }}
    .meta {{ color:#718096; font-size:13px; margin:6px 0; }}
    .tag {{ display:inline-block; background:#edf2f7; color:#4a5568; border-radius:999px;
            padding:2px 10px; font-size:12px; margin:4px 6px 0 0; }}
    .btn {{ display:inline-block; background:{buttons['button_bg']}; color:{buttons['button_text']}; border:none; border-radius:{buttons['button_radius']}px;
            padding:8px 18px; cursor:pointer; text-decoration:none; font-size:14px; }}
    .btn.gray {{ background:{buttons['button_secondary']}; }}
    .btn:hover, nav.nav-buttons a:hover {{ filter:brightness(.93); }}
    input[type="color"] {{ padding:3px; height:38px;cursor:pointer; }}
    input,select,textarea {{ width:100%; padding:8px 10px; border:1px solid #cbd5e0;
            border-radius:8px; margin:6px 0 14px; font-size:14px; }}
    textarea {{ min-height:180px; font-family:Consolas,monospace; }}
    table {{ width:100%; border-collapse:collapse; }}
    th,td {{ padding:8px; border-bottom:1px solid #e2e8f0; text-align:left; font-size:14px; }}
    .audio-bar {{ position:fixed; bottom:16px; right:16px; background:rgba(255,255,255,.92);
            border-radius:12px; padding:10px 14px; box-shadow:0 4px 16px rgba(0,0,0,.25); }}
    """


def layout(title, body, theme, site_title, music_html="", nav_extra="", show_background_video=True, admin_interface=False, ai_html=""):
    """全站页面骨架（含内联 <style>，无外部CSS文件）"""
    settings = db.get_json("component_styles", {})
    crop = cropped_background(theme, settings.get("site-background")) if show_background_video else ""
    labels = {key: value["label"] for key, value in settings.items() if value.get("label")}
    label_data = json.dumps(labels, ensure_ascii=True).replace("<", "\\u003c")
    public_links = ('<a data-style="nav-home" href="/">首页</a><a data-style="nav-archive" href="/archive">归档</a>' + nav_extra + '<a data-style="nav-admin" href="/admin">管理</a>')
    navigation = nav_extra if admin_interface else public_links
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} - {esc(site_title)}</title>
<style>{build_css(theme)}{styles.css(settings, admin_interface)}</style>
</head><body class="{'admin-interface' if admin_interface else 'blog-interface'}">
{crop or (background_video(theme) if show_background_video else "")}
<div class="wrap">
  <div class="card" data-style="site-header" style="padding:16px 28px;">
    <b style="font-size:18px;">🐍 {esc(site_title)}</b>
    <nav class="{'nav-buttons' if theme.get('nav_buttons') else ''}" style="margin-top:8px;">
      {navigation}
    </nav>
  </div>
  {body}
</div>
{music_html}
{ai_html}
{f'<script type="application/json" id="component-labels">{label_data}</script>' if labels else ''}
{'''<script>
const componentLabels = document.getElementById('component-labels');
if (componentLabels) {
    const labels = JSON.parse(componentLabels.textContent);
    for (const element of document.querySelectorAll('a[data-style],button[data-style]')) {
        if (Object.prototype.hasOwnProperty.call(labels, element.dataset.style)) {
            element.textContent = labels[element.dataset.style];
        }
    }
}
</script>''' if labels else ''}
</body></html>"""


def upload_url(filename):
    return "/uploads/" + quote(filename, safe="")


def music_player(music_cfg):
    """由 Python 动态生成 HTML5 audio 播放器（前台右下角悬浮）"""
    if not music_cfg.get("enabled") or not music_cfg.get("file"):
        return ""
    title = music_cfg.get("title") or music_cfg["file"]
    return f"""<div class="audio-bar" data-style="music-player">🎵 {esc(title)}<br>
    <audio controls loop autoplay src="{upload_url(music_cfg['file'])}"></audio></div>"""


def post_item(p, editing=False):
    import time
    path = "/admin/post/" if editing else "/post/"
    tags = "".join(f'<span class="tag">{esc(t.strip())}</span>'
                   for t in (p["tags"] or "").split(",") if t.strip())
    date = time.strftime("%Y-%m-%d", time.localtime(p["created_at"]))
    return f"""<div style="margin-bottom:18px;">
      <a data-style="post-link" href="{path}{p['id']}" style="font-size:18px;font-weight:700;color:#2d3748;text-decoration:none;">{esc(p['title'])}</a>
      <p class="meta">{date} · {esc(p['category'] or '未分类')} · 👁 {p['views']}</p>{tags}</div>"""
