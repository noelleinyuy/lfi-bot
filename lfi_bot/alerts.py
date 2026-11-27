from telegram.ext import ContextTypes
from .database import get_connection
from .sportmonks import get_live_fixtures, extract_teams, extract_scores
from .team_analysis import analyze_team
from .odds_analyzer import get_over_15_odds
from .config import TELEGRAM_ALLOWED_USER_ID
import asyncio

async def monitor_live_matches(context: ContextTypes.DEFAULT_TYPE):
    try:
        fixtures = await asyncio.to_thread(get_live_fixtures)
    except Exception as e:
        print(f"Error fetching live matches: {e}")
        return

    if not fixtures:
        return

    for fixture in fixtures:
        fixture_id = str(fixture.get("id"))
        home_team, away_team = extract_teams(fixture)
        
        if not home_team or not away_team:
            continue

        home_score, away_score = extract_scores(fixture)
        if home_score is None or away_score is None:
            continue

        state = fixture.get("state") or {}
        minute = state.get("minute") or 0
        status = state.get("name", "")

        if "Half Time" in status or status == "Full Time" or status == "Not Started":
            continue

        total_goals = home_score + away_score

        # Alert condition: 60+ minutes, tight game (0-0 or 1-1 or 1-0 or 0-1)
        if minute >= 60 and total_goals <= 1:
            market = "Over 1.5 Late Goal"
            with get_connection() as conn:
                match_row = conn.execute("SELECT id FROM matches WHERE provider_id = ?", (fixture_id,)).fetchone()
                match_id = match_row["id"] if match_row else None
                
                if match_id:
                    existing_alert = conn.execute(
                        "SELECT id FROM alerts WHERE match_id = ? AND market = ?",
                        (match_id, market)
                    ).fetchone()
                    if existing_alert:
                        continue

            home_analysis = await asyncio.to_thread(analyze_team, home_team, 10)
            away_analysis = await asyncio.to_thread(analyze_team, away_team, 10)

            if not home_analysis or not away_analysis:
                continue

            combined_avg_goals = home_analysis['average_scored'] + away_analysis['average_scored']

            if combined_avg_goals > 2.5:
                # Fetch the actual odds from the API
                odds_value = await asyncio.to_thread(get_over_15_odds, fixture_id)
                odds_display = f"{odds_value}" if odds_value != "N/A" else "N/A"

                alert_msg = (
                    f"🚨 <b>LFI LIVE ALERT</b> 🚨\n\n"
                    f"⚽ <b>{home_team} {home_score} - {away_score} {away_team}</b>\n"
                    f"⏱ <b>{minute}'</b>\n\n"
                    f"<b>Market:</b> Over 1.5 Goals\n"
                    f"<b>Odds:</b> {odds_display}\n\n"
                    f"<b>Statistical Evidence:</b>\n"
                    f"• Match is tight but past 60th minute.\n"
                    f"• {home_team} Avg Goals: {home_analysis['average_scored']}\n"
                    f"• {away_team} Avg Goals: {away_analysis['average_scored']}\n"
                    f"• Combined Avg: {combined_avg_goals}\n\n"
                    f"<i>An analytical signal, not a guaranteed outcome.</i>"
                )

                await context.bot.send_message(
                    chat_id=TELEGRAM_ALLOWED_USER_ID,
                    text=alert_msg,
                    parse_mode="HTML"
                )

                if match_id:
                    with get_connection() as conn:
                        conn.execute(
                            "INSERT INTO alerts (match_id, market, odds, message) VALUES (?, ?, ?, ?)",
                            (match_id, market, float(odds_value) if odds_value != "N/A" else None, alert_msg)
                        )
                        conn.commit()
