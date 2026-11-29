
from datetime import date, timedelta

import requests

from .config import SPORTMONKS_API_TOKEN
from .database import get_connection
from .sportmonks import TRACKED_LEAGUES as LEAGUES

BASE_URL = "https://api.sportmonks.com/v3/football"


def fetch_results(league_id, start_date, end_date):
    fixtures = []
    current_date = start_date

    while current_date <= end_date:
        chunk_end = min(current_date + timedelta(days=89), end_date)
        page = 1

        while True:
            params = {
                "api_token": SPORTMONKS_API_TOKEN,
                "filters": f"fixtureLeagues:{league_id}",
                "include": "participants;scores;league;season;state",
                "per_page": 50,
                "order": "desc",
                "page": page
            }

            url = (
                f"{BASE_URL}/fixtures/between/"
                f"{current_date}/{chunk_end}"
            )

            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            result = response.json()

            if result.get("errors"):
                raise RuntimeError(result["errors"])

            fixtures.extend(result.get("data", []))

            pagination = result.get("pagination") or {}

            if not pagination.get("has_more"):
                break

            page += 1

        current_date = chunk_end + timedelta(days=1)

    return fixtures


def save_results(fixtures):
    saved = 0

    with get_connection() as conn:
        for fixture in fixtures:
            state = fixture.get("state") or {}

            if state.get("name") != "Full Time":
                continue

            participants = fixture.get("participants", [])
            home_team = None
            away_team = None

            for team in participants:
                location = team.get("meta", {}).get("location")

                if location == "home":
                    home_team = team.get("name")
                elif location == "away":
                    away_team = team.get("name")

            if not home_team or not away_team:
                continue

            home_score = None
            away_score = None

            for score in fixture.get("scores", []):
                if score.get("description") != "CURRENT":
                    continue

                score_data = score.get("score", {})
                goals = score_data.get("goals")

                if goals is None:
                    continue

                if score_data.get("participant") == "home":
                    home_score = goals
                elif score_data.get("participant") == "away":
                    away_score = goals

            if home_score is None or away_score is None:
                continue

            league = fixture.get("league") or {}

            conn.execute("""
                INSERT INTO matches (
                    provider_id, competition, home_team,
                    away_team, kickoff, status,
                    home_score, away_score
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider_id) DO UPDATE SET
                    competition = excluded.competition,
                    home_team = excluded.home_team,
                    away_team = excluded.away_team,
                    kickoff = excluded.kickoff,
                    status = excluded.status,
                    home_score = excluded.home_score,
                    away_score = excluded.away_score
            """, (
                str(fixture["id"]),
                league.get("name", "Unknown"),
                home_team,
                away_team,
                fixture.get("starting_at"),
                state.get("name"),
                home_score,
                away_score
            ))

            saved += 1

    return saved


def main():
    end_date = date.today()
    start_date = end_date - timedelta(days=365)
    total = 0

    for league_id in LEAGUES:
        print(f"\nFetching league ID: {league_id}")

        fixtures = fetch_results(league_id, start_date, end_date)
        saved = save_results(fixtures)

        print(f"Fixtures retrieved: {len(fixtures)}")
        print(f"Completed results processed: {saved}")

        total += saved

    print(f"\nTotal completed results processed: {total}")


if __name__ == "__main__":
    main()

