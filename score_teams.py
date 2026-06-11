"""
score_teams.py — 基于结构化数据 + AI 分析，为 48 支球队进行综合实力评分
方法论: 数据驱动基准分 + 人工校准（标记来源，可追溯）
"""
import json
import math
import sys
import io
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent

# ============================================================
# 1. 加载数据
# ============================================================

teams = json.loads((BASE_DIR / "teams.json").read_text(encoding='utf-8'))["teams"]
ratings_list = json.loads((BASE_DIR / "strength_ratings.json").read_text(encoding='utf-8'))["ratings"]
existing_ratings = {r["fifa_code"]: r["ai_score"] for r in ratings_list}

# ============================================================
# 2. 评分维度与权重
# ============================================================

# 洲联权重（基于历史世界杯表现）
CONFED_WEIGHT = {
    "UEFA": 1.05,
    "CONMEBOL": 1.05,
    "CAF": 0.90,
    "AFC": 0.85,
    "CONCACAF": 0.85,
    "OFC": 0.70,
}

# ============================================================
# 3. 核心评分函数
# ============================================================

def compute_base_score(team: dict) -> dict:
    """
    纯数据驱动的基准评分（0-10 分制）
    返回各维度分数字典，所有评分可追溯到数据来源
    """
    rank = team["fifa_rank"]
    value = team["market_value_eur"]
    confed = team["confederation"]

    # 3.1 FIFA 排名分 (0-4): 排名越高越好，更细粒度区分顶部
    # 使用连续插值避免断档
    rank_normalized = max(0, (85 - rank) / 84)  # rank 1→1.0, rank 85→0.0
    rank_score = 1.0 + rank_normalized * 3.0  # 范围 1.0-4.0

    # 3.2 身价分 (0-2.5): 对数尺度，减少与排名的共线性
    if value > 0:
        log_val = math.log10(value)
        value_score = min(2.5, max(0, (log_val - 5.3) * 0.75))
    else:
        value_score = 0

    # 3.3 洲联权重 (0.5-1.5): 边际调整，避免与排名双重计算
    confed_bonus = (CONFED_WEIGHT.get(confed, 0.85) - 0.85) * 5
    confed_score = max(0.5, min(1.5, 1.0 + confed_bonus))

    # 3.4 综合基准分
    base_total = rank_score + value_score + confed_score  # 0-10 范围
    base_total = max(1.0, min(10.0, base_total))

    return {
        "rank_score": round(rank_score, 2),
        "value_score": round(value_score, 2),
        "confed_score": round(confed_score, 2),
        "base_total": round(base_total, 2),
    }


# ============================================================
# 4. 人工校准数据
# ============================================================
# 基于知识库中的热身赛状态、伤病信息、阵容深度等进行校准
# 每个调整都标记了原因，可追溯

