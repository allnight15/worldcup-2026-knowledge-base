"""
predict_matches.py — 2026世界杯比赛预测引擎
基于球队实力评分的 Elo 风格胜率计算 + 泊松分布蒙特卡洛模拟

方法来源:
- Elo 胜率公式: 国际象棋/足球评级标准方法
- 平局模型: 基于 historical football data (足球比赛 ~27% 平局率)
- 泊松进球模拟: Dixon-Coles 家族模型简化版
"""
import json
import math
import random
import sys
import io
from pathlib import Path
from collections import defaultdict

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
matches = matches_data["matches"]

# ============================================================
# 2. 预测参数（可调）
# ============================================================

# 将 1-10 评分映射到 Elo 尺度
ELO_BASE = 1000
ELO_SCALE = 100  # 每 1 分 = 100 Elo 点

# 主场优势（中立场地比赛通常为 0，但主办国有微弱优势）
HOME_ADVANTAGE_ELO = 30  # Elo 点

# 进球率参数
AVG_GOALS_PER_MATCH = 2.65  # 世界杯历史场均进球
GOAL_RATE_MULTIPLIER = 1.0  # 调整因子

# 蒙特卡洛参数
MONTE_CARLO_ITERATIONS = 10000

# ============================================================
# 3. 核心预测函数
# ============================================================

def score_to_elo(score: float) -> float:
    """将 1-10 综合评分映射到 Elo 尺度 (1000-2000)"""
    return ELO_BASE + score * ELO_SCALE


def compute_match_probs(team_a_score: float, team_b_score: float,
                        is_host_a: bool = False, is_host_b: bool = False) -> dict:
    """
    计算单场比赛的胜平负概率

    使用 Elo 公式 + 平局模型:
    1. Elo 胜率 = 1 / (1 + 10^((elo_b - elo_a) / 400))
    2. 平局概率随实力差距指数衰减
    3. 调整后胜率 = Elo胜率 × (1 - 平局概率)
    """
    elo_a = score_to_elo(team_a_score)
    elo_b = score_to_elo(team_b_score)

    # 主场优势
    if is_host_a:
        elo_a += HOME_ADVANTAGE_ELO
    if is_host_b:
        elo_b += HOME_ADVANTAGE_ELO

    diff = elo_a - elo_b

    # Elo 胜率
    win_expectancy_a = 1.0 / (1.0 + math.pow(10, -diff / 400.0))

    # 平局模型: 实力接近时平局率最高 (~28%)，差距增大时指数衰减
    abs_diff_norm = abs(diff) / 100.0
    draw_rate = 0.28 * math.exp(-abs_diff_norm**2 / 8.0)
    draw_rate = max(0.04, min(0.30, draw_rate))  # 限制在 4%-30%

    # 调整后的胜平负概率
    prob_a_win = win_expectancy_a * (1.0 - draw_rate)
    prob_b_win = (1.0 - win_expectancy_a) * (1.0 - draw_rate)
    prob_draw = draw_rate

    return {
        "win": round(prob_a_win, 4),
        "draw": round(prob_draw, 4),
        "lose": round(prob_b_win, 4),
        "elo_diff": round(diff, 1),
        "favorite": "A" if prob_a_win > prob_b_win else "B" if prob_b_win > prob_a_win else "draw",
    }


def expected_goals(team_score: float, opponent_score: float, is_host: bool = False) -> float:
    """
    估算一支球队的预期进球数

    基于球队实力 + 对手实力 + 主场因素
    """
    # 基础进球率
    strength_ratio = team_score / max(0.1, opponent_score)
    base_lambda = AVG_GOALS_PER_MATCH / 2.0  # 每队基础预期进球

    # 调整
    lam = base_lambda * strength_ratio * GOAL_RATE_MULTIPLIER

    # 主场加成
    if is_host:
        lam *= 1.15

    return lam


def simulate_match_poisson(team_a_score: float, team_b_score: float,
                           is_host_a: bool = False, is_host_b: bool = False) -> tuple:
    """
    使用泊松分布模拟一场比赛的具体比分
    返回 (goals_a, goals_b)
    """
    lam_a = expected_goals(team_a_score, team_b_score, is_host_a)
    lam_b = expected_goals(team_b_score, team_a_score, is_host_b)

    # 泊松采样
    goals_a = _poisson_sample(lam_a)
    goals_b = _poisson_sample(lam_b)

    return goals_a, goals_b


def _poisson_sample(lam: float) -> int:
    """泊松分布采样（Knuth 算法）"""
    if lam <= 0:
        return 0
    if lam > 30:
        # 大 lambda 用正态近似
        return max(0, round(random.gauss(lam, math.sqrt(lam))))

    L = math.exp(-lam)
    k = 0
    p = 1.0
    while p > L:
        k += 1
        p *= random.random()
    return k - 1


