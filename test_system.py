import asyncio
from telegram import Bot
from lfi_bot.config import TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_USER_ID
from lfi_bot.database import get_connection
from lfi_bot.team_analysis import analyze_team
from lfi_bot.odds_analyzer import get_over_15_odds

async def run_phase_9_tests():
    print("🧪 STARTING PHASE 9: FULL SYSTEM INTEGRATION TEST\n")

    # TEST 1: Database Integrity
    print("1️⃣ Testing Database Connection & Data Integrity...")
    try:
        with get_connection() as conn:
            match_count = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
            alert_count = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
        print(f"   ✅ Database connected. Total matches: {match_count}, Total alerts: {alert_count}\n")
    except Exception as e:
        print(f"   ❌ DATABASE FAILED: {e}\n")
        return

    # TEST 2: Historical Analysis Engine
    print("2️⃣ Testing Historical Analysis (Arsenal)...")
    try:
        home_team = "Arsenal"
        away_team = "Chelsea"
        home_analysis = analyze_team(home_team, 10)
        away_analysis = analyze_team(away_team, 10)
        
        if not home_analysis or not away_analysis:
            print("   ❌ ANALYSIS FAILED: Teams not found in DB.")
            return
            
        combined_avg = home_analysis['average_scored'] + away_analysis['average_scored']
        print(f"   ✅ Analysis successful. Combined Avg Goals: {combined_avg:.2f}\n")
    except Exception as e:
        print(f"   ❌ ANALYSIS FAILED: {e}\n")
        return

    # TEST 3: Odds API
    print("3️⃣ Testing Sportmonks Odds API...")
    try:
        # Grab a random fixture ID from the DB that has odds
        with get_connection() as conn:
            fixture_id = conn.execute("SELECT provider_id FROM matches LIMIT 1").fetchone()["provider_id"]
        
        odds = get_over_15_odds(fixture_id)
        print(f"   ✅ Odds API successful. Best Over 1.5 Odds: {odds}\n")
    except Exception as e:
        print(f"   ❌ ODDS API FAILED: {e}\n")
        return

    # TEST 4: End-to-End Alert Simulation
    print("4️⃣ Simulating Live Alert (Telegram + DB Save)...")
    try:
        # Mock Live Match Data
        minute = 65
        home_score = 0
        away_score = 0
        market = "Over 1.5 Late Goal (TEST)"
        
        msg = (
            f"🚨 <b>LFI PHASE 9 TEST ALERT</b> 🚨\n\n"
            f"⚽ <b>{home_team} {home_score} - {away_score} {away_team}</b>\n"
            f"⏱ <b>{minute}'</b>\n\n"
            f"<b>Market:</b> Over 1.5 Goals\n"
            f"<b>Odds:</b> {odds if odds != 'N/A' else '1.85 (Mock)'}\n\n"
            f"<b>Statistical Evidence:</b>\n"
            f"• Match is tight but past 60th minute.\n"
            f"• {home_team} Avg Goals: {home_analysis['average_scored']}\n"
            f"• {away_team} Avg Goals: {away_analysis['average_scored']}\n"
            f"• Combined Avg: {combined_avg:.2f}\n\n"
            f"<i>This is a Phase 9 simulation test.</i>"
        )

        # Send to Telegram
        bot = Bot(token=TELEGRAM_BOT_TOKEN)
        await bot.send_message(chat_id=TELEGRAM_ALLOWED_USER_ID, text=msg, parse_mode="HTML")
        print("   ✅ Telegram message sent successfully!")

        # Save to Database
        with get_connection() as conn:
            match_row = conn.execute("SELECT id FROM matches LIMIT 1").fetchone()
            match_id = match_row["id"]
            
            conn.execute(
                "INSERT INTO alerts (match_id, market, odds, message) VALUES (?, ?, ?, ?)",
                (match_id, market, float(odds) if odds != "N/A" else 1.85, msg)
            )
            conn.commit()
            
            # Verify save
            saved_alert = conn.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT 1").fetchone()
            print(f"   ✅ Alert saved to database! (Alert ID: {saved_alert['id']}, Odds: {saved_alert['odds']})\n")
            
    except Exception as e:
        print(f"   ❌ ALERT SIMULATION FAILED: {e}\n")

    print("🏁 PHASE 9 TESTING COMPLETE.")

if __name__ == "__main__":
    asyncio.run(run_phase_9_tests())
