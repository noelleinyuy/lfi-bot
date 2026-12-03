import requests
import json
from datetime import date
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import SPORTMONKS_API_TOKEN
from .database import get_connection

BASE_URL = "https://api.sportmonks.com/v3/football"
TRACKED_LEAGUES = [8, 82, 271, 501, 564, 384, 301, 2]


from email.utils import parsedate_to_datetime

def get_real_date():
    try:
        # Ask Google for the real date via HTTP headers, ignoring local PC clock
        r = requests.head("https://www.google.com", timeout=3)
        date_str = r.headers.get("Date")
        if date_str:
            return parsedate_to_datetime(date_str).date()
    except Exception:
        pass
    return date.today() # Fallback to PC clock if offline

def create_session():
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=["GET"])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session

def request_fixtures(endpoint, params=None):
    session = create_session()
    request_params = {"api_token": SPORTMONKS_API_TOKEN}
    if params:
        request_params.update(params)
    response = session.get(f"{BASE_URL}/{endpoint}", params=request_params, timeout=20)
    
    # Sportmonks returns a 404 if no fixtures exist for a specific date/query
    # We catch it here and return an empty list instead of crashing
    if response.status_code == 404:
        return []
        
    response.raise_for_status()
    result = response.json()
    if result.get("errors"):
        raise RuntimeError(result["errors"])
    return result.get("data") or []

def get_live_fixtures():
    from datetime import date
    # Fetch today's fixtures instead of the unsupported 'inplay' endpoint
    data = request_fixtures(
        f"fixtures/date/{get_real_date().isoformat()}",
        {"include": "participants,scores,state,league"}
    )
    live = []
    for f in data:
        state = (f.get("state") or {}).get("name", "")
        if state not in ["Not Started", "Full Time", "Half Time", "Finished", "Postponed", "Cancelled", ""]:
            live.append(f)
    return live

def get_fixtures(match_date=None):
    if match_date is None:
        match_date = get_real_date().isoformat()
    data = request_fixtures(
        f"fixtures/date/{match_date}",
        {"include": "participants;scores;state;league"}
    )
    return [fixture for fixture in data if _is_tracked_league(fixture)]

def _is_tracked_league(fixture):
    if fixture.get("league_id") in TRACKED_LEAGUES:
        return True
    league = fixture.get("league") or {}
    if isinstance(league, list):
        return any(item.get("id") in TRACKED_LEAGUES for item in league if isinstance(item, dict))
    return isinstance(league, dict) and league.get("id") in TRACKED_LEAGUES

def extract_teams(fixture):
    home_team, away_team = None, None
    for team in fixture.get("participants") or []:
        location = team.get("meta", {}).get("location")
        if location == "home": home_team = team.get("name")
        elif location == "away": away_team = team.get("name")
    return home_team, away_team

def extract_scores(fixture):
    home_score, away_score = None, None
    for item in fixture.get("scores") or []:
        if item.get("description") != "CURRENT": continue
        score = item.get("score") or {}
        goals = score.get("goals")
        if goals is None: continue
        if score.get("participant") == "home": home_score = goals
        elif score.get("participant") == "away": away_score = goals
    return home_score, away_score

def save_live_fixtures(fixtures):
    conn = get_connection()
    saved = 0
    try:
        for fixture in fixtures:
            fixture_id = fixture.get("id")
            if not fixture_id: continue
            home_team, away_team = extract_teams(fixture)
            if not home_team or not away_team: continue
            home_score, away_score = extract_scores(fixture)
            state = fixture.get("state") or {}
            league = fixture.get("league") or {}
            status = state.get("name")
            minute = state.get("minute")
            kickoff = fixture.get("starting_at")
            statistics = fixture.get("statistics") or []

            existing = conn.execute("SELECT id FROM matches WHERE provider_id = ?", (str(fixture_id),)).fetchone()
            if existing:
                match_id = existing["id"]
                conn.execute("UPDATE matches SET home_team = ?, away_team = ?, competition = ?, kickoff = ?, status = ?, home_score = ?, away_score = ? WHERE id = ?", (home_team, away_team, league.get("name"), kickoff, status, home_score, away_score, match_id))
            else:
                cursor = conn.execute("INSERT INTO matches (provider_id, competition, home_team, away_team, kickoff, status, home_score, away_score) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (str(fixture_id), league.get("name"), home_team, away_team, kickoff, status, home_score, away_score))
                match_id = cursor.lastrowid
            conn.execute("INSERT INTO live_snapshots (match_id, minute, home_score, away_score, statistics_json) VALUES (?, ?, ?, ?, ?)", (match_id, minute, home_score, away_score, json.dumps(statistics)))
            saved += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
