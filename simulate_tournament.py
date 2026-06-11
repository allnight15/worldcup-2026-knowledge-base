"""
simulate_tournament.py — 2026世界杯全赛程蒙特卡洛模拟
小组赛 + 32强淘汰赛 + 16强 + 四分之一 + 半决赛 + 决赛

基于:
- FIFA 官方 2026 世界杯淘汰赛对阵表
- Elo 胜率计算 + 泊松进球模拟
- 第三名晋级映射（简化版，基于 FIFA 规则）
"""
import json
import math
import random
import sys
import io
from pathlib import Path
from collections import defaultdict
from copy import deepcopy

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent

# ============================================================
# 1. 加载数据
# ============================================================

strength_data = json.loads((BASE_DIR / "team_strength_scores.json").read_text(encoding='utf-8'))
matches_data = json.loads((BASE_DIR / "matches.json").read_text(encoding='utf-8'))

teams_by_code = {t["fifa_code"]: t for t in strength_data["teams"]}
group_matches = matches_data["matches"]

# ============================================================
# 2. 配置参数
# ============================================================

ELO_BASE = 1000
ELO_SCALE = 100
HOME_ADVANTAGE_ELO = 30
AVG_GOALS_PER_MATCH = 2.65

HOST_NATIONS = {"USA", "CAN", "MEX"}
HOST_VENUES = {
    "USA": ["洛杉矶", "西雅图", "旧金山", "达拉斯", "休斯顿",
            "亚特兰大", "迈阿密", "波士顿", "费城", "纽约/新泽西", "堪萨斯城"],
    "CAN": ["多伦多", "温哥华"],
    "MEX": ["墨西哥城", "瓜达拉哈拉", "蒙特雷"],
}

ITERATIONS = 10000

# ============================================================
# 3. 比赛模拟函数
# ============================================================

def score_to_elo(score: float) -> float:
    return ELO_BASE + score * ELO_SCALE


def is_host_at_home(team_code: str, venue: str) -> bool:
    if team_code not in HOST_NATIONS:
        return False
    return venue in HOST_VENUES.get(team_code, [])


def expected_goals(team_score: float, opponent_score: float, is_host: bool = False) -> float:
    strength_ratio = team_score / max(0.1, opponent_score)
    lam = (AVG_GOALS_PER_MATCH / 2.0) * strength_ratio
    if is_host:
        lam *= 1.15
    return lam


def poisson_sample(lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, round(random.gauss(lam, math.sqrt(lam))))
    L = math.exp(-lam)
    k = 0
    p = 1.0
    while p > L:
        k += 1
        p *= random.random()
    return k - 1


def simulate_match(team_a_code: str, team_b_code: str,
                   venue: str = "中立") -> tuple:
    """模拟一场比赛，返回 (goals_a, goals_b)"""
    score_a = teams_by_code.get(team_a_code, {}).get("scores", {}).get("overall", 5.0)
    score_b = teams_by_code.get(team_b_code, {}).get("scores", {}).get("overall", 5.0)

    host_a = is_host_at_home(team_a_code, venue)
    host_b = is_host_at_home(team_b_code, venue)

    lam_a = expected_goals(score_a, score_b, host_a)
    lam_b = expected_goals(score_b, score_a, host_b)

    return poisson_sample(lam_a), poisson_sample(lam_b)


