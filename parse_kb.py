"""
parse_kb.py — 解析 2026世界杯知识库.md 生成结构化 JSON
输出: teams.json, matches.json, strength_ratings.json
"""
import json
import re
import sys
import io
from pathlib import Path

# Windows 终端 UTF-8 修复
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

BASE_DIR = Path(__file__).parent
KB_FILE = BASE_DIR / "2026世界杯知识库.md"

# ============================================================
# 1. 中文队名 → FIFA 三字码映射
# ============================================================
CN_TO_FIFA = {
    "墨西哥": "MEX",
    "南非": "RSA",
    "韩国": "KOR",
    "捷克": "CZE",
    "加拿大": "CAN",
    "波黑": "BIH",
    "卡塔尔": "QAT",
    "瑞士": "SUI",
    "巴西": "BRA",
    "摩洛哥": "MAR",
    "海地": "HAI",
    "苏格兰": "SCO",
    "美国": "USA",
    "巴拉圭": "PAR",
    "澳大利亚": "AUS",
    "土耳其": "TUR",
    "德国": "GER",
    "库拉索": "CUW",
    "科特迪瓦": "CIV",
    "厄瓜多尔": "ECU",
    "荷兰": "NED",
    "日本": "JPN",
    "瑞典": "SWE",
    "突尼斯": "TUN",
    "比利时": "BEL",
    "埃及": "EGY",
    "伊朗": "IRN",
    "新西兰": "NZL",
    "西班牙": "ESP",
    "佛得角": "CPV",
    "沙特阿拉伯": "KSA",
    "沙特": "KSA",  # 赛程中的简称
    "乌拉圭": "URU",
    "法国": "FRA",
    "塞内加尔": "SEN",
    "伊拉克": "IRQ",
    "挪威": "NOR",
    "阿根廷": "ARG",
    "阿尔及利亚": "ALG",
    "奥地利": "AUT",
    "约旦": "JOR",
    "葡萄牙": "POR",
    "刚果民主共和国": "COD",
    "乌兹别克斯坦": "UZB",
    "哥伦比亚": "COL",
    "英格兰": "ENG",
    "克罗地亚": "CRO",
    "加纳": "GHA",
    "巴拿马": "PAN",
}

# ============================================================
# 2. 解析函数
# ============================================================

def strip_flag(text: str) -> str:
    """去除 emoji 国旗和变体选择器，返回纯文本队名"""
    # 去除 emoji 国旗（\U0001F1E6-\U0001F1FF）和变体选择器
    cleaned = re.sub(r'[\U0001F1E6-\U0001F1FF\U000E0000-\U000E007F\U0001F3F4‍️]', '', text)
    # 去除 🏴 旗帜前缀（苏格兰、英格兰、威尔士等）
    cleaned = cleaned.replace('🏴', '')
    return cleaned.strip()


def parse_value(value_str: str) -> float:
    """解析身价字符串 '~€1.68亿' → 168000000 (欧元)"""
    m = re.search(r'(\d+\.?\d*)\s*亿', value_str)
    if m:
        yi = float(m.group(1))
        return round(yi * 100_000_000)
    m = re.search(r'(\d+\.?\d*)\s*万', value_str)
    if m:
        wan = float(m.group(1))
        return round(wan * 10_000)
    return 0


def parse_rank(rank_str: str) -> int:
    """解析排名字符串 '14' 或 '70+' → int"""
    m = re.search(r'(\d+)', rank_str)
    return int(m.group(1)) if m else 999


def parse_date_cn(date_str: str, year: int = 2026) -> str:
    """解析中文日期 '6月11日（四）' → '2026-06-11'"""
    m = re.match(r'(\d+)月(\d+)日', date_str)
    if m:
        month = int(m.group(1))
        day = int(m.group(2))
        return f"{year}-{month:02d}-{day:02d}"
    return date_str


