# PurePyBlog 设计与开发复盘

> 本文档记录 PurePyBlog（纯 Python 全栈博客系统）的设计动机、架构决策、部署思路、
> 参考资料与开发踩坑记录。

---

## 一、项目动机：为什么做一个"纯 Python"博客？

### 1.1 常规博客项目的问题

- **同质化严重**：不想只跟教
- **技术栈堆砌 ≠ 能力证明**：会调用 API 不等于理解底层。

### 1.2 核心思路：把"约束"变成"卖点"

与其比谁用的框架多，不如比谁离底层近。因此本项目主动加上两条硬约束：

1. **零前端文件**：不创建任何 `.html` / `.css` / `.js`，所有页面由 Python 字符串运行时生成；
2. **零 Web 框架**：不用 Flask/Django，基于标准库 `http.server` 手写路由、会话、上传解析。

这两条约束"逼迫"项目必须亲手实现一整套 Web 基础设施

### 1.3 技术选型对比

| 技术点    | 常规方案               | 本项目方案                        | 选择理由                      |
| ------ | ------------------ | ---------------------------- | ------------------------- |
| Web 框架 | Flask / Django     | 标准库 `http.server` 手写         | 展示对 HTTP 协议与 WSGI 之下世界的理解 |
| 模板引擎   | Jinja2             | f-string 拼接 + `html.escape`  | 零依赖；转义顺序自己控制，安全性可解释       |
| 图表     | ECharts（JS）        | matplotlib → PNG → base64 内嵌 | 坚持零 JS；base64 内嵌连图片文件都不落盘 |
| 音乐播放   | 前端播放器组件            | Python 动态生成 HTML5 `<audio>`  | 播放器本质就是一个标签，没必要引入组件库      |
| 数据库    | MySQL + SQLAlchemy | SQLite + 裸 SQL               | 单文件、零运维；SQL 能力直接可见        |
| 会话     | flask-session      | `secrets` 生成 token + Cookie  | 手写一遍才真正理解会话机制             |

---

## 二、架构设计思路

### 2.1 分层结构

```
HTTP 请求
   │
   ▼
┌─────────────────────────────────────────────┐
│  server.py    框架层：路由匹配/请求解析/响应封装  │
├─────────────────────────────────────────────┤
│  views.py / admin.py   业务层：前台 + 后台      │
├──────────────┬──────────────────────────────┤
│  db.py       │  render.py / charts.py        │
│  数据层(SQLite)│  渲染层(HTML/CSS/图表)         │
└──────────────┴──────────────────────────────┘
```

| 模块          | 职责                                  | 关键点                        |
| ----------- | ----------------------------------- | -------------------------- |
| `server.py` | 装饰器路由、Request/Response、multipart 解析 | 与业务完全解耦，可单独复用              |
| `db.py`     | 文章/分类/页面/设置的增删改查                    | 全部参数化 SQL，杜绝注入             |
| `render.py` | 页面骨架、CSS 生成、极简 Markdown             | 先转义后替换，机制上防 XSS            |
| `charts.py` | 图表渲染                                | matplotlib 优先，未安装自动降级纯 CSS |
| `views.py`  | 前台页面                                | 静态资源支持 HTTP Range          |
| `admin.py`  | 后台管理                                | 登录会话、CRUD、外观/音乐配置          |

### 2.2 关键设计决策

**决策 1：装饰器路由 + 正则路径参数**

```python
@route("/post/<pid>")          # 注册时把 <pid> 编译成命名正则组
def post_detail(req, pid): ...  # 匹配后自动注入参数
```

- 理由：借鉴 Flask 的开发体验，但实现只有 20 行，面试可以现场手写；
- 代价：路由是线性遍历匹配，路由多了性能下降——对博客规模完全够用。

**决策 2：图表 base64 内嵌 + 内存缓存**

- 图表 PNG 直接转 base64 写进 `<img src="data:image/png;base64,...">`，不产生任何静态文件，契合"零前端文件"理念；
- 以 `(图表类型, 数据)` 为 key 做内存缓存，避免每次请求重复绘图（matplotlib 绘图是毫秒级开销）。

**决策 3：降级设计**

- matplotlib 是唯一可选依赖：`try import` 失败则自动切换纯 CSS 柱状图；
- 收获：`pip install` 失败不该让整个项目不可用，优雅降级是工程素养。

**决策 4：SQLite 短连接**

