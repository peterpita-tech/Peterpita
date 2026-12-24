"""把 semi_value_chain 的公司介紹與供應鏈整理成 atlas/src/chain.json：
python atlas/tools/chain.py <semi_value_chain/web/data>
只取業務簡介、供應鏈位置、客戶與供應商，財務表不取（新站有自己的財務資料）。"""
import glob, json, re, sys
from pathlib import Path
SRC, OUT = Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "src" / "chain.json"
TIER = re.compile(r"^\s*(?:[-*]\s+)?\*\*\s*((?:上游|中游|下游|上中游|中下游|上下游|角色|定位|競爭)[^*]*?)\s*[:：]?\s*\*\*\s*[:：]?\s*(.*)$")
def line(s):
    """「- **標籤:** 內容」→「標籤：內容」，去掉其他粗體符號"""
    s = re.sub(r"^\s*(?:[-*•]|\d+\.)\s+", "", s.strip())
    s = re.sub(r"^\*\*([^*]{1,40}?)\s*[:：]\s*\*\*\s*[:：]?\s*", r"\1：", s)
    s = re.sub(r"^\*\*([^*]{1,40}?)\*\*\s*[:：]\s*", r"\1：", s)
    return re.sub(r"\s+", " ", s.replace("**", "").replace("`", "")).strip(" 　.") or None
def block(t): return [x for x in map(line, t.split("\n")) if x and not x.startswith("#")]
def sect(b, h):
    m = re.search(rf"^{h}[^\n]*\n(.*?)(?=^## |\Z)", b, re.S | re.M); return m[1] if m else ""
def parse(v):
    b = v.split("## 財務概況")[0].replace("\\n", "\n").replace("\r", "")
    d = "\n".join(x for x in re.split(r"^## 業務簡介.*$", b, flags=re.M)[1:]); d = d.split("\n## ")[0]
    d = [x for x in block(d) if not re.match(r"(板塊|產業|市值|企業價值)：", x)]
    P, cur = [], None
    for x in sect(b, "## 供應鏈位置").split("\n"):
        m = TIER.match(x)
        if m: cur = [m[1].replace("（", "(").replace("）", ")"), []]; P.append(cur); x = m[2]
        x = line(x)
        if not x or x.startswith("#"): continue
        if cur is None: cur = ["", []]; P.append(cur)
        cur[1].append(x)
    P = [[k, L] for k, L in P if L]
    cs = sect(b, "## 主要客戶及供應商"); parts = re.split(r"^### *(.+)$", cs, flags=re.M); q = {}
    if parts[0].strip(): q[""] = block(parts[0])
    for h, t in zip(parts[1::2], parts[2::2]):
        L = block(t)
        if L: q.setdefault("c" if "客戶" in h else "s" if "供應商" in h else "k" if "競爭" in h else "o", []).extend(L)
    return {k: v for k, v in {"d": d, "p": P, "c": q.get("c"), "s": q.get("s"), "k": q.get("k")}.items() if v}
if __name__ == "__main__":
    idx = json.loads((SRC / "index.json").read_text(encoding="utf-8")); th = json.loads((SRC / "themes.json").read_text(encoding="utf-8")); R = {}
    for f in sorted(glob.glob(str(SRC / "r" / "*.json"))):
        for k, v in json.loads(Path(f).read_text(encoding="utf-8")).items():
            r = parse(v)
            if r: R[k] = r
    o = {"asof": min(r["asof"] for r in idx["rows"] if r.get("asof")),   # 文字沒有隨股價更新，日期取底稿匯入當天
          "themes": [[g["group"], [i["name"] for i in g["items"]]] for g in th], "r": R}
    OUT.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = len(R); print(n, OUT.stat().st_size, {k: sum(1 for r in R.values() if k in r) for k in "dpcsk"}, "層數", sum(len(r.get("p", [])) for r in R.values()) / n)