def clean_venue(venue_str: str) -> str:
    """清洗场地字符串 '墨西哥城（揭幕战）' → '墨西哥城'"""
    return re.sub(r'（[^）]*）', '', venue_str).strip()


# ============================================================
# 3. 解析团队表格
# ============================================================

def parse_teams(content: str) -> list[dict]:
    """解析 '## 二、12个小组完整名单' 中的球队信息"""
    teams = []
    # 找到小组名单章节
    section_match = re.search(r'## 二、12个小组完整名单\n(.*?)(?=\n---\n)', content, re.DOTALL)
    if not section_match:
        print("[WARN] 未找到小组名单章节")
        return teams

    section = section_match.group(1)
    # 按 ### 分割各组
    group_blocks = re.split(r'\n### ', section)

    for block in group_blocks:
        if not block.strip():
            continue
        # 提取组名
        group_match = re.match(r'([A-L])组', block)
        if not group_match:
            continue
        group_name = group_match.group(1)

        # 提取表格行（跳过表头和分隔行）
        lines = block.split('\n')
        in_table = False
        for line in lines:
            line = line.strip()
            if not line.startswith('|'):
                continue
            # 跳过表头和分隔行
            if '---' in line or '队伍' in line:
                in_table = True
                continue
            if not in_table:
                continue

            # 解析表格列: | 队伍(含旗) | FIFA排名 | 身价估值 | 所属洲联 |
            cells = [c.strip() for c in line.split('|')]
            cells = [c for c in cells if c]  # 去除首尾空元素
            if len(cells) < 4:
                continue

            team_name_full = cells[0]
            team_name = strip_flag(team_name_full)
            rank = parse_rank(cells[1])
            value_eur = parse_value(cells[2])
            confederation = cells[3].strip()

            fifa_code = CN_TO_FIFA.get(team_name)
            if not fifa_code:
                print(f"[WARN] 未找到 FIFA 代码: '{team_name}' (原始: '{team_name_full}')")
                fifa_code = team_name  # fallback

            teams.append({
                "fifa_code": fifa_code,
                "name_cn": team_name,
                "group": group_name,
                "fifa_rank": rank,
                "market_value_eur": value_eur,
                "confederation": confederation,
            })

    return teams


# ============================================================
# 4. 解析赛程表格
# ============================================================

def parse_matches(content: str) -> list[dict]:
    """解析 '## 五、各小组完整赛程' 中的比赛信息"""
    matches = []
    section_match = re.search(r'## 五、各小组完整赛程\n(.*?)(?=\n---\n)', content, re.DOTALL)
    if not section_match:
        print("[WARN] 未找到赛程章节")
        return matches

    section = section_match.group(1)
    group_blocks = re.split(r'\n### ', section)

    for block in group_blocks:
        if not block.strip():
            continue
        group_match = re.match(r'([A-L])组', block)
        if not group_match:
            continue
        group_name = group_match.group(1)

        lines = block.split('\n')
        in_table = False
        for line in lines:
            line = line.strip()
            if not line.startswith('|'):
                continue
            if '---' in line or '日期' in line:
                in_table = True
                continue
            if not in_table:
                continue

            # 解析表格列: | 日期 | 对阵 | 场地 |
            cells = [c.strip() for c in line.split('|')]
            cells = [c for c in cells if c]
            if len(cells) < 3:
                continue

            date_str = parse_date_cn(cells[0])
            matchup_str = cells[1]
            venue_str = clean_venue(cells[2])

            # 解析 "🇲🇽 墨西哥 vs 🇿🇦 南非"
            vs_parts = matchup_str.split(' vs ')
            if len(vs_parts) != 2:
                print(f"[WARN] 无法解析对阵: '{matchup_str}'")
                continue

            home_name = strip_flag(vs_parts[0])
            away_name = strip_flag(vs_parts[1])

            home_code = CN_TO_FIFA.get(home_name)
            away_code = CN_TO_FIFA.get(away_name)

            if not home_code:
                print(f"[WARN] 未找到主队 FIFA 代码: '{home_name}'")
                home_code = home_name
            if not away_code:
                print(f"[WARN] 未找到客队 FIFA 代码: '{away_name}'")
                away_code = away_name

            matches.append({
                "group": group_name,
                "date": date_str,
                "home_team": home_code,
                "away_team": away_code,
                "venue": venue_str,
                "stage": "group",
            })

    return matches


