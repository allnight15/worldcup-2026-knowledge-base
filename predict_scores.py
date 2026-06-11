"""
predict_scores.py — 输出每场比赛的具体比分预测
方法: 泊松进球模拟 5000 次 → 取最频比分 + 胜负结果
"""
import json
import math
import sys
import io
from pathlib import Path
from collections import Counter, defaultdict

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent

# 加载数据
strength = json.loads((BASE_DIR / "team_strength_scores.json").read_text(encoding='utf-8'))
matches_data = json.loads((BASE_DIR / "matches.json").read_text(encoding='utf-8'))

teams_by_code = {t["fifa_code"]: t for t in strength["teams"]}
matches = matches_data["matches"]

# 参数
AVG_GOALS = 2.65
SIMULATIONS = 5000

HOST_NATIONS = {"USA", "CAN", "MEX"}
HOST_VENUES = {
    "USA": ["洛杉矶", "西雅图", "旧金山", "达拉斯", "休斯顿",
            "亚特兰大", "迈阿密", "波士顿", "费城", "纽约/新泽西", "堪萨斯城"],
    "CAN": ["多伦多", "温哥华"],
    "MEX": ["墨西哥城", "瓜达拉哈拉", "蒙特雷"],
}


def is_host_home(code, venue):
    return code in HOST_NATIONS and venue in HOST_VENUES.get(code, [])


def pois(lam):
    """泊松采样"""
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, round(__import__('random').gauss(lam, math.sqrt(lam))))
    L = math.exp(-lam)
    k = 0
    p = 1.0
    import random
    while p > L:
        k += 1
        p *= random.random()
    return k - 1


def expected_goals(team_score, opponent_score, is_host=False):
    ratio = team_score / max(0.1, opponent_score)
    lam = (AVG_GOALS / 2.0) * ratio
    if is_host:
        lam *= 1.15
    return lam


def predict_score(home_code, away_code, venue="中立"):
    """
    预测比赛比分 — 两步法:
    1. 从概率判定最可能结果（主胜/平局/客胜）
    2. 在该结果下取最频比分
    这样避免"1-1平局是众数但主胜概率更高"的矛盾
    """
    score_h = teams_by_code.get(home_code, {}).get("scores", {}).get("overall", 5.0)
    score_a = teams_by_code.get(away_code, {}).get("scores", {}).get("overall", 5.0)

    host_h = is_host_home(home_code, venue)
    host_a = is_host_home(away_code, venue)

    lam_h = expected_goals(score_h, score_a, host_h)
    lam_a = expected_goals(score_a, score_h, host_a)

    # 模拟 5000 次
    import random
    all_scores = Counter()       # 所有比分
    home_win_scores = Counter()  # 主胜比分
    draw_scores = Counter()      # 平局比分
    away_win_scores = Counter()  # 客胜比分
    outcomes = {"home_win": 0, "draw": 0, "away_win": 0}

    for _ in range(SIMULATIONS):
        gh = pois(lam_h)
        ga = pois(lam_a)
        all_scores[(gh, ga)] += 1

        if gh > ga:
            outcomes["home_win"] += 1
            home_win_scores[(gh, ga)] += 1
        elif ga > gh:
            outcomes["away_win"] += 1
            away_win_scores[(gh, ga)] += 1
        else:
            outcomes["draw"] += 1
            draw_scores[(gh, ga)] += 1

    # 判定最可能的结果类型
    max_result = max(outcomes, key=outcomes.get)

    if max_result == "home_win":
        result = "主胜"
        winner = home_code
        best = home_win_scores.most_common(1)[0] if home_win_scores else all_scores.most_common(1)[0]
    elif max_result == "away_win":
        result = "客胜"
        winner = away_code
        best = away_win_scores.most_common(1)[0] if away_win_scores else all_scores.most_common(1)[0]
    else:
        result = "平局"
        winner = None
        best = draw_scores.most_common(1)[0] if draw_scores else all_scores.most_common(1)[0]

    pred_goals_h, pred_goals_a = best[0]
    pred_freq = best[1] / SIMULATIONS

    # TOP 5 比分（来自对应结果类型）
    if max_result == "home_win":
        top_list = home_win_scores.most_common(5)
    elif max_result == "away_win":
        top_list = away_win_scores.most_common(5)
    else:
        top_list = draw_scores.most_common(5)

    # 如果该结果类型不足5个，从全部比分补
    if len(top_list) < 5:
        extra = [x for x in all_scores.most_common(10) if x not in top_list]
        top_list = (top_list + extra)[:5]

    return {
        "pred_score": f"{pred_goals_h}-{pred_goals_a}",
        "pred_freq": round(pred_freq * 100, 1),
        "result": result,
        "winner": winner,
        "probs": {
            "home_win": round(outcomes["home_win"] / SIMULATIONS * 100, 1),
            "draw": round(outcomes["draw"] / SIMULATIONS * 100, 1),
            "away_win": round(outcomes["away_win"] / SIMULATIONS * 100, 1),
        },
        "top_scores": [{"score": f"{s[0]}-{s[1]}", "prob": round(c / SIMULATIONS * 100, 1)}
                       for (s, c) in top_list],
        "expected_goals": {"home": round(lam_h, 2), "away": round(lam_a, 2)},
    }


