"""
feishu_full_upload.py — 将所有预测数据上传到飞书多维表格(Bitable)

使用前:
  1. 创建 feishu_config.json: {"app_id": "cli_xxx", "app_secret": "xxx"}
  2. 或在飞书开放平台创建应用，添加 bitable 权限

功能:
  1. 创建/更新飞书多维表格
  2. 上传 48队三模评分对比
  3. 上传 72场比分预测(混合模型)
  4. 上传夺冠概率完整排名
  5. 上传各小组积分预测
"""
import json, sys, io, time, os
from pathlib import Path
from collections import defaultdict

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent

# ============================================================
# 飞书客户端 (纯 urllib，无外部依赖)
# ============================================================

class FeishuClient:
    BASE = "https://open.feishu.cn/open-apis"

    def __init__(self, app_id, app_secret):
        self.app_id = app_id
        self.app_secret = app_secret
        self.token = None

    def get_token(self):
        if self.token:
            return self.token
        resp = self._req("POST", "/auth/v3/tenant_access_token/internal",
                         body={"app_id": self.app_id, "app_secret": self.app_secret})
        self.token = resp.get("tenant_access_token")
        if not self.token:
            raise Exception(f"获取token失败: {resp}")
        return self.token

    def _req(self, method, path, body=None, params=None):
        import urllib.request, urllib.error
        if self.token is None and "/auth/" not in path:
            self.get_token()
        url = f"{self.BASE}{path}"
        if params:
            url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if body:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read().decode('utf-8'))
                code = result.get("code", -1)
                if code != 0:
                    raise Exception(f"API错误[{code}]: {result.get('msg')}")
                return result.get("data", result)
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8')
            raise Exception(f"HTTP {e.code}: {body}")


# ============================================================
# 数据加载
# ============================================================

def load_all_data():
    """加载所有预测数据"""
    data = {}
    data["hybrid_scores"] = json.loads((BASE_DIR / "hybrid_team_scores.json").read_text(encoding='utf-8'))
    data["hybrid_preds"] = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))
    data["hybrid_tournament"] = json.loads((BASE_DIR / "hybrid_tournament_simulation.json").read_text(encoding='utf-8'))
    data["teams"] = json.loads((BASE_DIR / "teams.json").read_text(encoding='utf-8'))
    data["matches"] = json.loads((BASE_DIR / "matches.json").read_text(encoding='utf-8'))
    return data


# ============================================================
# Markdown 文档上传 (知识库 + 报告)
# ============================================================

