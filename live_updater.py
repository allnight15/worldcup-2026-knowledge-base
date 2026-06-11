"""
live_updater.py v3 — 实时比赛更新系统 (多维表格版)
  python live_updater.py                    # 单次(自动API+手动兜底)
  python live_updater.py --manual           # 手动输入比分
  python live_updater.py --watch            # 持续监控(30分钟)
  python live_updater.py --stats            # 查看准确率统计
"""
import json, sys, io, os, time
from pathlib import Path
from datetime import datetime
from collections import defaultdict

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE_DIR = Path(__file__).parent

# ============================================================
# 飞书配置
# ============================================================
BASE_TOKEN = "AgJybt0LyacJlgsRL1Rcf6ranNb"
TABLE_PREDICTIONS = "tbloSHcd57QSVdE5"   # ⚽ 比分预测
TABLE_RESULTS = "tblgmcRsqJj5je9h"        # 📋 准确率追踪
TABLE_GROUP = "tblHkM0QUIcI85Nb"          # 📊 小组积分

FEISHU_URL = f"https://gcnazgunndsc.feishu.cn/base/{BASE_TOKEN}"


# ============================================================
# 数据加载
# ============================================================
def load_data():
    preds_data = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))
    teams_data = json.loads((BASE_DIR / "teams.json").read_text(encoding='utf-8'))
    return teams_data, preds_data


# ============================================================
# 手动输入
# ============================================================
def manual_input():
    print("\n" + "=" * 50)
    print("  手动输入比赛结果")
    print("  格式: 主队代码 客队代码 主进球 客进球 [日期]")
    print("  示例: MEX RSA 2 1")
    print("        ARG ALG 3 0 2026-06-17")
    print("  输入 done 提交, quit 退出")
    print("=" * 50)

    results = []
    today = datetime.now().strftime("%Y-%m-%d")

    teams_data = json.loads((BASE_DIR / "teams.json").read_text(encoding='utf-8'))
    name_map = {t["fifa_code"]: t["name_cn"] for t in teams_data["teams"]}

    while True:
        try:
            inp = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if inp.lower() == 'done':
            break
        if inp.lower() == 'quit':
            return None
        if not inp:
            continue

        parts = inp.split()
        if len(parts) < 4:
            print("  格式错误: 主队 客队 进球 进球 [日期]")
            continue

        h, a, gh, ga = parts[0].upper(), parts[1].upper(), int(parts[2]), int(parts[3])
        date = parts[4] if len(parts) > 4 else today

        hn = name_map.get(h, h)
        an = name_map.get(a, a)

        results.append({
            "home": h, "away": a, "score_home": gh, "score_away": ga,
            "date": date, "status": "FT",
            "home_cn": hn, "away_cn": an
        })
        print(f"  ✓ {hn} {gh}-{ga} {an}")

    return results


# ============================================================
# 准确率计算
# ============================================================
def calc_accuracy():
    results_file = BASE_DIR / "match_results.json"
    if not results_file.exists():
        print("暂无比赛结果数据")
        return 0

    all_results = json.loads(results_file.read_text(encoding='utf-8'))
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))

    pred_lookup = {}
    for p in preds["predictions"]:
        pred_lookup[(p["date"], p["home"], p["away"])] = p

    total = score_exact = result_correct = 0
    group_stats = defaultdict(lambda: {"total": 0, "correct": 0})

    for r in all_results:
        h, a, gh, ga = r["home"], r["away"], r["score_home"], r["score_away"]
        pred = pred_lookup.get((r["date"], h, a)) or pred_lookup.get((r["date"], a, h))
        if not pred:
            continue

        total += 1
        actual_score = f"{gh}-{ga}"
        if actual_score == pred["score"]:
            score_exact += 1

        pred_gh, pred_ga = map(int, pred["score"].split("-"))
        pred_r = "W" if pred_gh > pred_ga else "D" if pred_gh == pred_ga else "L"
        actual_r = "W" if gh > ga else "D" if gh == ga else "L"
        if pred_r == actual_r:
            result_correct += 1

        g = pred.get("group", "?")
        group_stats[g]["total"] += 1
        if pred_r == actual_r:
            group_stats[g]["correct"] += 1

    print(f"\n{'='*50}")
    print(f"  📊 预测准确率 (已赛 {total} 场)")
    print(f"{'='*50}")
    if total > 0:
        print(f"  比分全中:  {score_exact}/{total} = {score_exact/total*100:.1f}%")
        print(f"  胜负平中:  {result_correct}/{total} = {result_correct/total*100:.1f}%")
        print(f"\n  按小组:")
        for g in sorted(group_stats):
            s = group_stats[g]
            if s["total"] > 0:
                pct = s["correct"] / s["total"] * 100
                bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
                print(f"    {g}组: {s['correct']}/{s['total']} = {pct:.0f}% [{bar}]")
    print(f"{'='*50}")
    return total


# ============================================================
# 持久化保存
# ============================================================
def save_results(results):
    results_file = BASE_DIR / "match_results.json"
    existing = []
    if results_file.exists():
        existing = json.loads(results_file.read_text(encoding='utf-8'))

    seen = set()
    for r in existing:
        seen.add((r["date"], r["home"], r["away"]))
    for r in results:
        key = (r["date"], r["home"], r["away"])
        if key not in seen:
            existing.append(r)
            seen.add(key)

    results_file.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"  结果已保存 ({len(existing)} 场)")


