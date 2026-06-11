"""
live_fetcher.py — 多数据源实时比分获取
  数据源优先级: api-football > 手动输入
  世界杯期间每30分钟自动拉取一次
"""
import json, sys, io, os, time
from pathlib import Path
from datetime import datetime

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE_DIR = Path(__file__).parent

# 比赛日程 (FIFA代码 → 中文名)
TEAM_CN = {}
teams_data = json.loads((BASE_DIR / "teams.json").read_text(encoding='utf-8'))
for t in teams_data["teams"]:
    TEAM_CN[t["fifa_code"]] = t["name_cn"]


def fetch_api_football(date_str=None):
    """
    从 api-football.com 获取比赛数据
    免费: 100请求/天 | 注册: https://www.api-football.com/
    环境变量: API_FOOTBALL_KEY
    """
    api_key = os.environ.get("API_FOOTBALL_KEY")
    if not api_key:
        return None, "未设置 API_FOOTBALL_KEY 环境变量"

    import urllib.request, urllib.error

    date = date_str or datetime.now().strftime("%Y-%m-%d")
    url = f"https://v3.football.api-sports.io/fixtures?date={date}&league=1&season=2026"

    try:
        req = urllib.request.Request(url, headers={"x-apisports-key": api_key})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())

        if data.get("errors"):
            return None, f"API错误: {data['errors']}"

        fixtures = data.get("response", [])
        if not fixtures:
            return [], "今日无数据"

        results = []
        for f in fixtures:
            goals = f.get("goals", {})
            teams = f.get("teams", {})
            status = f.get("fixture", {}).get("status", {}).get("short", "NS")

            results.append({
                "home_name": teams.get("home", {}).get("name", "?"),
                "away_name": teams.get("away", {}).get("name", "?"),
                "score_home": goals.get("home"),
                "score_away": goals.get("away"),
                "status": status,  # NS=未开始, 1H=上半场, HT=中场, 2H=下半场, FT=完赛
                "elapsed": f.get("fixture", {}).get("status", {}).get("elapsed", 0),
            })
        return results, f"API获取: {len(results)} 场"
    except urllib.error.HTTPError as e:
        return None, f"HTTP {e.code}: {e.read().decode()[:200]}"
    except Exception as e:
        return None, str(e)


def match_api_to_fifa(results):
    """
    将 API 返回的英文队名映射到 FIFA 三字码
    返回: [(home_code, away_code, goals_h, goals_a, status), ...]
    """
    # 英文名 → FIFA代码 映射
    EN_TO_FIFA = {
        "Argentina": "ARG", "Brazil": "BRA", "France": "FRA", "Germany": "GER",
        "Spain": "ESP", "England": "ENG", "Portugal": "POR", "Netherlands": "NED",
        "Belgium": "BEL", "Croatia": "CRO", "Uruguay": "URU", "Colombia": "COL",
        "Morocco": "MAR", "Senegal": "SEN", "Norway": "NOR", "Austria": "AUT",
        "Switzerland": "SUI", "Turkey": "TUR", "Ecuador": "ECU", "Japan": "JPN",
        "United States": "USA", "Mexico": "MEX", "South Korea": "KOR", "Iran": "IRN",
        "Sweden": "SWE", "Czech Republic": "CZE", "Algeria": "ALG", "Australia": "AUS",
        "Canada": "CAN", "Scotland": "SCO", "Egypt": "EGY", "Ghana": "GHA",
        "Ivory Coast": "CIV", "South Africa": "RSA", "Tunisia": "TUN", "Panama": "PAN",
        "Paraguay": "PAR", "Bosnia": "BIH", "Saudi Arabia": "KSA", "Qatar": "QAT",
        "DR Congo": "COD", "Uzbekistan": "UZB", "Haiti": "HAI", "Jordan": "JOR",
        "Iraq": "IRQ", "Cape Verde": "CPV", "Curacao": "CUW", "New Zealand": "NZL",
        "Korea Republic": "KOR", "USA": "USA", "Korea": "KOR",
        "Czechia": "CZE", "Bosnia & Herzegovina": "BIH",
        "Congo DR": "COD", "Côte d'Ivoire": "CIV",
        "Saudi": "KSA", "South Africa": "RSA",
    }

    mapped = []
    for r in results:
        h = EN_TO_FIFA.get(r["home_name"], r["home_name"][:3].upper())
        a = EN_TO_FIFA.get(r["away_name"], r["away_name"][:3].upper())
        mapped.append((h, a, r["score_home"], r["score_away"], r["status"]))
    return mapped


def fetch_all_sources(date_str=None):
    """
    尝试所有数据源，返回匹配的比赛结果
    返回: [(home_code, away_code, goals_h, goals_a, status), ...]
    """
    date = date_str or datetime.now().strftime("%Y-%m-%d")

    print(f"📅 获取 {date} 的比赛数据...")

    # 数据源1: api-football
    results, msg = fetch_api_football(date)
    if results is not None:
        print(f"  [api-football] {msg}")
        if results:
            mapped = match_api_to_fifa(results)
            completed = [(h, a, gh, ga, s) for h, a, gh, ga, s in mapped if s == "FT"]
            live = [(h, a, gh, ga, s) for h, a, gh, ga, s in mapped if s not in ("FT", "NS")]
            print(f"    完赛: {len(completed)}, 进行中: {len(live)}")
            return mapped
        return []
    else:
        print(f"  [api-football] 不可用: {msg}")

    # 数据源2: 手动输入
    print("\n  ⚠️ 自动数据源不可用，请手动输入")
    return None


def get_today_match_schedule():
    """获取今日赛程"""
    today = datetime.now().strftime("%Y-%m-%d")
    matches = json.loads((BASE_DIR / "matches.json").read_text(encoding='utf-8'))
    return [m for m in matches["matches"] if m["date"] == today]


if __name__ == "__main__":
    print("=" * 50)
    print("  实时比分获取测试")
    print("=" * 50)

    # 先显示今天有没有比赛
    schedule = get_today_match_schedule()
    if schedule:
        print(f"\n今日 {len(schedule)} 场比赛:")
        for m in schedule:
            hn = TEAM_CN.get(m["home_team"], m["home_team"])
            an = TEAM_CN.get(m["away_team"], m["away_team"])
            print(f"  {m['group']}组: {hn} vs {an} @ {m['venue']}")

    # 尝试获取
    results = fetch_all_sources()
    if results:
        print(f"\n获取到 {len(results)} 条记录:")
        for h, a, gh, ga, s in results:
            hn = TEAM_CN.get(h, h)
            an = TEAM_CN.get(a, a)
            score = f"{gh}-{ga}" if gh is not None else "?-?"
            print(f"  {s}: {hn} {score} {an}")
