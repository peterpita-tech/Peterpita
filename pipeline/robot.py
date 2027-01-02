"""人形機器人專頁（#/robot）的「最新突破」：每小時跟著新聞一起跑，每個來源自己決定隔多久抓一次，輸出 news_out/robot.json。

    co     廠商與模型公司官網公告（Figure、1X、智元、Agility、Generalist、Skild、Dyna、小鵬等）
    med    NVIDIA、Google DeepMind、IEEE Spectrum 的 RSS，只留和機器人有關的
    pap    Hugging Face 每日論文裡和機器人有關的，附推薦數
    mod    Hugging Face 上最近熱門的機器人模型（可以下載）
    cnt    arXiv 每個月的人形機器人論文數
只存標題、日期與連結，不存內文。哪個來源抓不到就沿用上次，錯誤寫在 err。
"""
import datetime as dt
import html
import json
import re
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import NEWS  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0"}
TODAY = dt.date.today()
VER = 1
EVERY = {"co": 3, "med": 3, "pap": 6, "mod": 12, "cnt": 24}
MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
ROB = re.compile(r"robot|humanoid|dexter|embodied|physical ai|gr00t|manipulat|locomotion|whole-body|tactile|teleop", re.I)
# 依標題分主題，由上往下第一個符合的
TAG = [("靈巧手", r"\bhands?\b|dexter|grasp|tactile|finger|in-hand"), ("走路與全身控制", r"locomotion|whole-?body|walk|balanc|gait|loco-|running|parkour|motion"), ("資料與模擬", r"dataset|\bdata\b|simulat|teleop|benchmark|synthetic|sim-to-real|sim2real"), ("大腦模型", r"vla\b|vision-language|world[- ](action|model)|foundation model|helix|gen-\d|gr00t|policy|policies|in-context|reinforcement|learning|model|reason|agent|autonom"), ("量產與落地", r"product|factory|deliver|deploy|ship|order|customer|partner|plant|bmw|warehouse|launch|unveil|expand|contract|trading|listing|ipo|series [a-f]\b|raises|funding")]


def get(u, **k):
    for w in (0, 20, 60):   # 太頻繁或對方暫時出錯時，等一下再試
        time.sleep(w); r = requests.get(u, headers=UA, timeout=60, **k)
        if r.status_code not in (429, 500, 502, 503): break
    r.raise_for_status(); return r



def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
def tag(t): return next((n for n, p in TAG if re.search(p, t, re.I)), "其他")


def day(s, eu=False):
    """從一段文字找日期：December 22, 2026／DEC 29 '26／2026-12-31／Dec 17, 2026／09.28.26"""
    if m := re.search(r"(20\d\d)-(\d\d)-(\d\d)", s): return m[0]
    if m := re.search(r"\b([A-Z][A-Za-z]{2,8})\.? (\d{1,2})(?:,| )\s*(?:'|’)?(20\d\d|\d\d)\b", s):
        k = MON.get(m[1][:3].lower()); y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        if k and 1 <= int(m[2]) <= 31: return f"{y}-{k:02d}-{int(m[2]):02d}"
    if m := re.search(r"\b(\d\d)\.(\d\d)\.(\d{4}|\d\d)\b", s): a, b = (m[2], m[1]) if eu or int(m[1]) > 12 else (m[1], m[2]); return f"20{m[3][-2:]}-{a}-{b}"
    return None


