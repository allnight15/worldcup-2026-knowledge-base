"""
feishu_upload_v3.py — 使用飞书原生表格块上传预测数据，观感好
"""
import json, sys, io, time
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE_DIR = Path(__file__).parent

# ============================================================
class FeishuClient:
    BASE = "https://open.feishu.cn/open-apis"
    def __init__(self, aid, sec):
        self.aid, self.sec, self.tok = aid, sec, None
    def auth(self):
        if self.tok: return self.tok
        import urllib.request
        d = json.dumps({"app_id": self.aid, "app_secret": self.sec}).encode()
        r = urllib.request.Request(f"{self.BASE}/auth/v3/tenant_access_token/internal",
                                   data=d, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(r) as resp:
            self.tok = json.loads(resp.read())["tenant_access_token"]
        return self.tok
    def call(self, method, path, body=None, params=None):
        import urllib.request, urllib.error
        if not self.tok: self.auth()
        url = self.BASE + path
        if params: url += "?" + "&".join(f"{k}={v}" for k,v in params.items())
        h = {"Authorization": f"Bearer {self.tok}"}
        data = None
        if body:
            data = json.dumps(body, ensure_ascii=False).encode()
            h["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                r = json.loads(resp.read().decode())
                if r.get("code", -1) != 0:
                    raise Exception(f"API[{r['code']}]: {r.get('msg')}")
                return r.get("data", r)
        except urllib.error.HTTPError as e:
            raise Exception(f"HTTP {e.code}: {e.read().decode()}")


# ============================================================
# 文档构建器
# ============================================================

def h1(text): return {"block_type": 3, "heading1": {"elements": [{"text_run": {"content": text}}], "style": {}}}
def h2(text): return {"block_type": 4, "heading2": {"elements": [{"text_run": {"content": text}}], "style": {}}}
def h3(text): return {"block_type": 5, "heading3": {"elements": [{"text_run": {"content": text}}], "style": {}}}
def para(text, bold=False):
    e = [{"text_run": {"content": text, "text_element_style": {"bold": bold}}}]
    return {"block_type": 2, "text": {"elements": e, "style": {}}}
def divider(): return {"block_type": 22, "divider": {}}
def empty(): return para("")


def make_table(client, doc_id, parent_id, headers, rows):
    """
    在飞书文档中创建真正的表格
    返回创建的表格块数量
    """
    n_rows = len(rows) + 1  # +1 for header
    n_cols = len(headers)

    # Step 1: 创建空表格
    resp = client.call("POST",
        f"/docx/v1/documents/{doc_id}/blocks/{parent_id}/children",
        body={"children": [{
            "block_type": 31,
            "table": {"property": {"row_size": n_rows, "column_size": n_cols}}
        }], "index": -1})

    # 获取单元格 block_id (按行顺序返回)
    cells = resp.get("children", [])
    if not cells:
        print("  [WARN] 表格创建未返回单元格，回退到文本模式")
        return False

    # Step 2: 填充表头
    for j, header in enumerate(headers):
        cell_idx = j
        if cell_idx < len(cells):
            client.call("PUT",
                f"/docx/v1/documents/{doc_id}/blocks/{cells[cell_idx]}",
                body={"update_text_elements": {
                    "elements": [{"text_run": {"content": header, "text_element_style": {"bold": True}}}],
                    "style": {}
                }})

    # Step 3: 填充数据行
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cell_idx = (i + 1) * n_cols + j
            if cell_idx < len(cells):
                client.call("PUT",
                    f"/docx/v1/documents/{doc_id}/blocks/{cells[cell_idx]}",
                    body={"update_text_elements": {
                        "elements": [{"text_run": {"content": str(val)}}],
                        "style": {}
                    }})
    return True


def create_doc(client, title, blocks_fn):
    """创建文档并用 blocks_fn 填充内容"""
    resp = client.call("POST", "/docx/v1/documents", body={"title": title})
    doc_id = resp["document"]["document_id"]

    # 先添加基本块
    blocks_fn(client, doc_id, doc_id)

    return f"https://bytedance.feishu.cn/docx/{doc_id}"


def add_blocks(client, doc_id, parent_id, blocks):
    """批量添加文本块"""
    for i in range(0, len(blocks), 50):
        batch = blocks[i:i+50]
        client.call("POST", f"/docx/v1/documents/{doc_id}/blocks/{parent_id}/children",
                    body={"children": batch, "index": -1})


# ============================================================
# 各文档内容
# ============================================================

def build_champion_doc(client, doc_id, parent_id):
    """夺冠概率排名文档"""
    tournament = json.loads((BASE_DIR / "hybrid_tournament_simulation.json").read_text(encoding='utf-8'))
    teams = sorted(tournament["tournament_results"], key=lambda x: x["champion_prob"], reverse=True)

    add_blocks(client, doc_id, parent_id, [
        h1("🏆 2026世界杯夺冠概率 TOP 24"),
        para("混合模型: 克莱门特宏观经济(40%) + Claude足球数据(60%)"),
        para(f"模拟次数: {tournament['methodology']['iterations']:,} 次蒙特卡洛"),
        para("已删除所有叙事偏见(梅西/C罗最后一舞等)"),
        empty(),
    ])

    headers = ["排名", "球队", "组", "夺冠", "进决赛", "进四强", "进八强", "32强"]
    rows = []
    for i, t in enumerate(teams[:24], 1):
        rows.append([str(i), t["name_cn"], t["group"],
                     f"{t['champion_prob']:.1f}%", f"{t['final_prob']:.1f}%",
                     f"{t['semi_prob']:.1f}%", f"{t['quarter_prob']:.1f}%",
                     f"{t['r32_prob']:.1f}%"])
    make_table(client, doc_id, parent_id, headers, rows)

    add_blocks(client, doc_id, parent_id, [
        empty(),
        divider(),
        para("完整48队数据见知识库", bold=True),
        para(f"生成时间: 2026-06-10"),
    ])


def build_matches_doc(client, doc_id, parent_id):
    """72场比分预测文档 — 按日期分组"""
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))

    add_blocks(client, doc_id, parent_id, [
        h1("⚽ 72场小组赛比分预测"),
        para("混合模型 | 泊松模拟5000次/场 | 先定胜负再取最频比分"),
        empty(),
    ])

    # 按日期分组
    current_date = ""
    for p in preds["predictions"]:
        if p["date"] != current_date:
            current_date = p["date"]
            add_blocks(client, doc_id, parent_id, [h2(f"📅 {current_date}"), empty()])

        icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"
        add_blocks(client, doc_id, parent_id, [
            para(f"{icon} **{p['group']}组**: {p['home']} **{p['score']}** {p['away']} | "
                 f"{p['result']} | 置信度{p['confidence']}% | "
                 f"主{p['probs']['home_win']}% 平{p['probs']['draw']}% 客{p['probs']['away_win']}%")
        ])

    add_blocks(client, doc_id, parent_id, [empty(), divider(), para("生成时间: 2026-06-10")])


