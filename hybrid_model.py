"""
hybrid_model.py — 克莱门特 + Claude 混合预测模型

克氏变量 (40%): GDP人均(20%) + 人口(20%) ← 已证明预测力(3/3连中)
Claude变量 (60%): FIFA排名(25%) + 身价(20%) + 洲联(10%) + 伤病/状态(5%)
叙事偏见: 全部删除（没有"最后一舞"加分）
"""
import json, math, sys, io
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent

# ============================================================
# 1. 48国宏观经济数据（来源: IMF 2026, World Bank）
# ============================================================
MACRO_DATA = {
    # FIFA_code: (gdp_per_capita_usd, population_millions)
    "SUI": (106000, 9.0),
    "NOR": (95000, 5.5),
    "USA": (94500, 340.0),
    "QAT": (83000, 3.0),
    "NED": (65000, 18.0),
    "GER": (65000, 84.5),
    "AUS": (65000, 27.0),
    "CAN": (60000, 40.0),
    "AUT": (56000, 9.1),
    "SWE": (56000, 10.5),
    "BEL": (55000, 11.7),
    "ENG": (54000, 57.0),  # 英格兰(非全英国)
    "FRA": (52000, 68.0),
    "NZL": (48000, 5.3),
    "SCO": (48000, 5.5),  # 苏格兰
    "KOR": (36000, 52.0),
    "JPN": (35000, 124.0),
    "ESP": (35000, 48.0),
    "KSA": (33000, 37.0),
    "CZE": (31000, 10.9),
    "POR": (30000, 10.7),
    "CRO": (25000, 3.9),
    "URU": (22000, 3.4),
    "PAN": (20000, 4.5),
    "MEX": (16000, 130.0),
    "ARG": (14500, 46.0),
    "TUR": (13500, 86.0),
    "BRA": (12500, 215.0),
    "COL": (8000, 53.0),
    "BIH": (7800, 3.2),
    "RSA": (6800, 60.0),
    "ECU": (6700, 18.0),
    "PAR": (6000, 7.5),
    "IRQ": (5800, 46.0),
    "IRN": (5200, 89.0),
    "JOR": (4800, 11.3),
    "ALG": (4500, 46.0),
    "TUN": (4100, 12.5),
    "CPV": (4000, 0.6),
    "MAR": (4000, 38.0),
    "EGY": (3700, 113.0),
    "UZB": (3300, 36.4),
    "GHA": (2500, 33.0),
    "CIV": (2500, 29.0),
    "SEN": (1800, 18.0),
    "HAI": (1700, 11.7),
    "COD": (700, 109.0),
    "CUW": (15000, 0.15),  # 库拉索(荷兰自治领土)
}

# ============================================================
# 2. 加载足球数据
# ============================================================
teams_data = json.loads((BASE_DIR / "teams.json").read_text(encoding='utf-8'))["teams"]

# ============================================================
# 3. 混合评分函数
# ============================================================

def hybrid_score(team: dict) -> dict:
    """计算混合评分（0-10分制）"""
    code = team["fifa_code"]
    rank = team["fifa_rank"]
    market_value = team["market_value_eur"]
    confed = team["confederation"]

    macro = MACRO_DATA.get(code, (5000, 5.0))  # 缺数据用中位数
    gdp_pc = macro[0]
    pop = macro[1]

    # ---- 克氏变量 (40%) ----

    # GDP人均分 (0-2.0): 对数尺度
    # $700→0, $1000→0.3, $10K→1.0, $50K→1.5, $100K→1.8
    gdp_score = min(2.0, max(0, (math.log10(gdp_pc) - 2.7) * 1.2))

    # 人口分 (0-2.0): 人才池深度
    # 0.15M→0, 1M→0.5, 10M→1.0, 50M→1.5, 200M+→2.0
    pop_score = min(2.0, max(0, (math.log10(pop) + 0.8) * 0.9))

    # ---- Claude足球变量 (60%) ----

    # FIFA排名分 (0-2.5): 排名越高越好
    rank_norm = max(0, (85 - rank) / 84)
    rank_score = 0.5 + rank_norm * 2.0

    # 身价分 (0-2.0): 对数尺度
    if market_value > 0:
        val_score = min(2.0, max(0, (math.log10(market_value) - 5.5) * 0.7))
    else:
        val_score = 0

    # 洲联分 (0-1.0): 历史竞争力
    confed_weights = {"UEFA": 1.0, "CONMEBOL": 1.0, "CAF": 0.5, "AFC": 0.4, "CONCACAF": 0.4, "OFC": 0.2}
    confed_score = confed_weights.get(confed, 0.5)

    # ---- 伤病/状态调整 (-0.3 to +0.3) ----
    # 仅保留客观可验证的调整，删除所有叙事
    injury_adjustments = {
        "BRA": -0.2,   # 内马尔恢复中 + 韦斯利重伤
        "PAR": -0.2,   # 恩西索伤退(担架)
        "USA": -0.1,   # 对欧洲队5连败
        "CAN": -0.1,   # 拉林状态差
        "POR": -0.1,   # 莱奥红牌纪律问题(不是C罗！)
        "GER": +0.1,   # 9连胜状态火热
        "MAR": +0.1,   # FIFA第7非洲最高被市场低估
    }
    injury_adj = injury_adjustments.get(code, 0.0)

    # ---- 合成 ----
    klement_part = gdp_score + pop_score  # 0-4.0
    claude_part = rank_score + val_score + confed_score  # 0-5.5
    total = klement_part + claude_part + injury_adj

    # 缩放到 0-10
    scaled = total / 9.5 * 10
    scaled = max(1.0, min(10.0, scaled))

    return {
        "overall": round(scaled, 1),
        "breakdown": {
            "gdp_pc_score": round(gdp_score, 2),
            "population_score": round(pop_score, 2),
            "klement_subtotal": round(klement_part, 2),
            "rank_score": round(rank_score, 2),
            "value_score": round(val_score, 2),
            "confed_score": round(confed_score, 2),
            "claude_subtotal": round(claude_part, 2),
            "injury_adj": injury_adj,
        },
        "macro_data": {"gdp_per_capita": gdp_pc, "population_millions": pop},
    }


