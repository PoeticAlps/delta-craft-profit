#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""
特勤收益 · 手机端实时面板（单文件服务）
- GET /            移动端页面
- GET /api/data    最新行情 JSON（服务端缓存 5 分钟，失败返回旧数据）
- 静态资源：/manifest.webmanifest /icon-180.png /icon-512.png
端口：环境变量 PORT，默认 8000
"""
import gzip
import json
import os
import random
import re
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8000"))
SRC = "https://shushu.fan/chi/profitRank"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
TTL = 180
STATION_CN = {"workbench": "工作台", "armory": "防具台", "tech": "技术中心", "pharmacy": "制药台"}

_cache = {"ts": 0, "payload": None, "err": None}
_lock = threading.Lock()


UPDATE_RE = re.compile(r'updateTime[^0-9]{0,16}(20\d\d-\d\d-\d\d \d\d:\d\d:\d\d)')


def _sample_once(rsc=False):
    """带 cache-buster 抓一次，尽量绕过 CDN 边缘缓存。
    rsc=True 走 Next.js 的 RSC 通道：体积只有 HTML 的一半，且缓存键不同。"""
    url = "%s?t=%d&r=%d" % (SRC, int(time.time() * 1000), random.randint(1, 99999))
    headers = {
        "User-Agent": UA,
        "Referer": "https://shushu.fan/chi/profitRank",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    if rsc:
        headers["RSC"] = "1"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "ignore")


def fetch_html(samples=6):
    """源站有多个 CDN 副本、批次时间会差 10~40 分钟。
    连续采样数份，取 updateTime 最新的那份，避免拿到旧行情。"""
    probes = []
    best_html, best_ut = None, ""
    for i in range(samples):
        try:
            # RSC 通道更容易命中新副本，前五次走它；最后一次走 HTML 兜底
            html = _sample_once(rsc=(i < 5))
        except Exception:
            if best_html:
                break
            raise
        m = UPDATE_RE.search(html)
        ut = m.group(1) if m else ""
        probes.append(ut)
        if ut > best_ut:
            best_html, best_ut = html, ut
        if i + 1 < samples:
            time.sleep(0.3)
    return best_html, probes


def extract(text):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("[\s\S]*?")\]\)', text)
    parts = []
    for c in chunks:
        try:
            parts.append(json.loads(c))
        except Exception:
            continue
    buf = "".join(parts) if parts else text
    i = buf.find('"stations":')
    if i < 0:
        raise ValueError("stations not found")
    j = buf.find("{", i)
    depth, instr, esc = 0, False, False
    for k in range(j, len(buf)):
        ch = buf[k]
        if instr:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                instr = False
            continue
        if ch == '"':
            instr = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                stations = json.loads(buf[j:k + 1])
                break
    else:
        raise ValueError("unbalanced json")
    m = re.search(r'"updateTime":"([^"]+)"', buf)
    updated = m.group(1) if m else ""

    rows = []
    for st, levels in stations.items():
        for lv_key, items in levels.items():
            lv = int(lv_key.split("_")[-1])
            for it in items:
                d = it.get("duration_seconds") or 0
                rows.append({
                    "s": st, "l": lv, "n": it.get("game_name", ""),
                    "g": it.get("grade"), "h": round(d / 3600, 2),
                    "p": it.get("profit"), "ph": it.get("profit_per_hour"),
                })
    return {"updated_at": updated, "served_at": time.strftime("%Y-%m-%d %H:%M:%S"), "rows": rows}


def get_payload(force=False):
    with _lock:
        fresh = _cache["payload"] and (time.time() - _cache["ts"] < TTL)
        if fresh and not force:
            p = dict(_cache["payload"])
            p["cached"] = True
            return p
        try:
            html, probes = fetch_html()
            payload = extract(html)
            payload["probes"] = probes

            # 源站多个 CDN 副本批次不一，可能抓到比已缓存更旧的版本。
            # 批次时间只增不减，因此绝不降级：保留已知最新的那一份。
            prev = _cache["payload"]
            older = bool(prev and prev.get("updated_at") and payload.get("updated_at")
                         and payload["updated_at"] < prev["updated_at"])
            if older:
                payload = dict(prev)
                payload["probes"] = probes
                payload["kept_best"] = True
                # 60 秒后再试一次，尽快追上最新批次
                _cache.update(ts=time.time() - TTL + 60, payload=payload, err=None)
            else:
                _cache.update(ts=time.time(), payload=payload, err=None)

            out = dict(payload)
            out["cached"] = False
            return out
        except Exception as e:
            _cache["err"] = repr(e)
            if _cache["payload"]:
                p = dict(_cache["payload"])
                p["cached"] = True
                p["stale"] = True
                return p
            return {"error": repr(e), "rows": [], "updated_at": "", "served_at": ""}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=HERE, **kw)

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/data":
            force = "force=1" in self.path
            body = json.dumps(get_payload(force), ensure_ascii=False).encode()
            self._send(body, "application/json; charset=utf-8")
            return
        if path == "/health":
            self._send(b'{"ok":true}', "application/json")
            return
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                self._send(f.read(), "text/html; charset=utf-8")
            return
        if path == "/manifest.webmanifest":
            with open(os.path.join(HERE, "manifest.webmanifest"), "rb") as f:
                self._send(f.read(), "application/manifest+json; charset=utf-8")
            return
        fp = os.path.join(HERE, path.lstrip("/"))
        if os.path.isfile(fp):
            ctype = "image/png" if fp.endswith(".png") else "application/octet-stream"
            with open(fp, "rb") as f:
                self._send(f.read(), ctype)
            return
        self.send_error(404)

    def _send(self, body, ctype):
        accept = self.headers.get("Accept-Encoding", "")
        headers = {"Content-Type": ctype, "Cache-Control": "no-store"}
        if "gzip" in accept and len(body) > 1024:
            body = gzip.compress(body, 5)
            headers["Content-Encoding"] = "gzip"
        self.send_response(200)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


if __name__ == "__main__":
    print("serving on :%d" % PORT, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
