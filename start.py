"""PurePyBlog 兼容启动器：为 Python 3.6 补齐 ThreadingHTTPServer"""
import http.server
import socketserver

if not hasattr(http.server, "ThreadingHTTPServer"):
    class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
    http.server.ThreadingHTTPServer = ThreadingHTTPServer

import run

run.main()
