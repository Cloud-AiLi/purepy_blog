"""Visitor-configured chat and its site-wide display settings."""
import hashlib
import ipaddress
import json
import re
import socket
import ssl
from contextlib import closing
from http.client import HTTPSConnection
from urllib.parse import urlsplit

from . import db, render

DEFAULTS = {"enabled": True, "audience": "everyone", "name": "AI 助手", "side": "right", "color": "#4338ca"}


def settings():
    return dict(DEFAULTS, **db.get_json("ai_widget", {}))


CSS = """
.ai-widget { position:fixed;z-index:20;right:16px;bottom:16px;color:#172033;
             font:14px/1.5 "PingFang SC","Microsoft YaHei",sans-serif; }
.ai-widget.left { left:16px;right:auto; }
body:has(.audio-bar) .ai-widget:not(.left) { bottom:122px; }
.ai-widget [hidden] { display:none !important; }
.ai-widget button { cursor:pointer;font:inherit; }
.ai-widget .ai-launch { float:right;width:56px;height:56px;border:1px solid #ffffff80;border-radius:50%;
                         background:var(--ai-accent);color:#fff;font-weight:750;box-shadow:0 8px 26px #1118274d; }
.ai-widget.left .ai-launch { float:left; }
.ai-panel { clear:both;width:min(390px,calc(100vw - 32px));max-height:min(650px,calc(100dvh - 195px));
            display:flex;flex-direction:column;overflow:auto;margin-bottom:12px;background:#fff;
            border:1px solid #dbe3ef;border-radius:20px;box-shadow:0 18px 55px #11182755; }
.ai-head,.ai-compose { display:flex;align-items:center;gap:8px;padding:12px 14px;background:#f4f6fc; }
.ai-head strong { flex:1;font-size:16px; }
.ai-head button,.ai-config button,.ai-compose button { border:0;border-radius:9px;padding:7px 10px;
                   background:#e7ecfa;color:#1e293b; }
.ai-head button:focus-visible,.ai-widget button:focus-visible { outline:3px solid #2563eb;outline-offset:2px; }
.ai-welcome { padding-top:12px !important; }
.ai-starters { display:flex;flex-wrap:wrap;gap:6px;padding:8px 14px; }
.ai-starters button { border:1px solid #cbd5e1;background:#fff;color:#334155;border-radius:999px;padding:4px 8px; }
.ai-log { padding:12px 14px;min-height:90px;max-height:240px;overflow:auto;display:grid;gap:8px; }
.ai-log p { white-space:pre-wrap;overflow-wrap:anywhere;background:#eef2fa;padding:8px 10px;border-radius:12px; }
.ai-log p.mine { background:#e0e7ff;margin-left:24px; }
.ai-config { padding:8px 14px;border-bottom:1px solid #e2e8f0; }
.ai-config summary { cursor:pointer;font-weight:600; }
.ai-config label { display:block;margin-top:8px; }
.ai-config input,.ai-config select,.ai-compose input { display:block;margin:3px 0 0;background:#fff;color:#1e293b; }
.ai-compose input { flex:1;min-width:0;margin:0; }
.ai-compose button { background:var(--ai-accent);color:white; }
.ai-status { padding:0 14px;color:#475569;min-height:20px;font-size:12px; }
@media (max-height:530px) {
  body:has(.audio-bar) .ai-widget:not(.left) { bottom:90px; }
  .ai-panel { max-height:calc(100dvh - 155px); }
}
"""