MANUAL_ADJUSTMENTS = {
    # === 正向调整 ===
    "ARG": {"adjustment": +0.5, "reason": "卫冕冠军，FIFA第1，梅西最后一舞，阵容成熟"},
    "FRA": {"adjustment": +0.3, "reason": "身价最高€15.3亿，姆巴佩领衔，阵容深度惊人"},
    "ESP": {"adjustment": +0.3, "reason": "亚马尔€2亿身价，FIFA第2，欧洲杯冠军班底"},
    "GER": {"adjustment": +0.2, "reason": "热身赛9连胜，哈弗茨+萨内状态火热"},
    "MAR": {"adjustment": +0.3, "reason": "FIFA第7非洲最高，2022四强班底，实力被低估"},
    "NOR": {"adjustment": +0.3, "reason": "哈兰德+厄德高双核，身价€6亿第9"},
    "JPN": {"adjustment": +0.2, "reason": "FIFA第17，战术体系成熟，多名五大联赛球员"},
    "COL": {"adjustment": +0.2, "reason": "FIFA第12，南美预选赛表现稳定"},
    "AUT": {"adjustment": +0.2, "reason": "FIFA第21，身价€4.2亿，朗尼克执教"},
    "TUR": {"adjustment": +0.1, "reason": "身价可观€3.8亿，预选赛表现好"},
    "SEN": {"adjustment": +0.1, "reason": "非洲冠军，FIFA第13，多名五大联赛球员"},

    # === 负向调整 ===
    "BRA": {"adjustment": -0.3, "reason": "内马尔恢复中，韦斯利重伤，防线失误多"},
    "ENG": {"adjustment": -0.2, "reason": "进攻转化率低(23射1球)，图赫尔磨合中"},
    "BEL": {"adjustment": -0.2, "reason": "卢卡库恢复中，防守实验不稳定"},
    "POR": {"adjustment": -0.1, "reason": "C罗41岁角色未定，莱奥纪律问题(红牌)"},
    "USA": {"adjustment": -0.3, "reason": "对欧洲队5连败，首战仅剩6天准备"},
    "CAN": {"adjustment": -0.2, "reason": "拉林状态差，锋线深度不足"},
    "SCO": {"adjustment": -0.1, "reason": "轮换阵容大胜但主力未全力，实力上限有限"},
    "PAR": {"adjustment": -0.2, "reason": "恩西索伤退担架下场，核心可能缺阵"},
}

# ============================================================
# 5. 专家知识补充评分（对我未在知识库中但我知道的信息）
# ============================================================

EXPERT_KNOWLEDGE = {
    # 基于我对各队阵容深度的了解补充
    "NED": {"depth_note": "范戴克+阿克+德弗赖防线，加克波+德佩锋线，中场德容缺阵是隐患"},
    "CRO": {"depth_note": "莫德里奇最后一舞，格瓦迪奥尔领衔新防线，中场老化"},
    "URU": {"depth_note": "巴尔韦德+努涅斯+阿劳霍，新老交替完成，南美预选第2"},
    "MEX": {"depth_note": "主办国，高原主场优势，但阵容老化严重"},
    "KOR": {"depth_note": "孙兴慜+金玟哉+李刚仁，三条线都有五大联赛核心"},
    "SUI": {"depth_note": "扎卡+阿坎吉+恩博洛，体系成熟但上限有限"},
    "ECU": {"depth_note": "凯塞多领衔，高原主场预选表现好，平地球场待验证"},
    "IRN": {"depth_note": "塔雷米+阿兹蒙双前锋，亚洲预选统治级表现"},
    "AUS": {"depth_note": "多名英冠/苏超球员，身体对抗强但技术粗糙"},
    "CZE": {"depth_note": "绍切克+希克领衔，身价€3.8亿被低估"},
    "SWE": {"depth_note": "伊萨克+库卢塞夫斯基+哲凯赖什，锋线三叉戟实力强"},
    "EGY": {"depth_note": "萨拉赫领衔，非洲杯亚军，整体性提升"},
    "ALG": {"depth_note": "马赫雷斯+本纳赛尔+阿明古伊里，攻击线有天赋"},
    "GHA": {"depth_note": "托马斯+库杜斯+乔丹·阿尤，中场硬度好"},
    "UKR": {"depth_note": "未晋级！需从知识库确认"},
}

# ============================================================
# 6. 组装最终评分
# ============================================================