# ============================================================
# 4. 主办国检测
# ============================================================

HOST_NATIONS = {"USA", "CAN", "MEX"}

# 主办国主场城市映射
HOST_VENUES = {
    "USA": ["洛杉矶", "西雅图", "旧金山", "达拉斯", "休斯顿",
            "亚特兰大", "迈阿密", "波士顿", "费城", "纽约/新泽西", "堪萨斯城"],
    "CAN": ["多伦多", "温哥华"],
    "MEX": ["墨西哥城", "瓜达拉哈拉", "蒙特雷"],
}


def is_host_at_home(team_code: str, venue: str) -> bool:
    """检查主办国是否在主场城市比赛"""
    if team_code not in HOST_NATIONS:
        return False
    return venue in HOST_VENUES.get(team_code, [])


# ============================================================
# 5. 批量预测
# ============================================================

def predict_all_matches() -> list[dict]:
    """预测所有小组赛"""
    results = []

    for m in matches:
        team_a = m["home_team"]
        team_b = m["away_team"]

        score_a = teams_by_code.get(team_a, {}).get("scores", {}).get("overall", 5.0)
        score_b = teams_by_code.get(team_b, {}).get("scores", {}).get("overall", 5.0)

        host_a = is_host_at_home(team_a, m["venue"])
        host_b = is_host_at_home(team_b, m["venue"])

        probs = compute_match_probs(score_a, score_b, host_a, host_b)

        name_a = teams_by_code.get(team_a, {}).get("name_cn", team_a)
        name_b = teams_by_code.get(team_b, {}).get("name_cn", team_b)

        results.append({
            "match_id": f"{m['group']}_{team_a}_{team_b}",
            "group": m["group"],
            "date": m["date"],
            "home_team": team_a,
            "home_name": name_a,
            "home_score": score_a,
            "away_team": team_b,
            "away_name": name_b,
            "away_score": score_b,
            "venue": m["venue"],
            "host_advantage": "A" if host_a else "B" if host_b else None,
            "prediction": {
                "home_win": probs["win"],
                "draw": probs["draw"],
                "away_win": probs["lose"],
                "favorite": probs["favorite"],
                "elo_diff": probs["elo_diff"],
            },
        })

    return results


# ============================================================
# 6. 蒙特卡洛模拟（小组赛积分）
# ============================================================

