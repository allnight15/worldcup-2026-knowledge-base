"""
hybrid_predict.py — 用混合模型评分预测所有比赛比分
"""
import json, math, sys, io
from pathlib import Path
from collections import Counter, defaultdict
import random

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent

# 加载混合评分
hybrid = json.loads((BASE_DIR / "hybrid_team_scores.json").read_text(encoding='utf-8'))
matches_data = json.loads((BASE_DIR / "matches.json").read_text(encoding='utf-8'))

teams_by_code = {t["fifa_code"]: t for t in hybrid["teams"]}
matches = matches_data["matches"]

AVG_GOALS = 2.65
SIM = 5000

HOST_VENUES = {
    "USA": ["洛杉矶", "西雅图", "旧金山", "达拉斯", "休斯顿", "亚特兰大", "迈阿密", "波士顿", "费城", "纽约/新泽西", "堪萨斯城"],
    "CAN": ["多伦多", "温哥华"],
    "MEX": ["墨西哥城", "瓜达拉哈拉", "蒙特雷"],
}


def pois(lam):
    if lam <= 0: return 0
    if lam > 30: return max(0, round(random.gauss(lam, math.sqrt(lam))))
    L = math.exp(-lam); k = 0; p = 1.0
    while p > L: k += 1; p *= random.random()
    return k - 1


def predict(hm, aw, venue):
    sh = teams_by_code.get(hm, {}).get("scores", {}).get("overall", 5.0)
    sa = teams_by_code.get(aw, {}).get("scores", {}).get("overall", 5.0)
    hh = hm in {"USA","CAN","MEX"} and venue in HOST_VENUES.get(hm, [])
    ha = aw in {"USA","CAN","MEX"} and venue in HOST_VENUES.get(aw, [])

    lh = (AVG_GOALS/2) * (sh/max(0.1,sa)) * (1.15 if hh else 1)
    la = (AVG_GOALS/2) * (sa/max(0.1,sh)) * (1.15 if ha else 1)

    outcomes = {"home_win": 0, "draw": 0, "away_win": 0}
    hw_scores = Counter(); dr_scores = Counter(); aw_scores = Counter()

    for _ in range(SIM):
        gh, ga = pois(lh), pois(la)
        if gh > ga:
            outcomes["home_win"] += 1; hw_scores[(gh, ga)] += 1
        elif ga > gh:
            outcomes["away_win"] += 1; aw_scores[(gh, ga)] += 1
        else:
            outcomes["draw"] += 1; dr_scores[(gh, ga)] += 1

    total = sum(outcomes.values())
    probs = {k: round(v/total*100, 1) for k, v in outcomes.items()}

    max_result = max(outcomes, key=outcomes.get)
    if max_result == "home_win":
        best = hw_scores.most_common(1)[0] if hw_scores else ((1, 0), 1)
        result, winner = "主胜", hm
    elif max_result == "away_win":
        best = aw_scores.most_common(1)[0] if aw_scores else ((0, 1), 1)
        result, winner = "客胜", aw
    else:
        best = dr_scores.most_common(1)[0] if dr_scores else ((1, 1), 1)
        result, winner = "平局", None

    return {
        "score": f"{best[0][0]}-{best[0][1]}",
        "confidence": round(best[1]/SIM*100, 1),
        "result": result,
        "winner": winner,
        "probs": probs,
    }


def main():
    random.seed(42)
    print("=" * 80)
    print("  混合模型(克莱门特40% + Claude60%) — 比分预测")
    print("=" * 80)
    print(f"\n{'日期':<12} {'组':<3} {'主队':<14} {'客队':<14} {'比分':<6} {'结果':<4} {'主胜':<7} {'平局':<7} {'客胜':<7}")
    print("-" * 80)

    all_preds = []
    groups = defaultdict(list)

    for m in matches:
        p = predict(m["home_team"], m["away_team"], m["venue"])
        p["match"] = m
        all_preds.append(p)
        groups[m["group"]].append(p)

        hn = teams_by_code.get(m["home_team"], {}).get("name_cn", m["home_team"])
        an = teams_by_code.get(m["away_team"], {}).get("name_cn", m["away_team"])
        icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"

        print(f"{m['date']:<12} {m['group']:<3} {hn:<14} {an:<14} **{p['score']:<5}** {icon:<4} "
              f"{p['probs']['home_win']:5.1f}%  {p['probs']['draw']:5.1f}%  {p['probs']['away_win']:5.1f}%")

    # 积分榜
    print(f"\n{'='*80}")
    print("  各组预测积分榜（混合模型）")
    print(f"{'='*80}")

    for g in "ABCDEFGHIJKL":
        gp = groups[g]
        table = defaultdict(lambda: {"pts": 0, "gf": 0, "ga": 0, "gd": 0, "p": 0})
        recs = defaultdict(lambda: {"w": 0, "d": 0, "l": 0})

        for p in gp:
            m = p["match"]
            h, a = m["home_team"], m["away_team"]
            gh, ga = map(int, p["score"].split("-"))
            table[h]["gf"] += gh; table[h]["ga"] += ga; table[h]["p"] += 1
            table[a]["gf"] += ga; table[a]["ga"] += gh; table[a]["p"] += 1
            if gh > ga:
                table[h]["pts"] += 3; recs[h]["w"] += 1; recs[a]["l"] += 1
            elif ga > gh:
                table[a]["pts"] += 3; recs[a]["w"] += 1; recs[h]["l"] += 1
            else:
                table[h]["pts"] += 1; table[a]["pts"] += 1
                recs[h]["d"] += 1; recs[a]["d"] += 1

        for c in table:
            table[c]["gd"] = table[c]["gf"] - table[c]["ga"]

        st = sorted(table.items(), key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"]), reverse=True)

        print(f"\n  Group {g}:")
        for i, (code, s) in enumerate(st, 1):
            name = teams_by_code.get(code, {}).get("name_cn", code)
            rec = recs[code]
            mk = "✅" if i <= 2 else "🟡" if i == 3 else "❌"
            print(f"  {mk} {i}. {name:<12} {s['p']}场 {rec['w']}胜{rec['d']}平{rec['l']}负 "
                  f"进{s['gf']}失{s['ga']} 净{s['gd']:+d} 积{s['pts']}分")

    # 保存
    out = {
        "methodology": "Klement(40% GDP+人口) + Claude(60% FIFA+身价+洲联)",
        "note": "已删除所有叙事偏见（最后一舞等），仅保留可验证伤病/状态调整",
        "predictions": [
            {
                "date": p["match"]["date"], "group": p["match"]["group"],
                "home": teams_by_code.get(p["match"]["home_team"], {}).get("name_cn", ""),
                "away": teams_by_code.get(p["match"]["away_team"], {}).get("name_cn", ""),
                "score": p["score"], "result": p["result"], "confidence": p["confidence"],
                "probs": p["probs"],
            } for p in all_preds
        ],
    }
    (BASE_DIR / "hybrid_predictions.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[OK] hybrid_predictions.json 已保存")


if __name__ == "__main__":
    main()