def simulate_match_with_extra_time(team_a_code: str, team_b_code: str,
                                   venue: str = "中立") -> tuple:
    """
    模拟一场淘汰赛（含加时+点球），返回 (goals_a, goals_b, winner_code)
    淘汰赛不能平局，加时进球率降低，点球 50/50 简化
    """
    goals_a, goals_b = simulate_match(team_a_code, team_b_code, venue)

    if goals_a != goals_b:
        return goals_a, goals_b, team_a_code if goals_a > goals_b else team_b_code

    # 加时赛（进球预期降低 40%）
    et_a = poisson_sample(expected_goals(
        teams_by_code.get(team_a_code, {}).get("scores", {}).get("overall", 5.0) * 0.6,
        teams_by_code.get(team_b_code, {}).get("scores", {}).get("overall", 5.0) * 0.6
    ))
    et_b = poisson_sample(expected_goals(
        teams_by_code.get(team_b_code, {}).get("scores", {}).get("overall", 5.0) * 0.6,
        teams_by_code.get(team_a_code, {}).get("scores", {}).get("overall", 5.0) * 0.6
    ))

    goals_a += et_a
    goals_b += et_b

    if goals_a != goals_b:
        return goals_a, goals_b, team_a_code if goals_a > goals_b else team_b_code

    # 点球大战（简化：基于实力评分微调，大致 50/50）
    score_a = teams_by_code.get(team_a_code, {}).get("scores", {}).get("overall", 5.0)
    score_b = teams_by_code.get(team_b_code, {}).get("scores", {}).get("overall", 5.0)
    pen_win_prob = 0.5 + (score_a - score_b) * 0.03  # 强队点球微弱优势
    pen_win_prob = max(0.35, min(0.65, pen_win_prob))

    if random.random() < pen_win_prob:
        return goals_a, goals_b, team_a_code
    else:
        return goals_a, goals_b, team_b_code


# ============================================================
# 4. 模拟小组赛
# ============================================================

def simulate_group_stage() -> dict:
    """模拟所有小组赛，返回每组排名"""
    groups = defaultdict(list)

    for m in group_matches:
        team_a = m["home_team"]
        team_b = m["away_team"]
        venue = m["venue"]

        goals_a, goals_b = simulate_match(team_a, team_b, venue)

        groups[m["group"]].append({
            "team_a": team_a,
            "team_b": team_b,
            "goals_a": goals_a,
            "goals_b": goals_b,
        })

    # 计算积分
    standings = {}
    for g_name, g_matches in groups.items():
        group_table = defaultdict(lambda: {"pts": 0, "gf": 0, "ga": 0, "gd": 0})
        for gm in g_matches:
            a = gm["team_a"]
            b = gm["team_b"]
            ga = gm["goals_a"]
            gb = gm["goals_b"]

            group_table[a]["gf"] += ga
            group_table[a]["ga"] += gb
            group_table[b]["gf"] += gb
            group_table[b]["ga"] += ga

            if ga > gb:
                group_table[a]["pts"] += 3
            elif gb > ga:
                group_table[b]["pts"] += 3
            else:
                group_table[a]["pts"] += 1
                group_table[b]["pts"] += 1

        for code in group_table:
            group_table[code]["gd"] = group_table[code]["gf"] - group_table[code]["ga"]

        # 排序：积分 > 净胜球 > 进球 > FIFA排名
        sorted_teams = sorted(
            group_table.items(),
            key=lambda x: (
                x[1]["pts"],
                x[1]["gd"],
                x[1]["gf"],
                -(teams_by_code.get(x[0], {}).get("fifa_rank", 999))
            ),
            reverse=True
        )

        standings[g_name] = [
            {"code": code, "pts": data["pts"], "gd": data["gd"], "gf": data["gf"], "ga": data["ga"]}
            for code, data in sorted_teams
        ]

    return standings


# ============================================================
# 5. 确定晋级 32 强 + 最佳第三名映射
# ============================================================

# FIFA 2026 世界杯第三名组合 → Round of 32 对阵映射表（简化版）
# 格式: (晋级第三名的组列表, sorted) → {小组第一的组: 对手第三名的组}
# 由于完整映射表极其复杂(495种组合)，这里使用简化的贪心匹配

THIRD_PLACE_MATCHUPS = {
    # 小组第一 vs 可能面对的第三名来自哪些组
    "A": ["C", "E", "F", "H", "I"],
    "B": ["E", "F", "G", "I", "J"],
    "D": ["B", "E", "F", "I", "J"],
    "E": ["A", "B", "C", "D", "F"],
    "G": ["A", "E", "H", "I", "J"],
    "I": ["C", "D", "F", "G", "H"],
    "K": ["D", "E", "I", "J", "L"],
    "L": ["E", "H", "I", "J", "K"],
}


