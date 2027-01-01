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
- POST /api/chat              画面からの操作（prompt・answer・interrupt・mode・new・resume・copy）
- GET  /claude-dock/comments.js  コメントの部品（<claude-comments>）
- GET  /claude-dock/api/comments?page=&rev=  コメントの一覧（rev が今と同じなら {"same": true} だけ返す）．DockConfig.comments を有効にしたときだけ
- GET  /claude-dock/api/icon?id=     名簿（claude_dock.directory）で決めたアプリのアイコン
- POST /claude-dock/api/peer         ほかのアプリの Claude からの頼み（この PC か同じ Tailscale の利用者の端末から，合言葉 X-Dock-Token が合うときだけ）
- GET  /claude-dock/api/peer-apps    この PC で動いているアプリの一覧（ほかの PC のアプリが聞く．同じ Tailscale の利用者の端末からだけ）
- POST /claude-dock/api/peer-result  頼んだことの結果（同じ）
- POST /claude-dock/api/peer-log     頼みに応えた回の経過を返す（同じ）
- GET  /api/chat/apps                @ で話しかけられるアプリの一覧
- GET  /api/chat/skills              入力欄で「/」を打ったときのスキル・コマンドの候補（claude_dock.skills）
- GET  /api/chat/peer-log?app=&id=   ほかのアプリに頼んだこと・話しかけたことの，相手の側の経過
- POST /claude-dock/api/comments  コメントの操作（add・edit・reply・state・delete）．書いた人は接続元で決める（who=）