def build_group_standings_doc(client, doc_id, parent_id):
    """各小组积分预测"""
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))

    add_blocks(client, doc_id, parent_id, [
        h1("📊 各小组积分预测"),
        para("混合模型 | 基于72场比分预测计算"),
        empty(),
    ])

    # 按组聚合
    groups = {}
    for p in preds["predictions"]:
        g = p["group"]
        if g not in groups: groups[g] = []
        groups[g].append(p)

    for g in "ABCDEFGHIJKL":
        add_blocks(client, doc_id, parent_id, [h2(f"Group {g}")])

        # 计算积分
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

        headers = ["#", "球队", "场", "胜", "平", "负", "进", "失", "±", "分"]
        rows = []
        for i, (name, s) in enumerate(st, 1):
            mk = "✅" if i <= 2 else "🟡"
            rows.append([f"{mk}{i}", name, str(s["p"]), str(s["w"]), str(s["d"]), str(s["l"]),
                        str(s["gf"]), str(s["ga"]), f"{s['gd']:+d}", str(s["pts"])])

        if not make_table(client, doc_id, parent_id, headers, rows):
            # 回退: 文本表格
            hl = "| " + " | ".join(headers) + " |"
            sl = "|" + "|".join(["---" for _ in headers]) + "|"
            add_blocks(client, doc_id, parent_id, [para(hl), para(sl)])
            for row in rows:
                add_blocks(client, doc_id, parent_id, [para("| " + " | ".join(row) + " |")])

        add_blocks(client, doc_id, parent_id, [empty()])

    add_blocks(client, doc_id, parent_id, [divider(), para("生成时间: 2026-06-10")])


# ============================================================
def main():
    cfg = json.loads((BASE_DIR / "feishu_config.json").read_text(encoding='utf-8'))
    client = FeishuClient(cfg["app_id"], cfg["app_secret"])

    links = json.loads((BASE_DIR / "feishu_links.json").read_text(encoding='utf-8'))

    print("=" * 60)
    print("  飞书文档上传 V3 (原生表格版)")
    print("=" * 60)

    # 文档4: 夺冠概率 (带真正表格)
    print("\n[1/3] 夺冠概率排名 (表格版)...")
    url4 = create_doc(client, "🏆 夺冠概率排名", build_champion_doc)
    links["夺冠排名(表格版)"] = url4
    print(f"  ✓ {url4}")

    # 文档5: 72场比分 (按日期分组)
    print("[2/3] 72场比分预测 (日期分组版)...")
    url5 = create_doc(client, "⚽ 72场比分预测", build_matches_doc)
    links["比分预测(日期分组)"] = url5
    print(f"  ✓ {url5}")

    # 文档6: 小组积分 (带真正表格)
    print("[3/3] 小组积分 (表格版)...")
    url6 = create_doc(client, "📊 小组积分预测", build_group_standings_doc)
    links["小组积分(表格版)"] = url6
    print(f"  ✓ {url6}")

    (BASE_DIR / "feishu_links.json").write_text(
        json.dumps(links, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[OK] 完成! 所有文档已更新")


if __name__ == "__main__":
    main()
