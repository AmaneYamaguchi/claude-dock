"""アプリの画面の中の Claude との会話（tat app の chat.py から切り出した，2026-12-03）．

Claude Agent SDK で，ターミナルの Claude Code と同じ設定（CLAUDE.md，記憶，許可の規則）のセッションを持つ．
Web サーバーには依存しない．SDK は別のスレッドの asyncio のループで動かし，画面へ送る項目は emit() で溜める．
Web サーバー側（http.py など）は，submit()（画面からの操作）と wait()（溜まった項目を待って受け取る）だけを使う．

- 許可の確認は画面のボタンで答える（DockConfig.pre_allowed の道具は確かめない）
- アプリの会話とターミナルの会話を分ける（利用者の判断，2026-12-03）．アプリが続けるのは，アプリで始めた会話（印 APP_TAG を付ける）だけ．
  ターミナルの会話は読むだけで，「写して続ける」と言われたときだけ写し（fork）を作る．写しが勝手に増えないように
- アプリの会話でも，別の所（ターミナルで claude --resume など）で今開かれていれば続けない（同じ記録に 2 か所から書くと枝分かれする）．
  開かれているかは Claude Code の ~/.claude/sessions/<pid>.json で見る
- 最後の会話の番号を作業場所ごとに覚えておき（saved），アプリを起動し直しても同じ会話に書き足す（会話を増やさない）
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import os
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from claude_dock.proc import alive

# 確かめずに使ってよい道具の既定: 読むことと，git の状態だけ．ほかは画面で確かめる
READ_ONLY_TOOLS = (
    "Read", "Glob", "Grep",
    "Bash(ls:*)", "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(grep:*)", "Bash(wc:*)",
    "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)",
)
# Claude Code から受け取る 1 通の大きさの上限．既定の 1MB では，画像を読んだ道具の結果（base64）で受け取りが止まる
MAX_BUFFER = 64 * 1024 * 1024
# 長い会話を開くときの初めの応答待ち（ミリ秒）．既定の 60 秒では足りないことがある
os.environ.setdefault("CLAUDE_CODE_STREAM_CLOSE_TIMEOUT", "180000")
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "claude-dock"
PERMISSION_MODES = {"default": "毎回確かめる", "auto": "自動（危なそうなものだけ止める）"}
CONTEXT_TAG = "app-context"  # 利用者の発言の頭に添える，開いているページの知らせ
APP_TAG = "claude-dock"  # アプリで始めた会話に付ける印（Claude Code の会話の tag．記録の中に残る）

BASE_NOTE = """
## この会話が動いている場所
あなたは {app_name} の画面にある会話の欄で動いている．
利用者はターミナルではなくアプリの画面を見ていて，iPhone などの音声入力で話しかけることも多い．
音声入力の誤認識（同音の別の語）がありうるので，文脈から読み替え，迷うときは確かめる．返事は日本語で，欄の幅が狭いので短めに．
利用者の発言の頭の <{tag}> は，そのとき利用者が開いていたアプリのページや状態．
確かめずに使える道具は {pre}．ほかは画面のボタンで利用者が許可する．
"""


@dataclasses.dataclass(frozen=True)
class DockConfig:
    """アプリごとの設定．"""

    cwd: Path  # 会話の作業場所（たいていアプリのリポジトリ）
    app_name: str = "Web アプリ"  # Claude に伝えるアプリの呼び名
    app_note: str = ""  # アプリ固有の説明（ページの構成，データの置き場所など）．BASE_NOTE の後に足す
    pre_allowed: tuple[str, ...] = READ_ONLY_TOOLS
    model: str | None = None
    default_mode: str = "auto"  # 許可の確かめ方の既定（tat では利用者の判断で自動に，2026-11-29）
    saved: Path = CACHE / "sessions.json"  # 作業場所ごとの最後の会話の番号
    # 画面のコメント（claude_dock.comments）．使うツールだけ True（置き場は既定の <作業場所>/.claude-dock/comments.jsonl）か置き場を渡す
    comments: Path | bool = False
    # アプリどうしの会話（claude_dock.peers）．使うツールだけ短い名前を付ける（"テーマ分析"，"論文" など．ほかのアプリはこの名前で頼む）
    peer_name: str | None = None
    # 欄の吹き出しの左に出すアイコン（短い文字．既定は名前の頭 2 文字）と色（CSS の色．既定は名前から決まる色）
    peer_icon: str = ""
    peer_color: str = ""
    # 利用の上限で止まったら，上限が解ける時刻に「つづけて」と送って自動で再開する（limit.py）
    auto_resume: bool = True
    # 画面の［再起動］や Claude の道具 restart_app で，サーバーが自分を起動し直す前に呼ぶもの（書きかけの保存など）
    on_restart: Callable[[], None] | None = None
    # アプリが Claude に足す道具（MCP サーバー）．会話を始めるたびに呼ぶ（SDK の MCP サーバーは会話ごとに作る）．
    # 返り値は {名前: サーバー}．アプリどうしの会話（apps）には載らず，このアプリの Claude だけが使える（agy-dock など）
    extra_mcp: Callable[[], dict] | None = None
    extra_allowed: tuple[str, ...] = ()  # 確かめずに使ってよい足した道具（mcp__<名前>__<道具>）

    @property
    def comments_path(self) -> Path | None:
        from claude_dock.comments import default_path

        if self.comments is True:
            return default_path(self.cwd)
        return Path(self.comments) if self.comments else None

    def system_append(self) -> str:
        pre = "，".join(self.pre_allowed) if self.pre_allowed else "ない"
        note = BASE_NOTE.format(app_name=self.app_name, tag=CONTEXT_TAG, pre=pre)
        if self.comments_path:
            from claude_dock.comments import claude_note

            note += claude_note(self.comments_path)
        if self.peer_name:
            from claude_dock import peers

            note += peers.note(self.peer_name)
        return note + self.app_note


# 発言に添える画像（欄に貼る・落とす・選ぶ．2026-12-24）．種類と大きさを絞る（画面の側で長い辺を縮めてから送る）
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
IMAGE_MAX = 8      # 1回に添えられる枚数
IMAGE_BYTES = 6 * 1024 * 1024  # 1枚の base64 の長さの上限


def _images(raw) -> list[dict]:
    """画面から届いた画像（{media_type, data, thumb}）を確かめる．合わないものは捨てる．"""
    out = []
    for x in raw if isinstance(raw, list) else []:
        if not isinstance(x, dict) or x.get("media_type") not in IMAGE_TYPES:
            continue
        data = x.get("data")
        if not isinstance(data, str) or not data or len(data) > IMAGE_BYTES:
            continue
        thumb = x.get("thumb") if isinstance(x.get("thumb"), str) and len(x["thumb"]) < 200_000 else ""
        out.append({"media_type": x["media_type"], "data": data, "thumb": thumb})
    return out[:IMAGE_MAX]


async def _one(message: dict):
    yield message


def _blocks(content) -> list[dict]:
    """メッセージの中身を，画面が描く形（API の content ブロックの辞書）にそろえる．"""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    out = []
    for b in content or []:
        if isinstance(b, dict):
            out.append(b)
            continue
        kind = {"TextBlock": "text", "ThinkingBlock": "thinking", "ToolUseBlock": "tool_use",
                "ToolResultBlock": "tool_result"}.get(type(b).__name__, type(b).__name__)
        out.append({"type": kind, **dataclasses.asdict(b)})
    return out


def _ask_answer(content, app: str) -> str:
    """ask_app の道具の結果から，相手の答えの本文を取り出す（頭の「「app」の答え：」は外す）．"""
    if isinstance(content, list):
        text = "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    else:
        text = str(content or "")
    head = f"「{app}」の答え：\n"
    return text.removeprefix(head)


def _jsonable(obj):
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def live_sessions() -> set[str]:
    """いま動いている Claude Code（ターミナルやほかのアプリ）が開いている会話の番号．"""
    out = set()
    for f in (Path.home() / ".claude" / "sessions").glob("*.json"):
        try:
            d = json.loads(f.read_text())
            if not alive(int(d["pid"])):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if d.get("sessionId"):
            out.add(d["sessionId"])
    return out


def saved_session(saved: Path, cwd: Path) -> str | None:
    try:
        return json.loads(saved.read_text()).get(str(cwd))
    except (OSError, ValueError, AttributeError):
        return None


def remember_session(saved: Path, cwd: Path, sid: str) -> None:
    try:
        d = json.loads(saved.read_text()) if saved.exists() else {}
    except (OSError, ValueError):
        d = {}
    if d.get(str(cwd)) == sid:
        return
    d[str(cwd)] = sid
    with contextlib.suppress(OSError):
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(d))


def is_app_session(info, extra: set[str] = frozenset()) -> bool:
    """アプリで始めた会話か．印があるか，印を付ける前に欄で始めた会話（最初の発言にページの知らせ）か，extra に入っているか．"""
    return (info.tag == APP_TAG or (info.first_prompt or "").lstrip().startswith(f"<{CONTEXT_TAG}>")
            or info.session_id in extra)


class Chat:
    """1 つの Claude のセッション．画面を開き直しても続くよう，接続とは切り離して持つ．
    スレッドから呼ぶのは submit()・sessions()・history()・wait()・state() だけ（ほかはループのスレッドで動く）．"""

    def __init__(self, config: DockConfig):
        self.config = config
        self.cwd = str(config.cwd)
        self.client = None
        self.session_id: str | None = None
        self.lost: str | None = None  # 接続が切れた会話（次に送るときにつなぎ直す）
        self.busy = False
        self.limited: dict | None = None  # 利用の上限で止まった回：{"reset": 時刻（epoch 秒）か None, "text": 知らせの文}
        self._resume_task = None
        self.mode = config.default_mode
        self.items: list[tuple[int, dict, bool]] = []  # (番号, 画面に送るもの, 開き直したときに送り直すか)
        self.seq = 0
        self.cond = threading.Condition()
        self.pending: dict[str, asyncio.Future] = {}  # 許可の確認の答え待ち
        self._n = 0
        self._reader = None
        self._tagged: set[str] = set()
        self._asked: dict[str, str] = {}  # 記録を読み直すとき：ask_app の道具の id → 頼んだアプリ
        # アプリどうしの会話（peers）
        self.peer_url: str | None = None  # 一覧に載せた自分の URL
        self.peer_token: str | None = None  # ほかのアプリがこのアプリに送るときの合言葉
        self.waiters: dict[str, asyncio.Future] = {}  # 頼んだことの結果待ち（id → 結果）
        self.waiting_on: dict[str, str] = {}  # 結果待ちの相手（id → アプリ名）
        self.mentions: dict[str, str] = {}  # 利用者が @ で直接話しかけた相手（id → アプリ名．返事は欄に出すだけ）
        self.back: dict[str, dict] = {}  # ほかの PC からの頼みの，結果の返し先（id → {name, url, token}）
        self.inbox: list[dict] = []  # 頼まれたこと・後から届いた結果（会話が空くのを待っている）
        self.serving: dict | None = None  # いま応えている頼み {id, from, depth}
        self.turn_text = ""  # この回の最後の返事（頼まれた回なら，これを頼んだ側に返す）
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, name="claude-dock", daemon=True).start()
        last = saved_session(config.saved, config.cwd)
        if last and last not in live_sessions():  # 前に起動したときの会話．次に送るとそこへ書き足す
            asyncio.run_coroutine_threadsafe(self._restore(last), self.loop)

    # ---- スレッドから ----
    def submit(self, data: dict) -> None:
        asyncio.run_coroutine_threadsafe(self.handle(data), self.loop)

    def wait(self, after: int, timeout: float) -> list[tuple[int, dict]]:
        """after より後の項目．無ければ timeout 秒まで待つ．after が -1 なら残すものを最初から（流れの途中の差分は除く）．"""
        with self.cond:
            if after < 0:
                return [(n, it) for n, it, keep in self.items if keep]
            if not any(n > after for n, _, _ in self.items[-1:]):
                self.cond.wait(timeout)
            return [(n, it) for n, it, _ in self.items if n > after]

    # ---- アプリどうしの会話（スレッドから） ----
    def register_peer(self, port: int) -> None:
        """このアプリを一覧に載せる（名前が無ければ何もしない）．載せた後も，画面から呼ばれるたびに（5 秒に一度まで）
        登録が消えていたり，止まった別のものに上書きされていたりしないかを確かめ，そうなら同じ合言葉で載り直す．"""
        if not self.config.peer_name:
            return
        import atexit
        import time

        from claude_dock import peers

        if self.peer_token:
            if time.monotonic() - getattr(self, "_peer_checked", 0) < 5:
                return
            self._peer_checked = time.monotonic()
            self._check_update()
            if peers.needs_reregister(self.config.peer_name, self.peer_token):
                peers.register(self.config.peer_name, self.peer_url, self.cwd, self.config.peer_icon, self.config.peer_color,
                               token=self.peer_token)
            return
        self.peer_url = f"http://127.0.0.1:{port}"
        self.peer_token = peers.register(self.config.peer_name, self.peer_url, self.cwd,
                                         self.config.peer_icon, self.config.peer_color)
        self._peer_checked = time.monotonic()
        atexit.register(peers.unregister, self.config.peer_name, self.peer_token)

    def _check_update(self) -> None:
        """claude-dock の新しい版があるか（一分に一度まで）．変われば画面に state を送る（欄の上に帯が出る）．"""
        from claude_dock import peers

        if time.monotonic() - getattr(self, "_update_checked", -1e9) < 60:
            return
        self._update_checked = time.monotonic()
        u = peers.newer_dock(self.config.peer_name)
        if (u or {}).get("rev") != (getattr(self, "update", None) or {}).get("rev"):
            self.update = u
            self.emit(self.state(), keep=False)

    def peer_apps(self) -> list[dict]:
        """@ で話しかけられるアプリ（自分のほか）．"""
        from claude_dock import directory, peers

        return [{"name": a["name"], "icon": a.get("icon", ""), "color": a.get("color", ""),
                 "img": directory.icon_url(a["id"]), "old": directory.aliases(a["id"])}
                for a in sorted(peers.apps().values(), key=lambda a: a["name"]) if a["id"] != self.config.peer_name]

    def peer_log(self, rid: str) -> list[dict]:
        """頼み（rid）に応えた回の経過：その頼みの後から，次の発言の前までの返事と道具（今の会話の記録から）．"""
        from claude_agent_sdk import get_session_messages

        sid = self.session_id or self.lost
        if not sid:
            return []
        try:
            msgs = get_session_messages(sid, directory=self.cwd)
        except Exception:  # noqa: BLE001
            return []
        out, on = [], False
        for m in msgs:
            for it in self._history_items(m):
                if it["kind"] in ("peer_in", "peer_back", "user"):
                    if on:
                        return out
                    on = it["kind"] == "peer_in" and it.get("id") == rid
                elif on and it["kind"] in ("assistant", "peer_out"):
                    out.append(it)
        return out if on else []

    def fetch_peer_log(self, app: str, rid: str) -> list[dict]:
        """ほかのアプリに，頼み（rid）の経過を聞く．"""
        from claude_dock import peers

        target = peers.find(app)
        if not target:
            return []
        try:
            return peers.post(target, "/claude-dock/api/peer-log", {"id": rid}).get("items", [])
        except Exception:  # noqa: BLE001
            return []

    def peer_request(self, data: dict) -> None:
        asyncio.run_coroutine_threadsafe(self._peer_request(data), self.loop)

    def peer_result(self, data: dict) -> None:
        asyncio.run_coroutine_threadsafe(self._peer_result(data), self.loop)

    def self_item(self) -> dict:
        """このアプリの名前とアイコン（欄がつないだ直後，残っている会話より先に送る．吹き出しのアイコンに使う）．"""
        return {"kind": "self", **self._face()}

    def _face(self) -> dict:
        from claude_dock import directory

        me = self.config.peer_name
        return {"peer": directory.call(me) if me else me, "icon": self.config.peer_icon, "color": self.config.peer_color,
                "img": directory.icon_url(me) if me else "", "old": directory.aliases(me) if me else []}

    def state(self) -> dict:
        return {"kind": "state", "session": self.session_id or self.lost, "busy": self.busy, "mode": self.mode,
                "modes": PERMISSION_MODES, **self._face(),
                "limited": self.limited, "update": getattr(self, "update", None)}

    def _mine(self) -> set[str]:
        """印がまだ無くてもアプリの会話とみなすもの: 前に覚えた最後の会話と，この起動で作った会話．"""
        last = saved_session(self.config.saved, self.config.cwd)
        return self._tagged | ({last} if last else set())

    def sessions(self) -> list[dict]:
        """この作業場所の会話の一覧．app はアプリの会話か（違うものはターミナルなどの会話で，読むだけ）．"""
        from claude_agent_sdk import list_sessions

        try:
            infos = list_sessions(directory=self.cwd, limit=30)
        except Exception:  # noqa: BLE001
            return []
        mine = self._mine()
        return [{"id": s.session_id, "title": s.custom_title or s.summary or s.first_prompt or s.session_id,
                 "t": (s.last_modified or 0) / 1000, "app": is_app_session(s, mine)} for s in infos]

    def is_app(self, sid: str) -> bool:
        from claude_agent_sdk import get_session_info

        try:
            info = get_session_info(sid, directory=self.cwd)
        except Exception:  # noqa: BLE001
            return False
        return info is not None and is_app_session(info, self._mine())

    def _tag(self, sid: str) -> None:
        """アプリの会話に印を付ける（一度だけ．記録ができる最初の返事の後に呼ぶ）．"""
        from claude_agent_sdk import get_session_info, tag_session

        if sid in self._tagged:
            return
        self._tagged.add(sid)
        with contextlib.suppress(Exception):  # 印が付かなくても，この起動の間は _tagged で見分ける
            info = get_session_info(sid, directory=self.cwd)
            if info is not None and info.tag != APP_TAG:
                tag_session(sid, APP_TAG, directory=self.cwd)

    def history(self, sid: str) -> list[dict]:
        """前の会話を読むだけ（読むだけの閲覧者用．会話をつながない）．"""
        from claude_agent_sdk import get_session_messages

        try:
            msgs = get_session_messages(sid, directory=self.cwd)
        except Exception:  # noqa: BLE001
            return []
        return [it for m in msgs for it in self._history_items(m)]

    # ---- ループのスレッドで ----
    def emit(self, item: dict, keep: bool = True) -> None:
        with self.cond:
            self.seq += 1
            self.items.append((self.seq, item, keep))
            if len(self.items) > 4000:  # 流れの途中の差分（送り直さないもの）は古いものから捨てる
                self.items = [x for x in self.items if x[2] or x[0] > self.seq - 500]
            self.cond.notify_all()

    async def ask(self, tool_name, tool_input, title, can_always) -> dict:
        self._n += 1
        rid = f"p{self._n}"
        fut = self.loop.create_future()
        self.pending[rid] = fut
        self.emit({"kind": "permission", "id": rid, "tool": tool_name, "input": _jsonable(tool_input),
                   "title": title, "can_always": can_always})
        ans = await fut
        self.emit({"kind": "permission_done", "id": rid, "answer": ans.get("answer")})
        return ans

    async def _can_use_tool(self, tool_name, tool_input, context):
        from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

        ans = await self.ask(tool_name, tool_input, getattr(context, "title", None), bool(context.suggestions))
        if ans.get("answer") == "deny":
            return PermissionResultDeny(message=ans.get("message") or "利用者が許可しなかった")
        if ans.get("answer") == "always":
            return PermissionResultAllow(updated_permissions=context.suggestions)
        return PermissionResultAllow()

    async def start(self, resume: str | None = None, fork: bool = False) -> None:
        """新しい会話か，resume の会話の続き．fork なら写しを作って続け（ターミナルの会話を写すとき），そうでなければ同じ会話に書き足す．"""
        from claude_agent_sdk import (
            ClaudeAgentOptions,
            ClaudeSDKClient,
            get_session_messages,
        )

        await self.stop()
        with self.cond:
            self.items = []
        self.emit({"kind": "reset"}, keep=False)
        self.session_id = None
        self.lost = None
        opts = ClaudeAgentOptions(
            cwd=self.cwd,
            setting_sources=["user", "project", "local"],
            system_prompt={"type": "preset", "preset": "claude_code", "append": self.config.system_append()},
            can_use_tool=self._can_use_tool,
            allowed_tools=list(self.config.pre_allowed) + list(self.config.extra_allowed)
            + (["mcp__apps__list_apps", "mcp__apps__ask_app"] if self.config.peer_name else []),
            mcp_servers={**({"apps": self._peer_tools()} if self.config.peer_name else {}), "dock": self._dock_tools(),
                         **(self.config.extra_mcp() if self.config.extra_mcp else {})},
            include_partial_messages=True,
            resume=resume,
            fork_session=bool(resume) and fork,  # 写すときは元の会話（ターミナルの会話）を書き換えない
            model=self.config.model,
            permission_mode=self.mode,
            max_buffer_size=MAX_BUFFER,
        )
        self.client = ClaudeSDKClient(opts)
        await self.client.connect()
        self._reader = asyncio.create_task(self._read())
        if resume:
            for m in get_session_messages(resume, directory=self.cwd):
                for item in self._history_items(m):
                    self.emit(item)
            self.emit({"kind": "notice", "text": "ターミナルのチャットを複製しました．以降はこのアプリのチャットとして続きます（元のチャットは変更されません）"
                       if fork else "この会話の続きです"})
        self.emit(self.state(), keep=False)

    async def _restore(self, sid: str) -> None:
        """起動し直した後，前の会話を画面に出しておく（つなぐのは次に送るとき）．"""
        from claude_agent_sdk import get_session_messages

        try:
            msgs = await asyncio.to_thread(get_session_messages, sid, directory=self.cwd)
        except Exception:  # noqa: BLE001
            return
        if self.client or self.session_id:
            return
        self.lost = sid
        for m in msgs:
            for item in self._history_items(m):
                self.emit(item)
        self.emit({"kind": "notice", "text": "前回のチャットの続きです．送信するとこのチャットに追加されます（+ New で新規チャット）"})
        self.emit(self.state(), keep=False)

    async def stop(self) -> None:
        for fut in self.pending.values():
            if not fut.done():
                fut.set_result({"answer": "deny", "message": "会話を切り替えた"})
        self.pending.clear()
        if self._reader:
            self._reader.cancel()
        if self.client:
            with contextlib.suppress(Exception):
                await self.client.disconnect()
        self.client, self._reader, self.busy = None, None, False

    def _history_items(self, m) -> list[dict]:
        msg = m.message or {}
        role = msg.get("role") or m.type
        blocks = _blocks(msg.get("content"))
        if role == "user":
            if blocks and all(b.get("type") == "tool_result" for b in blocks):
                out = [{"kind": "tool_results", "blocks": blocks}]
                for b in blocks:  # ほかのアプリに頼んだことの結果（ask_app の道具の結果）
                    app = self._asked.pop(b.get("tool_use_id"), None)
                    if app:
                        out.append({"kind": "peer_back", "from": app, "id": "", "text": _ask_answer(b.get("content"), app)})
                return out
            texts = [b for b in blocks if b.get("type") == "text"]
            if texts:
                from claude_dock import directory, peers

                got = peers.parse(texts[0].get("text") or "")
                if got:  # ほかのアプリからの頼み・結果
                    kind, attr, body = got
                    return [{"kind": "peer_in" if kind == peers.TAG_IN else "peer_back", "from": directory.call(attr.get("from", "?")),
                             "id": attr.get("id", ""), "text": body, "user": attr.get("user") == "1"}]
            for b in texts:  # 頭に添えたページの知らせは，履歴には出さない
                if f"</{CONTEXT_TAG}>" in (b.get("text") or ""):
                    b["text"] = b["text"].split(f"</{CONTEXT_TAG}>", 1)[1].lstrip()
            if not texts or any("<command-" in (b.get("text") or "") or "<system-reminder>" in (b.get("text") or "")
                                for b in texts):
                return []
            n_img = sum(1 for b in blocks if b.get("type") == "image")  # 添えた画像は，履歴では枚数の印だけ出す
            return [{"kind": "user", "blocks": texts + [{"type": "image", "thumb": ""}] * n_img}]
        from claude_dock import directory

        out = [{"kind": "assistant", "blocks": blocks}]
        for b in blocks:  # ほかのアプリに頼んだこと
            if b.get("type") == "tool_use" and b.get("name") == "mcp__apps__ask_app":
                x = b.get("input") or {}
                out.append({"kind": "peer_out", "to": directory.call(x.get("app", "?")), "text": x.get("text", "")})
                if b.get("id"):
                    self._asked[b["id"]] = directory.call(x.get("app", "?"))
        return out

    async def _read(self) -> None:
        from claude_agent_sdk import (
            AssistantMessage,
            ResultMessage,
            StreamEvent,
            SystemMessage,
            UserMessage,
        )

        try:
            async for msg in self.client.receive_messages():
                if isinstance(msg, StreamEvent):
                    ev = msg.event or {}
                    if ev.get("type") == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                        self.emit({"kind": "delta", "text": ev["delta"]["text"]}, keep=False)
                elif isinstance(msg, AssistantMessage):
                    blocks = _blocks(msg.content)
                    if getattr(msg, "error", None) == "rate_limit":  # 利用の上限：解ける時刻を覚える（自動の再開に使う）
                        from claude_dock import limit

                        note = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                        self.limited = {"reset": limit.reset_time(note), "text": note, "spend": limit.is_spend_limit(note)}
                    self.emit({"kind": "assistant", "blocks": blocks})
                    texts = [b["text"] for b in blocks if b.get("type") == "text" and b.get("text")]
                    if texts:
                        self.turn_text = texts[-1]
                elif isinstance(msg, UserMessage):
                    blocks = _blocks(msg.content)
                    if any(b.get("type") == "tool_result" for b in blocks):
                        self.emit({"kind": "tool_results", "blocks": blocks})
                elif isinstance(msg, SystemMessage):
                    sid = (msg.data or {}).get("session_id")
                    if msg.subtype == "init" and sid:
                        self.session_id = sid
                        remember_session(self.config.saved, self.config.cwd, sid)
                        self.emit(self.state(), keep=False)
                elif isinstance(msg, ResultMessage):
                    self.busy = False
                    self.session_id = msg.session_id or self.session_id
                    if self.session_id and self.session_id not in self._tagged:
                        await asyncio.to_thread(self._tag, self.session_id)
                    self.emit({"kind": "result", "ms": msg.duration_ms, "error": msg.is_error})
                    if not msg.is_error and self.limited:  # 上限が解けて回が終わった
                        self.limited = None
                    self.emit(self.state(), keep=False)
                    await self._turn_done(msg.is_error)
                    if self.limited:
                        self._schedule_resume()
        except asyncio.CancelledError:
            return
        except Exception as e:  # noqa: BLE001  セッションが落ちたら画面に出し，次に送るときに同じ会話へつなぎ直す
            self._lose(str(e))
            return
        self._lose("Claude Code が終わった")  # 子プロセスが落ちると，例外なしに受け取りが終わる

    # ---- 利用の上限で止まったときの自動の再開 ----
    def _schedule_resume(self) -> None:
        from claude_dock import limit

        lim = self.limited or {}
        if not self.config.auto_resume:
            return
        if lim.get("spend"):  # 月の支払いの上限は時刻では解けない：知らせるだけ
            self.emit({"kind": "notice", "text": "利用上限（月額の支払い）に達したため停止しました．自動では再開しません"})
            return
        at = limit.resume_at(lim.get("reset"))
        if self._resume_task and not self._resume_task.done():
            self._resume_task.cancel()
        self._resume_task = self.loop.create_task(self._resume_later(at))
        self.emit({"kind": "notice", "text": f"利用上限に達したため停止しました．{limit.fmt(at)} に自動で再開します"})

    async def _resume_later(self, at: float) -> None:
        import time as _time

        from claude_dock import limit

        await asyncio.sleep(max(0.0, at - _time.time()))
        if not self.limited:
            return
        if self.busy:  # 人が先に動かしている
            return
        self.emit({"kind": "notice", "text": "利用上限が解除されたため，停止していた作業を再開します"})
        await self._send(limit.RESUME_PROMPT, show={"kind": "user", "blocks": [{"type": "text", "text": limit.RESUME_PROMPT}]})

    def _lose(self, why: str) -> None:
        self.busy = False
        self.lost = self.session_id
        self.emit({"kind": "error", "text": f"Claude との接続が切れました：{why}"
                   + ("．次に送ると，同じ会話につなぎ直します" if self.lost else "")})
        self.emit(self.state(), keep=False)
        self.loop.create_task(self._drop())

    async def _drop(self) -> None:
        """受け取りが止まった接続を閉じる（Claude Code の子プロセスを残さない）．会話の番号は lost に残す．"""
        client, self.client, self._reader = self.client, None, None
        if client:
            with contextlib.suppress(Exception):
                await client.disconnect()

    async def handle(self, data: dict) -> None:
        try:
            await self._handle(data)
        except Exception as e:  # noqa: BLE001
            self.busy = False
            self.emit({"kind": "error", "text": f"{type(e).__name__}: {e}"})
            self.emit(self.state(), keep=False)

    async def _handle(self, data: dict) -> None:
        kind = data.get("kind")
        if kind == "prompt":
            text = (data.get("text") or "").strip()
            images = _images(data.get("images"))
            if not text and not images:
                return
            if not text:
                text = "（画像）"
            page = (data.get("page") or "").strip()
            if not text.startswith("/") and page:  # /compact などの命令はそのまま
                text_q = f"<{CONTEXT_TAG}>開いているページ: {page}</{CONTEXT_TAG}>\n\n{text}"
            else:
                text_q = text
            # 欄に出すのは小さな見本だけ（流れは残してつなぐたびに送り直すので，元の画像は載せない）
            show = {"kind": "user", "blocks": [{"type": "text", "text": text}]
                    + [{"type": "image", "thumb": im["thumb"]} for im in images]}
            await self._send(text_q, show=show, images=images)
        elif kind == "mention":  # 利用者が @ でほかのアプリの Claude に直接話しかける
            await self._mention(str(data.get("app") or ""), (data.get("text") or "").strip())
        elif kind == "answer":
            fut = self.pending.pop(data.get("id"), None)
            if fut and not fut.done():
                fut.set_result(data)
        elif kind == "interrupt" and self.client:
            await self.client.interrupt()
        elif kind == "mode" and data.get("mode") in PERMISSION_MODES:
            self.mode = data["mode"]
            if self.client:
                await self.client.set_permission_mode(self.mode)
            self.emit(self.state(), keep=False)
        elif kind == "new":
            await self.start()
        elif kind == "restart":
            self.request_restart()
        elif kind == "resume" and data.get("id"):  # アプリの会話を続ける
            sid = data["id"]
            if sid == (self.session_id or self.lost) and self.client:
                return  # 今の会話
            if not await asyncio.to_thread(self.is_app, sid):
                self.emit({"kind": "error", "text": "ターミナルのチャットはこのアプリから再開できません（閲覧するか，複製して続けてください）"})
                return
            if sid in live_sessions():
                self.emit({"kind": "error", "text": self._elsewhere()})
                return
            await self.start(resume=sid)
        elif kind == "copy" and data.get("id"):  # ターミナルなどの会話を写して，アプリの会話として続ける
            await self.start(resume=data["id"], fork=True)

    async def _send(self, text: str, show: dict | None = None, images: list[dict] | None = None) -> bool:
        """会話に発言を送る（つながっていなければつなぐ）．送れなければ False．"""
        if not self.client:
            if self.lost and self.lost in live_sessions():
                self.emit({"kind": "error", "text": self._elsewhere()})
                return False
            await (self.start(resume=self.lost) if self.lost else self.start())
        if show:
            self.emit(show)
        self.busy = True
        self.turn_text = ""
        self.emit(self.state(), keep=False)
        if images:  # 画像を添えるときは，content のブロックの並びで送る
            content = [{"type": "text", "text": text}] + [
                {"type": "image", "source": {"type": "base64", "media_type": im["media_type"], "data": im["data"]}} for im in images]
            await self.client.query(_one({"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None}))
        else:
            await self.client.query(text)
        return True

    # ---- アプリどうしの会話（ループのスレッドで） ----
    def _peer_tools(self):
        from claude_agent_sdk import create_sdk_mcp_server, tool

        from claude_dock import peers

        def text(s):
            return {"content": [{"type": "text", "text": s}]}

        @tool("list_apps", "同じ PC とほかの PC（名前@ホスト）で動いている，頼みごとのできるアプリの一覧（名前・作業場所）", {})
        async def list_apps(args):
            me = self.config.peer_name
            rows = [f"- {a['name']}（{a['cwd']}）" for a in peers.apps().values() if a["id"] != me]
            return text("\n".join(rows) or "ほかに動いているアプリはない")

        @tool("ask_app", f"ほかのアプリの Claude に頼みごとをし，相手が終えるまで（最大 {peers.WAIT // 60} 分）待って答えを受け取る．"
              "app は list_apps の名前，text は頼みの中身（目的・必要な形・置き場所を具体的に）", {"app": str, "text": str})
        async def ask_app(args):
            return text(await self._ask(str(args.get("app") or ""), str(args.get("text") or "")))

        return create_sdk_mcp_server("apps", tools=[list_apps, ask_app])

    def _dock_tools(self):
        """このアプリ自身の道具（再起動）．"""
        from claude_agent_sdk import create_sdk_mcp_server, tool

        @tool("restart_app", "このアプリ（サーバー）を起動し直す．claude-dock やアプリの Python のコードを変えて再起動が要るときに使う．"
              "今の返事が終わってから起動し直し，画面は自動で読み込み直す．会話は記録から続く", {})
        async def restart_app(args):
            self.request_restart()
            return {"content": [{"type": "text", "text": "この返事が終わったら起動し直す．利用者には「再起動します」と短く伝えて返事を終える"}]}

        return create_sdk_mcp_server("dock", tools=[restart_app])

    # ---- 再起動（画面の［再起動］・道具 restart_app） ----
    def request_restart(self) -> None:
        """返事の最中なら終わってから，そうでなければすぐに起動し直す．"""
        if self.busy:
            self.restart_pending = True
            self.emit({"kind": "notice", "text": "現在の応答の完了後に，アプリを再起動します"})
            return
        self._restart_now()

    def _restart_now(self) -> None:
        import sys

        self.restart_pending = False
        self.emit({"kind": "restarting"}, keep=False)
        if self.config.on_restart:
            try:
                self.config.on_restart()
            except Exception as e:  # noqa: BLE001  保存に失敗しても起動し直す（知らせだけ）
                self.emit({"kind": "error", "text": f"再起動前の終了処理に失敗しました：{e}"})
        argv = list(getattr(sys, "orig_argv", None) or [sys.executable, *sys.argv])

        def go():
            try:
                os.execv(sys.executable, [sys.executable, *argv[1:]])
            except OSError as e:
                self.emit({"kind": "error", "text": f"再起動に失敗しました：{e}（ターミナルから再起動してください）"})

        threading.Timer(0.8, go).start()  # 画面に「起動し直す」が届いてから

    async def _ask(self, app: str, body: str) -> str:
        from claude_dock import peers

        me = self.config.peer_name
        target = peers.find(app)
        if not target or target["id"] == me:
            names = [n for n, a in peers.apps().items() if a["id"] != me]
            return f"「{app}」というアプリは動いていないか，名簿で呼べるようになっていない（動いているもの：{'，'.join(names) or 'なし'}）"
        app = target["name"]
        if target.get("relay"):  # 中継の相手：渡すだけで待たない（結果は後から peer-result で届く）
            rid = secrets.token_hex(4)
            try:
                got = await asyncio.to_thread(peers.send_relay, target, {"from": me, "id": rid, "text": body, "url": self.peer_url or ""})
            except Exception as e:  # noqa: BLE001
                return f"「{app}」に渡せなかった：{e}"
            self.emit({"kind": "peer_out", "to": app, "id": rid, "text": body})
            return f"「{app}」に渡した（{got or '受付済み'}）．相手は待たない．結果は後からこの会話に <{peers.TAG_BACK}> として届く"
        depth = (self.serving["depth"] if self.serving else 0) + 1
        if depth > peers.MAX_DEPTH:
            return f"頼みの往復が {peers.MAX_DEPTH} 段を超えるので送らない．頼んだ側への答えの中で，必要なことを伝える"
        rid = secrets.token_hex(4)
        fut = self.loop.create_future()
        self.waiters[rid] = fut
        self.waiting_on[rid] = app
        try:
            await asyncio.to_thread(peers.post, target, "/claude-dock/api/peer", {"from": me, "id": rid, "text": body, "depth": depth, **self._back_info()})
        except Exception as e:  # noqa: BLE001
            self.waiters.pop(rid, None)
            self.waiting_on.pop(rid, None)
            return f"「{app}」に送れなかった：{e}"
        self.emit({"kind": "peer_out", "to": app, "id": rid, "text": body})
        try:
            ans = await asyncio.wait_for(asyncio.shield(fut), peers.WAIT)
        except TimeoutError:
            return f"「{app}」はまだ作業中（{peers.WAIT // 60} 分待った）．終わったら結果がこの会話に <{peers.TAG_BACK}> として届く"
        finally:
            self.waiting_on.pop(rid, None)
        return f"「{app}」の答え：\n{ans}"

    async def _mention(self, app: str, body: str) -> None:
        from claude_dock import peers

        target = peers.find(app) if self.config.peer_name else None
        if not body:
            return
        if not target or target["id"] == self.config.peer_name:
            self.emit({"kind": "error", "text": f"「{app}」は起動していないか，呼べるようになっていません"})
            return
        app = target["name"]
        if target.get("relay"):  # 中継の相手：この欄の Claude が文脈をまとめて渡す（利用者が説明し直さなくて済むように）
            text = (f"（利用者が @{app} で「{app}」への頼みを書いた．「{app}」は中継の相手で，この会話を見られない．"
                    f"この会話の文脈（目的・経緯・決まったこと・関係するファイル・報告の仕方）をまとめて頼みの中身に添え，"
                    f"mcp__apps__ask_app で「{app}」に渡す．渡したら，何を渡したかを利用者に短く伝える）\n\n{body}")
            await self._send(text, show={"kind": "user", "blocks": [{"type": "text", "text": body}]})
            return
        rid = secrets.token_hex(4)
        self.mentions[rid] = app
        self.emit({"kind": "mention_out", "to": app, "id": rid, "text": body})
        try:
            await asyncio.to_thread(peers.post, target, "/claude-dock/api/peer",
                                    {"from": self.config.peer_name, "id": rid, "text": body, "depth": 1, "user": True, **self._back_info()})
        except Exception as e:  # noqa: BLE001
            self.mentions.pop(rid, None)
            self.emit({"kind": "error", "text": f"「{app}」への送信に失敗しました：{e}"})

    def _back_info(self) -> dict:
        """頼みに添える，結果の返し先（ほかの PC の相手が使う．同じ PC の相手は一覧から引く）．"""
        port = urlparse(self.peer_url or "").port
        return {"back_port": port, "back_token": self.peer_token} if port and self.peer_token else {}

    async def _peer_request(self, data: dict) -> None:
        from claude_dock import directory, peers

        if isinstance(data.get("back"), dict) and data.get("id"):
            self.back[str(data["id"])] = data["back"]
        sender, rid, body = directory.call(str(data.get("from") or "?")), str(data.get("id") or ""), str(data.get("text") or "")
        depth = int(data.get("depth") or 1)
        user = bool(data.get("user"))
        if depth > peers.MAX_DEPTH or not body:
            await self._reply(sender, rid, "受け付けなかった（頼みの往復が多すぎるか，中身が空）")
            return
        if sender in self.waiting_on.values():  # こちらが相手の答えを待っている最中（互いに待ち合って止まらないように）
            await self._reply(sender, rid, "こちらはあなたの答えを待っている最中なので受けられない．聞きたいことは，こちらへの答えの中に書いてほしい")
            return
        self.inbox.append({"kind": "request", "from": sender, "id": rid, "text": body, "depth": depth, "user": user})
        if self.busy:
            self.emit({"kind": "notice", "text": f"「{sender}」から依頼が届きました（現在の応答の完了後に対応します）"})
        await self._drain()

    async def _peer_result(self, data: dict) -> None:
        from claude_dock import directory

        app, rid, body = directory.call(str(data.get("from") or "?")), str(data.get("id") or ""), str(data.get("text") or "")
        if rid in self.mentions:  # 利用者が @ で話しかけた相手の返事：欄に出すだけ（このアプリの Claude には渡さない）
            self.emit({"kind": "peer_back", "from": app, "id": rid, "text": body, "mention": True})
            self.mentions.pop(rid, None)
            return
        fut = self.waiters.pop(rid, None)
        if fut and not fut.done():  # 道具がまだ待っている（会話はつながっている）
            self.emit({"kind": "peer_back", "from": app, "id": rid, "text": body})
            fut.set_result(body)
            return
        self.inbox.append({"kind": "result", "from": app, "id": rid, "text": body})  # 待ちきれなかった頼みの結果
        await self._drain()

    async def _drain(self) -> None:
        """会話が空いていれば，待っている頼み・結果を一つ送る．"""
        from claude_dock import peers

        if self.busy or not self.inbox:
            return
        x = self.inbox.pop(0)
        if x["kind"] == "request":
            self.serving = x
            ok = await self._send(peers.request_text(x["from"], x["id"], x["text"], x["depth"], x.get("user", False)),
                                  show={"kind": "peer_in", "from": x["from"], "id": x["id"], "text": x["text"], "user": x.get("user", False)})
            if not ok:
                self.serving = None
                await self._reply(x["from"], x["id"], "受け付けられなかった（このアプリの会話がほかで開かれている）")
        else:
            await self._send(peers.result_text(x["from"], x["id"], x["text"]),
                             show={"kind": "peer_back", "from": x["from"], "id": x["id"], "text": x["text"]})

    async def _turn_done(self, error: bool) -> None:
        """一回の返事が終わった．頼まれた回なら結果を返し，待っているものがあれば次を送る．"""
        x, self.serving = self.serving, None
        if x:
            await self._reply(x["from"], x["id"], (self.turn_text or "（答えがなかった）") + ("\n（途中で止まった）" if error else ""))
        if getattr(self, "restart_pending", False):  # 返事が終わったので起動し直す（待っている頼みは起動し直したあとに来る）
            self._restart_now()
            return
        await self._drain()

    async def _reply(self, app: str, rid: str, body: str) -> None:
        from claude_dock import peers

        target = self.back.pop(rid, None) or peers.find(app, anyone=True)
        if not target:
            self.emit({"kind": "error", "text": f"「{app}」が動いていないので，結果を返せなかった"})
            return
        try:
            await asyncio.to_thread(peers.post, target, "/claude-dock/api/peer-result",
                                    {"from": self.config.peer_name, "id": rid, "text": body})
            self.emit({"kind": "notice", "text": f"→ 「{app}」に結果を返信しました"})
        except Exception as e:  # noqa: BLE001
            self.emit({"kind": "error", "text": f"「{app}」に結果を返せなかった：{e}"})

    @staticmethod
    def _elsewhere() -> str:
        return ("この会話は別の所（ターミナルなど）で開かれています．同じ記録に 2 か所から書くと枝分かれするので，"
                "そちらを終えて（/exit）からもう一度送ってください")


_chats: dict[str, Chat] = {}
_lock = threading.Lock()


def get_chat(config: DockConfig) -> Chat:
    """作業場所ごとに 1 つの会話（最初に呼ばれたときに作る）．"""
    key = str(config.cwd)
    with _lock:
        if key not in _chats:
            _chats[key] = Chat(config)
        return _chats[key]