- 每个请求新建连接、用完即关，而不是全局共享一个连接；
- 理由：`sqlite3` 连接对象默认不可跨线程使用，而服务器是 `ThreadingHTTPServer` 多线程模型；短连接 + SQLite 自身的文件锁，在博客并发量级下最简单可靠。

**决策 5：会话 = 内存 set + 随机 token**

- 登录成功后 `secrets.token_hex(16)` 生成 token 存入内存集合，写入 HttpOnly Cookie；
- 已知取舍：重启后会话失效。对单机博客可接受，持久化留作演进方向。

---

## 三、部署思路

### 3.1 开发环境（本机）

```bash
python run.py --demo        # 127.0.0.1:8000，写入演示数据
```

### 3.2 生产部署（云服务器）

**基本流程**：购买最低配云服务器（1核1G足够）→ 安装 Python 3.8+ → 上传代码 →
监听 `0.0.0.0` → 在云控制台安全组放行端口。

```bash
python run.py --host 0.0.0.0 --port 8000
```

**用 systemd 守护进程**（保证崩溃/重启后自动拉起），新建 `/etc/systemd/system/purepyblog.service`：

```ini
[Unit]
Description=PurePyBlog
After=network.target

[Service]
WorkingDirectory=/home/ubuntu/purepy_blog
ExecStart=/usr/bin/python3 run.py --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now purepyblog
```

**用 Nginx 反向代理 + HTTPS**（应用只监听本机，对外由 Nginx 承接）：

```nginx
server {
    listen 80;
    server_name blog.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
    }
}
# HTTPS 可用 certbot 一键签发 Let's Encrypt 证书
```

### 3.3 当前架构的部署局限与演进路线

| 局限      | 说明                                        | 演进方向                          |
| ------- | ----------------------------------------- | ----------------------------- |
| 并发能力    | `ThreadingHTTPServer` 是线程模型，无 worker 进程管理 | 重构为 WSGI 应用，对接 gunicorn/uwsgi |
| 会话不持久   | token 存内存，重启即失效                           | 签名 Cookie（无状态）或存入 SQLite      |
| 无 HTTPS | 标准库不直接提供 TLS                              | 由 Nginx 终结 TLS（如上）            |
| 单机部署    | 无水平扩展能力                                   | 容器化（Docker）+ 负载均衡             |

> 部署原则：**当前规模用当前方案**。个人博客日 PV 几百以内，这套"单进程 + systemd + Nginx"就是性价比最高的架构；过度设计反而是负分项。

---

## 四、参考的文档与前人经验

| 资料                                      | 用在了哪里                                                   |
| --------------------------------------- | ------------------------------------------------------- |
| Python 官方文档：`http.server`               | `BaseHTTPRequestHandler` 的钩子方法、`ThreadingHTTPServer` 选型 |
| Python 官方文档：`urllib.parse`              | query string 解析、`parse_qs` 处理表单编码                       |
| Python 官方文档：`sqlite3`                   | `row_factory`、参数化查询防注入                                  |
| Python 官方文档：`secrets`                   | 会话 token 生成、`compare_digest` 防时序攻击                      |
| Python 官方文档：`html` / `mimetypes`        | XSS 转义、静态资源 Content-Type 推断                             |
| **RFC 7578**（multipart/form-data）       | 手写文件上传解析的报文格式依据                                         |
| **RFC 7233**（HTTP Range Requests）       | 音频拖动进度条所需的 206 响应实现依据                                   |
| MDN HTTP 文档                             | 状态码语义（302/206/405）、Cookie 属性                            |
| OWASP Cheat Sheet（XSS / Path Traversal） | "先转义后替换"原则、`basename` 防目录穿越                             |
| Flask 源码（仅借鉴设计）                         | 装饰器路由的开发体验设计                                            |
| matplotlib 官方文档                         | `Agg` 无 GUI 后端、中文字体配置                                   |
| PEP 20（Python 之禅）                       | 项目哲学："简单胜过复杂"，能用标准库就不引依赖                                |

---

## 五、开发踩坑记录

> 每个坑按「现象 → 原因 → 解决」记录，均为面试可展开的素材。

**坑 1：`cgi` 模块废弃，文件上传解析没了轮子**

- 现象：想用 `cgi.FieldStorage` 解析 multipart，发现 Python 3.11 起废弃、3.13 已移除；
- 解决：依据 RFC 7578 手写解析——按 `boundary` 切分报文，分离 part 头与内容。

**坑 2：multipart 报文的 `\r\n` 细节**