# ============================================================
# 4. 主入口
# ============================================================

def main():
    print("=" * 70)
    print("  混合预测模型: 克莱门特(40%) + Claude(60%)")
    print("=" * 70)

    # 评分所有球队
    results = []
    for t in teams_data:
        scores = hybrid_score(t)
        results.append({
            "fifa_code": t["fifa_code"],
            "name_cn": t["name_cn"],
            "group": t["group"],
            "fifa_rank": t["fifa_rank"],
            "market_value_eur": t["market_value_eur"],
            "confederation": t["confederation"],
            "gdp_per_capita": scores["macro_data"]["gdp_per_capita"],
            "population_m": scores["macro_data"]["population_millions"],
            "scores": scores,
        })

    results.sort(key=lambda x: x["scores"]["overall"], reverse=True)

    # 打印
    print(f"\n{'排名':<4} {'代码':<5} {'球队':<12} {'组':<3} {'评分':<6} "
          f"{'FIFA':<5} {'身价(亿€)':<9} {'GDP人均':<8} {'人口(百万)':<10}")
    print("-" * 75)
    for i, t in enumerate(results, 1):
        bd = t["scores"]["breakdown"]
        k_part = bd["klement_subtotal"]
        c_part = bd["claude_subtotal"]
        adj = bd["injury_adj"]
        adj_str = f" [{adj:+.1f}]" if adj != 0 else ""
        print(f"{i:<4} {t['fifa_code']:<5} {t['name_cn']:<12} {t['group']:<3} "
              f"{t['scores']['overall']:<6.1f} {t['fifa_rank']:<5} "
              f"{t['market_value_eur']/1e8:<9.2f} "
              f"${t['gdp_per_capita']:<7,} {t['population_m']:<10.1f}"
              f"{adj_str}")

    # 打印克氏贡献 vs Claude贡献
    print(f"\n{'='*70}")
    print("  克氏贡献(宏观) vs Claude贡献(足球) — TOP 20")
    print(f"{'='*70}")
    print(f"{'代码':<5} {'球队':<12} {'总分':<5} {'克氏(40%)':<10} {'Claude(60%)':<10} {'GDP人均':<8} {'人口(百万)':<10}")
    print("-" * 65)

    # 按克氏贡献排序看差异
    by_klement = sorted(results, key=lambda x: x["scores"]["breakdown"]["klement_subtotal"], reverse=True)
    for t in by_klement[:20]:
        bd = t["scores"]["breakdown"]
        print(f"{t['fifa_code']:<5} {t['name_cn']:<12} {t['scores']['overall']:<5.1f} "
              f"{bd['klement_subtotal']:<10.2f} {bd['claude_subtotal']:<10.2f} "
              f"${t['gdp_per_capita']:<7,} {t['population_m']:<10.1f}")

    # 与纯Claude模型对比
    old_scores = json.loads((BASE_DIR / "team_strength_scores.json").read_text(encoding='utf-8'))
    old_map = {t["fifa_code"]: t["scores"]["overall"] for t in old_scores["teams"]}

    print(f"\n{'='*70}")
    print("  混合模型 vs 纯Claude模型 — 最大变化")
    print(f"{'='*70}")
    changes = []
    for t in results:
        code = t["fifa_code"]
        old = old_map.get(code, 5.0)
        new = t["scores"]["overall"]
        diff = new - old
        changes.append((code, t["name_cn"], old, new, diff, t["gdp_per_capita"]))

    changes.sort(key=lambda x: abs(x[4]), reverse=True)
    print(f"{'代码':<5} {'球队':<12} {'旧分':<5} {'新分':<5} {'变化':<6} {'GDP人均':<8}")
    print("-" * 50)
    for code, name, old, new, diff, gdp in changes[:20]:
        arrow = "↑" if diff > 0 else "↓" if diff < 0 else "→"
        print(f"{code:<5} {name:<12} {old:<5.1f} {new:<5.1f} {arrow} {abs(diff):.1f}   ${gdp:<7,}")

    # 保存
    output = {
        "methodology": {
            "name": "Klement-Claude 混合模型",
            "weights": "克氏宏观经济变量40% + Claude足球变量60%",
            "klement_vars": ["GDP per capita (对数尺度)", "Population (对数尺度)"],
            "claude_vars": ["FIFA排名", "Transfermarkt身价", "洲联历史竞争力"],
            "injury_form_adj": "仅保留可验证的伤病/状态调整，删除所有叙事偏见",
            "note": "GDP和人口数据来自IMF 2026和World Bank",
        },
        "teams": results,
    }
    out_path = BASE_DIR / "hybrid_team_scores.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[OK] hybrid_team_scores.json → {out_path}")

    return results


if __name__ == "__main__":
    main()
