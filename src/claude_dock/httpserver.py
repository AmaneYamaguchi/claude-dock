"""標準ライブラリの http.server（BaseHTTPRequestHandler）に会話の欄をつなぐ部分．

    from claude_dock import DockConfig, get_chat
    from claude_dock.httpserver import handle_get, handle_post

    CONFIG = DockConfig(cwd=REPO, app_name="…", app_note="…")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if handle_get(self, CONFIG):
                return
            ...
        def do_POST(self):
            if handle_post(self, CONFIG):
                return
            ...

道（パス）:
- GET  /claude-dock/dock.js   画面の部品（<claude-dock>）
- GET  /api/chat/stream       Server-Sent Events．最初に残っている会話を送り，あとは増えるたびに送る
- GET  /api/chat/sessions     この作業場所の前の会話の一覧
- GET  /api/chat/history?id=  前の会話を読むだけ
- POST /api/chat              画面からの操作（prompt・answer・interrupt・mode・new・resume）

使ってよい接続元は allow で決める（既定はこの PC と Tailscale だけ．Claude はこの PC で道具を使うので，同じ LAN の他の人には開かない）．
POST は同じオリジンの画面からだけ受ける（ほかのサイトを開いているブラウザから localhost へ送らせる手口を断る）．
"""

from __future__ import annotations

import ipaddress
import json
import re
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from claude_dock.session import DockConfig, get_chat

API = "/api/chat"
STATIC_PREFIX = "/claude-dock/"
STATIC = Path(__file__).resolve().parent / "static"
_TAILSCALE = ipaddress.ip_network("100.64.0.0/10")  # Tailscale（CGNAT の範囲）
_SID = re.compile(r"[0-9a-f-]{8,64}")


def is_local_or_tailscale(host: str) -> bool:
    """この PC（ループバック）か Tailscale（自分の端末）からの接続か．"""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip in _TAILSCALE


def _default_allow(h: BaseHTTPRequestHandler) -> bool:
    return is_local_or_tailscale(h.client_address[0])


def same_origin(h: BaseHTTPRequestHandler) -> bool:
    """画面と同じオリジンから送られたか．Origin が無いのはブラウザ以外（curl など）なので通す．"""
    origin = h.headers.get("Origin")
    if origin is None:
        return True
    return urlparse(origin).netloc == (h.headers.get("Host") or "")


def _json(h: BaseHTTPRequestHandler, obj, status=HTTPStatus.OK) -> None:
    body = json.dumps(obj, ensure_ascii=False).encode()
    h.send_response(status)
    h.send_header("Content-Type", "application/json; charset=utf-8")
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


def _static(h: BaseHTTPRequestHandler, name: str) -> bool:
    f = STATIC / name
    if "/" in name or not f.is_file():
        return False
    body = f.read_bytes()
    h.send_response(HTTPStatus.OK)
    h.send_header("Content-Type", {".js": "text/javascript", ".css": "text/css"}.get(f.suffix, "application/octet-stream")
                  + "; charset=utf-8")
    h.send_header("Content-Length", str(len(body)))
    h.send_header("Cache-Control", "no-cache")
    h.end_headers()
    h.wfile.write(body)
    return True


def handle_get(h: BaseHTTPRequestHandler, config: DockConfig,
               allow: Callable[[BaseHTTPRequestHandler], bool] = _default_allow) -> bool:
    """会話の欄の GET なら答えて True．ほかの道なら何もせず False．"""
    url = urlparse(h.path)
    if url.path.startswith(STATIC_PREFIX):
        return _static(h, url.path[len(STATIC_PREFIX):]) or (h.send_error(HTTPStatus.NOT_FOUND) or True)
    if url.path != API and not url.path.startswith(API + "/"):
        return False
    if not allow(h):
        h.send_error(HTTPStatus.FORBIDDEN)
        return True
    chat = get_chat(config)
    if url.path == API + "/sessions":
        _json(h, chat.sessions())
        return True
    if url.path == API + "/history":
        sid = parse_qs(url.query).get("id", [""])[0]
        if not _SID.fullmatch(sid):
            h.send_error(HTTPStatus.BAD_REQUEST)
            return True
        _json(h, chat.history(sid))
        return True
    if url.path != API + "/stream":
        h.send_error(HTTPStatus.NOT_FOUND)
        return True
    _stream(h, chat)
    return True


def _stream(h: BaseHTTPRequestHandler, chat) -> None:
    h.send_response(HTTPStatus.OK)
    h.send_header("Content-Type", "text/event-stream; charset=utf-8")
    h.send_header("Cache-Control", "no-cache")
    h.end_headers()

    def send(item, n=None):
        head = f"id: {n}\n" if n is not None else ""
        h.wfile.write(f"{head}data: {json.dumps(item, ensure_ascii=False)}\n\n".encode())

    try:
        after = chat.seq
        send({"kind": "reset"})
        for n, item in chat.wait(-1, 0):
            send(item, n)
        send(chat.state())
        h.wfile.flush()
        while True:
            got = chat.wait(after, 15)
            for n, item in got:
                send(item, n)
                after = n
            if not got:
                h.wfile.write(b": ping\n\n")
            h.wfile.flush()
    except (BrokenPipeError, ConnectionResetError):
        pass


def handle_post(h: BaseHTTPRequestHandler, config: DockConfig,
                allow: Callable[[BaseHTTPRequestHandler], bool] = _default_allow) -> bool:
    """会話の欄への POST なら受けて True．ほかの道なら何もせず False．"""
    if urlparse(h.path).path != API:
        return False
    if not allow(h) or not same_origin(h):
        h.send_error(HTTPStatus.FORBIDDEN)
        return True
    if not (h.headers.get("Content-Type") or "").startswith("application/json"):
        h.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)  # 別のサイトのフォームからの送信（text/plain など）は断る
        return True
    try:
        data = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))))
    except ValueError:
        h.send_error(HTTPStatus.BAD_REQUEST)
        return True
    if not isinstance(data, dict):
        h.send_error(HTTPStatus.BAD_REQUEST)
        return True
    get_chat(config).submit(data)
    _json(h, {"ok": True})
    return True