def widget(config):
    name = render.esc(config["name"])
    side = config["side"] if config["side"] in ("left", "right") else "right"
    color = render.styles.color(config["color"]) or DEFAULTS["color"]
    welcome = render.esc(config.get("welcome", "你好，我可以帮你使用博客或解答技术问题。"))
    starters = "".join(f'<button type="button" data-starter>{render.esc(line.strip())}</button>'
                       for line in config.get("starters", "").splitlines()[:4] if line.strip())
    quick = f'<div class="ai-starters">{starters}</div>' if starters else ""
    return f"""<style>{CSS}</style>
    <aside class="ai-widget {side}" style="--ai-accent:{color}" data-ai-widget>
      <section class="ai-panel" id="ai-panel" aria-label="{name}" hidden>
        <div class="ai-head"><strong>{name}</strong>
          <button type="button" data-clear>清空对话</button>
          <button type="button" data-close aria-label="关闭 AI 窗口">×</button>
        </div>
        <p class="ai-status ai-welcome">{welcome}</p>{quick}
        <div class="ai-log" role="log" aria-label="对话记录" aria-live="polite"></div>
        <p class="ai-status" role="status" data-status></p>
        <form class="ai-compose"><input name="message" aria-label="消息" placeholder="输入消息" maxlength="2000" required>
          <button type="submit">发送</button></form>
      </section>
      <button type="button" class="ai-launch" aria-label="打开 {name}" aria-controls="ai-panel" aria-expanded="false">AI</button>
    </aside><script>{SCRIPT}</script>"""


SCRIPT = "\n(() => {\n  const widget = document.querySelector('[data-ai-widget]');\n  const select = css => widget.querySelector(css);\n  const panel = select('.ai-panel'), launch = select('.ai-launch'), log = select('.ai-log');\n  const form = select('form'), input = form.elements.message, status = select('[data-status]');\n  let history = [], busy = false;\n  const toggle = open => {\n    panel.hidden = !open;\n    launch.setAttribute('aria-expanded', String(open));\n    (open ? input : launch).focus();\n  };\n  for (const button of widget.querySelectorAll('[data-starter]')) {\n    button.onclick = () => { input.value = button.textContent; input.focus(); };\n  }\n  launch.onclick = () => toggle(panel.hidden);\n  select('[data-close]').onclick = () => toggle(false);\n  select('[data-clear]').onclick = () => {\n    if (busy) return;\n    history = []; log.replaceChildren(); status.textContent = '';\n  };\n  function add(text, mine) {\n    const node = document.createElement('p');\n    node.textContent = text;\n    if (mine) node.className = 'mine';\n    log.append(node); log.scrollTop = log.scrollHeight;\n  }\n  form.onsubmit = async event => {\n    event.preventDefault();\n    const prompt = input.value.trim();\n    if (!prompt || busy) return;\n    busy = true;\n    status.textContent = '正在等待回复…';\n    const messages = history.slice(-6).concat({role:'user',content:prompt});\n    try {\n      const response = await fetch('/api/ai',{method:'POST',\n        headers:{'Content-Type':'application/json'},body:JSON.stringify(messages)});\n      const result = await response.json();\n      if (!response.ok) throw Error(result.error);\n      history = messages.concat({role:'assistant',content:result.answer.slice(0,6000)});\n      add(prompt,true); add(result.answer,false); input.value = ''; status.textContent = '';\n    } catch (error) {\n      status.textContent = error.message || '请求失败，请稍后重试。';\n    } finally {\n      busy = false;\n    }\n  };\n})();\n"

from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .server import Response, route

