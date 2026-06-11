"""
feishu_upload_tables.py — 将结构化表格数据上传为飞书文档 (不需要 bitable 权限)
"""
import json, sys, io
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent


class FeishuClient:
    BASE = "https://open.feishu.cn/open-apis"
    def __init__(self, app_id, app_secret):
        self.app_id, self.app_secret, self.token = app_id, app_secret, None
    def get_token(self):
        if self.token: return self.token
        import urllib.request
        data = json.dumps({"app_id": self.app_id, "app_secret": self.app_secret}).encode()
        req = urllib.request.Request(f"{self.BASE}/auth/v3/tenant_access_token/internal",
                                     data=data, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req) as r:
            self.token = json.loads(r.read())["tenant_access_token"]
        return self.token
    def _req(self, method, path, body=None, params=None):
        import urllib.request, urllib.error
        if not self.token: self.get_token()
        url = self.BASE + path
        if params: url += "?" + "&".join(f"{k}={v}" for k,v in params.items())
        headers = {"Authorization": f"Bearer {self.token}"}
        data = None
        if body:
            data = json.dumps(body, ensure_ascii=False).encode()
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                result = json.loads(r.read().decode())
                if result.get("code", -1) != 0:
                    raise Exception(f"API错误[{result['code']}]: {result.get('msg')}")
                return result.get("data", result)
        except urllib.error.HTTPError as e:
            raise Exception(f"HTTP {e.code}: {e.read().decode()}")