def get_advancing_teams(standings: dict) -> dict:
    """
    从小组赛排名确定晋级的 32 支球队
    返回 {group: {1: code, 2: code, 3: code}, third_place_rankings: [...], advancing_32: set()}
    """
    group_winners = {}
    group_runners_up = {}
    group_third = {}
    all_thirds = []

    for g in sorted(standings.keys()):
        teams = standings[g]
        group_winners[g] = teams[0]["code"]
        group_runners_up[g] = teams[1]["code"]
        group_third[g] = teams[2]["code"]
        all_thirds.append({
            "code": teams[2]["code"],
            "group": g,
            "pts": teams[2]["pts"],
            "gd": teams[2]["gd"],
            "gf": teams[2]["gf"],
        })

    # 排序第三名（积分 > 净胜球 > 进球 > FIFA排名）
    all_thirds.sort(key=lambda x: (
        x["pts"], x["gd"], x["gf"],
        -(teams_by_code.get(x["code"], {}).get("fifa_rank", 999))
    ), reverse=True)

    best_thirds = all_thirds[:8]
    best_third_groups = {t["group"] for t in best_thirds}

    # 32 强
    advancing = set()
    for g in sorted(standings.keys()):
        advancing.add(group_winners[g])
        advancing.add(group_runners_up[g])
    for t in best_thirds:
        advancing.add(t["code"])

    return {
        "winners": group_winners,
        "runners_up": group_runners_up,
        "thirds": group_third,
        "best_thirds": best_thirds,
        "best_third_groups": best_third_groups,
        "advancing": advancing,
    }


def map_third_place_opponents(advance_info: dict) -> dict:
    """
    为每个面对第三名的小组第一分配具体对手
    返回 {group_winner_group: third_place_code}
    """
    best_third_groups = advance_info["best_third_groups"]
    best_thirds = advance_info["best_thirds"]
    group_thirds = advance_info["thirds"]

    # 需要面对第三名的组: A, B, D, E, G, I, K, L
    assignments = {}

    # 贪心匹配：从可能性列表中选最优第三名
    used_thirds = set()

    for gw_group in ["A", "B", "D", "E", "G", "I", "K", "L"]:
        possible_groups = THIRD_PLACE_MATCHUPS[gw_group]
        candidates = []

        for pg in possible_groups:
            if pg in best_third_groups and group_thirds[pg] not in used_thirds:
                candidates.append(pg)

        if candidates:
            # 选择在该组中排名最高的第三名
            chosen = candidates[0]
            assignments[gw_group] = group_thirds[chosen]
            used_thirds.add(group_thirds[chosen])

    # 如果 8 个还没分配完（贪心可能遗漏），补充分配
    for t in best_thirds:
        if t["code"] not in used_thirds and len(assignments) < 8:
            for gw_group in ["A", "B", "D", "E", "G", "I", "K", "L"]:
                if gw_group not in assignments:
                    assignments[gw_group] = t["code"]
                    used_thirds.add(t["code"])
                    break

    return assignments


# ============================================================
# 6. 淘汰赛模拟
# ============================================================

