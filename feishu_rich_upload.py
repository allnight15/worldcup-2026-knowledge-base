"""
feishu_rich_upload.py — 飞书富文本文档 (标题+粗体+分隔线+清晰结构)
快速可靠，观感好
"""
import json, sys, io, urllib.request, urllib.error
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE_DIR = Path(__file__).parent

# ===== 飞书客户端 =====
class FS:
    B = "https://open.feishu.cn/open-apis"
    def __init__(self, a, s):
        self.a, self.s, self.t = a, s, None
        self.auth()
    def auth(self):
        d = json.dumps({"app_id": self.a, "app_secret": self.s}).encode()
        r = urllib.request.Request(f"{FS.B}/auth/v3/tenant_access_token/internal",
                                   data=d, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(r) as resp:
            self.t = json.loads(resp.read())["tenant_access_token"]
    def api(self, m, p, body=None):
        url = self.B + p
        h = {"Authorization": f"Bearer {self.t}"}
        data = None
        if body:
            data = json.dumps(body, ensure_ascii=False).encode()
            h["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=h, method=m)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                r = json.loads(resp.read().decode())
                if r.get("code", 0) != 0:
                    raise Exception(f"API[{r['code']}]: {r.get('msg')}")
                return r.get("data", r)
        except urllib.error.HTTPError as e:
            raise Exception(f"HTTP {e.code}: {e.read().decode()[:200]}")

    def doc(self, title, blocks):
        did = self.api("POST", "/docx/v1/documents", {"title": title})["document"]["document_id"]
        for i in range(0, len(blocks), 50):
            self.api("POST", f"/docx/v1/documents/{did}/blocks/{did}/children",
                     {"children": blocks[i:i+50], "index": -1})
        return f"https://bytedance.feishu.cn/docx/{did}"


# ===== 块构建 =====
def H1(t): return {"block_type": 3, "heading1": {"elements": [{"text_run": {"content": t}}], "style": {}}}
def H2(t): return {"block_type": 4, "heading2": {"elements": [{"text_run": {"content": t}}], "style": {}}}
def H3(t): return {"block_type": 5, "heading3": {"elements": [{"text_run": {"content": t}}], "style": {}}}
def P(t): return {"block_type": 2, "text": {"elements": [{"text_run": {"content": t}}], "style": {}}}
def B(t): return {"block_type": 2, "text": {"elements": [{"text_run": {"content": t, "text_element_style": {"bold": True}}}], "style": {}}}
def BR(): return P("")
def HR(): return {"block_type": 22, "divider": {}}

def row(items, widths, bold=False):
    """创建等宽格式的行"""
    parts = []
    for i, item in enumerate(items):
        w = widths[i] if i < len(widths) else 10
        s = str(item)
        parts.append(s + " " * max(1, w - len(s)))
    return B("  ".join(parts)) if bold else P("  ".join(parts))


# ===== 主流程 =====
def main():
    cfg = json.loads((BASE_DIR / "feishu_config.json").read_text(encoding='utf-8'))
    fs = FS(cfg["app_id"], cfg["app_secret"])
    links = {}

    hybrid = json.loads((BASE_DIR / "hybrid_team_scores.json").read_text(encoding='utf-8'))
    tournament = json.loads((BASE_DIR / "hybrid_tournament_simulation.json").read_text(encoding='utf-8'))
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))

    print("=" * 50)
    print("  飞书富文本上传")
    print("=" * 50)

    # ===== 文档1: 夺冠概率 TOP 24 =====
    print("[1/3] 夺冠概率...")
    blk1 = [H1("🏆 2026世界杯夺冠概率 TOP 24"),
            P("混合模型: 克莱门特宏观经济(40%) + Claude足球数据(60%)"),
            P("已删除所有叙事偏见 | 10,000次蒙特卡洛模拟"),
            BR()]

    tteams = sorted(tournament["tournament_results"], key=lambda x: x["champion_prob"], reverse=True)
    blk1.append(B(f"{'排名':<4} {'球队':<10} {'组':<4} {'夺冠':<8} {'进决赛':<8} {'进四强':<8} {'进八强':<8}"))
    for i, t in enumerate(tteams[:24], 1):
        medal = "🥇" if i==1 else "🥈" if i==2 else "🥉" if i==3 else f" {i}"
        blk1.append(P(f"{medal:<4} {t['name_cn']:<10} {t['group']:<4} "
                       f"{t['champion_prob']:5.1f}%   {t['final_prob']:5.1f}%   "
                       f"{t['semi_prob']:5.1f}%   {t['quarter_prob']:5.1f}%"))
    blk1 += [BR(), HR(), P("生成: 2026-06-10 | Claude AI 混合预测引擎")]
    links["夺冠概率"] = fs.doc("🏆 夺冠概率排名", blk1)
    print(f"  ✓ {links['夺冠概率']}")

    # ===== 文档2: 12组积分 + 72场比分 =====
    print("[2/3] 小组积分+比分...")

    groups = {}
    for p in preds["predictions"]:
        g = p["group"]
        if g not in groups: groups[g] = []
        groups[g].append(p)

    # 小组积分+比分 放一个文档
    blk2 = [H1("📊 2026世界杯完整预测"), BR()]

    for g in "ABCDEFGHIJKL":
        blk2.append(H2(f"Group {g} — 积分榜"))
        # 积分
        tab = {}
        for p in groups[g]:
            h, a = p["home"], p["away"]
            gh, ga = map(int, p["score"].split("-"))
            for t in [h, a]:
                if t not in tab:
                    tab[t] = {"pts": 0, "gf": 0, "ga": 0, "p": 0, "w": 0, "d": 0, "l": 0}
            tab[h]["gf"] += gh; tab[h]["ga"] += ga; tab[h]["p"] += 1
            tab[a]["gf"] += ga; tab[a]["ga"] += gh; tab[a]["p"] += 1
            if gh > ga: tab[h]["pts"] += 3; tab[h]["w"] += 1; tab[a]["l"] += 1
            elif ga > gh: tab[a]["pts"] += 3; tab[a]["w"] += 1; tab[h]["l"] += 1
            else: tab[h]["pts"] += 1; tab[a]["pts"] += 1; tab[h]["d"] += 1; tab[a]["d"] += 1
        for t in tab: tab[t]["gd"] = tab[t]["gf"] - tab[t]["ga"]
        st = sorted(tab.items(), key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"]), reverse=True)

        blk2.append(B(f"{'#':<3} {'球队':<12} {'场':<3} {'胜':<3} {'平':<3} {'负':<3} {'进':<3} {'失':<3} {'±':<4} {'分':<4}"))
        for i, (name, s) in enumerate(st, 1):
            mk = "✅" if i <= 2 else "🟡"
            blk2.append(P(f"{mk}{i:<2} {name:<12} {s['p']:<3} {s['w']:<3} {s['d']:<3} {s['l']:<3} "
                          f"{s['gf']:<3} {s['ga']:<3} {s['gd']:+4d} {s['pts']:<4}"))

        # 该组比分
        blk2.append(BR())
        blk2.append(H3(f"Group {g} — 比分预测"))
        for p in groups[g]:
            icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"
            blk2.append(P(f"  {p['date']}  {icon} {p['home']} {p['score']} {p['away']}  "
                          f"({p['result']}, 置信{p['confidence']}%, "
                          f"主{p['probs']['home_win']}%/平{p['probs']['draw']}%/客{p['probs']['away_win']}%)"))
        blk2.append(BR())

    blk2 += [HR(), P("生成: 2026-06-10 | 混合模型")]
    links["小组+比分"] = fs.doc("📊 小组积分+比分预测", blk2)
    print(f"  ✓ {links['小组+比分']}")

    # ===== 文档3: 球队评分对比 =====
    print("[3/3] 球队评分...")
    blk3 = [H1("📊 48队综合评分"), P("混合模型 vs 纯Claude模型"), P("GDP/人口: IMF 2026"), BR()]

    old_scores = json.loads((BASE_DIR / "team_strength_scores_backup.json").read_text(encoding='utf-8'))
    old_map = {t["fifa_code"]: t["scores"]["overall"] for t in old_scores["teams"]}

    blk3.append(B(f"{'排名':<4} {'代码':<5} {'球队':<10} {'组':<3} {'混合':<5} {'原版':<5} {'FIFA':<5} {'身价亿':<7} {'GDP人均':<9} {'人口M':<7}"))
    sorted_t = sorted(hybrid["teams"], key=lambda x: x["scores"]["overall"], reverse=True)
    for i, t in enumerate(sorted_t, 1):
        blk3.append(P(f"{i:<4} {t['fifa_code']:<5} {t['name_cn']:<10} {t['group']:<3} "
                       f"{t['scores']['overall']:<5.1f} {old_map.get(t['fifa_code'],0):<5.1f} "
                       f"{t['fifa_rank']:<5} {t['market_value_eur']/1e8:<7.2f} "
                       f"${t.get('gdp_per_capita',0):<8,} {t.get('population_m',0):<7.1f}"))

    blk3 += [BR(), HR(), P("生成: 2026-06-10")]
    links["球队评分"] = fs.doc("📊 48队评分对比", blk3)
    print(f"  ✓ {links['球队评分']}")

    # 保存
    (BASE_DIR / "feishu_links.json").write_text(
        json.dumps(links, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"\n{'='*50}")
    print("  ✅ 完成! 3份富文本文档")
    print(f"{'='*50}")
    for k, v in links.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
