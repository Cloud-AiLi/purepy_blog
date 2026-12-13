# 🐍 PurePyBlog —— 纯 Python 全栈博客系统

> 零前端文件 · 零 Web 框架 · 单命令启动
> 所有 HTML / CSS / 图表 / 音乐播放器均由 Python 在运行时动态生成

## ✨ 特性

- **零前端文件**：不创建任何 .html / .css / .js 文件，全部页面由 Python 字符串运行时渲染
- **零 Web 框架**：基于标准库 http.server 手写路由 / Cookie 会话 / multipart 文件上传
- **图表**：matplotlib 生成 PNG 转 base64 内嵌，柱状图 / 折线图 / 饼图后台热切换（未安装 matplotlib 自动降级为纯 CSS 图表）
- **音乐管理**：后台上传音频，Python 动态生成 HTML5 audio 播放器，支持 HTTP Range 拖动进度
- **完整后台**：文章 / 分类 / 标签 / 自定义页面 CRUD，外观（背景 / 图表）在线配置
- **安全细节**：html.escape 防 XSS、basename 防目录穿越、secrets.compare_digest 防时序攻击

## 🚀 快速开始

> 完整部署流程（systemd 常驻、Nginx 反代、Python 3.6 兼容、安全组配置）见 [安装指南](INSTALL.md)

    pip install matplotlib        # 可选依赖，不装则图表降级为纯CSS
    python run.py --demo          # 启动并写入演示数据

- 前台：http://127.0.0.1:8000
- 后台：http://127.0.0.1:8000/admin （默认密码 admin123，请及时修改）

## 📁 项目结构

    purepy_blog/
    ├── run.py              # 启动入口
    ├── blog/
    │   ├── server.py       # 手写Web框架：路由/请求/响应/上传解析
    │   ├── db.py           # SQLite 数据层
    │   ├── render.py       # HTML/CSS 渲染引擎（纯字符串生成）
    │   ├── charts.py       # 图表模块（matplotlib / CSS降级）
    │   ├── views.py        # 前台页面
    │   └── admin.py        # 后台管理
    └── data/               # 运行时自动生成（数据库+上传文件，已gitignore）

## 📄 License

MIT
