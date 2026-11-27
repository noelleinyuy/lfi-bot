import time
from .database import get_connection

_cache = {}
_cache_expiry = 300 # 5 minutes

def get_team_matches(team_name, limit=20):
    cache_key = f"{team_name}_{limit}"
    if cache_key in _cache:
        if time.time() - _cache[cache_key]['time'] < _cache_expiry:
            return _cache[cache_key]['data']

    with get_connection() as conn:
        rows = conn.execute("""
            SELECT competition, home_team, away_team, kickoff, home_score, away_score
            FROM matches
            WHERE (home_team = ? OR away_team = ?)
            AND status IN ('Full Time', 'After Extra Time', 'After Penalties')
            AND home_score IS NOT NULL
            AND away_score IS NOT NULL
            ORDER BY kickoff DESC
            LIMIT ?
        """, (team_name, team_name, limit)).fetchall()

    matches = []
    for row in rows:
        is_home = row["home_team"] == team_name
        goals_for = row["home_score"] if is_home else row["away_score"]
        goals_against = row["away_score"] if is_home else row["home_score"]

        if goals_for is None or goals_against is None: continue

        if goals_for > goals_against: result = "W"
        elif goals_for == goals_against: result = "D"
        else: result = "L"

        matches.append({
            "competition": row["competition"],
            "date": row["kickoff"],
            "opponent": row["away_team"] if is_home else row["home_team"],
            "venue": "Home" if is_home else "Away",
            "goals_for": goals_for,
            "goals_against": goals_against,
            "result": result,
            "total_goals": goals_for + goals_against
        })

    _cache[cache_key] = {'data': matches, 'time': time.time()}
    return matches

def analyze_team(team_name, limit=20):
    matches = get_team_matches(team_name, limit)
    total = len(matches)
    if total == 0: return None

    wins = sum(m["result"] == "W" for m in matches)
    draws = sum(m["result"] == "D" for m in matches)
    losses = sum(m["result"] == "L" for m in matches)
    goals_for = sum(m["goals_for"] for m in matches)
    goals_against = sum(m["goals_against"] for m in matches)

    home_matches = [m for m in matches if m["venue"] == "Home"]
    away_matches = [m for m in matches if m["venue"] == "Away"]

    btts = sum(m["goals_for"] > 0 and m["goals_against"] > 0 for m in matches)
    over_15 = sum(m["total_goals"] > 1 for m in matches)
    over_25 = sum(m["total_goals"] > 2 for m in matches)
    under_25 = sum(m["total_goals"] < 3 for m in matches)
    clean_sheets = sum(m["goals_against"] == 0 for m in matches)
    failed_to_score = sum(m["goals_for"] == 0 for m in matches)

    return {
        "team": team_name, "matches_played": total, "wins": wins, "draws": draws, "losses": losses,
        "win_rate": round(wins / total * 100, 1), "goals_scored": goals_for, "goals_conceded": goals_against,
        "average_scored": round(goals_for / total, 2), "average_conceded": round(goals_against / total, 2),
        "form": "".join(m["result"] for m in matches), "home_matches": len(home_matches),
        "home_wins": sum(m["result"] == "W" for m in home_matches), "home_goals_scored": sum(m["goals_for"] for m in home_matches),
        "home_goals_conceded": sum(m["goals_against"] for m in home_matches), "away_matches": len(away_matches),
        "away_wins": sum(m["result"] == "W" for m in away_matches), "away_goals_scored": sum(m["goals_for"] for m in away_matches),
        "away_goals_conceded": sum(m["goals_against"] for m in away_matches), "btts_count": btts, "btts_rate": round(btts / total * 100, 1),
        "over_15_count": over_15, "over_15_rate": round(over_15 / total * 100, 1), "over_25_count": over_25, "over_25_rate": round(over_25 / total * 100, 1),
        "under_25_count": under_25, "under_25_rate": round(under_25 / total * 100, 1), "clean_sheets": clean_sheets, "clean_sheet_rate": round(clean_sheets / total * 100, 1),
        "failed_to_score": failed_to_score, "failed_to_score_rate": round(failed_to_score / total * 100, 1), "matches": matches
    }
