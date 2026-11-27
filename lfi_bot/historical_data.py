import argparse
import json
import time

import requests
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


def fetch_match(session, provider_id):
    response = session.get(
        f"{BASE_URL}/fixtures/{provider_id}",
        params={
            "api_token": SPORTMONKS_API_TOKEN,
            "include": "statistics.type;events.type;participants"
        },
        timeout=60
    )
    response.raise_for_status()

    result = response.json()

    if result.get("errors"):
        raise RuntimeError(result["errors"])

    return result.get("data") or {}


def save_match_data(match_id, data):
    statistics_saved = 0
    events_saved = 0

    with get_connection() as conn:
        for item in data.get("statistics") or []:
            statistic_type = item.get("type") or {}
            statistic_data = item.get("data") or {}

            if not statistic_type.get("id"):
                continue

            conn.execute("""
                INSERT INTO match_statistics (
                    match_id, participant_id, statistic_type_id,
                    statistic_name, statistic_value, raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(match_id, participant_id, statistic_type_id)
                DO UPDATE SET
                    statistic_name = excluded.statistic_name,
                    statistic_value = excluded.statistic_value,
                    raw_json = excluded.raw_json
            """, (
                match_id,
                item.get("participant_id"),
                statistic_type.get("id"),
                statistic_type.get("name"),
                str(statistic_data.get("value")),
                json.dumps(item)
            ))
            statistics_saved += 1

        for item in data.get("events") or []:
            event_type = item.get("type") or {}
            player = item.get("player") or {}
            related_player = item.get("related_player") or {}

            conn.execute("""
                INSERT INTO match_events (
                    provider_event_id, match_id, minute, extra_minute,
                    participant_id, event_type_id, event_type,
                    player_name, related_player_name, result,
                    info, addition, rescinded, raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider_event_id) DO UPDATE SET
                    minute = excluded.minute,
                    extra_minute = excluded.extra_minute,
                    participant_id = excluded.participant_id,
                    event_type_id = excluded.event_type_id,
                    event_type = excluded.event_type,
                    player_name = excluded.player_name,
                    related_player_name = excluded.related_player_name,
                    result = excluded.result,
                    info = excluded.info,
                    addition = excluded.addition,
                    rescinded = excluded.rescinded,
                    raw_json = excluded.raw_json
            """, (
                str(item["id"]) if item.get("id") is not None else None,
                match_id,
                item.get("minute"),
                item.get("extra_minute"),
                item.get("participant_id"),
                item.get("type_id") or event_type.get("id"),
                event_type.get("name"),
                player.get("name"),
                related_player.get("name"),
                item.get("result"),
                item.get("info"),
                item.get("addition"),
                str(item.get("rescinded")),
                json.dumps(item)
            ))
            events_saved += 1

    return statistics_saved, events_saved


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    with get_connection() as conn:
        query = """
            SELECT id, provider_id, home_team, away_team
            FROM matches
            WHERE status = 'Full Time'
            AND home_score IS NOT NULL
            AND away_score IS NOT NULL
            ORDER BY kickoff DESC
        """
        matches = conn.execute(query).fetchall()

    if not args.all:
        matches = matches[:args.limit]

    print(f"Matches to process: {len(matches)}")

    session = create_session()
    total_statistics = 0
    total_events = 0
    failed = 0

    for number, match in enumerate(matches, 1):
        try:
            data = fetch_match(session, match["provider_id"])
            stats, events = save_match_data(match["id"], data)

            total_statistics += stats
            total_events += events

            print(
                f"[{number}/{len(matches)}] "
                f"{match['home_team']} vs {match['away_team']} "
                f"| Statistics: {stats} | Events: {events}"
            )

        except Exception as error:
            failed += 1
            print(
                f"[{number}/{len(matches)}] "
                f"FAILED {match['provider_id']}: {error}"
            )

        time.sleep(0.3)

    print("\nCOLLECTION COMPLETE")
    print(f"Statistics saved: {total_statistics}")
    print(f"Events saved: {total_events}")
    print(f"Failed matches: {failed}")


if __name__ == "__main__":
    main()
