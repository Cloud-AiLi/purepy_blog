"""图表：matplotlib 生成 PNG -> base64 -> 内嵌 <img>（带缓存）。
未安装 matplotlib 时自动降级为纯 CSS 柱状图——依然零前端文件。"""
import base64
import io

try:
    import matplotlib
    matplotlib.use("Agg")  # 无GUI后端，服务器环境可用
    import matplotlib.pyplot as plt
    matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "PingFang SC", "Arial Unicode MS"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

_cache = {}  # 简单内存缓存，避免重复绘图


def render_chart(data, chart_type="bar"):
    """data: [{'label': 'Python', 'value': 12}, ...]"""
    if not data:
        return '<p class="meta">暂无数据</p>'
    key = (chart_type, tuple((d["label"], d["value"]) for d in data))
    if key not in _cache:
        _cache[key] = _mpl_chart(data, chart_type) if HAS_MPL else _css_bar_chart(data)
    return _cache[key]


def _mpl_chart(data, chart_type):
    labels = [d["label"] for d in data]
    values = [d["value"] for d in data]
    fig, ax = plt.subplots(figsize=(6, 3.4), dpi=110)
    if chart_type == "pie":
        ax.pie(values, labels=labels, autopct="%1.1f%%", startangle=90)
    elif chart_type == "line":
        ax.plot(labels, values, marker="o", color="#4c51bf")
        ax.grid(alpha=.3)
    else:
        ax.bar(labels, values, color="#4c51bf")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True)
    plt.close(fig)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f'<img style="max-width:100%;" src="data:image/png;base64,{b64}" alt="chart">'


def _css_bar_chart(data):
    """降级方案：纯内联样式柱状图"""
    vmax = max(d["value"] for d in data) or 1
    rows = "".join(
        f'<div style="display:flex;align-items:center;margin:6px 0;">'
        f'<span style="width:110px;font-size:13px;">{d["label"]}</span>'
        f'<span style="display:inline-block;height:16px;border-radius:8px;background:#4c51bf;'
        f'width:{d["value"] / vmax * 60}%;"></span>'
        f'<span style="margin-left:8px;font-size:12px;color:#718096;">{d["value"]}</span></div>'
        for d in data)
    return f"<div>{rows}</div>"