# 名稱、列表頁、文章連結的樣子
SITES = [("Figure", "https://www.figure.ai/news", r"/news/[a-z0-9-]+$"), ("1X", "https://www.1x.tech/discover", r"/discover/(?!category)[A-Za-z0-9-]+$"), ("智元 AgiBot", "https://www.agibot.com/news/newsroom", r"/news/newsroom/[a-z0-9-]{12,}$"), ("Agility", "https://www.agilityrobotics.com/latest-press", r"/content/|/press|/latest-press/"), ("Generalist", "https://generalistai.com/blog", r"/blog/[a-z0-9.-]+$"), ("Skild AI", "https://www.skild.ai/blogs", r"/blogs/[a-z0-9-]+$"), ("Dyna", "https://www.dyna.co/research", r"dyna\.co/(?:research/)?[a-z0-9.-]+$|^/(?:research/)?[a-z0-9.-]+$"), ("小鵬", "https://www.xpeng.com/news", r"/news/[0-9a-f]{20,}"), ("Sunday", "https://www.sunday.ai/blog", r"/blog/[a-z0-9-]+$"), ("Humanoid", "https://thehumanoid.ai/newsroom/", r"thehumanoid\.ai/[a-z0-9-]{20,}/?$"), ("優必選", "https://www.ubtrobot.com/en/about/news", r"/news/")]


BIG = {"小鵬", "優必選"}      # 產品線很多的公司，只留標題和機器人有關的