def create_doc(client, title, blocks):
    """创建文档并写入块"""
    resp = client._req("POST", "/docx/v1/documents", body={"title": title})
    doc_id = resp["document"]["document_id"]

    for i in range(0, len(blocks), 50):
        batch = blocks[i:i+50]
        client._req("POST", f"/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                    body={"children": batch, "index": -1})

    return f"https://bytedance.feishu.cn/docx/{doc_id}"


def text_block(content, bold=False):
    """创建文本块"""
    elements = []
    if bold:
        elements.append({"text_run": {"content": content, "text_element_style": {"bold": True}}})
    else:
        elements.append({"text_run": {"content": content}})
    return {"block_type": 2, "text": {"elements": elements, "style": {}}}


def make_table_doc(title, headers, rows, notes=None):
    """生成包含表格的文档块列表"""
    blocks = []

    # 标题
    blocks.append({"block_type": 3, "heading1": {
        "elements": [{"text_run": {"content": title}}], "style": {}}})

    if notes:
        for n in notes:
            blocks.append(text_block(n))

    blocks.append(text_block(""))

    # 表头
    header_line = "| " + " | ".join(headers) + " |"
    sep_line = "|" + "|".join(["------" for _ in headers]) + "|"
    blocks.append(text_block(header_line))
    blocks.append(text_block(sep_line))

    # 数据行
    for row in rows:
        line = "| " + " | ".join(str(c) for c in row) + " |"
        blocks.append(text_block(line))

    blocks.append(text_block(""))
    return blocks


def main():
    cfg = json.loads((BASE_DIR / "feishu_config.json").read_text(encoding='utf-8'))
    client = FeishuClient(cfg["app_id"], cfg["app_secret"])

    # 加载数据
    hybrid = json.loads((BASE_DIR / "hybrid_team_scores.json").read_text(encoding='utf-8'))
    tournament = json.loads((BASE_DIR / "hybrid_tournament_simulation.json").read_text(encoding='utf-8'))

    links = json.loads((BASE_DIR / "feishu_links.json").read_text(encoding='utf-8'))

    # ====== 文档4: 夺冠概率完整排名 ======
    print("[4/6] 夺冠概率排名表...")
    blocks = []
    blocks.append({"block_type": 3, "heading1": {
        "elements": [{"text_run": {"content": "🏆 混合模型夺冠概率 TOP 24"}}], "style": {}}})
    blocks.append(text_block("克氏宏观经济变量(40%) + Claude足球变量(60%)，无叙事偏见"))
    blocks.append(text_block(""))

    headers = ["排名", "球队", "组", "评分", "夺冠", "进决赛", "进四强", "进八强", "32强"]
    blocks.append(text_block("| " + " | ".join(headers) + " |"))
    blocks.append(text_block("|" + "|".join(["---" for _ in headers]) + "|"))

    sorted_teams = sorted(tournament["tournament_results"], key=lambda x: x["champion_prob"], reverse=True)
    for i, t in enumerate(sorted_teams[:24], 1):
        row = [str(i), t["name_cn"], t["group"],
               f"{t['champion_prob']:.1f}%", f"{t['final_prob']:.1f}%",
               f"{t['semi_prob']:.1f}%", f"{t['quarter_prob']:.1f}%", f"{t['r32_prob']:.1f}%"]
        blocks.append(text_block("| " + " | ".join(row) + " |"))

    url4 = create_doc(client, "🏆 2026世界杯夺冠概率排名", blocks)
    links["夺冠概率表"] = url4
    print(f"  ✓ {url4}")

    # ====== 文档5: 72场比分预测完整表 ======
    print("[5/6] 72场比分预测表...")
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))

    blocks = []
    blocks.append({"block_type": 3, "heading1": {
        "elements": [{"text_run": {"content": "⚽ 72场小组赛比分预测（混合模型）"}}], "style": {}}})
    blocks.append(text_block("泊松进球模拟 5000次/场，先定胜负再取该结果最频比分"))
    blocks.append(text_block(""))

    headers = ["日期", "组", "主队", "客队", "预测比分", "结果", "置信度", "主胜%", "平%", "客胜%"]
    blocks.append(text_block("| " + " | ".join(headers) + " |"))
    blocks.append(text_block("|" + "|".join(["---" for _ in headers]) + "|"))

    for p in preds["predictions"]:
        icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"
        row = [p["date"], p["group"], p["home"], p["away"],
               p["score"], f"{icon} {p['result']}", f"{p['confidence']}%",
               f"{p['probs']['home_win']}%", f"{p['probs']['draw']}%", f"{p['probs']['away_win']}%"]
        blocks.append(text_block("| " + " | ".join(row) + " |"))

    url5 = create_doc(client, "⚽ 72场比分预测完整表", blocks)
    links["比分预测表"] = url5
    print(f"  ✓ {url5}")

    # ====== 文档6: 小组积分预测 ======
    print("[6/6] 小组积分预测...")

    blocks = []
    blocks.append({"block_type": 3, "heading1": {
        "elements": [{"text_run": {"content": "📊 各小组积分预测（混合模型）"}}], "style": {}}})

    # 按组生成
    groups = {}
    for p in preds["predictions"]:
        g = p["group"]
        if g not in groups: groups[g] = []
        groups[g].append(p)

    for g in "ABCDEFGHIJKL":
        blocks.append(text_block(f"## Group {g}", bold=True))

        # 计算积分
        table = {}
        for p in groups[g]:
            h, a = p["home"], p["away"]
            gh, ga = map(int, p["score"].split("-"))
            for team in [h, a]:
                if team not in table:
                    table[team] = {"pts": 0, "gf": 0, "ga": 0, "p": 0, "w": 0, "d": 0, "l": 0}
            table[h]["gf"] += gh; table[h]["ga"] += ga; table[h]["p"] += 1
            table[a]["gf"] += ga; table[a]["ga"] += gh; table[a]["p"] += 1
            if gh > ga:
                table[h]["pts"] += 3; table[h]["w"] += 1; table[a]["l"] += 1
            elif ga > gh:
                table[a]["pts"] += 3; table[a]["w"] += 1; table[h]["l"] += 1
            else:
                table[h]["pts"] += 1; table[a]["pts"] += 1
                table[h]["d"] += 1; table[a]["d"] += 1
        for t in table:
            table[t]["gd"] = table[t]["gf"] - table[t]["ga"]

        st = sorted(table.items(), key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"]), reverse=True)

        headers = ["排名", "球队", "场", "胜", "平", "负", "进球", "失球", "净胜", "积分"]
        blocks.append(text_block("| " + " | ".join(headers) + " |"))
        blocks.append(text_block("|" + "|".join(["---" for _ in headers]) + "|"))

        for i, (name, s) in enumerate(st, 1):
            mk = "✅" if i <= 2 else "🟡"
            row = [f"{mk}{i}", name, str(s["p"]), str(s["w"]), str(s["d"]), str(s["l"]),
                   str(s["gf"]), str(s["ga"]), f"{s['gd']:+d}", str(s["pts"])]
            blocks.append(text_block("| " + " | ".join(row) + " |"))
        blocks.append(text_block(""))

    url6 = create_doc(client, "📊 小组积分预测", blocks)
    links["小组积分表"] = url6
    print(f"  ✓ {url6}")

    # 保存
    (BASE_DIR / "feishu_links.json").write_text(
        json.dumps(links, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[OK] 全部6份文档上传完成!")


if __name__ == "__main__":
    main()
