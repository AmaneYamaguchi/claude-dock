"""アプリの名簿（2027-01-01）：アプリの呼び方・呼んでよいか・アイコンを，この PC で 1 か所にまとめて決める．

- ~/.config/claude-dock/directory.json（環境変数 CLAUDE_DOCK_DIRECTORY でその場所を変えられる）
    {"apps": {"<登録名>": {"call": "呼び方", "old": ["前の呼び方"], "allow": true}}}
  登録名は DockConfig.peer_name（ほかの PC のアプリは「名前@ホスト」）．アプリの間の送り・登録は登録名のまま行い，
  画面・Claude に見せる名前と @・ask_app で受ける名前だけを読み替える（名簿を知らない版の claude-dock とも話せる）
- 名簿が無ければ，これまでどおり全部のアプリを登録名で呼べる．名簿があれば，allow が true のアプリだけを呼べる
  （足したばかりのアプリは，名簿で許すまで呼べない）．中継の相手は relays.json に手で書くものなので，名簿に無くても呼べる
- 隣の icons.json：{"<登録名>": "data:image/…;base64,…"}．あれば，吹き出しのアイコンとページの favicon の両方に使う
- 書くのはアプリのハブ（app-hub）．ここは読むだけで，変わればすぐ効く（起動し直さなくてよい）
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import quote

ICON_PATH = "/claude-dock/api/icon"
_cache: dict[Path, tuple] = {}


def path() -> Path:
    return Path(os.environ.get("CLAUDE_DOCK_DIRECTORY") or Path.home() / ".config" / "claude-dock" / "directory.json")


def _read(f: Path) -> dict | None:
    """JSON の辞書．無い・壊れているなら None．変わっていなければ読み直さない．"""
    try:
        st = f.stat()
        key = (st.st_mtime_ns, st.st_size, st.st_ino)
        if f not in _cache or _cache[f][0] != key:
            d = json.loads(f.read_text(encoding="utf-8"))
            _cache[f] = (key, d if isinstance(d, dict) else None)
        return _cache[f][1]
    except (OSError, ValueError):
        return None


def entries() -> dict[str, dict] | None:
    """登録名 → 名簿の行．名簿が無ければ None．"""
    d = (_read(path()) or {}).get("apps")
    return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else None


def call(name: str) -> str:
    """登録名 → 呼び方．前の呼び方（会話の記録に残っているもの）も今の呼び方にする．知らない名前はそのまま．"""
    es = entries() or {}
    if name in es:
        return str(es[name].get("call") or name)
    return next((str(e.get("call") or k) for k, e in es.items() if name in (e.get("old") or [])), name)


def aliases(app_id: str) -> list[str]:
    """今の呼び方のほかに通じる名前（登録名と前の呼び方）．"""
    e = (entries() or {}).get(app_id, {})
    return [n for n in dict.fromkeys([app_id, *map(str, e.get("old") or [])]) if n != call(app_id)]


def allowed(app_id: str) -> bool:
    es = entries()
    return es is None or es.get(app_id, {}).get("allow") is True


def _icon(app_id: str) -> str:
    v = (_read(path().with_name("icons.json")) or {}).get(app_id)
    return v if isinstance(v, str) and v.startswith("data:image/") and ";base64," in v else ""


def icon_url(app_id: str) -> str:
    """画面が読むアイコンの場所（中身が変わると場所も変わる）．無ければ空．"""
    v = _icon(app_id)
    return f"{ICON_PATH}?id={quote(app_id)}&v={hashlib.sha256(v.encode()).hexdigest()[:12]}" if v else ""


def icon_data(app_id: str) -> tuple[str, bytes] | None:
    v = _icon(app_id)
    if not v:
        return None
    head, body = v.split(",", 1)
    try:
        return head[5:].split(";")[0], base64.b64decode(body)
    except ValueError:
        return None