def upload_markdown_doc(client: FeishuClient, title: str, content: str) -> str:
    """上传 Markdown 内容为飞书文档，返回文档链接"""
    # 创建文档
    resp = client._req("POST", "/docx/v1/documents", body={"title": title})
    doc_id = resp["document"]["document_id"]

    # 分段写入 (飞书文档块)
    blocks = []
    for line in content.split('\n'):
        blocks.append({
            "block_type": 2,
            "text": {"elements": [{"text_run": {"content": line}}], "style": {}}
        })

    # 分批写入
    for i in range(0, len(blocks), 50):
        batch = blocks[i:i+50]
        client._req("POST", f"/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                    body={"children": batch, "index": -1})

    return f"https://bytedance.feishu.cn/docx/{doc_id}"


# ============================================================
# 多维表格创建与上传
# ============================================================

def create_bitable(client: FeishuClient, name: str) -> str:
    """创建飞书多维表格，返回 app_token"""
    resp = client._req("POST", "/bitable/v1/apps", body={"name": name})
    return resp["app"]["app_token"]


def add_table(client: FeishuClient, app_token: str, table_name: str, fields: list) -> str:
    """在多维表格中创建数据表，返回 table_id"""
    resp = client._req("POST", f"/bitable/v1/apps/{app_token}/tables",
                       body={"table": {"name": table_name, "fields": fields}})
    return resp["table"]["table_id"]


def batch_insert_records(client: FeishuClient, app_token: str, table_id: str, records: list):
    """批量插入记录"""
    for i in range(0, len(records), 50):
        batch = records[i:i+50]
        body = {"records": [{"fields": r} for r in batch]}
        client._req("POST", f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_create",
                    body=body)
        print(f"  [{i+1}-{min(i+50, len(records))}/{len(records)}] 已上传")


# ============================================================
# 主流程
# ============================================================

def main():
    # 加载配置
    config_file = BASE_DIR / "feishu_config.json"
    app_id = os.environ.get("FEISHU_APP_ID")
    app_secret = os.environ.get("FEISHU_APP_SECRET")

    if config_file.exists():
        cfg = json.loads(config_file.read_text(encoding='utf-8'))
        app_id = app_id or cfg.get("app_id")
        app_secret = app_secret or cfg.get("app_secret")

    if not app_id or not app_secret:
        print("=" * 60)
        print("  ❌ 未配置飞书凭证!")
        print("=" * 60)
        print("\n请创建 feishu_config.json:")
        print('  {"app_id": "cli_xxx", "app_secret": "xxx"}')
        print("\n获取步骤:")
        print("  1. https://open.feishu.cn → 创建企业自建应用")
        print("  2. 添加权限: docx:document, bitable:app")
        print("  3. 发布并审核通过")
        return 1

    print("=" * 60)
    print("  2026世界杯预测数据 → 飞书全面上传")
    print("=" * 60)

    client = FeishuClient(app_id, app_secret)
    data = load_all_data()
    links = {}

    # ---- 1. 上传预测报告文档 ----
    print("\n[1/5] 上传预测报告...")
    report = (BASE_DIR / "worldcup_prediction_report.md").read_text(encoding='utf-8')
    links["报告"] = upload_markdown_doc(client, "🏆 2026世界杯预测报告", report)
    print(f"  ✓ {links['报告']}")

    # ---- 2. 上传三模对比文档 ----
    print("\n[2/5] 上传三模对比分析...")
    comparison = (BASE_DIR / "klement_vs_claude_comparison.md").read_text(encoding='utf-8')
    links["三模对比"] = upload_markdown_doc(client, "📊 克莱门特 vs Claude 三模对比", comparison)
    print(f"  ✓ {links['三模对比']}")

    # ---- 3. 上传比分预测文档 ----
    print("\n[3/5] 上传72场比分预测...")
    score_md = (BASE_DIR / "score_predictions.md").read_text(encoding='utf-8')
    links["比分预测"] = upload_markdown_doc(client, "⚽ 72场比分预测", score_md)
    print(f"  ✓ {links['比分预测']}")

    # ---- 4. 创建多维表格: 球队评分 ----
    print("\n[4/5] 创建多维表格...")
    try:
        app_token = create_bitable(client, "2026世界杯预测数据")
        print(f"  多维表格 app_token: {app_token}")

        # 4.1 球队评分表
        team_fields = [
            {"field_name": "球队代码", "type": 1},       # 文本
            {"field_name": "中文名", "type": 1},
            {"field_name": "小组", "type": 1},
            {"field_name": "FIFA排名", "type": 2},       # 数字
            {"field_name": "身价(亿€)", "type": 2},
            {"field_name": "GDP人均($)", "type": 2},
            {"field_name": "人口(百万)", "type": 2},
            {"field_name": "混合评分", "type": 2},
            {"field_name": "纯Claude评分", "type": 2},
            {"field_name": "夺冠概率(混合)", "type": 2},
            {"field_name": "进决赛概率", "type": 2},
            {"field_name": "进四强概率", "type": 2},
        ]
        table_id = add_table(client, app_token, "球队评分", team_fields)

        # 准备数据
        hybrid_teams = {t["fifa_code"]: t for t in data["hybrid_scores"]["teams"]}
        tournament_teams = {t["fifa_code"]: t for t in data["hybrid_tournament"]["tournament_results"]}
        old_scores = {t["fifa_code"]: t["scores"]["overall"]
                      for t in json.loads((BASE_DIR / "team_strength_scores_backup.json").read_text(encoding='utf-8'))["teams"]}

        records = []
        for t in data["teams"]["teams"]:
            code = t["fifa_code"]
            ht = hybrid_teams.get(code, {})
            tt = tournament_teams.get(code, {})
            records.append({
                "球队代码": code,
                "中文名": t["name_cn"],
                "小组": t["group"],
                "FIFA排名": t["fifa_rank"],
                "身价(亿€)": round(t["market_value_eur"]/1e8, 2),
                "GDP人均($)": ht.get("gdp_per_capita", 0),
                "人口(百万)": ht.get("population_m", 0),
                "混合评分": ht.get("scores", {}).get("overall", 0),
                "纯Claude评分": old_scores.get(code, 0),
                "夺冠概率(混合)": tt.get("champion_prob", 0),
                "进决赛概率": tt.get("final_prob", 0),
                "进四强概率": tt.get("semi_prob", 0),
            })
        batch_insert_records(client, app_token, table_id, records)
        print(f"  ✓ 球队评分表: {len(records)} 条记录")

        # 4.2 比赛预测表
        match_fields = [
            {"field_name": "日期", "type": 1},
            {"field_name": "小组", "type": 1},
            {"field_name": "主队", "type": 1},
            {"field_name": "客队", "type": 1},
            {"field_name": "预测比分", "type": 1},
            {"field_name": "预测结果", "type": 1},
            {"field_name": "置信度(%)", "type": 2},
            {"field_name": "主胜概率(%)", "type": 2},
            {"field_name": "平局概率(%)", "type": 2},
            {"field_name": "客胜概率(%)", "type": 2},
            {"field_name": "实际比分", "type": 1},
            {"field_name": "是否正确", "type": 1},
        ]
        table_id2 = add_table(client, app_token, "比赛预测", match_fields)

        match_records = []
        for p in data["hybrid_preds"]["predictions"]:
            match_records.append({
                "日期": p["date"],
                "小组": p["group"],
                "主队": p["home"],
                "客队": p["away"],
                "预测比分": p["score"],
                "预测结果": p["result"],
                "置信度(%)": p["confidence"],
                "主胜概率(%)": p["probs"]["home_win"],
                "平局概率(%)": p["probs"]["draw"],
                "客胜概率(%)": p["probs"]["away_win"],
                "实际比分": "",       # 待比赛后填入
                "是否正确": "",       # 待比赛后填入
            })
        batch_insert_records(client, app_token, table_id2, match_records)
        print(f"  ✓ 比赛预测表: {len(match_records)} 条记录")

        links["多维表格"] = f"https://bytedance.feishu.cn/base/{app_token}"

    except Exception as e:
        print(f"  ⚠️ 多维表格创建失败: {e}")
        print(f"  (可能缺少 bitable 权限，文档部分已上传)")

    # ---- 5. 汇总 ----
    print(f"\n{'='*60}")
    print(f"  上传完成!")
    print(f"{'='*60}")
    for name, url in links.items():
        print(f"  {name}: {url}")

    # 保存链接
    (BASE_DIR / "feishu_links.json").write_text(
        json.dumps(links, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[OK] 链接已保存到 feishu_links.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
