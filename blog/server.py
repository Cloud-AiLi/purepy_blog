"""仅用标准库 http.server 实现的迷你Web框架：
装饰器路由 / Request封装 / Response封装 / multipart文件上传解析 / Cookie"""
import json
import re
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 50 * 1024 * 1024  # 50MB 上传上限


# ---------------- 路由 ----------------
class Router:
    def __init__(self):
        self.routes = []

    def add(self, pattern, methods, func):
        # /post/<pid> -> ^/post/(?P<pid>[^/]+)$
        regex = re.sub(r"<(\w+)>", r"(?P<\1>[^/]+)", pattern)
        self.routes.append((re.compile(f"^{regex}$"), set(methods), func))

    def match(self, path, method):
        for regex, methods, func in self.routes:
            m = regex.match(path)
            if m:
                return (func, m.groupdict()) if method in methods else ("405", m.groupdict())
        return None, None


ROUTER = Router()


def route(pattern, methods=("GET",)):
    """装饰器注册路由：@route('/post/<pid>')"""
    def wrapper(func):
        ROUTER.add(pattern, methods, func)
        return func
    return wrapper


# ---------------- 请求 ----------------
class Request:
    def __init__(self, handler):
        self.handler = handler
        self.method = handler.command
        parsed = urllib.parse.urlparse(handler.path)
        self.path = parsed.path
        self.query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        self.headers = handler.headers
        self.cookies = self._parse_cookies()
        self.body, self.form, self.files = b"", {}, {}

    def _parse_cookies(self):
        result = {}
        for pair in self.headers.get("Cookie", "").split(";"):
            if "=" in pair:
                k, _, v = pair.strip().partition("=")
                result[k] = v
        return result

    def read_body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length > MAX_BODY:
            raise ValueError("请求体过大")
        if length:
            self.body = self.handler.rfile.read(length)
        ctype = self.headers.get("Content-Type", "")
        if "application/x-www-form-urlencoded" in ctype:
            data = urllib.parse.parse_qs(self.body.decode("utf-8"))
            self.form = {k: v[0] for k, v in data.items()}
        elif "multipart/form-data" in ctype:
            self._parse_multipart(ctype)

    def _parse_multipart(self, ctype):
        """手写 multipart/form-data 解析（不依赖已废弃的 cgi 模块）"""
        boundary = ctype.split("boundary=", 1)[1].strip().strip('"').encode()
        for seg in self.body.split(b"--" + boundary)[1:-1]:
            if seg.startswith(b"\r\n"):
                seg = seg[2:]
            if seg.endswith(b"\r\n"):
                seg = seg[:-2]
            raw_headers, _, content = seg.partition(b"\r\n\r\n")
            headers = raw_headers.decode("utf-8", "ignore")
            name_m = re.search(r'name="([^"]+)"', headers)
            if not name_m:
                continue
            name = name_m.group(1)
            file_m = re.search(r'filename="([^"]*)"', headers)
            if file_m:
                self.files[name] = {"filename": file_m.group(1), "content": content}
            else:
                self.form[name] = content.decode("utf-8", "ignore")


# ---------------- 响应 ----------------
class Response:
    def __init__(self, body=b"", status=200, content_type="text/html; charset=utf-8", headers=None):
        self.body = body.encode("utf-8") if isinstance(body, str) else body
        self.status, self.content_type = status, content_type
        self.headers = headers or []

    @classmethod
    def html(cls, text, status=200):
        return cls(text, status=status)

    @classmethod
    def json(cls, data, status=200):
        return cls(json.dumps(data, ensure_ascii=False), status=status, content_type="application/json")

    @classmethod
    def redirect(cls, location):
        return cls(b"", status=302, headers=[("Location", location)])


class FileResponse(Response):
    """Send an upload in bounded chunks, including byte-range requests."""

    def __init__(self, path, offset, length, **kwargs):
        super().__init__(**kwargs)
        self.path, self.offset, self.length = path, offset, length

    def send_to(self, stream):
        with open(self.path, "rb") as source:
            source.seek(self.offset)
            remaining = self.length
            while remaining:
                chunk = source.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                stream.write(chunk)
                remaining -= len(chunk)


# ---------------- HTTP 处理器 ----------------
class Handler(BaseHTTPRequestHandler):
    server_version = "PurePyBlog/1.0"

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def _dispatch(self):
        try:
            from . import members
            req = Request(self)
            blocked = members.gate(req)
            if blocked:
                self._send(blocked)
                return
            if req.method == "POST":
                req.read_body()
            func, params = ROUTER.match(req.path, req.method)
            if func is None:
                resp = Response.html("<h1>404 Not Found</h1>", status=404)
            elif func == "405":
                resp = Response.html("<h1>405 Method Not Allowed</h1>", status=405)
            else:
                resp = func(req, **params)
            self._send(resp)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            tb = traceback.format_exc()
            self._send(Response.html(f"<h1>500</h1><pre>{tb}</pre>", status=500))

    def _send(self, resp):
        self.send_response(resp.status)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Vary", "Cookie")
        self.send_header("Content-Type", resp.content_type)
        file_response = isinstance(resp, FileResponse)
        length = resp.length if file_response else len(resp.body)
        self.send_header("Content-Length", str(length))
        for k, v in resp.headers:
            self.send_header(k, v)
        self.end_headers()
        if file_response:
            resp.send_to(self.wfile)
        else:
            self.wfile.write(resp.body)

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")


def run(host="127.0.0.1", port=8000):
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"🐍 PurePyBlog 已启动: http://{host}:{port}  (后台 /admin，默认密码 admin123)")
    server.serve_forever()
