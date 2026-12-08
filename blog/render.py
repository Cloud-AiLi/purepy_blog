"""渲染引擎：全站无 .html/.css/.js 文件，所有标记与样式由 Python 字符串运行时生成。
自带极简 Markdown 渲染器（先 html.escape 转义再替换，天然防 XSS）。"""
import html
import re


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


def background_css(theme):
    """根据后台配置生成背景：纯色 / 渐变 / 图片"""
    t, v = theme.get("bg_type"), theme.get("bg_value", "")
    if t == "color" and v:
        return f"background-color:{v};"
    if t == "gradient" and v:
        return f"background:{v};background-attachment:fixed;"
    if t == "image" and v:
        return f"background:url('{v}') center/cover no-repeat fixed;"
    return "background:linear-gradient(135deg,#667eea,#764ba2);background-attachment:fixed;"


def build_css(theme):
    """整站 CSS 由 Python f-string 生成"""
    bg = background_css(theme)
    return f"""
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    body {{ {bg} color:#2d3748; font-family:"PingFang SC","Microsoft YaHei",sans-serif; min-height:100vh; }}
    .wrap {{ max-width:860px; margin:0 auto; padding:24px 16px; }}
    .card {{ background:rgba(255,255,255,.92); border-radius:14px; padding:24px 28px; margin-bottom:20px;
             box-shadow:0 8px 24px rgba(0,0,0,.15); }}
    nav a {{ color:#4c51bf; text-decoration:none; margin-right:14px; font-weight:600; font-size:14px; }}
    h1 {{ font-size:24px; margin-bottom:12px; }}
    .meta {{ color:#718096; font-size:13px; margin:6px 0; }}
    .tag {{ display:inline-block; background:#edf2f7; color:#4a5568; border-radius:999px;
            padding:2px 10px; font-size:12px; margin:4px 6px 0 0; }}
    .btn {{ display:inline-block; background:#4c51bf; color:#fff; border:none; border-radius:8px;
            padding:8px 18px; cursor:pointer; text-decoration:none; font-size:14px; }}
    .btn.gray {{ background:#a0aec0; }}
    input,select,textarea {{ width:100%; padding:8px 10px; border:1px solid #cbd5e0;
            border-radius:8px; margin:6px 0 14px; font-size:14px; }}
    textarea {{ min-height:180px; font-family:Consolas,monospace; }}
    table {{ width:100%; border-collapse:collapse; }}
    th,td {{ padding:8px; border-bottom:1px solid #e2e8f0; text-align:left; font-size:14px; }}
    .audio-bar {{ position:fixed; bottom:16px; right:16px; background:rgba(255,255,255,.92);
            border-radius:12px; padding:10px 14px; box-shadow:0 4px 16px rgba(0,0,0,.25); }}
    """


def layout(title, body, theme, site_title, music_html="", nav_extra=""):
    """全站页面骨架（含内联 <style>，无外部CSS文件）"""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} - {esc(site_title)}</title>
<style>{build_css(theme)}</style>
</head><body>
<div class="wrap">
  <div class="card" style="padding:16px 28px;">
    <b style="font-size:18px;">🐍 {esc(site_title)}</b>
    <nav style="margin-top:8px;">
      <a href="/">首页</a><a href="/archive">归档</a>{nav_extra}<a href="/admin">管理</a>
    </nav>
  </div>
  {body}
</div>
{music_html}
</body></html>"""


def music_player(music_cfg):
    """由 Python 动态生成 HTML5 audio 播放器（前台右下角悬浮）"""
    if not music_cfg.get("enabled") or not music_cfg.get("file"):
        return ""
    title = music_cfg.get("title") or music_cfg["file"]
    return f"""<div class="audio-bar">🎵 {esc(title)}<br>
    <audio controls loop autoplay src="/uploads/{esc(music_cfg['file'])}"></audio></div>"""


def post_item(p):
    import time
    tags = "".join(f'<span class="tag">{esc(t.strip())}</span>'
                   for t in (p["tags"] or "").split(",") if t.strip())
    date = time.strftime("%Y-%m-%d", time.localtime(p["created_at"]))
    return f"""<div style="margin-bottom:18px;">
      <a href="/post/{p['id']}" style="font-size:18px;font-weight:700;color:#2d3748;text-decoration:none;">{esc(p['title'])}</a>
      <p class="meta">{date} · {esc(p['category'] or '未分类')} · 👁 {p['views']}</p>{tags}</div>"""
