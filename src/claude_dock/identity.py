"""書いた人の見分け方（tat app の figure_notes.who から移した）．

この PC（ループバック）はホスト名，Tailscale の端末は `tailscale whois` の端末名．種類は pc・phone・tablet・other．
"""

from __future__ import annotations

import ipaddress
import json
import socket
import subprocess

_whois: dict[str, dict] = {}


def who(host: str) -> dict:
    """接続元の名前と種類（pc・phone・tablet・other）．"""
    if host in _whois:
        return _whois[host]
    try:
        ip = ipaddress.ip_address(host)
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
    except ValueError:
        ip = None
    out = {"name": host, "kind": "other"}
    if ip is not None and ip.is_loopback:
        out = {"name": socket.gethostname(), "kind": "pc"}
    elif ip is not None:
        try:
            r = subprocess.run(["tailscale", "whois", "--json", str(ip)], capture_output=True, text=True, timeout=3, check=False)
            node = json.loads(r.stdout)["Node"]
            os_ = (node.get("Hostinfo") or {}).get("OS", "")
            name = node.get("ComputedName") or node.get("Name", "").split(".")[0] or host
            low = name.lower()
            kind = "tablet" if "ipad" in low or "tablet" in low else "phone" if os_ in ("iOS", "android") else "pc"
            out = {"name": name, "kind": kind}
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
    _whois[host] = out
    return out



_same: dict[str, bool] = {}


def _ts_json(*args: str) -> dict:
    r = subprocess.run(["tailscale", args[0], "--json", *args[1:]], capture_output=True, text=True, timeout=3, check=False)
    return json.loads(r.stdout)


def same_tailnet_user(host: str) -> bool:
    """接続元が，この PC と同じ Tailscale の利用者の端末か（ほかの PC のアプリからの頼みを受けてよいか）．"""
    if host in _same:
        return _same[host]
    ok = False
    try:
        ip = ipaddress.ip_address(host)
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip in ipaddress.ip_network("100.64.0.0/10") or ip in ipaddress.ip_network("fd7a:115c:a1e0::/48"):
            me = _ts_json("status")["Self"]["UserID"]
            them = _ts_json("whois", str(ip))["UserProfile"]["ID"]
            ok = bool(me) and me == them
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        ok = False
    _same[host] = ok
    return ok
