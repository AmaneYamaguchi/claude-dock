"""入力欄で「/」を打ったときに出すスキル・コマンドの候補．

Claude Code が読むのと同じ置き場から集める：
- 利用者のスキル    ~/.claude/skills/<名前>/SKILL.md
- 作業場所のスキル  <作業場所>/.claude/skills/<名前>/SKILL.md
- 利用者のコマンド  ~/.claude/commands/**/*.md（入れ子は「dir:name」）
- 作業場所のコマンド <作業場所>/.claude/commands/**/*.md
- プラグイン        ~/.claude/plugins/installed_plugins.json の installPath の skills/・commands/（名前は「plugin:name」）

名前と説明は SKILL.md・コマンドの頭の YAML（name・description）から取る．無ければフォルダ名・ファイル名と本文の最初の行．
"""

from __future__ import annotations

import json
from pathlib import Path

HOME_CLAUDE = Path.home() / ".claude"
_DESC_MAX = 200


def _front(text: str) -> tuple[dict[str, str], str]:
    """頭の --- で囲んだ YAML から name・description だけを読む（ブロック文字列「|」「>」も一段だけ読む）．"""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return {}, text
    out: dict[str, str] = {}
    i = 1
    while i < end:
        line = lines[i]
        key, sep, val = line.partition(":")
        if sep and not line[:1].isspace() and key.strip() in ("name", "description"):
            val = val.strip()
            if val in ("|", ">", "|-", ">-", ""):
                block = []
                while i + 1 < end and (lines[i + 1].startswith((" ", "\t")) or not lines[i + 1].strip()):
                    i += 1
                    block.append(lines[i].strip())
                val = " ".join(b for b in block if b)
            out[key.strip()] = val.strip().strip("\"'")
        i += 1
    return out, "\n".join(lines[end + 1:])


def _first_line(body: str) -> str:
    for line in body.splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            return s
    return ""


def _short(s: str) -> str:
    s = " ".join(s.split())
    return s if len(s) <= _DESC_MAX else s[: _DESC_MAX - 1] + "…"


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _skills_in(root: Path, scope: str, prefix: str = "") -> list[dict]:
    out = []
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir()):
        f = d / "SKILL.md"
        if not f.is_file():
            continue
        meta, body = _front(_read(f))
        name = meta.get("name") or d.name
        out.append({"name": prefix + name, "description": _short(meta.get("description") or _first_line(body)),
                    "kind": "skill", "scope": scope})
    return out


def _commands_in(root: Path, scope: str, prefix: str = "") -> list[dict]:
    out = []
    if not root.is_dir():
        return out
    for f in sorted(root.rglob("*.md")):
        rel = f.relative_to(root).with_suffix("")
        meta, body = _front(_read(f))
        name = ":".join(rel.parts)
        out.append({"name": prefix + name, "description": _short(meta.get("description") or _first_line(body)),
                    "kind": "command", "scope": scope})
    return out


def _plugin_roots(home: Path) -> list[tuple[str, Path]]:
    try:
        data = json.loads((home / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    plugins = data.get("plugins", data) if isinstance(data, dict) else {}
    out = []
    for key, entries in (plugins.items() if isinstance(plugins, dict) else []):
        name = str(key).split("@", 1)[0]
        for e in entries if isinstance(entries, list) else [entries]:
            p = e.get("installPath") if isinstance(e, dict) else None
            if p:
                out.append((name, Path(p)))
    return out


def list_skills(cwd: Path | str, home: Path = HOME_CLAUDE) -> list[dict]:
    """「/」の候補の一覧．同じ名前は先に見つけた方（作業場所 → 利用者 → プラグイン）を残す．"""
    cwd = Path(cwd)
    found: list[dict] = []
    found += _skills_in(cwd / ".claude" / "skills", "project")
    found += _commands_in(cwd / ".claude" / "commands", "project")
    found += _skills_in(home / "skills", "user")
    found += _commands_in(home / "commands", "user")
    for name, root in _plugin_roots(home):
        found += _skills_in(root / "skills", "plugin", name + ":")
        found += _commands_in(root / "commands", "plugin", name + ":")
    seen, out = set(), []
    for x in found:
        if x["name"] and x["name"] not in seen:
            seen.add(x["name"])
            out.append(x)
    return out
