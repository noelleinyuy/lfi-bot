
import requests
import json
from datetime import date
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import SPORTMONKS_API_TOKEN
from .database import get_connection

BASE_URL = "https://api.sportmonks.com/v3/football"


def create_session():
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"]
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def request_fixtures(endpoint, params=None):
    session = create_session()

    request_params = {
        "api_token": SPORTMONKS_API_TOKEN
    }

    if params:
        request_params.update(params)

    response = session.get(
        f"{BASE_URL}/{endpoint}",
        params=request_params,
        timeout=60
    )

    response.raise_for_status()
    result = response.json()

    if result.get("errors"):
        raise RuntimeError(result["errors"])

    return result.get("data") or []


def get_live_fixtures():
    return request_fixtures(
        "livescores/inplay",
        {
            "include": "participants,scores,state,league,statistics.type,events.type,periods"
        }
    )


def get_fixtures(match_date=None):
    if match_date is None:
        match_date = date.today().isoformat()

    return request_fixtures(
        f"fixtures/date/{match_date}",
        {
            "include": "participants;scores;state"
        }
    )


def extract_teams(fixture):
    home_team = None
    away_team = None

    for team in fixture.get("participants") or []:
        location = team.get("meta", {}).get("location")

        if location == "home":
            home_team = team.get("name")
        elif location == "away":
            away_team = team.get("name")

    return home_team, away_team


def extract_scores(fixture):
    home_score = None
    away_score = None

    for item in fixture.get("scores") or []:
        if item.get("description") != "CURRENT":
            continue

        score = item.get("score") or {}
        goals = score.get("goals")

        if goals is None:
            continue

        if score.get("participant") == "home":
            home_score = goals
        elif score.get("participant") == "away":
            away_score = goals

    return home_score, away_score


def save_live_fixtures(fixtures):
    conn = get_connection()
    saved = 0

    try:
        for fixture in fixtures:
            fixture_id = fixture.get("id")

            if not fixture_id:
                continue

            home_team, away_team = extract_teams(fixture)

            if not home_team or not away_team:
                continue

            home_score, away_score = extract_scores(fixture)

            state = fixture.get("state") or {}
            league = fixture.get("league") or {}

            status = state.get("name")
            minute = state.get("minute")
            kickoff = fixture.get("starting_at")
            statistics = fixture.get("statistics") or []

            existing = conn.execute(
                "SELECT id FROM matches WHERE provider_id = ?",
                (str(fixture_id),)
            ).fetchone()

            if existing:
                match_id = existing["id"]

                conn.execute(
                    """
                    UPDATE matches
                    SET home_team = ?,
                        away_team = ?,
                        competition = ?,
                        kickoff = ?,
                        status = ?,
                        home_score = ?,
                        away_score = ?
                    WHERE id = ?
                    """,
                    (
                        home_team,
                        away_team,
                        league.get("name"),
                        kickoff,
                        status,
                        home_score,
                        away_score,
                        match_id
                    )
                )

            else:
                cursor = conn.execute(
                    """
                    INSERT INTO matches
                    (provider_id, competition, home_team, away_team,
                     kickoff, status, home_score, away_score)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(fixture_id),
                        league.get("name"),
                        home_team,
                        away_team,
                        kickoff,
                        status,
                        home_score,
                        away_score
                    )
                )

                match_id = cursor.lastrowid

            conn.execute(
                """
                INSERT INTO live_snapshots
                (match_id, minute, home_score, away_score, statistics_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    match_id,
                    minute,
                    home_score,
                    away_score,
                    json.dumps(statistics)
                )
            )

            saved += 1

        conn.commit()
        print("Live snapshots saved:", saved)

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def display_live_fixtures(fixtures):
    print(f"\nLIVE MATCHES FOUND: {len(fixtures)}")
    print("=" * 50)

    for fixture in fixtures:
        home_team, away_team = extract_teams(fixture)
        home_score, away_score = extract_scores(fixture)

        state = fixture.get("state") or {}
        statistics = fixture.get("statistics") or []
        events = fixture.get("events") or []

        print(
            f"\n{home_team or 'Unknown'} "
            f"{home_score if home_score is not None else '-'} - "
            f"{away_score if away_score is not None else '-'} "
            f"{away_team or 'Unknown'}"
        )

        print("Status:", state.get("name", "Unknown"))
        print("Fixture ID:", fixture.get("id"))
        print("Statistics received:", len(statistics))
        print("Events received:", len(events))
        print("-" * 50)


def main():
    try:
        fixtures = get_live_fixtures()
        display_live_fixtures(fixtures)
        save_live_fixtures(fixtures)

    except requests.RequestException as error:
        print("Connection error:", error)

    except Exception as error:
        print("Error:", error)


if __name__ == "__main__":
    main()