def monte_carlo_group_stage(predictions: list[dict], n_iterations: int = MONTE_CARLO_ITERATIONS) -> dict:
    """
    蒙特卡洛模拟小组赛
    基于预期进球泊松模拟每场比赛比分，计算积分和出线概率
    """
    # 初始化积分追踪
    team_points = defaultdict(lambda: defaultdict(int))  # team_code -> {points_sum, ...}
    team_advance = defaultdict(int)  # team_code -> 晋级次数
    team_win_group = defaultdict(int)  # team_code -> 小组第一次数

    # 分组
    groups = defaultdict(list)
    for p in predictions:
        if p["group"] not in groups:
            groups[p["group"]] = []
        groups[p["group"]].append(p)

    for iteration in range(n_iterations):
        group_standings = defaultdict(lambda: {"pts": 0, "gf": 0, "ga": 0, "gd": 0})

        for group_name, group_matches in groups.items():
            for m in group_matches:
                team_a = m["home_team"]
                team_b = m["away_team"]
                score_a = m["home_score"]
                score_b = m["away_score"]

                host_a = is_host_at_home(team_a, m["venue"])
                host_b = is_host_at_home(team_b, m["venue"])

                goals_a, goals_b = simulate_match_poisson(score_a, score_b, host_a, host_b)

                # 更新积分
                ga = group_standings[team_a]
                gb = group_standings[team_b]

                ga["gf"] += goals_a
                ga["ga"] += goals_b
                ga["gd"] = ga["gf"] - ga["ga"]
                gb["gf"] += goals_b
                gb["ga"] += goals_a
                gb["gd"] = gb["gf"] - gb["ga"]

                if goals_a > goals_b:
                    ga["pts"] += 3
                elif goals_b > goals_a:
                    gb["pts"] += 3
                else:
                    ga["pts"] += 1
                    gb["pts"] += 1

        # 按积分 → 净胜球 → 进球排序
        for group_name, group_matches in groups.items():
            group_teams = set()
            for m in group_matches:
                group_teams.add(m["home_team"])
                group_teams.add(m["away_team"])

            standings = [(code, group_standings[code]) for code in group_teams]
            standings.sort(key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"]), reverse=True)

            for i, (code, _) in enumerate(standings):
                team_points[code]["total_pts"] += standings[i][1]["pts"]
                team_points[code]["total_gf"] += standings[i][1]["gf"]
                team_points[code]["total_ga"] += standings[i][1]["ga"]
                team_points[code]["simulations"] += 1

                if i < 2:
                    team_advance[code] += 1
                if i == 0:
                    team_win_group[code] += 1

    # 计算概率
    results = {}
    for code in team_points:
        sims = team_points[code]["simulations"]
        results[code] = {
            "fifa_code": code,
            "name_cn": teams_by_code.get(code, {}).get("name_cn", code),
            "group": teams_by_code.get(code, {}).get("group", "?"),
            "avg_points": round(team_points[code]["total_pts"] / sims, 2) if sims else 0,
            "avg_gf": round(team_points[code]["total_gf"] / sims, 2) if sims else 0,
            "avg_ga": round(team_points[code]["total_ga"] / sims, 2) if sims else 0,
            "advance_prob": round(team_advance[code] / sims * 100, 1) if sims else 0,
            "win_group_prob": round(team_win_group[code] / sims * 100, 1) if sims else 0,
        }

    return results


# ============================================================
# 7. 输出
# ============================================================

def main():
    print("=" * 60)
    print("  2026世界杯小组赛预测引擎")
    print("=" * 60)

    # 加载数据
    print(f"\n[数据] 加载 {len(matches)} 场小组赛, {len(teams_by_code)} 支球队")

    # 预测所有比赛
    print("[预测] 计算胜平负概率...")
    predictions = predict_all_matches()

    # 打印摘要
    print(f"\n{'='*60}")
    print("  关键比赛预览")
    print(f"{'='*60}")
    key_matches = []
    for p in predictions:
        # 标记高分对决（双方评分 >= 7.0）
        if p["home_score"] >= 7.0 and p["away_score"] >= 7.0:
            key_matches.append(p)

    key_matches.sort(key=lambda x: x["date"])
    for m in key_matches:
        fav = "主队" if m["prediction"]["favorite"] == "A" else "客队" if m["prediction"]["favorite"] == "B" else "平局"
        print(f"\n  {m['date']} | Group {m['group']}")
        print(f"  {m['home_name']}({m['home_score']:.1f}) vs {m['away_name']}({m['away_score']:.1f})")
        print(f"  胜 {m['prediction']['home_win']:.0%} / 平 {m['prediction']['draw']:.0%} / 负 {m['prediction']['away_win']:.0%}")
        print(f"  倾向: {fav} | Elo差: {m['prediction']['elo_diff']:+.0f}")

    # 蒙特卡洛模拟
    print(f"\n{'='*60}")
    print(f"  蒙特卡洛模拟 ({MONTE_CARLO_ITERATIONS} 次迭代)")
    print(f"{'='*60}")
    mc_results = monte_carlo_group_stage(predictions, MONTE_CARLO_ITERATIONS)

    # 按组打印
    for g in "ABCDEFGHIJKL":
        print(f"\n  Group {g}:")
        group_teams = [t for t in mc_results.values() if t["group"] == g]
        group_teams.sort(key=lambda x: x["advance_prob"], reverse=True)
        for t in group_teams:
            bar = "█" * int(t["advance_prob"] / 5) + "░" * (20 - int(t["advance_prob"] / 5))
            print(f"    {t['fifa_code']:<5} {t['name_cn']:<10} "
                  f"积分{t['avg_points']:.1f} "
                  f"晋级{t['advance_prob']:5.1f}% [{bar}]")

    # 保存完整预测结果
    output = {
        "methodology": {
            "prediction_model": "Elo胜率公式 + 平局模型 + 泊松进球模拟",
            "elo_base": ELO_BASE,
            "elo_scale_per_score_point": ELO_SCALE,
            "home_advantage_elo": HOME_ADVANTAGE_ELO,
            "avg_goals_per_match": AVG_GOALS_PER_MATCH,
            "monte_carlo_iterations": MONTE_CARLO_ITERATIONS,
            "draw_model": "P(draw) = 0.28 * exp(-|diff|²/800), 范围 [4%, 30%]",
            "limitations": [
                "未考虑球队近期状态波动",
                "未考虑伤病实时更新",
                "未考虑红黄牌/停赛",
                "天气/场地因素未纳入",
                "泊松模型假设进球独立（忽略比赛态势）",
            ],
            "date": "2026-06-10",
        },
        "match_predictions": predictions,
        "monte_carlo": {code: t for code, t in mc_results.items()},
    }

    output_path = BASE_DIR / "group_stage_predictions.json"
    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding='utf-8'
    )
    print(f"\n[OK] group_stage_predictions.json → {output_path}")

    return 0


if __name__ == "__main__":
    random.seed(42)  # 固定随机种子保证可复现
    sys.exit(main())