def main():
    import random
    random.seed(42)

    print("=" * 70)
    print("  2026世界杯 — 比分预测（泊松模拟 5000次/场）")
    print("=" * 70)

    all_predictions = []
    groups = defaultdict(list)

    for m in matches:
        pred = predict_score(m["home_team"], m["away_team"], m["venue"])
        pred["match"] = m
        all_predictions.append(pred)
        groups[m["group"]].append(pred)

    # 按日期排序输出
    all_predictions.sort(key=lambda x: x["match"]["date"])

    print(f"\n{'日期':<12} {'组':<3} {'主队':<12} {'客队':<12} {'预测比分':<8} {'结果':<4} {'主胜':<6} {'平局':<6} {'客胜':<6}")
    print("-" * 70)

    for p in all_predictions:
        m = p["match"]
        home_name = teams_by_code.get(m["home_team"], {}).get("name_cn", m["home_team"])
        away_name = teams_by_code.get(m["away_team"], {}).get("name_cn", m["away_team"])
        result_icon = "🏠" if p["result"] == "主胜" else "➖" if p["result"] == "平局" else "✈️"

        print(f"{m['date']:<12} {m['group']:<3} {home_name:<12} {away_name:<12} "
              f"**{p['pred_score']:<6}** {result_icon:<4} "
              f"{p['probs']['home_win']:5.1f}% {p['probs']['draw']:5.1f}% {p['probs']['away_win']:5.1f}%")

    # 按组汇总
    print(f"\n{'='*70}")
    print("  各组预测积分榜")
    print(f"{'='*70}")

    for g in "ABCDEFGHIJKL":
        group_preds = groups[g]
        table = defaultdict(lambda: {"pts": 0, "gf": 0, "ga": 0, "gd": 0, "played": 0})

        for p in group_preds:
            m = p["match"]
            h = m["home_team"]
            a = m["away_team"]
            gh, ga = map(int, p["pred_score"].split("-"))

            table[h]["gf"] += gh
            table[h]["ga"] += ga
            table[h]["played"] += 1
            table[a]["gf"] += ga
            table[a]["ga"] += gh
            table[a]["played"] += 1

            if gh > ga:
                table[h]["pts"] += 3
            elif ga > gh:
                table[a]["pts"] += 3
            else:
                table[h]["pts"] += 1
                table[a]["pts"] += 1

        for code in table:
            table[code]["gd"] = table[code]["gf"] - table[code]["ga"]

        sorted_teams = sorted(table.items(),
                              key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"]),
                              reverse=True)

        print(f"\n  Group {g}:")
        print(f"  {'排名':<4} {'球队':<12} {'赛':<3} {'胜':<3} {'平':<3} {'负':<3} {'进球':<4} {'失球':<4} {'净胜':<4} {'积分':<4}")
        print(f"  {'-'*42}")

        # 计算胜平负：需要遍历该队的预测
        team_records = defaultdict(lambda: {"w": 0, "d": 0, "l": 0})
        for p in group_preds:
            m = p["match"]
            h = m["home_team"]
            a = m["away_team"]
            gh, ga = map(int, p["pred_score"].split("-"))
            if gh > ga:
                team_records[h]["w"] += 1
                team_records[a]["l"] += 1
            elif ga > gh:
                team_records[a]["w"] += 1
                team_records[h]["l"] += 1
            else:
                team_records[h]["d"] += 1
                team_records[a]["d"] += 1

        for i, (code, stats) in enumerate(sorted_teams, 1):
            name = teams_by_code.get(code, {}).get("name_cn", code)
            rec = team_records[code]
            marker = "✅" if i <= 2 else "🟡" if i == 3 else "❌"
            print(f"  {marker} {i:<1}  {name:<12} {stats['played']:<3} "
                  f"{rec['w']:<3} {rec['d']:<3} {rec['l']:<3} "
                  f"{stats['gf']:<4} {stats['ga']:<4} {stats['gd']:<4} {stats['pts']:<4}")

    # 保存
    output = {
        "methodology": {
            "model": "泊松进球模拟",
            "simulations_per_match": SIMULATIONS,
            "avg_goals_per_match": AVG_GOALS,
            "score_selection": "众数（最频繁比分）",
            "date": "2026-06-10",
        },
        "predictions": [
            {
                "date": p["match"]["date"],
                "group": p["match"]["group"],
                "home_team": p["match"]["home_team"],
                "home_name": teams_by_code.get(p["match"]["home_team"], {}).get("name_cn", ""),
                "away_team": p["match"]["away_team"],
                "away_name": teams_by_code.get(p["match"]["away_team"], {}).get("name_cn", ""),
                "venue": p["match"]["venue"],
                "predicted_score": p["pred_score"],
                "winner": p["winner"],
                "result": p["result"],
                "confidence": p["pred_freq"],
                "probabilities": p["probs"],
                "top_5_scores": p["top_scores"],
            }
            for p in all_predictions
        ],
    }

    out_path = BASE_DIR / "score_predictions.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[OK] score_predictions.json → {out_path}")

    # 同时生成可读的 Markdown
    md_path = BASE_DIR / "score_predictions.md"
    md_lines = [
        "# ⚽ 2026世界杯比分预测",
        "",
        f"> 每场比赛模拟 {SIMULATIONS} 次，取最频繁比分",
        f"> 生成日期: 2026-06-10",
        "",
        "---",
        "",
    ]

    current_date = ""
    for p in all_predictions:
        m = p["match"]
        if m["date"] != current_date:
            current_date = m["date"]
            md_lines.append(f"## {current_date}")
            md_lines.append("")

        h_name = teams_by_code.get(m["home_team"], {}).get("name_cn", m["home_team"])
        a_name = teams_by_code.get(m["away_team"], {}).get("name_cn", m["away_team"])
        icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"

        md_lines.append(
            f"| {m['group']}组 | {h_name} | **{p['pred_score']}** | {a_name} | "
            f"{icon} {p['result']} | 置信度 {p['pred_freq']}% |"
        )

    md_lines.append("")
    md_lines.append("---")
    md_lines.append("*预测引擎: Claude AI + 泊松进球模拟*")

    md_path.write_text("\n".join(md_lines), encoding='utf-8')
    print(f"[OK] score_predictions.md → {md_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
