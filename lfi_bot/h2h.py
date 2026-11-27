from .database import get_connection

def get_h2h(team1, team2):
    with get_connection() as conn:
        # Find matches where these two teams played each other
        rows = conn.execute("""
            SELECT kickoff, home_team, away_team, home_score, away_score, competition
            FROM matches
            WHERE ((home_team = ? AND away_team = ?) OR (home_team = ? AND away_team = ?))
            AND home_score IS NOT NULL
            AND away_score IS NOT NULL
            ORDER BY kickoff DESC
            LIMIT 5
        """, (team1, team2, team2, team1)).fetchall()

    return [dict(row) for row in rows]