def co(old):
    """一家一家抓，抓不到的沿用上次那一家"""
    from urllib.parse import urljoin
    P = {}; [P.setdefault(r[1], []).append(r) for r in (old or {}).get("r", [])]; out, ok, bad = [], 0, []
    for n, u, pat in SITES:
        try:
            t = get(u).text; t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", t, flags=re.S); A = list(re.finditer(r'<a\b[^>]*?href="([^"#?]+)[^"]*"[^>]*>(.*?)</a>', t, re.S)); S = {}
            for i, m in enumerate(A):
                if not re.search(pat, m[1]): continue
                inner = clean(m[2]); near = clean(t[m.end():min(m.end() + 700, A[i + 1].start() if i + 1 < len(A) else len(t))]); prev = clean(t[max(A[i - 1].end() if i else 0, m.start() - 500):m.start()]); e = n == "Humanoid"; d = day(inner, e) or day(near, e) or day(prev, e); h = re.search(r"<h\d[^>]*>(.*?)</h\d>", m[2], re.S); ti = clean(h[1]) if h else re.sub(r"(?:20\d\d-\d\d-\d\d|[A-Z][A-Za-z]{2,8}\.? \d{1,2},? ?(?:'|’)?\d{2,4}|\b\d\d\.\d\d\.\d\d\b)", " ", inner); ti = re.sub(r"\s+", " ", ti).strip(" -|·"); v = urljoin(u, m[1])
                if len(ti) < 12 or re.fullmatch(r"(read|learn) (more|article).*", ti, re.I): ti = S.get(v, ("", ""))[1]
                c = S.get(v, ("", "")); S[v] = (c[0] or d or "", c[1] if len(c[1]) >= len(ti) else ti)
            R = sorted(([d, n, ti[:150], v, tag(ti)] for v, (d, ti) in S.items() if d and ti and d <= TODAY.isoformat() and (n not in BIG or ROB.search(ti))), reverse=True)[:12]
            if not R: raise RuntimeError("列表格式變了")
            out += R; ok += 1
        except Exception as e: bad.append(f"{n} {type(e).__name__} {str(e)[:50]}"); out += P.get(n, [])  # noqa: BLE001
    if ok < 3: raise RuntimeError("；".join(bad))
    out.sort(key=lambda r: r[0], reverse=True); return {"up": out[0][0], "r": out[:90], "bad": bad}


def med(_):
    R = []
    for n, u, need in (("NVIDIA", "https://blogs.nvidia.com/blog/category/robotics/feed/", 0), ("Google DeepMind", "https://deepmind.google/blog/rss.xml", 1), ("IEEE Spectrum", "https://spectrum.ieee.org/feeds/topic/robotics.rss", 1)):
        try: X = ET.fromstring(get(u).content)
        except Exception as e: print("[robot]", n, str(e)[:80]); continue  # noqa: BLE001
        for i in X.iter("item"):
            t = clean(i.findtext("title")); d = dt.datetime.strptime((i.findtext("pubDate") or "")[5:16], "%d %b %Y").date().isoformat()
            if (not need or ROB.search(t)) and not re.search(r"Video Friday", t): R.append([d, n, t[:150], (i.findtext("link") or "").strip(), tag(t)])
    if len(R) < 5: raise RuntimeError("RSS 都抓不到")
    R.sort(reverse=True); return {"up": R[0][0], "r": R[:40]}


def pap(old):
    R = {r[3]: r for r in (old or {}).get("r", []) if r[0] >= (TODAY - dt.timedelta(45)).isoformat()}
    Q = [x for n in range(0, 1 if len(R) > 20 else 21) if (TODAY - dt.timedelta(n)).weekday() < 5 or not n for x in get("https://huggingface.co/api/daily_papers", params={"limit": 100, **({"date": (TODAY - dt.timedelta(n)).isoformat()} if n else {})}).json()]
    for x in Q:
        p = x["paper"]; t = clean(p["title"])
        if re.search(r"robot-use agent", t, re.I) or not (ROB.search(t) or len(ROB.findall(p.get("summary", ""))) >= 3): continue
        u = f"https://arxiv.org/abs/{p['id']}"; R[u] = [x["publishedAt"][:10], "論文", t[:170], u, tag(t), p.get("upvotes") or 0]
    L = sorted(R.values(), key=lambda r: (-r[5], r[0])); return {"up": max((r[0] for r in L), default=TODAY.isoformat()), "r": L[:40]}


def mod(_):
    L = get("https://huggingface.co/api/models", params={"pipeline_tag": "robotics", "sort": "trendingScore", "direction": "-1", "limit": 30}).json()
    R = [[m["id"], (m.get("createdAt") or "")[:10], m.get("likes") or 0, m.get("downloads") or 0] for m in L if (m.get("likes") or 0) >= 10 and not re.search(r"alpamayo", m["id"], re.I)]
    if len(R) < 4: raise RuntimeError("模型清單格式變了")
    return {"up": TODAY.isoformat(), "r": R[:12]}


def cnt(old):
    H = dict((old or {}).get("m", [])); out = []
    for k in range(13, -1, -1):
        y, m = divmod(TODAY.year * 12 + TODAY.month - 1 - k, 12); m += 1; key = f"{y}-{m:02d}"
        if key not in H or k < 2:
            e = (dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(1)).day; t = get("https://export.arxiv.org/api/query", params={"search_query": f"cat:cs.RO AND abs:humanoid AND submittedDate:[{y}{m:02d}010000 TO {y}{m:02d}{e}2359]", "max_results": 1}).text; H[key] = int(re.search(r"totalResults[^>]*>(\d+)", t)[1]); time.sleep(3.2)
        out.append([key, H[key]])
    if sum(v for _, v in out) < 100: raise RuntimeError("arXiv 篇數不合理")
    return {"up": TODAY.isoformat(), "m": out}


def main():
    p = NEWS / "robot.json"; o = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}; now = dt.datetime.now(dt.timezone.utc); T = o.setdefault("t", {}); E = {}; force = "--all" in sys.argv or o.get("ver") != VER; o["ver"] = VER
    for k, f in (("co", co), ("med", med), ("pap", pap), ("mod", mod), ("cnt", cnt)):
        if not force and k in o and k in T and (now - dt.datetime.fromisoformat(T[k])).total_seconds() < EVERY[k] * 3600 - 600: continue
        try: o[k] = f(o.get(k)); T[k] = now.isoformat(timespec="seconds"); print("[robot]", k, o[k]["up"], len(o[k].get("r") or o[k].get("m")), o[k].get("bad") or "", flush=True)
        except Exception as e: traceback.print_exc(); E[k] = f"{type(e).__name__} {str(e)[:120]}"  # noqa: BLE001
    o["err"] = E; NEWS.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__": main()
