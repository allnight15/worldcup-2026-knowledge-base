"""
feishu_v5_final.py — 飞书原生表格上传 (遵守 9行×9列 限制)
每个小组单独表格 | 夺冠概率分梯队 | 比分按日分表
"""
import json, sys, io, urllib.request, urllib.error
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE_DIR = Path(__file__).parent


class FS:
    B = "https://open.feishu.cn/open-apis"
    def __init__(self, cfg):
        self.cfg, self.tok = cfg, None
    def auth(self):
        if self.tok: return self.tok
        d = json.dumps({"app_id": self.cfg["app_id"], "app_secret": self.cfg["app_secret"]}).encode()
        r = urllib.request.Request(f"{FS.B}/auth/v3/tenant_access_token/internal",
                                   data=d, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(r) as resp:
            self.tok = json.loads(resp.read())["tenant_access_token"]
        return self.tok
    def api(self, method, path, body=None):
        if not self.tok: self.auth()
        url = self.B + path
        h = {"Authorization": f"Bearer {self.tok}"}
        data = None
        if body:
            data = json.dumps(body, ensure_ascii=False).encode()
            h["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                r = json.loads(resp.read().decode())
                if r.get("code", 0) != 0:
                    raise Exception(f"API[{r['code']}]: {r.get('msg')}")
                return r.get("data", r)
        except urllib.error.HTTPError as e:
            raise Exception(f"HTTP {e.code}: {e.read().decode()[:200]}")

    def new_doc(self, title):
        return self.api("POST", "/docx/v1/documents", {"title": title})["document"]["document_id"]

    def blocks(self, doc_id, blks, pid=None):
        pid = pid or doc_id
        for i in range(0, len(blks), 50):
            self.api("POST", f"/docx/v1/documents/{doc_id}/blocks/{pid}/children",
                     {"children": blks[i:i+50], "index": -1})

    def table(self, doc_id, headers, rows, pid=None):
        """创建≤9x9表格并填充"""
        pid = pid or doc_id
        rn = len(rows) + 1
        cn = len(headers)
        if rn > 9 or cn > 9:
            print(f"    ⚠️ {rn}x{cn}超限, 拆分为多个表")
            return False

        resp = self.api("POST", f"/docx/v1/documents/{doc_id}/blocks/{pid}/children",
                        {"children": [{"block_type": 31,
                                       "table": {"property": {"row_size": rn, "column_size": cn}}}],
                         "index": -1})

        tb = resp.get("children", [])[0] if resp.get("children") else None
        if not tb:
            return False
        cells = tb.get("children", [])
        if not cells:
            return False

        for j in range(cn):
            if j < len(cells):
                self.fill(doc_id, cells[j], headers[j], bold=True)
        for i, row in enumerate(rows):
            for j in range(cn):
                idx = (i + 1) * cn + j
                if idx < len(cells):
                    self.fill(doc_id, cells[idx], str(row[j]))
        return True

    def fill(self, doc_id, cell_id, content, bold=False):
        """表格单元格是容器(block_type=32)，需更新其内部子文本块"""
        # 获取单元格的子块
        cell_info = self.api("GET", f"/docx/v1/documents/{doc_id}/blocks/{cell_id}")
        cell_children = cell_info.get("block", {}).get("children", [])
        if not cell_children:
            return
        text_block_id = cell_children[0]  # 第一个子块就是文本块
        els = [{"text_run": {"content": content,
                "text_element_style": {"bold": bold}}}]
        self.api("PATCH", f"/docx/v1/documents/{doc_id}/blocks/{text_block_id}",
                 {"update_text_elements": {"elements": els}})


def H1(t): return {"block_type": 3, "heading1": {"elements": [{"text_run": {"content": t}}], "style": {}}}
def H2(t): return {"block_type": 4, "heading2": {"elements": [{"text_run": {"content": t}}], "style": {}}}
def P(t, bold=False):
    els = [{"text_run": {"content": t}}]
    if bold:
        els[0]["text_run"]["text_element_style"] = {"bold": True}
    return {"block_type": 2, "text": {"elements": els, "style": {}}}
def BR(): return P("")
def HR(): return {"block_type": 22, "divider": {}}


def chunk_table(headers, rows, max_rows=8):
    """将大表拆分为多个≤9行的子表, 每个子表带表头"""
    chunks = []
    for i in range(0, len(rows), max_rows):
        chunk_rows = rows[i:i+max_rows]
        chunks.append((headers, chunk_rows))
    return chunks


def main():
    cfg = json.loads((BASE_DIR / "feishu_config.json").read_text(encoding='utf-8'))
    fs = FS(cfg)
    links = json.loads((BASE_DIR / "feishu_links.json").read_text(encoding='utf-8'))

    hybrid = json.loads((BASE_DIR / "hybrid_team_scores.json").read_text(encoding='utf-8'))
    tournament = json.loads((BASE_DIR / "hybrid_tournament_simulation.json").read_text(encoding='utf-8'))
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))
    old_scores = json.loads((BASE_DIR / "team_strength_scores_backup.json").read_text(encoding='utf-8'))
    old_map = {t["fifa_code"]: t["scores"]["overall"] for t in old_scores["teams"]}

    print("=" * 60)
    print("  飞书 V5 Final: 原生表格 (≤9x9)")
    print("=" * 60)

    # ===== 文档1: 夺冠概率 (拆3段) =====
    print("\n[1/4] 夺冠概率...")
    doc1 = fs.new_doc("🏆 夺冠概率排名(混合模型)")

    fs.blocks(doc1, [
        H1("🏆 2026世界杯夺冠概率 TOP 24"),
        P("混合模型: 克莱门特(40%) + Claude(60%) | 已删除叙事偏见"),
        P(f"10,000次蒙特卡洛模拟"),
        BR(),
    ])

    tteams = sorted(tournament["tournament_results"], key=lambda x: x["champion_prob"], reverse=True)
    h1 = ["#", "球队", "组", "夺冠", "进决赛", "进四强", "进八强"]
    rows1 = [[str(i), t["name_cn"], t["group"],
              f"{t['champion_prob']:.1f}%", f"{t['final_prob']:.1f}%",
              f"{t['semi_prob']:.1f}%", f"{t['quarter_prob']:.1f}%"]
             for i, t in enumerate(tteams[:24], 1)]

    for ci, (ch, cr) in enumerate(chunk_table(h1, rows1, 8)):
        fs.blocks(doc1, [P(f"第{ci+1}段 (排名{ci*8+1}-{min((ci+1)*8, len(rows1))})", bold=True)])
        fs.table(doc1, ch, cr)

    fs.blocks(doc1, [BR(), HR(), P("生成: 2026-06-10 | Claude AI 混合模型")])
    links["夺冠V5"] = f"https://bytedance.feishu.cn/docx/{doc1}"
    print(f"  ✓ {links['夺冠V5']}")

    # ===== 文档2: 球队评分 (按组拆分) =====
    print("[2/4] 球队评分...")
    doc2 = fs.new_doc("📊 48队综合评分(混合 vs 纯Claude)")

    fs.blocks(doc2, [
        H1("📊 48队综合实力评分对比"),
        P("混合模型 vs 纯Claude模型 | 按小组分组"),
        P("GDP人均/人口数据: IMF 2026 & World Bank"),
        BR(),
    ])

    hteams = {t["fifa_code"]: t for t in hybrid["teams"]}
    h2h = ["代码", "球队", "混合", "原版", "FIFA", "身价亿€", "GDP人均", "人口M"]

    for g in "ABCDEFGHIJKL":
        fs.blocks(doc2, [H2(f"Group {g}")])
        gteams = [t for t in hybrid["teams"] if t["group"] == g]
        gteams.sort(key=lambda x: x["scores"]["overall"], reverse=True)
        r2 = [[t["fifa_code"], t["name_cn"],
               f"{t['scores']['overall']:.1f}", f"{old_map.get(t['fifa_code'], 0):.1f}",
               str(t["fifa_rank"]), f"{t['market_value_eur']/1e8:.2f}",
               f"${t.get('gdp_per_capita',0):,}", str(t.get('population_m',0))]
              for t in gteams]
        fs.table(doc2, h2h, r2)  # 4行×8列 < 9×9 ✓

    fs.blocks(doc2, [HR(), P("生成: 2026-06-10")])
    links["评分V5"] = f"https://bytedance.feishu.cn/docx/{doc2}"
    print(f"  ✓ {links['评分V5']}")

    # ===== 文档3: 小组积分 (每组一个表) =====
    print("[3/4] 小组积分...")
    doc3 = fs.new_doc("📊 小组积分预测(混合模型)")

    fs.blocks(doc3, [
        H1("📊 各小组积分预测"),
        P("基于72场比分预测 | 混合模型"),
        P("✅=晋级 ⚠️=可能(第3名) ❌=淘汰"),
        BR(),
    ])

    groups = {}
    for p in preds["predictions"]:
        g = p["group"]
        if g not in groups: groups[g] = []
        groups[g].append(p)

    for g in "ABCDEFGHIJKL":
        fs.blocks(doc3, [H2(f"Group {g}")])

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

        h3 = ["#", "球队", "场", "胜", "平", "负", "进", "失", "±", "分"]
        # 10列超限, 改为9列合并
        h3 = ["#", "球队", "场", "胜", "平", "负", "进球", "积分"]
        r3 = []
        for i, (name, s) in enumerate(st, 1):
            mk = "✅" if i <= 2 else "🟡"
            r3.append([f"{mk}{i}", name, str(s["p"]), str(s["w"]), str(s["d"]), str(s["l"]),
                       f"{s['gf']}:{s['ga']} ({s['gd']:+d})", str(s["pts"])])
        fs.table(doc3, h3, r3)  # 4行×8列 ✓

    fs.blocks(doc3, [HR(), P("生成: 2026-06-10")])
    links["积分V5"] = f"https://bytedance.feishu.cn/docx/{doc3}"
    print(f"  ✓ {links['积分V5']}")

    # ===== 文档4: 72场比分 (按日期, 每天一个表) =====
    print("[4/4] 72场比分...")
    doc4 = fs.new_doc("⚽ 72场比分预测(混合模型)")

    fs.blocks(doc4, [
        H1("⚽ 72场小组赛比分预测"),
        P("混合模型 | 泊松5000次/场 | 先判定胜负→取最频比分"),
        BR(),
    ])

    date_groups = {}
    for p in preds["predictions"]:
        d = p["date"]
        if d not in date_groups: date_groups[d] = []
        date_groups[d].append(p)

    for date_str in sorted(date_groups):
        day_preds = date_groups[date_str]
        fs.blocks(doc4, [H2(f"📅 {date_str} ({len(day_preds)}场)")])

        # 如果当天超8场, 拆分
        for chunk in [day_preds[i:i+8] for i in range(0, len(day_preds), 8)]:
            h4 = ["组", "主队", "比分", "客队", "结果", "置信度"]
            r4 = []
            for p in chunk:
                icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"
                r4.append([p["group"], p["home"], p["score"], p["away"],
                           f"{icon} {p['result']}", f"{p['confidence']}%"])
            fs.table(doc4, h4, r4)  # ≤8行×6列 ✓

    fs.blocks(doc4, [HR(), P("生成: 2026-06-10 | 全72场")])
    links["比分V5"] = f"https://bytedance.feishu.cn/docx/{doc4}"
    print(f"  ✓ {links['比分V5']}")

    (BASE_DIR / "feishu_links.json").write_text(
        json.dumps(links, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"\n{'='*60}")
    print("  ✅ 全部完成! 4份原生表格文档")
    print(f"{'='*60}")
    for k in sorted(links):
        if 'V5' in k: print(f"  {k}: {links[k]}")


if __name__ == "__main__":
    main()