# ============================================================
# 5. 解析综合实力评估
# ============================================================

def parse_strength_ratings(content: str) -> list[dict]:
    """解析 '## 九、综合实力评估' 中的评分"""
    ratings = []
    section_match = re.search(
        r'## 九、综合实力评估.*?\n(.*?)(?=\n## 十、|\n---\n\n## 十、)',
        content, re.DOTALL
    )
    if not section_match:
        print("[WARN] 未找到实力评估章节")
        return ratings

    section = section_match.group(1)

    # 解析所有表格中的队伍评分
    # 格式: | 🇫🇷 法国 | 9.5/10 | 身价最高、姆巴佩、阵容深度 | 内部气氛历史问题 |
    rating_pattern = re.compile(
        r'\|\s*(?:[^\|]*?)\s*([\w一-鿿]+)\s*\|\s*([\d.]+)/10\s*\|',
        re.MULTILINE
    )

    for match in rating_pattern.finditer(section):
        name_cn = match.group(1).strip()
        score = float(match.group(2))
        fifa_code = CN_TO_FIFA.get(name_cn)
        if fifa_code:
            ratings.append({
                "fifa_code": fifa_code,
                "name_cn": name_cn,
                "ai_score": score,
            })

    return ratings


# ============================================================
# 6. 主入口
# ============================================================

def main():
    if not KB_FILE.exists():
        print(f"[ERR] 知识库文件不存在: {KB_FILE}")
        return 1

    content = KB_FILE.read_text(encoding='utf-8')

    print("=" * 50)
    print("  解析 2026世界杯知识库")
    print("=" * 50)

    # 解析球队
    print("\n[1/3] 解析球队信息...")
    teams = parse_teams(content)
    print(f"  → 提取 {len(teams)} 支球队")
    if len(teams) != 48:
        print(f"  [WARN] 预期 48 支球队，实际 {len(teams)} 支")

    # 解析赛程
    print("[2/3] 解析赛程信息...")
    matches = parse_matches(content)
    print(f"  → 提取 {len(matches)} 场小组赛")
    if len(matches) != 72:
        print(f"  [WARN] 预期 72 场小组赛，实际 {len(matches)} 场")

    # 解析实力评估
    print("[3/3] 解析实力评估...")
    ratings = parse_strength_ratings(content)
    print(f"  → 提取 {len(ratings)} 条评分")

    # 输出 JSON
    teams_path = BASE_DIR / "teams.json"
    matches_path = BASE_DIR / "matches.json"
    ratings_path = BASE_DIR / "strength_ratings.json"

    teams_path.write_text(
        json.dumps({"teams": teams}, ensure_ascii=False, indent=2),
        encoding='utf-8'
    )
    print(f"\n[OK] teams.json → {teams_path}")

    matches_path.write_text(
        json.dumps({"matches": matches}, ensure_ascii=False, indent=2),
        encoding='utf-8'
    )
    print(f"[OK] matches.json → {matches_path}")

    if ratings:
        ratings_path.write_text(
            json.dumps({"ratings": ratings}, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        print(f"[OK] strength_ratings.json → {ratings_path}")

    # 汇总
    print("\n" + "=" * 50)
    print(f"  完成! 解析结果:")
    print(f"    球队: {len(teams)}")
    print(f"    赛程: {len(matches)}")
    print(f"    评分: {len(ratings)}")
    print("=" * 50)

    return 0


if __name__ == "__main__":
    sys.exit(main())