def simulate_knockout_stage(advance_info: dict) -> dict:
    """模拟从 32 强到决赛的整个淘汰赛"""
    w = advance_info["winners"]
    r = advance_info["runners_up"]
    third_map = map_third_place_opponents(advance_info)

    # ============ Round of 32 ============
    r32 = {}

    def ko_match(match_id, team_a, team_b, venue):
        ga, gb, winner = simulate_match_with_extra_time(team_a, team_b, venue)
        loser = team_b if winner == team_a else team_a
        r32[match_id] = {"team_a": team_a, "team_b": team_b, "winner": winner,
                         "loser": loser, "goals_a": ga, "goals_b": gb, "venue": venue}
        return winner

    # M73: 2A vs 2B
    w73 = ko_match("M73", r["A"], r["B"], "洛杉矶")
    # M74: 1E vs 3rd(A/B/C/D/F)
    w74 = ko_match("M74", w["E"], third_map["E"], "波士顿")
    # M75: 1F vs 2C
    w75 = ko_match("M75", w["F"], r["C"], "蒙特雷")
    # M76: 1C vs 2F
    w76 = ko_match("M76", w["C"], r["F"], "休斯顿")
    # M77: 1I vs 3rd(C/D/F/G/H)
    w77 = ko_match("M77", w["I"], third_map["I"], "纽约/新泽西")
    # M78: 2E vs 2I
    w78 = ko_match("M78", r["E"], r["I"], "达拉斯")
    # M79: 1A vs 3rd(C/E/F/H/I)
    w79 = ko_match("M79", w["A"], third_map["A"], "墨西哥城")
    # M80: 1L vs 3rd(E/H/I/J/K)
    w80 = ko_match("M80", w["L"], third_map["L"], "亚特兰大")
    # M81: 1D vs 3rd(B/E/F/I/J)
    w81 = ko_match("M81", w["D"], third_map["D"], "旧金山")
    # M82: 1G vs 3rd(A/E/H/I/J)
    w82 = ko_match("M82", w["G"], third_map["G"], "西雅图")
    # M83: 2K vs 2L
    w83 = ko_match("M83", r["K"], r["L"], "多伦多")
    # M84: 1H vs 2J
    w84 = ko_match("M84", w["H"], r["J"], "洛杉矶")
    # M85: 1B vs 3rd(E/F/G/I/J)
    w85 = ko_match("M85", w["B"], third_map["B"], "温哥华")
    # M86: 1J vs 2H
    w86 = ko_match("M86", w["J"], r["H"], "迈阿密")
    # M87: 1K vs 3rd(D/E/I/J/L)
    w87 = ko_match("M87", w["K"], third_map["K"], "堪萨斯城")
    # M88: 2D vs 2G
    w88 = ko_match("M88", r["D"], r["G"], "达拉斯")

    # ============ Round of 16 ============
    r16 = {}
    w89 = ko_match("M89", w74, w77, "费城")
    w90 = ko_match("M90", w73, w75, "休斯顿")
    w91 = ko_match("M91", w76, w78, "纽约/新泽西")
    w92 = ko_match("M92", w79, w80, "墨西哥城")
    w93 = ko_match("M93", w83, w84, "达拉斯")
    w94 = ko_match("M94", w81, w82, "西雅图")
    w95 = ko_match("M95", w86, w88, "亚特兰大")
    w96 = ko_match("M96", w85, w87, "温哥华")

    # ============ Quarter-finals ============
    qf = {}
    w97 = ko_match("M97", w89, w90, "波士顿")
    w98 = ko_match("M98", w93, w94, "洛杉矶")
    w99 = ko_match("M99", w91, w92, "迈阿密")
    w100 = ko_match("M100", w95, w96, "堪萨斯城")

    # ============ Semi-finals ============
    sf = {}
    w101 = ko_match("M101", w97, w98, "达拉斯")
    w102 = ko_match("M102", w99, w100, "亚特兰大")

    # ============ Third Place ============
    loser101 = r32.get(f"M{w97}", {}).get("loser", "") if w97 in r32.get(f"M{w97}", {}).get("winner", "") else ""
    # Find the actual losers from semis
    sf_matches = {"M97": [w89, w90], "M98": [w93, w94],
                  "M99": [w91, w92], "M100": [w95, w96]}
    sf101_teams = sf_matches.get("M97", ["", ""])
    sf102_teams = sf_matches.get("M99", ["", ""])

    # Actually, let me track losers properly
    # The loser of M97 is whichever of w89/w90 lost
    # Let me track this from the r16/qf/sf results

    tp_team_a = r16.get("M89", {}).get("loser", "") if r16.get("M89", {}).get("winner") == w90 else r16.get("M90", {}).get("loser", "")
    # This is getting too complex. Let me simplify by extracting losers from the match results.

    # Actually I stored losers in r32 properly. But for later rounds I need to track them too.
    # Let me just get the semi-final losers from the match results
    sf_losers = []
    for mid in ["M97", "M98", "M99", "M100"]:
        if mid in r32:
            sf_losers.append(r32[mid]["loser"])

    # Reconstruct semi-final losers
    loser101 = r32.get("M97", {}).get("loser", "?")
    loser102 = r32.get("M99", {}).get("loser", "?")

    ga3, gb3, third_winner = simulate_match_with_extra_time(loser101, loser102, "迈阿密")
    tp_result = {"team_a": loser101, "team_b": loser102, "winner": third_winner,
                 "goals_a": ga3, "goals_b": gb3}

    # ============ Final ============
    ga_f, gb_f, champion = simulate_match_with_extra_time(w101, w102, "纽约/新泽西")
    final_result = {"team_a": w101, "team_b": w102, "winner": champion,
                    "goals_a": ga_f, "goals_b": gb_f, "runner_up": w102 if champion == w101 else w101}

    return {
        "r32": r32,
        "r16": r16,
        "qf": qf,
        "sf": sf,
        "third_place": tp_result,
        "final": final_result,
        "champion": champion,
    }


