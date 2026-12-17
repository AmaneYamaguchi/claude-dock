"""「/」の候補（claude_dock.skills）．"""

import json

from claude_dock.skills import list_skills


def _skill(root, name, text):
    d = root / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(text, encoding="utf-8")


def test_list_skills_sources_and_order(tmp_path):
    home, cwd = tmp_path / "home", tmp_path / "repo"
    _skill(home / "skills", "humanizer", "---\nname: humanizer\ndescription: |\n  Rewrite AI-sounding text\n  so it reads well.\n---\n# body\n")
    _skill(home / "skills", "plain", "# 見出しが説明になる\n本文\n")
    _skill(cwd / ".claude" / "skills", "humanizer", "---\nname: humanizer\ndescription: 作業場所の版\n---\n")
    (home / "commands" / "git").mkdir(parents=True)
    (home / "commands" / "git" / "sync.md").write_text("---\ndescription: \"同期する\"\n---\n", encoding="utf-8")
    plug = tmp_path / "plug"
    _skill(plug / "skills", "review", "---\nname: review\ndescription: 見直す\n---\n")
    (home / "plugins").mkdir(parents=True)
    (home / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"version": 2, "plugins": {"tools@market": [{"installPath": str(plug)}]}}), encoding="utf-8")
    xs = {x["name"]: x for x in list_skills(cwd, home=home)}
    assert xs["humanizer"]["scope"] == "project" and xs["humanizer"]["description"] == "作業場所の版"  # 作業場所が先
    assert xs["plain"]["description"] == "見出しが説明になる"
    assert xs["git:sync"] == {"name": "git:sync", "description": "同期する", "kind": "command", "scope": "user"}
    assert xs["tools:review"]["scope"] == "plugin"


def test_block_description_and_missing_dirs(tmp_path):
    home = tmp_path / "home"
    _skill(home / "skills", "x", "---\nname: x\ndescription: |\n  一行目\n  二行目\nlicense: MIT\n---\n")
    xs = list_skills(tmp_path / "nowhere", home=home)
    assert xs == [{"name": "x", "description": "一行目 二行目", "kind": "skill", "scope": "user"}]