- 现象：解析出的表单值末尾总带 `\r\n`，文件内容头部多出空行；
- 原因：每个 part 以 `--boundary\r\n` 开始、内容以 `\r\n` 结尾，切分后残留边界字符；
- 解决：对每个 part 首尾做 `\r\n` 修剪；文件内容必须保持 bytes，绝不能整体 decode。

**坑 3：音频进度条拖不动**

- 现象：播放器能播放，但无法 seek，拖动进度条直接回到开头；
- 原因：浏览器拖动进度会发 `Range: bytes=x-y` 请求头，服务端只会返回 200 全量响应；
- 解决：实现 Range 解析，返回 `206 Partial Content` + `Content-Range` 头（RFC 7233）。

**坑 4：matplotlib 中文显示为方块**

- 原因：matplotlib 默认字体不含中文字形；
- 解决：`rcParams["font.sans-serif"]` 配置系统的中文字体候选列表。

**坑 5：服务器上 matplotlib 报错 / 卡死**

- 原因：默认后端需要 GUI，而服务器无显示环境；
- 解决：显式 `matplotlib.use("Agg")` 切换到纯内存渲染后端，且必须在 `pyplot` 导入前调用。

**坑 6：XSS 防御的顺序陷阱**

- 现象：如果先做 Markdown 替换再转义，会把自己生成的 `<b>` 标签也转义掉；如果只替换不转义，用户内容里的 `<script>` 就会原样输出；
- 解决：确立"**先 `html.escape` 全文转义，再做受控的 Markdown 替换**"的顺序——用户输入永远不可能变成裸标签。

**坑 7：f-string 生成 CSS 的花括号冲突**

- 现象：`SyntaxError`，f-string 里的 CSS `{ }` 被当成占位符；
- 解决：CSS 花括号全部写成 `{{ }}` 转义。

**坑 8：目录穿越漏洞**

- 现象：`/uploads/../../blog/server.py` 这类请求可能读到任意文件；
- 解决：对文件名做 `os.path.basename`，只取最后一段，再拼接上传目录。

**坑 9：密码比较的时序攻击**

- 原因：`==` 比较字符串是逐字符短路返回，响应时间差会泄露"前缀正确长度"；
- 解决：改用 `secrets.compare_digest`（恒定时间比较）。

**坑 10：单线程 HTTPServer 会被音频请求阻塞**

- 现象：用 `HTTPServer` 时，一人听歌全站卡死——一个连接独占整个服务循环；
- 解决：换 `ThreadingHTTPServer`（Python 3.7+），每请求一个线程。

**坑 11：`BrokenPipeError` 刷屏**

- 现象：用户在响应传输中途关闭页面，服务端写 socket 抛异常，日志被刷屏；
- 解决：在分发入口捕获 `BrokenPipeError` / `ConnectionResetError` 静默处理。

**坑 12：Windows 控制台 emoji 报错**

- 现象：启动日志里的 🐍 在某些 Windows 终端触发 `UnicodeEncodeError`；
- 解决：文件统一 UTF-8 保存 + `newline="\n"`；终端编码问题可用 `chcp 65001` 或升级到 Windows Terminal。

---

## 六、已知局限与后续规划

- [ ] 文章搜索页与标签聚合页（数据层已预留 `keyword` 参数）
- [ ] 会话持久化：签名 Cookie 或 SQLite 存储
- [ ] WSGI 化改造，支持 gunicorn 多 worker 部署
- [ ] Dockerfile 一键容器化
- [ ] Markdown 渲染器增强（链接、代码块、图片）

## 七、本项目可能遇到的挑战

1. **为什么不用框架？** —— 不是反对框架，而是用"造轮子"验证自己理解轮子；生产中我会按场景选型。
2. **multipart 报文长什么样？** —— `Content-Type` 带 `boundary`，报文以 `--boundary` 分隔各 part，每个 part 有自己的头和体（RFC 7578）。
3. **如何防 XSS？** —— 输出前 `html.escape` 全量转义，Markdown 替换只作用于已转义文本，白名单式生成标签。
4. **如何防目录穿越 / 时序攻击 / SQL 注入？** —— `basename`、`compare_digest`、参数化查询，代码中均有对应实现。
5. **并发模型是什么？** —— `ThreadingHTTPServer` 线程模型；瓶颈与演进方向见第三节。
6. **如果访问量涨 100 倍怎么办？** —— WSGI 化 + gunicorn 多 worker + Nginx，SQLite 换 PostgreSQL，加缓存。
