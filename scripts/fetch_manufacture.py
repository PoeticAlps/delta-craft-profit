#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
特勤处制造收益 —— 取数与看板生成
数据源: shushu.fan (三角洲鼠鼠工具) 内嵌的 Next.js 数据载荷
用法: python3 fetch_manufacture.py [--no-html]
产出: data/manufacture_latest.json / .csv / 制造收益看板.html
"""
import json, re, csv, sys, time, random, urllib.request, pathlib, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
if not DATA.exists():
    DATA.mkdir(parents=True)
URL = "https://shushu.fan/chi/profitRank"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

STATION_CN = {"workbench": "工作台", "armory": "防具台", "tech": "技术中心", "pharmacy": "制药台"}
STATION_ORDER = ["workbench", "armory", "tech", "pharmacy"]


UPD_RE = re.compile(r'updateTime[^0-9]{0,16}(20\d\d-\d\d-\d\d \d\d:\d\d:\d\d)')


def _sample(rsc=False):
    """单次抓取。rsc=True 走 Next.js RSC 通道（体积减半、缓存键不同）。"""
    url = "%s?t=%d&r=%d" % (URL, int(time.time() * 1000), random.randint(1, 99999))
    h = {"User-Agent": UA, "Referer": "https://shushu.fan/chi/profitRank",
         "Cache-Control": "no-cache", "Pragma": "no-cache"}
    if rsc:
        h["RSC"] = "1"
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")


def fetch(url=URL, samples=6):
    """源站有多份 CDN 副本、批次时间可能差 10~40 分钟。
    多次采样（以 RSC 通道为主）后取 updateTime 最新的一份。"""
    best, best_ut = None, ""
    for i in range(samples):
        try:
            text = _sample(rsc=(i < samples - 1))
        except Exception:
            if best:
                break
            raise
        m = UPD_RE.search(text)
        ut = m.group(1) if m else ""
        if ut > best_ut:
            best, best_ut = text, ut
        if i + 1 < samples:
            time.sleep(0.3)
    return best


def extract_payload(html):
    """把 self.__next_f.push([1,"..."]) 的字符串块逐个 JSON 解码后拼接"""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("[\s\S]*?")\]\)', html)
    if not chunks:
        return html  # RSC 通道返回的就是纯 JSON 片段
    parts = []
    for c in chunks:
        try:
            parts.append(json.loads(c))
        except Exception:
            continue
    return "".join(parts)


def slice_object(buf, key):
    i = buf.find('"%s":' % key)
    if i < 0:
        raise SystemExit("未找到字段 %s，页面结构可能已变" % key)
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
                return json.loads(buf[j:k + 1])
    raise SystemExit("JSON 括号未闭合")


def normalize(stations):
    rows = []
    for st, levels in stations.items():
        for lv_key, items in levels.items():
            lv = int(lv_key.split("_")[-1])
            for it in items:
                d = it.get("duration_seconds") or 0
                rows.append({
                    "station": st,
                    "station_cn": STATION_CN.get(st, st),
                    "level": lv,
                    "name": it.get("game_name", ""),
                    "grade": it.get("grade"),
                    "hours": round(d / 3600, 2),
                    "profit": it.get("profit"),
                    "profit_per_hour": it.get("profit_per_hour"),
                    "object_id": it.get("object_id"),
                })
    rows.sort(key=lambda r: (STATION_ORDER.index(r["station"]) if r["station"] in STATION_ORDER else 9,
                             r["level"], -(r["profit_per_hour"] or 0)))
    return rows


def main():
    html = fetch()
    buf = extract_payload(html)
    stations = slice_object(buf, "stations")
    m = re.search(r'"updateTime":"([^"]+)"', buf)
    updated = m.group(1) if m else datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows = normalize(stations)
    payload = {
        "updated_at": updated,
        "fetched_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": URL,
        "unit": "哈夫币",
        "rows": rows,
    }
    (DATA / "manufacture_latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    with open(DATA / "manufacture_latest.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["制造台", "制造等级", "物品", "品质", "时长(小时)", "每小时利润", "总利润", "object_id", "数据更新时间"])
        for r in rows:
            w.writerow([r["station_cn"], r["level"], r["name"], r["grade"], r["hours"],
                        r["profit_per_hour"], r["profit"], r["object_id"], updated])

    print("更新于", updated, "| 条目", len(rows))
    for st in STATION_ORDER:
        sub = [r for r in rows if r["station"] == st and r["level"] == 3]
        if sub:
            top = max(sub, key=lambda r: r["profit_per_hour"] or 0)
            print(f"  {STATION_CN[st]:<5} Lv3 {len(sub):>3} 条  榜首 {top['name']} "
                  f"{top['profit_per_hour']:,}/h 总 {top['profit']:,}")

    if "--no-html" not in sys.argv:
        build_html(payload)


def build_html(payload):
    src = pathlib.Path(__file__).resolve().parent
    blob = json.dumps(payload, ensure_ascii=False)
    for tpl_name, out_path in (
        ("dashboard_template.html", ROOT / "制造收益看板.html"),
        ("widget_template.html", ROOT / "widget" / "特勤收益挂件.html"),
    ):
        tpl = (src / tpl_name).read_text(encoding="utf-8")
        if not out_path.parent.exists():
            out_path.parent.mkdir(parents=True)
        out_path.write_text(tpl.replace("/*__DATA__*/", blob), encoding="utf-8")
        print("已生成", out_path.relative_to(ROOT))


if __name__ == "__main__":
    main()