使ってよい接続元は allow で決める（既定はこの PC と Tailscale だけ．Claude はこの PC で道具を使うので，同じ LAN の他の人には開かない）．
コメントを読み書きしてよい接続元は allow_comment で別に決める（既定は allow と同じ．外から招いた人にコメントだけ許すときなど）．
POST は同じオリジンの画面からだけ受ける（ほかのサイトを開いているブラウザから localhost へ送らせる手口を断る）．
"""

from __future__ import annotations

import ipaddress
import json
import re
import secrets
import socket
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from claude_dock import directory
from claude_dock.comments import CLAUDE, get_store
from claude_dock.identity import same_tailnet_user
from claude_dock.identity import who as default_who
from claude_dock.session import DockConfig, get_chat

API = "/api/chat"
COMMENTS = "/claude-dock/api/comments"  # アプリの道とぶつからないように，部品の道の下に置く
PEER = "/claude-dock/api/peer"
PEER_RESULT = "/claude-dock/api/peer-result"
PEER_LOG = "/claude-dock/api/peer-log"
PEER_APPS = "/claude-dock/api/peer-apps"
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


Allow = Callable[[BaseHTTPRequestHandler], bool]
Who = Callable[[BaseHTTPRequestHandler], dict]


def _default_who(h: BaseHTTPRequestHandler) -> dict:
    return default_who(h.client_address[0])


def register(config: DockConfig, port: int) -> None:
    """アプリどうしの会話の一覧にこのアプリを載せる（DockConfig.peer_name があるとき．サーバーを起動したときに呼ぶ）．
    呼ばなくても，画面から最初に欄やコメントの道が呼ばれたときに載る．"""
    if config.peer_name:
        get_chat(config).register_peer(port)


def _register(h: BaseHTTPRequestHandler, config: DockConfig) -> None:
    if config.peer_name:
        register(config, h.server.server_address[1])


def _is_loopback(h: BaseHTTPRequestHandler) -> bool:
    try:
        ip = ipaddress.ip_address(h.client_address[0])
    except ValueError:
        return False
    return (getattr(ip, "ipv4_mapped", None) or ip).is_loopback


def _peer_host_ok(h: BaseHTTPRequestHandler) -> bool:
    """ほかのアプリが送ってよい接続元：この PC か，同じ Tailscale の利用者の端末．"""
    return _is_loopback(h) or same_tailnet_user(h.client_address[0])


def _peer_ok(h: BaseHTTPRequestHandler, config: DockConfig) -> bool:
    """ほかのアプリからの送りか：この PC か同じ Tailscale の利用者の端末から，合言葉が合う．"""
    token = get_chat(config).peer_token if config.peer_name else None
    got = h.headers.get("X-Dock-Token") or ""
    return bool(token and secrets.compare_digest(got, token) and _peer_host_ok(h))


def _peer_from_remote(h: BaseHTTPRequestHandler, data: dict, path: str) -> dict:
    """ほかの PC からの頼み・結果：送り手の名前を「名前@ホスト」にし，頼みなら結果の返し先（送り手のポートと合言葉）を付ける．"""
    if _is_loopback(h):
        return data
    host = h.client_address[0]
    ip = ipaddress.ip_address(host)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    label = default_who(str(ip)).get("name") or str(ip)
    data = {**data, "from": f"{data.get('from') or '?'}@{label}"}
    port, token = data.pop("back_port", None), data.pop("back_token", None)
    if path == PEER and isinstance(port, int) and token:
        h_ = f"[{ip}]" if ip.version == 6 else str(ip)
        data["back"] = {"name": data["from"], "url": f"http://{h_}:{port}", "token": str(token)}
    return data


def handle_get(h: BaseHTTPRequestHandler, config: DockConfig, allow: Allow = _default_allow,
               allow_comment: Allow | None = None, who: Who = _default_who) -> bool:
    """会話の欄・コメントの GET なら答えて True．ほかの道なら何もせず False．"""
    url = urlparse(h.path)
    if url.path == PEER_APPS:
        if not (config.peer_name and _peer_host_ok(h)):
            h.send_error(HTTPStatus.FORBIDDEN)
            return True
        from claude_dock import peers

        _register(h, config)
        keep = ("name", "url", "token", "cwd", "icon", "color")
        _json(h, {"host": socket.gethostname(), "apps": [{k: a.get(k, "") for k in keep} for a in peers.local_apps().values()]})
        return True
    if url.path.startswith((STATIC_PREFIX, API)):
        _register(h, config)
    if url.path == COMMENTS and config.comments_path:
        if not (allow_comment or allow)(h):
            h.send_error(HTTPStatus.FORBIDDEN)
            return True
        q = parse_qs(url.query)
        store = get_store(config.comments_path)
        rev = store.rev()
        if q.get("rev", [""])[0] == rev:
            _json(h, {"rev": rev, "same": True})
        else:
            page = q.get("page", [None])[0]
            _json(h, {"rev": rev, "items": store.list(page), "pending": len(store.pending()), "me": who(h)})
        return True
    if url.path == directory.ICON_PATH:
        got = directory.icon_data(parse_qs(url.query).get("id", [""])[0]) if allow(h) else None
        if not got:
            h.send_error(HTTPStatus.NOT_FOUND)
            return True
        h.send_response(HTTPStatus.OK)
        h.send_header("Content-Type", got[0])
        h.send_header("Content-Length", str(len(got[1])))
        h.send_header("Cache-Control", "private, max-age=86400")  # 中身が変わると場所（v=）も変わる
        h.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")  # SVG を直に開いても何も動かさない
        h.send_header("X-Content-Type-Options", "nosniff")
        h.end_headers()
        h.wfile.write(got[1])
        return True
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
    if url.path == API + "/apps":
        _json(h, chat.peer_apps() if config.peer_name else [])
        return True
    if url.path == API + "/skills":
        from claude_dock.skills import list_skills

        _json(h, list_skills(config.cwd))
        return True
    if url.path == API + "/peer-log":
        q = parse_qs(url.query)
        _json(h, chat.fetch_peer_log(q.get("app", [""])[0], q.get("id", [""])[0]) if config.peer_name else [])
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
        send(chat.self_item())  # 残っている会話を描く前に，このアプリのアイコンを知らせる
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


BODY_MAX = 64 * 1024 * 1024


def _body(h: BaseHTTPRequestHandler, ok: bool) -> dict | None:
    """同じオリジンからの JSON の本文．だめなら断りを返して None．"""
    if not ok or not same_origin(h):
        h.send_error(HTTPStatus.FORBIDDEN)
        return None
    if not (h.headers.get("Content-Type") or "").startswith("application/json"):
        h.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)  # 別のサイトのフォームからの送信（text/plain など）は断る
        return None
    n = int(h.headers.get("Content-Length", 0) or 0)
    if n > BODY_MAX:  # 画像を添えた発言でも収まる大きさ（画像は画面の側で縮めてから送る）
        h.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        return None
    try:
        data = json.loads(h.rfile.read(n))
    except ValueError:
        data = None
    if not isinstance(data, dict):
        h.send_error(HTTPStatus.BAD_REQUEST)
        return None
    return data


def handle_post(h: BaseHTTPRequestHandler, config: DockConfig, allow: Allow = _default_allow,
                allow_comment: Allow | None = None, who: Who = _default_who) -> bool:
    """会話の欄・コメントへの POST なら受けて True．ほかの道なら何もせず False．"""
    path = urlparse(h.path).path
    if path in (PEER, PEER_RESULT, PEER_LOG):
        data = _body(h, _peer_ok(h, config))
        if data is None:
            return True
        chat = get_chat(config)
        if path == PEER_LOG:
            _json(h, {"items": chat.peer_log(str(data.get("id") or ""))})
            return True
        data = _peer_from_remote(h, data, path)
        (chat.peer_request if path == PEER else chat.peer_result)(data)
        _json(h, {"ok": True})
        return True
    if path.startswith((STATIC_PREFIX, API)):
        _register(h, config)
    if path == COMMENTS and config.comments_path:
        data = _body(h, (allow_comment or allow)(h))
        if data is None:
            return True
        by = CLAUDE if data.get("as") == "claude" and allow(h) else who(h)  # Claude として書けるのは会話の欄を使える接続元だけ
        if by.get("kind") == "guest" and data.get("name"):  # 外から招いた人は名乗った名前で（画面で一度聞く）
            by = {**by, "name": str(data["name"]).strip()[:40] or by.get("name")}
        kw = {k: data.get(k) for k in ("id", "page", "key", "quote", "start", "pos", "anchor", "text", "state", "note", "i", "refs")}
        try:
            c = get_store(config.comments_path).apply(str(data.get("op")), by, **kw)
        except KeyError:
            h.send_error(HTTPStatus.NOT_FOUND)
            return True
        except PermissionError as e:
            _json(h, {"error": str(e)}, HTTPStatus.FORBIDDEN)
            return True
        except (ValueError, TypeError) as e:
            _json(h, {"error": str(e)}, HTTPStatus.BAD_REQUEST)
            return True
        _json(h, {"comment": c})
        return True
    if path != API:
        return False
    data = _body(h, allow(h))
    if data is None:
        return True
    get_chat(config).submit(data)
    _json(h, {"ok": True})
    return True