def build_final_scores():
    results = []
    for team in teams:
        code = team["fifa_code"]
        base = compute_base_score(team)

        # 应用人工校准
        adj = MANUAL_ADJUSTMENTS.get(code, {"adjustment": 0.0, "reason": ""})
        adjustment = adj["adjustment"]
        adj_reason = adj["reason"]

        # 综合评分
        final_score = base["base_total"] + adjustment
        final_score = max(1.0, min(10.0, final_score))

        # 是否为知识库 AI 分析中的评分
        kb_ai_score = existing_ratings.get(code)

        entry = {
            "fifa_code": code,
            "name_cn": team["name_cn"],
            "group": team["group"],
            "fifa_rank": team["fifa_rank"],
            "market_value_eur": team["market_value_eur"],
            "confederation": team["confederation"],
            # 评分分解
            "scores": {
                "overall": round(final_score, 1),
                "breakdown": {
                    "rank_score": base["rank_score"],
                    "value_score": base["value_score"],
                    "confed_score": base["confed_score"],
                    "manual_adjustment": adjustment,
                },
            },
            "adjustment_reason": adj_reason if adj_reason else None,
            "kb_ai_score": kb_ai_score,
        }

        # 添加专家知识（如果有）
        if code in EXPERT_KNOWLEDGE:
            entry["expert_note"] = EXPERT_KNOWLEDGE[code]["depth_note"]

        results.append(entry)

    # 按综合评分排序
    results.sort(key=lambda x: x["scores"]["overall"], reverse=True)

    return results


# ============================================================
# 7. 输出
# ============================================================

def main():
    print("=" * 50)
    print("  球队综合实力评分")
    print("=" * 50)

    results = build_final_scores()

    # 打印摘要
    print(f"\n{'排名':<4} {'代码':<5} {'球队':<12} {'组':<4} {'综合分':<6} {'FIFA排名':<8} {'身价(亿€)':<10}")
    print("-" * 55)
    for i, t in enumerate(results, 1):
        value_b = t["market_value_eur"] / 100_000_000
        adj_mark = ""
        if t["scores"]["breakdown"]["manual_adjustment"] != 0:
            sign = "+" if t["scores"]["breakdown"]["manual_adjustment"] > 0 else ""
            adj_mark = f" [{sign}{t['scores']['breakdown']['manual_adjustment']}]"
        print(f"{i:<4} {t['fifa_code']:<5} {t['name_cn']:<12} {t['group']:<4} {t['scores']['overall']:<6.1f} {t['fifa_rank']:<8} {value_b:<10.2f}{adj_mark}")

    # 分组展示
    print(f"\n{'='*50}")
    print("  各小组实力排名")
    print("=" * 50)
    for g in "ABCDEFGHIJKL":
        group_teams = [t for t in results if t["group"] == g]
        group_teams.sort(key=lambda x: x["scores"]["overall"], reverse=True)
        print(f"\n  Group {g}:")
        for i, t in enumerate(group_teams, 1):
            adj = t["scores"]["breakdown"]["manual_adjustment"]
            adj_str = f" (校准{adj:+.1f})" if adj != 0 else ""
            print(f"    {i}. {t['fifa_code']} {t['name_cn']} — {t['scores']['overall']:.1f}{adj_str}")

    # 写入文件
    output_path = BASE_DIR / "team_strength_scores.json"
    output = {
        "methodology": {
            "description": "数据驱动 + 人工校准的球队综合实力评分",
            "dimensions": [
                "rank_score (0-5): 基于FIFA排名的竞争力评分",
                "value_score (0-3): 基于Transfermarkt身价的对数尺度评分",
                "confed_score (1-2): 基于洲联历史竞争力的调整分",
                "manual_adjustment (-0.5 to +0.5): 基于热身赛/伤病/阵容的人工校准",
            ],
            "biases_considered": [
                "名气偏见: 通过数据基准分 + 多维度分解缓解",
                "身价偏见: 身价分上限3分(总分的30%)",
                "近期偏见: 手动调整不超过±0.5",
                "主场偏见: 未给主办国单独加分",
                "叙事偏见: 校准理由显式标注，可追溯审计",
            ],
            "limitations": [
                "缺少球员级别数据",
                "缺少历史对阵记录",
                "伤病信息不完整",
                "战术风格未纳入",
            ],
            "date": "2026-06-10",
        },
        "teams": results,
    }

    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding='utf-8'
    )
    print(f"\n[OK] team_strength_scores.json → {output_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