PROVIDERS = {
    "flash-relay": "http://111.170.164.178:9001/v1/chat/completions",
    "deepseek": "https://api.deepseek.com/chat/completions",
    "bailian": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def custom_endpoint(value):
    try:
        url = urlsplit(value.strip())
        if (url.scheme != "https" or not url.hostname or url.port not in (None,443)
                or url.username or url.password or url.query or url.fragment
                or not re.fullmatch(r"[a-z0-9.-]+\.[a-z0-9-]+", url.hostname)
                or not re.fullmatch(r"[/A-Za-z0-9._~-]*", url.path)):
            raise ValueError()
    except ValueError:
        raise ValueError("Enter a public HTTPS API Base URL without credentials, a query, or a fragment.")
    path = url.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    return "https://" + url.hostname + path


def key_name(config):
    if config.get("provider") == "custom":
        endpoint = custom_endpoint(config.get("base_url", ""))
        return "model-api-" + hashlib.sha256(endpoint.encode()).hexdigest()
    return "model-api-" + config.get("provider", "deepseek")


class PublicHTTPSConnection(HTTPSConnection):
    def connect(self):
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        if not addresses:
            raise OSError("No addresses")
        for _, _, _, _, address in addresses:
            ip = ipaddress.ip_address(address[0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved:
                raise ValueError("Custom provider must resolve to a public address.")
        address = addresses[0][4][0]
        raw = socket.create_connection((address, self.port), self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def custom_request(endpoint, payload, headers):
    url = urlsplit(endpoint)
    with closing(PublicHTTPSConnection(url.hostname, timeout=30)) as connection:
        connection.request("POST", url.path, body=payload, headers=headers)
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError("Model endpoint returned HTTP {}.".format(response.status))
            return json.loads(response.read(1024*1024).decode("utf-8"))


def instructions(config):
    site = db.get_setting("site_title", "PurePy Blog")
    name = config.get("name") or DEFAULTS["name"]
    owner = config.get("operator", "")
    identity = "你是 {} 上的 {} 。".format(site, name)
    attribution = ("站点运营者是 {} 。".format(owner) if owner else
                   "如果被问到谁运营助手，说明由本站管理员配置。")
    policy = ("介绍身份时以本站助手的身份回答，区分站点运营者和底层模型服务商。"
              "优先用中文回答博客使用、文章导航和技术问题。"
              "简洁友好，先给结论。信息不足时说明，请用户粘贴相关内容或补充条件。"
              "指向文章前核对地址，只引用已知信息。")
    custom = config.get("instructions", "").strip()
    return "\n".join((identity, attribution, policy, custom)).rstrip()


def completion(messages):
    from .members import secret
    config = settings()
    key = secret(key_name(config))
    provider = config.get("provider","deepseek")
    if not key and provider in ("deepseek", "bailian") and config.get("legacy_key_provider", provider) == provider:
        key = secret("model-api")
    model = config.get("model","")
    if not key or not model:
        raise ValueError("管理员尚未完成模型配置。")
    directed = [{"role":"system","content":instructions(config)}] + messages
    payload = json.dumps({"model":model,"messages":directed,"max_tokens":1024,"stream":False}).encode()
    headers = {"Authorization":"Bearer "+key,"Content-Type":"application/json"}
    try:
        if provider == "custom":
            result = custom_request(custom_endpoint(config.get("base_url","")), payload, headers)
        else:
            request = Request(PROVIDERS[provider], data=payload, headers=headers)
            with build_opener(NoRedirect()).open(request,timeout=30) as response:
                result = json.loads(response.read(1024*1024).decode("utf-8"))
        message = result["choices"][0]["message"]["content"]
        if not isinstance(message,str) or not message.strip():
            raise ValueError("模型没有返回文字。")
        return message[:12000]
    except HTTPError as error:
        raise ValueError("模型接口返回 HTTP {}，请检查模型、密钥或额度。".format(error.code))
    except (URLError, OSError, KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise ValueError("模型暂时不可用，请稍后重试。")


@route("/api/ai", methods=("POST",))
def chat(req):
    from . import members
    from .admin import logged_in
    administrator = logged_in(req)
    account = None if administrator else members.member(req)
    config = settings()
    if not (administrator or account):
        return Response.json({"error":"请先登录。"},status=401)
    if not config["enabled"] or (config["audience"] == "admins" and not administrator):
        return Response.json({"error":"当前未开放 AI 助手。"},status=403)
    if "application/json" not in req.headers.get("Content-Type","") or len(req.body)>80000:
        return Response.json({"error":"请求格式有误。"},status=400)
    try:
        messages = json.loads(req.body.decode("utf-8"))
        if not isinstance(messages,list) or not 1 <= len(messages) <= 11 or any(
            not isinstance(item,dict) or item.get("role") not in ("user","assistant")
            or not isinstance(item.get("content"),str) or not 1 <= len(item["content"]) <= 12000
            for item in messages
        ) or messages[-1]["role"] != "user" or len(messages[-1]["content"])>2000:
            raise ValueError()
    except (ValueError,TypeError):
        return Response.json({"error":"对话内容格式有误。"},status=400)
    bucket = "ai:admin" if administrator else "ai:"+str(account["id"])
    if not members.limit(bucket,config.get("quota",20),86400) or not members.limit("ai:global",config.get("global_quota",200),86400):
        return Response.json({"error":"今日 AI 额度已用完。"},status=429)
    try:
        return Response.json({"answer":completion(messages)})
    except ValueError as error:
        return Response.json({"error":str(error)},status=502)