# ============================================================
# 生成准确度标签
# ============================================================
def accuracy_label(actual_score, pred_score):
    """返回准确度标签"""
    if pred_score == actual_score:
        return "✅ 比分全中"
    gh, ga = map(int, actual_score.split("-"))
    ph, pa = map(int, pred_score.split("-"))
    actual_r = "W" if gh > ga else "D" if gh == ga else "L"
    pred_r = "W" if ph > pa else "D" if ph == pa else "L"
    if actual_r == pred_r:
        return "🟢 胜负正确"
    return "🔴 预测错误"


# ============================================================
# 打印操作指南
# ============================================================
def print_guide():
    teams_data, preds_data = load_data()
    preds = preds_data["predictions"]

    print(f"\n{'='*60}")
    print(f"  ⚽ 2026世界杯实时更新系统 v3")
    print(f"{'='*60}")
    print(f"  Base: {FEISHU_URL}")
    print(f"  预测表: 72 场 | 结果表: 待填入")
    print(f"{'='*60}")

    # ⚠️ 时区说明：比赛日期为北美当地时间
    # 墨西哥/美国/加拿大 UTC-5 ~ UTC-8，北京 UTC+8，时差 13-16 小时
    # 当地时间 6月11日 的比赛 → 北京时间 6月12日 凌晨/上午
    print(f"\n  ⚠️  时区提示:")
    print(f"  {'─'*40}")
    print(f"  赛程日期 = 北美当地时间")
    print(f"  北京时间 = 当地 +13~16小时（凌晨/上午）")
    print(f"  例: 6/11 墨西哥城17:00 → 6/12 北京07:00")
    print(f"  所以 当天比赛结果 → 北京时间次日才能看到")

    from datetime import timedelta
    # 北京时间"今天"能看到的比赛 = 昨天当地日期的比赛
    today_cn = datetime.now().strftime("%Y-%m-%d")
    yesterday_local = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    # 今天当地日期的比赛（北京时间明天凌晨进行）
    today_matches = [p for p in preds if p["date"] == today_cn]
    # 昨天当地日期的比赛（北京时间今天可查看结果）
    yesterday_matches = [p for p in preds if p["date"] == yesterday_local]

    if yesterday_matches:
        print(f"\n  📅 可查结果 (当地{yesterday_local}，北京今天)")
        print(f"  {'─'*40}")
        for m in yesterday_matches:
            print(f"  {m['group']}组 | {m['home']} vs {m['away']} | 预测: {m['score']} ({m['result']})")

    if today_matches:
        print(f"\n  📅 即将进行 (当地{today_cn}，北京明天凌晨)")
        print(f"  {'─'*40}")
        for m in today_matches:
            print(f"  {m['group']}组 | {m['home']} vs {m['away']} | 预测: {m['score']} ({m['result']})")

    # 显示未来几天的比赛
    for offset in range(1, 4):
        future = (datetime.now() + timedelta(days=offset)).strftime("%Y-%m-%d")
        future_matches = [p for p in preds if p["date"] == future]
        if future_matches:
            print(f"\n  📅 当地 {future} ({len(future_matches)}场)")
            for m in future_matches:
                print(f"  {m['group']}组 | {m['home']} vs {m['away']} | 预测: {m['score']}")

    print(f"\n  💡 操作命令:")
    print(f"  {'─'*40}")
    print(f"  python live_updater.py --manual   手动输入比分")
    print(f"  python live_updater.py --stats    查看准确率")
    print(f"  python live_updater.py --watch    自动监控模式")
    print(f"{'='*60}\n")


# ============================================================
# 主入口
# ============================================================
def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "guide"

    if mode == "--stats":
        calc_accuracy()
        return 0

    if mode == "--manual":
        print_guide()
        results = manual_input()
        if results:
            save_results(results)
            # 打印对比
            preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))
            pred_lookup = {}
            for p in preds["predictions"]:
                pred_lookup[(p["date"], p["home"], p["away"])] = p

            print(f"\n  📊 预测对比:")
            print(f"  {'─'*50}")
            for r in results:
                key = (r["date"], r["home"], r["away"])
                rev_key = (r["date"], r["away"], r["home"])
                pred = pred_lookup.get(key) or pred_lookup.get(rev_key)
                actual = f"{r['score_home']}-{r['score_away']}"
                if pred:
                    label = accuracy_label(actual, pred["score"])
                    print(f"  {pred['group']}组 {r['home']} {actual} {r['away']}")
                    print(f"    预测: {pred['score']} → {label}")
                else:
                    print(f"  {r['home']} {actual} {r['away']}  无预测")
            calc_accuracy()
        return 0

    if mode == "--watch":
        print_guide()
        print("🔍 实时监控模式 (每30分钟检查)")
        print("按 Ctrl+C 停止\n")
        try:
            while True:
                now = datetime.now()
                print(f"[{now.strftime('%H:%M')}] 检查新结果...")
                print("  (手动输入模式 — 看到比分后输入)")
                results = manual_input()
                if results:
                    save_results(results)
                    calc_accuracy()
                time.sleep(1800)
        except KeyboardInterrupt:
            print("\n监控停止")
        return 0

    # 默认: 打印指南
    print_guide()
    print("  指定操作模式:")
    print("    --manual   手动输入比分")
    print("    --stats    查看准确率")
    print("    --watch    持续监控")
    return 0


if __name__ == "__main__":
    sys.exit(main())
