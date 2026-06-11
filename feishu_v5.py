"""
feishu_v5.py — 创建带原生表格的飞书文档 (表格API已验证可用)
"""
import json, sys, io, urllib.request, urllib.error
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE_DIR = Path(__file__).parent


class FS:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tok = None

    def auth(self):
        if self.tok: return self.tok
        d = json.dumps({"app_id": self.cfg["app_id"], "app_secret": self.cfg["app_secret"]}).encode()
        r = urllib.request.Request(f"{FS.B}/auth/v3/tenant_access_token/internal",
                                   data=d, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(r) as resp:
            self.tok = json.loads(resp.read())["tenant_access_token"]
        return self.tok

    B = "https://open.feishu.cn/open-apis"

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
            raise Exception(f"HTTP {e.code}: {e.read().decode()[:300]}")

    def create_doc(self, title):
        return self.api("POST", "/docx/v1/documents", {"title": title})["document"]["document_id"]

    def add_blocks(self, doc_id, blocks, parent_id=None):
        pid = parent_id or doc_id
        for i in range(0, len(blocks), 50):
            self.api("POST", f"/docx/v1/documents/{doc_id}/blocks/{pid}/children",
                     {"children": blocks[i:i+50], "index": -1})

    def add_table(self, doc_id, headers, rows, parent_id=None):
        """创建表格并填充内容，一步到位"""
        pid = parent_id or doc_id
        n_rows = len(rows) + 1
        n_cols = len(headers)

        # 1. 创建空表格
        resp = self.api("POST", f"/docx/v1/documents/{doc_id}/blocks/{pid}/children",
                        {"children": [{
                            "block_type": 31,
                            "table": {"property": {"row_size": n_rows, "column_size": n_cols}}
                        }], "index": -1})

        children = resp.get("children", [])
        if not children:
            print("    [WARN] 表格创建失败")
            return False

        # children[0] 是 Table Block 对象, 其 children 才是 cell ID 列表
        table_block = children[0]
        cells = table_block.get("children", [])
        if not cells:
            print("    [WARN] 表格无单元格")
            return False

        # 2. 填充表头
        for j in range(n_cols):
            if j < len(cells):
                self.fill_cell(doc_id, cells[j], headers[j], bold=True)

        # 3. 填充数据行
        for i, row in enumerate(rows):
            for j in range(n_cols):
                idx = (i + 1) * n_cols + j
                if idx < len(cells):
                    self.fill_cell(doc_id, cells[idx], str(row[j]))

        return True

    def fill_cell(self, doc_id, cell_id, content, bold=False):
        """向单元格写入文本"""
        elements = [{"text_run": {"content": content,
                    "text_element_style": {"bold": bold}}}]
        self.api("PATCH", f"/docx/v1/documents/{doc_id}/blocks/{cell_id}",
                 {"update_text_elements": {"elements": elements}})


def H1(text): return {"block_type": 3, "heading1": {"elements": [{"text_run": {"content": text}}], "style": {}}}
def H2(text): return {"block_type": 4, "heading2": {"elements": [{"text_run": {"content": text}}], "style": {}}}
def H3(text): return {"block_type": 5, "heading3": {"elements": [{"text_run": {"content": text}}], "style": {}}}
def P(text, bold=False):
    els = [{"text_run": {"content": text, "text_element_style": {"bold": bold}}}]
    return {"block_type": 2, "text": {"elements": els, "style": {}}}
def BR(): return P("")
def HR(): return {"block_type": 22, "divider": {}}


def main():
    cfg = json.loads((BASE_DIR / "feishu_config.json").read_text(encoding='utf-8'))
    fs = FS(cfg)
    links = json.loads((BASE_DIR / "feishu_links.json").read_text(encoding='utf-8'))

    hybrid = json.loads((BASE_DIR / "hybrid_team_scores.json").read_text(encoding='utf-8'))
    tournament = json.loads((BASE_DIR / "hybrid_tournament_simulation.json").read_text(encoding='utf-8'))
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))

    print("=" * 60)
    print("  飞书 V5: 原生表格文档")
    print("=" * 60)

    # ===== 文档1: 球队评分对比 =====
    print("\n[1/4] 球队综合评分...")
    doc1 = fs.create_doc("📊 48队评分对比(混合 vs 纯Claude)")

    fs.add_blocks(doc1, [
        H1("📊 球队综合实力评分"),
        P("混合模型: 克莱门特宏观经济(40%) + Claude足球数据(60%)"),
        P("GDP人均、人口数据来自 IMF 2026 | 已删除所有叙事偏见"),
        BR(),
    ])

    headers = ["排名", "代码", "球队", "组", "混合评分", "纯Claude", "FIFA排名", "身价(亿€)", "GDP人均", "人口(百万)"]
    hteams = {t["fifa_code"]: t for t in hybrid["teams"]}
    old_scores = json.loads((BASE_DIR / "team_strength_scores_backup.json").read_text(encoding='utf-8'))
    old_map = {t["fifa_code"]: t["scores"]["overall"] for t in old_scores["teams"]}

    sorted_teams = sorted(hybrid["teams"], key=lambda x: x["scores"]["overall"], reverse=True)
    rows = []
    for i, t in enumerate(sorted_teams, 1):
        code = t["fifa_code"]
        rows.append([str(i), code, t["name_cn"], t["group"],
                     f"{t['scores']['overall']:.1f}", f"{old_map.get(code, 0):.1f}",
                     str(t["fifa_rank"]), f"{t['market_value_eur']/1e8:.2f}",
                     f"${t.get('gdp_per_capita', 0):,}", str(t.get('population_m', 0))])

    fs.add_table(doc1, headers, rows)
    fs.add_blocks(doc1, [BR(), P("生成: 2026-06-10 | Claude AI 混合预测引擎")])
    links["球队评分V5"] = f"https://bytedance.feishu.cn/docx/{doc1}"
    print(f"  ✓ {links['球队评分V5']}")

    # ===== 文档2: 夺冠概率排名 =====
    print("[2/4] 夺冠概率排名...")
    doc2 = fs.create_doc("🏆 夺冠概率排名")

    fs.add_blocks(doc2, [
        H1("🏆 2026世界杯夺冠概率 TOP 24"),
        P(f"混合模型 | {tournament['methodology']['iterations']:,} 次蒙特卡洛模拟"),
        P("已删除所有叙事偏见 | GDP+人口(40%) + FIFA+身价+洲联(60%)"),
        BR(),
    ])

    tteams = sorted(tournament["tournament_results"], key=lambda x: x["champion_prob"], reverse=True)
    headers2 = ["排名", "球队", "组", "夺冠", "进决赛", "进四强", "进八强", "32强"]
    rows2 = []
    for i, t in enumerate(tteams[:24], 1):
        rows2.append([str(i), t["name_cn"], t["group"],
                      f"{t['champion_prob']:.1f}%", f"{t['final_prob']:.1f}%",
                      f"{t['semi_prob']:.1f}%", f"{t['quarter_prob']:.1f}%",
                      f"{t['r32_prob']:.1f}%"])

    fs.add_table(doc2, headers2, rows2)
    fs.add_blocks(doc2, [BR(), HR(), P("完整48队数据见 球队评分文档"), P("生成: 2026-06-10")])
    links["夺冠排名V5"] = f"https://bytedance.feishu.cn/docx/{doc2}"
    print(f"  ✓ {links['夺冠排名V5']}")

    # ===== 文档3: 小组积分 =====
    print("[3/4] 小组积分...")
    doc3 = fs.create_doc("📊 小组积分预测")

    fs.add_blocks(doc3, [
        H1("📊 各小组积分预测"),
        P("混合模型 | 基于72场比分预测计算"),
        BR(),
    ])

    groups = {}
    for p in preds["predictions"]:
        g = p["group"]
        if g not in groups: groups[g] = []
        groups[g].append(p)

    for g in "ABCDEFGHIJKL":
        fs.add_blocks(doc3, [H2(f"Group {g}"), BR()])

        table = {}
        for p in groups[g]:
            h, a = p["home"], p["away"]
            gh, ga = map(int, p["score"].split("-"))
            for t in [h, a]:
                if t not in table:
                    table[t] = {"pts": 0, "gf": 0, "ga": 0, "p": 0, "w": 0, "d": 0, "l": 0}
            table[h]["gf"] += gh; table[h]["ga"] += ga; table[h]["p"] += 1
            table[a]["gf"] += ga; table[a]["ga"] += gh; table[a]["p"] += 1
            if gh > ga: table[h]["pts"] += 3; table[h]["w"] += 1; table[a]["l"] += 1
            elif ga > gh: table[a]["pts"] += 3; table[a]["w"] += 1; table[h]["l"] += 1
            else: table[h]["pts"] += 1; table[a]["pts"] += 1; table[h]["d"] += 1; table[a]["d"] += 1
        for t in table: table[t]["gd"] = table[t]["gf"] - table[t]["ga"]
        st = sorted(table.items(), key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"]), reverse=True)

        headers3 = ["#", "球队", "场", "胜", "平", "负", "进", "失", "±", "分"]
        rows3 = []
        for i, (name, s) in enumerate(st, 1):
            mk = "✅" if i <= 2 else "🟡"
            rows3.append([f"{mk}{i}", name, str(s["p"]), str(s["w"]), str(s["d"]), str(s["l"]),
                         str(s["gf"]), str(s["ga"]), f"{s['gd']:+d}", str(s["pts"])])
        fs.add_table(doc3, headers3, rows3)

    fs.add_blocks(doc3, [HR(), P("生成: 2026-06-10 | 全部12组完整数据")])
    links["小组积分V5"] = f"https://bytedance.feishu.cn/docx/{doc3}"
    print(f"  ✓ {links['小组积分V5']}")

    # ===== 文档4: 72场比分 (按日期) =====
    print("[4/4] 72场比分预测...")
    doc4 = fs.create_doc("⚽ 72场比分预测")

    fs.add_blocks(doc4, [
        H1("⚽ 72场小组赛比分预测"),
        P("混合模型 | 泊松模拟 5000次/场 | 先判定胜负 → 再取最频比分"),
        P("🏠=主胜  🤝=平局  ✈️=客胜"),
        BR(),
    ])

    date_groups = {}
    for p in preds["predictions"]:
        d = p["date"]
        if d not in date_groups: date_groups[d] = []
        date_groups[d].append(p)

    for date_str in sorted(date_groups):
        fs.add_blocks(doc4, [H2(f"📅 {date_str}"), BR()])
        day_preds = date_groups[date_str]

        h4 = ["组", "主队", "比分", "客队", "结果", "置信度", "主胜%", "平%", "客胜%"]
        r4 = []
        for p in day_preds:
            icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"
            r4.append([p["group"], p["home"], p["score"], p["away"],
                       f"{icon} {p['result']}", f"{p['confidence']}%",
                       f"{p['probs']['home_win']}%", f"{p['probs']['draw']}%",
                       f"{p['probs']['away_win']}%"])
        fs.add_table(doc4, h4, r4)

    fs.add_blocks(doc4, [HR(), P("生成: 2026-06-10 | 每组6场共72场")])
    links["比分预测V5"] = f"https://bytedance.feishu.cn/docx/{doc4}"
    print(f"  ✓ {links['比分预测V5']}")

    (BASE_DIR / "feishu_links.json").write_text(
        json.dumps(links, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"\n{'='*60}")
    print("  V5 全部完成! 4份原生表格文档")
    print(f"{'='*60}")
    for k, v in links.items():
        if 'V5' in k:
            print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