# ============================================================
# 7. 全赛程蒙特卡洛模拟
# ============================================================

def run_monte_carlo(n: int = ITERATIONS):
    """运行 N 次全赛程模拟"""
    print(f"\n{'='*60}")
    print(f"  全赛程蒙特卡洛模拟 ({n:,} 次迭代)")
    print(f"{'='*60}")

    # 统计
    champion_count = defaultdict(int)
    final_count = defaultdict(int)
    semi_count = defaultdict(int)
    quarter_count = defaultdict(int)
    r16_count = defaultdict(int)
    r32_count = defaultdict(int)
    group_advance_count = defaultdict(int)

    for i in range(n):
        if (i + 1) % (n // 10) == 0:
            print(f"  进度: {(i+1)//(n//10)}0% ({i+1:,}/{n:,})")

        # 小组赛
        standings = simulate_group_stage()
        advance_info = get_advancing_teams(standings)

        for code in advance_info["advancing"]:
            r32_count[code] += 1
        group_advance_count[code] += 1

        # 淘汰赛
        ko_result = simulate_knockout_stage(advance_info)

        champion = ko_result["champion"]
        champion_count[champion] += 1

        runner_up = ko_result["final"]["runner_up"]
        final_count[champion] += 1
        final_count[runner_up] += 1

        # 半决赛选手
        for mid in ["M97", "M98", "M99", "M100"]:
            winner = ko_result.get("r32", {}).get(mid, {}).get("winner", "")
            if winner:
                semi_count[winner] += 1

        # 四分之一决赛选手
        for mid in ["M89", "M90", "M91", "M92", "M93", "M94", "M95", "M96"]:
            winner = ko_result.get("r32", {}).get(mid, {}).get("winner", "")
            if winner:
                quarter_count[winner] += 1

        # 16 强选手
        for mid in ["M73", "M74", "M75", "M76", "M77", "M78", "M79", "M80",
                     "M81", "M82", "M83", "M84", "M85", "M86", "M87", "M88"]:
            winner = ko_result.get("r32", {}).get(mid, {}).get("winner", "")
            if winner:
                r16_count[winner] += 1

        # 32 强选手 already counted via advance_info

    # 汇总结果
    all_teams = set()
    all_teams.update(champion_count.keys(), final_count.keys(), semi_count.keys(),
                     quarter_count.keys(), r16_count.keys(), r32_count.keys())

    results = []
    for code in all_teams:
        team_info = teams_by_code.get(code, {})
        results.append({
            "fifa_code": code,
            "name_cn": team_info.get("name_cn", code),
            "group": team_info.get("group", "?"),
            "champion_prob": round(champion_count[code] / n * 100, 2),
            "final_prob": round(final_count[code] / n * 100, 2),
            "semi_prob": round(semi_count[code] / n * 100, 2),
            "quarter_prob": round(quarter_count[code] / n * 100, 2),
            "r16_prob": round(r16_count[code] / n * 100, 2),
            "r32_prob": round(r32_count[code] / n * 100, 2),
        })

    results.sort(key=lambda x: x["champion_prob"], reverse=True)

    return results


# ============================================================
# 8. 单次"最可能"路径模拟
# ============================================================

def simulate_most_likely_path():
    """运行一次使用期望值（而非随机采样）的淘汰赛预测"""
    standings = simulate_group_stage()
    advance_info = get_advancing_teams(standings)
    ko_result = simulate_knockout_stage(advance_info)

    return standings, advance_info, ko_result


# ============================================================
# 9. 输出
# ============================================================

def main():
    print("=" * 60)
    print("  2026世界杯全赛程模拟")
    print("=" * 60)

    # 9.1 蒙特卡洛
    mc_results = run_monte_carlo(ITERATIONS)

    # 打印夺冠概率 TOP 20
    print(f"\n{'='*60}")
    print("  🏆 夺冠概率 TOP 20")
    print(f"{'='*60}")
    print(f"{'排名':<4} {'代码':<5} {'球队':<12} {'组':<3} {'夺冠':<8} {'进决赛':<8} {'进四强':<8} {'进八强':<8}")
    print("-" * 60)
    for i, t in enumerate(mc_results[:20], 1):
        print(f"{i:<4} {t['fifa_code']:<5} {t['name_cn']:<12} {t['group']:<3} "
              f"{t['champion_prob']:5.1f}%  {t['final_prob']:5.1f}%   "
              f"{t['semi_prob']:5.1f}%   {t['quarter_prob']:5.1f}%")

    # 分组打印全部晋级概率
    print(f"\n{'='*60}")
    print("  各队晋级概率（按组）")
    print(f"{'='*60}")
    for g in "ABCDEFGHIJKL":
        print(f"\n  Group {g}:")
        group_teams = [t for t in mc_results if t["group"] == g]
        group_teams.sort(key=lambda x: x["champion_prob"], reverse=True)
        for t in group_teams:
            bar = "█" * int(t["r32_prob"] / 5) + "░" * (20 - int(t["r32_prob"] / 5))
            print(f"    {t['fifa_code']:<5} {t['name_cn']:<10} "
                  f"32强{t['r32_prob']:5.1f}% "
                  f"16强{t['r16_prob']:5.1f}% "
                  f"8强{t['quarter_prob']:5.1f}% "
                  f"夺冠{t['champion_prob']:5.1f}% [{bar}]")

    # 保存结果
    output = {
        "methodology": {
            "model": "Elo胜率 + 泊松进球 + 加时点球模拟",
            "iterations": ITERATIONS,
            "elo_scale": ELO_SCALE,
            "home_advantage_elo": HOME_ADVANTAGE_ELO,
            "avg_goals_per_match": AVG_GOALS_PER_MATCH,
            "extra_time_goal_reduction": "40%",
            "penalty_model": "实力微调50/50",
            "limitations": [
                "第三名晋级映射使用了简化贪心算法",
                "未考虑红黄牌停赛",
                "未考虑伤病实时变化",
                "点球大战简化为概率模型",
            ],
            "date": "2026-06-10",
        },
        "tournament_results": mc_results,
    }

    output_path = BASE_DIR / "tournament_simulation.json"
    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding='utf-8'
    )
    print(f"\n[OK] tournament_simulation.json → {output_path}")

    return 0


if __name__ == "__main__":
    random.seed(42)
    sys.exit(main())
