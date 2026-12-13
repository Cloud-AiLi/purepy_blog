"""PurePyBlog 启动入口：python run.py [--demo] [--port 8000]"""
import argparse
from blog import db, views, admin, members  # noqa: 导入即注册路由
from blog.server import run


def seed_demo():
    """写入演示数据"""
    if db.query("SELECT COUNT(*) AS n FROM posts", one=True)["n"]:
        return
    db.save_category("Python")
    db.save_category("随笔")
    cats = {c["name"]: c["id"] for c in db.list_categories()}
    db.save_post("你好，纯Python世界",
                 "# 第一篇文章\n\n这个博客**没有一行**前端文件，\n所有页面均由 `Python` 在运行时生成。\n\n- 零 HTML/CSS/JS 文件\n- 零 Web 框架\n- 单命令启动",
                 cats["Python"], "Python,全栈,原创")
    db.save_post("用 http.server 手搓 Web 框架",
                 "## 路由\n装饰器注册路由，正则匹配路径参数。\n## 模板\nf-string 拼接 HTML，`html.escape` 防 XSS。",
                 cats["Python"], "http.server,源码")
    db.save_page("关于", "about", "# 关于我\n\n一名热爱底层的 Python 开发者。", 0)


def main():
    parser = argparse.ArgumentParser(description="PurePyBlog - 纯Python全栈博客")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--demo", action="store_true", help="写入演示数据")
    args = parser.parse_args()
    db.init_db()
    members.init()
    if args.demo:
        seed_demo()
    run(args.host, args.port)


if __name__ == "__main__":
    main()
