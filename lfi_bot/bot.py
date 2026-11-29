from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters
from telegram.constants import ParseMode, ChatAction
from telegram.request import HTTPXRequest
import asyncio
from datetime import datetime, timedelta, date

from .config import TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_USER_ID, ADMIN_PASSWORD
from .database import initialize_database, get_connection, seed_admin
from .team_analysis import analyze_team
from .sportmonks import get_live_fixtures, extract_teams, extract_scores, get_fixtures
from .alerts import monitor_live_matches
from .prediction_engine import predict_match
from .h2h import get_h2h
from .results_tracker import fetch_results, save_results, LEAGUES

async def check_access(update: Update):
    user_id = update.effective_user.id
    with get_connection() as conn:
        user = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not user:
            # If the user doesn't exist, add them automatically
            conn.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
            conn.commit()
            user = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return user is not None

def get_main_menu():
    keyboard = [
        [KeyboardButton("🔴 Live Matches"), KeyboardButton("📅 Fixtures Calendar")],
        [KeyboardButton("🚨 Recent Alerts"), KeyboardButton("🟢 Bot Status")],
        [KeyboardButton("📊 Dashboard"), KeyboardButton("📖 Help")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Add user to DB and show menu
    await check_access(update)
    await update.message.reply_text(
        "⚽ <b>Welcome to LFI BOT!</b>\n\n"
        "Live Football Intelligence is now online.\n"
        "Use the menu below to navigate.",
        reply_markup=get_main_menu(),
        parse_mode=ParseMode.HTML
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    text = (
        "📖 <b>LFI BOT Commands</b>\n\n"
        "/start - Show the main menu\n/status - Check bot status\n"
        "/teams - List available teams\n/analyze &lt;team&gt; - Get team stats\n"
        "/predict &lt;home&gt; &lt;away&gt; - Predict probabilities\n/h2h &lt;team1&gt; &lt;team2&gt; - Head-to-Head history\n"
        "/today - Get today's fixtures\n/live - Get live matches\n/alerts - View signals"
    )
    await update.message.reply_text(text, reply_markup=get_main_menu(), parse_mode=ParseMode.HTML)

def get_calendar_keyboard():
    keyboard = []
    today = datetime.now()
    for i in range(7):
        day = today + timedelta(days=i)
        date_str = day.strftime("%Y-%m-%d")
        if i == 0: label = "📅 Today"
        elif i == 1: label = "📅 Tomorrow"
        else: label = f"📅 {day.strftime('%A, %b %d')}"
        keyboard.append([InlineKeyboardButton(label, callback_data=f"cal_{date_str}")])
    keyboard.append([InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')])
    return InlineKeyboardMarkup(keyboard)

async def show_calendar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    await update.message.reply_text("🗓 <b>Select a date to view fixtures:</b>", reply_markup=get_calendar_keyboard(), parse_mode=ParseMode.HTML)

# --- DATA FETCHERS ---
async def fetch_status_msg():
    with get_connection() as conn:
        match_count = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        team_count = conn.execute("SELECT COUNT(DISTINCT home_team) FROM matches").fetchone()[0]
    return f"🟢 <b>LFI BOT is online.</b>\n\nTotal Matches: {match_count}\nTotal Teams: {team_count}"

async def fetch_live_msg():
    try:
        fixtures = await asyncio.to_thread(get_live_fixtures)
        if not fixtures: return "😴 No live matches currently in play."
        msg = f"🔴 <b>Live Matches ({len(fixtures)})</b>\n\n"
        for f in fixtures:
            home, away = extract_teams(f)
            hs, aws = extract_scores(f)
            state = f.get("state") or {}
            msg += f"⚽ <b>{home} {hs or 0} - {aws or 0} {away}</b>\n⏱ {state.get('minute', '?')}' | {state.get('name', 'Live')}\n➖➖➖➖➖➖➖➖\n"
        return msg[:4000]
    except Exception as e: return f"⚠️ Error: {str(e)}"

async def fetch_alerts_msg():
    with get_connection() as conn:
        alerts = conn.execute("SELECT a.market, a.odds, a.created_at, m.home_team, m.away_team FROM alerts a JOIN matches m ON a.match_id = m.id ORDER BY a.id DESC LIMIT 10").fetchall()
    if not alerts: return "📭 No alerts have been generated yet."
    msg = "🚨 <b>Recent LFI Alerts</b>\n\n"
    for a in alerts:
        msg += f"⚽ <b>{a['home_team']} vs {a['away_team']}</b>\nMarket: {a['market']} | Odds: {a['odds']}\n🕒 {a['created_at']}\n➖➖➖➖➖➖➖➖\n"
    return msg

async def fetch_fixtures_for_date(date_str):
    try:
        fixtures = await asyncio.to_thread(get_fixtures, date_str)
        if not fixtures: return f"😴 No matches scheduled for <b>{date_str}</b> in your tracked leagues."
        msg = f"📅 <b>Fixtures for {date_str} ({len(fixtures)})</b>\n\n"
        for f in fixtures[:15]:
            home, away = extract_teams(f)
            league_data = f.get("league")
            if isinstance(league_data, dict):
                league = league_data.get("name", "Unknown League")
            elif isinstance(league_data, list) and len(league_data) > 0:
                league = league_data[0].get("name", "Unknown League")
            else:
                league = "Unknown League"
            time = f.get("starting_at", "").split(" ")[-1][:5] 
            if home and away:
                msg += f"🏆 <i>{league}</i>\n⚽ <b>{home} vs {away}</b>\n⏰ {time}\n➖➖➖➖➖➖➖➖\n"
        if len(fixtures) > 15: msg += f"\n<i>...and {len(fixtures) - 15} more matches.</i>"
        return msg
    except Exception as e: return f"⚠️ Error: {str(e)}"

async def scan_top_3_bets(date_str, context):
    try:
        fixtures = await asyncio.to_thread(get_fixtures, date_str)
        if not fixtures: return f"😴 No matches scheduled for <b>{date_str}</b>.", None
        all_bets, all_matches_data = [], []
        for f in fixtures:
            home, away = extract_teams(f)
            if not home or not away: continue
            pred = await asyncio.to_thread(predict_match, home, away)
            if not pred: continue
            all_matches_data.append((home, away, pred))
            
            top_score = pred.get('top_scores', [])
            score_display = f"{top_score[0][0]} ({top_score[0][1]}%)" if top_score else "N/A"
            
            markets = {"Over 1.5 Goals": pred['over_15_prob'], "Over 2.5 Goals": pred['over_25_prob'], "BTTS": pred['btts_prob'], f"{home} Win": pred['home_win_prob'], f"{away} Win": pred['away_win_prob'], "Draw": pred['draw_prob']}
            for market_name, prob in markets.items():
                all_bets.append({
                    "match": f"{home} vs {away}", "market": market_name, "prob": prob, 
                    "odds": round(100 / prob, 2) if prob > 0 else 0, "pred_score": score_display
                })
                
        if not all_bets: return f"❌ Not enough historical data to predict the matches for {date_str}.", None
        context.user_data[f"preds_{date_str}"] = all_matches_data
        all_bets.sort(key=lambda x: x["prob"], reverse=True)
        
        msg = f"🔥 <b>Top 3 Value Bets for {date_str}</b>\n<i>(Scanned {len(all_matches_data)} matches)</i>\n\n"
        for i, bet in enumerate(all_bets[:3], 1):
            msg += f"{i}️⃣ <b>{bet['match']}</b>\n"
            msg += f"Market: {bet['market']}\n"
            msg += f"Probability: {bet['prob']}%\n"
            msg += f"Fair Odds: <b>{bet['odds']}</b>\n"
            msg += "➖➖➖➖➖➖➖➖\n"
            
        msg += "<i>💡 Tip: If bookmaker odds are HIGHER than Fair Odds, it's a Value Bet.</i>"
        
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 See All Predictions", callback_data=f"all_{date_str}_1")],
            [InlineKeyboardButton("🎯 Correct Scores", callback_data=f"cs_{date_str}_1")],
            [InlineKeyboardButton("🔙 Back to Calendar", callback_data='show_cal')]
        ])
        return msg, kb
    except Exception as e: return f"⚠️ Error scanning value bets: {str(e)}", None

async def show_all_predictions(date_str, page, context):
    all_matches = context.user_data.get(f"preds_{date_str}")
    if not all_matches: return "⏳ Session expired or no data. Please go back and scan again.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Calendar", callback_data='show_cal')]])
    items_per_page = 10
    total_pages = (len(all_matches) + items_per_page - 1) // items_per_page
    start_idx = (page - 1) * items_per_page
    chunk = all_matches[start_idx : start_idx + items_per_page]
    msg = f"📋 <b>All Predictions for {date_str}</b>\n(Page {page}/{total_pages})\n\n"
    for home, away, pred in chunk:
        msg += f"⚽ <b>{home} vs {away}</b>\n"
        markets = {"Over 1.5": pred['over_15_prob'], "Over 2.5": pred['over_25_prob'], "BTTS": pred['btts_prob'], f"{home} Win": pred['home_win_prob'], f"{away} Win": pred['away_win_prob'], "Draw": pred['draw_prob']}
        top_3 = sorted(markets.items(), key=lambda x: x[1], reverse=True)[:3]
        for i, (market, prob) in enumerate(top_3, 1):
            msg += f"  {i}. {market}: {prob}% (Odds: {round(100 / prob, 2) if prob > 0 else 0})\n"
        msg += "➖➖➖➖➖➖➖➖\n"
        
    nav = []
    if page > 1: nav.append(InlineKeyboardButton("⏪ Previous", callback_data=f"all_{date_str}_{page-1}"))
    if page < total_pages: nav.append(InlineKeyboardButton("Next ⏩", callback_data=f"all_{date_str}_{page+1}"))
    
    kb_list = []
    if nav: kb_list.append(nav)
    kb_list.append([InlineKeyboardButton("🔝 Back to Top 3", callback_data=f"scan_{date_str}")])
    kb_list.append([InlineKeyboardButton("🔙 Back to Calendar", callback_data='show_cal')])
    return msg, InlineKeyboardMarkup(kb_list)

async def show_correct_scores(date_str, page, context):
    all_matches = context.user_data.get(f"preds_{date_str}")
    if not all_matches: return "⏳ Session expired or no data. Please go back and scan again.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Calendar", callback_data='show_cal')]])
    
    items_per_page = 10
    total_pages = (len(all_matches) + items_per_page - 1) // items_per_page
    start_idx = (page - 1) * items_per_page
    chunk = all_matches[start_idx : start_idx + items_per_page]
    
    msg = f"🎯 <b>Correct Scores for {date_str}</b>\n(Page {page}/{total_pages})\n\n"
    
    for home, away, pred in chunk:
        msg += f"⚽ <b>{home} vs {away}</b>\n"
        top_scores = pred.get('top_scores', [])[:3]
        if not top_scores:
            msg += "  No score data available.\n"
        else:
            for score, prob in top_scores:
                msg += f"  • <b>{score}</b> ({prob}%)\n"
        msg += "➖➖➖➖➖➖➖➖\n"
        
    nav = []
    if page > 1: nav.append(InlineKeyboardButton("⏪ Previous", callback_data=f"cs_{date_str}_{page-1}"))
    if page < total_pages: nav.append(InlineKeyboardButton("Next ⏩", callback_data=f"cs_{date_str}_{page+1}"))
    
    kb_list = []
    if nav: kb_list.append(nav)
    kb_list.append([InlineKeyboardButton("📋 See All Predictions", callback_data=f"all_{date_str}_1")])
    kb_list.append([InlineKeyboardButton("🔝 Back to Top 3", callback_data=f"scan_{date_str}")])
    kb_list.append([InlineKeyboardButton("🔙 Back to Calendar", callback_data='show_cal')])
    
    return msg, InlineKeyboardMarkup(kb_list)

# --- ADMIN DATABASE UPDATE LOGIC ---
async def update_database_task(update: Update, context: ContextTypes.DEFAULT_TYPE, query):
    await query.edit_message_text("⏳ <b>Updating Database...</b>\nFetching matches from the last 365 days.", parse_mode=ParseMode.HTML)
    end_date = date.today()
    start_date = end_date - timedelta(days=365)
    total_saved = 0
    for league_id in LEAGUES:
        try:
            fixtures = await asyncio.to_thread(fetch_results, league_id, start_date, end_date)
            saved = await asyncio.to_thread(save_results, fixtures)
            total_saved += saved
        except Exception as e:
            print(f"Error updating league {league_id}: {e}")
    msg = f"✅ <b>Database Update Complete!</b>\n\nProcessed <b>{total_saved}</b> new/recent matches."
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data='admin_panel')]])
    await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)

async def list_users(query):
    with get_connection() as conn:
        users = conn.execute("SELECT user_id, role, added_at FROM users").fetchall()
    msg = "👥 <b>Bot Users</b>\n\n"
    for u in users:
        msg += f"ID: <code>{u['user_id']}</code> | Role: {u['role']}\n"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data='admin_panel')]])
    await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)

async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): 
        await update.message.reply_text("⛔ You are not authorized to use this bot.")
        return
    text = update.message.text

    if context.user_data.get('awaiting_admin_password'):
        if update.effective_user.id != TELEGRAM_ALLOWED_USER_ID: return
        if text == ADMIN_PASSWORD:
            context.user_data['is_admin'] = True
            context.user_data['awaiting_admin_password'] = False
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Update Database", callback_data='admin_update_db'), InlineKeyboardButton("👥 Manage Users", callback_data='admin_users')],[InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')]])
            await update.message.reply_text("✅ <b>Login Successful!</b>\n\nWelcome to the Admin Panel.", reply_markup=kb, parse_mode=ParseMode.HTML)
        else:
            await update.message.reply_text("❌ Incorrect password. Please try again.")
        return

    if context.user_data.get('awaiting_user_add_id'):
        try:
            new_id = int(text)
            with get_connection() as conn:
                conn.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (new_id,))
            await update.message.reply_text(f"✅ User <code>{new_id}</code> added successfully.", parse_mode=ParseMode.HTML)
        except ValueError:
            await update.message.reply_text("❌ Invalid ID. Please send a numeric Telegram ID.")
        context.user_data['awaiting_user_add_id'] = False
        return

    if context.user_data.get('awaiting_user_remove_id'):
        try:
            remove_id = int(text)
            if remove_id == TELEGRAM_ALLOWED_USER_ID:
                await update.message.reply_text("❌ You cannot remove the primary admin.")
            else:
                with get_connection() as conn:
                    conn.execute("DELETE FROM users WHERE user_id = ?", (remove_id,))
                await update.message.reply_text(f"✅ User <code>{remove_id}</code> removed.", parse_mode=ParseMode.HTML)
        except ValueError:
            await update.message.reply_text("❌ Invalid ID. Please send a numeric Telegram ID.")
        context.user_data['awaiting_user_remove_id'] = False
        return

    if text == "🔴 Live Matches":
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
        msg = await update.message.reply_text("🔄 Fetching...")
        await msg.edit_text(await fetch_live_msg(), parse_mode=ParseMode.HTML)
    elif text == "📅 Fixtures Calendar":
        await show_calendar(update, context)
    elif text == "🚨 Recent Alerts":
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
        msg = await update.message.reply_text("🔄 Fetching...")
        await msg.edit_text(await fetch_alerts_msg(), parse_mode=ParseMode.HTML)
    elif text == "🟢 Bot Status":
        await update.message.reply_text(await fetch_status_msg(), parse_mode=ParseMode.HTML)
    elif text == "📊 Dashboard":
        await dashboard(update, context)
    elif text == "📖 Help":
        await help_command(update, context)
    else:
        await update.message.reply_text("Unknown command. Please use the menu or /help.")

async def dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    keyboard = [
        [InlineKeyboardButton("📅 Fixtures Calendar", callback_data='show_cal'), InlineKeyboardButton("🔴 Live Matches", callback_data='live')],
        [InlineKeyboardButton("🚨 Recent Alerts", callback_data='alerts'), InlineKeyboardButton("🟢 Bot Status", callback_data='status')],
        [InlineKeyboardButton("🔮 How to Predict", callback_data='predict_help')]
    ]
    if update.effective_user.id == TELEGRAM_ALLOWED_USER_ID:
        keyboard.append([InlineKeyboardButton("🔐 Admin Login", callback_data='admin_login')])
        
    await update.message.reply_text("⚽ <b>LFI BOT Dashboard</b>\nSelect an option:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == 'show_cal':
        await query.edit_message_text("🗓 <b>Select a date to view fixtures:</b>", reply_markup=get_calendar_keyboard(), parse_mode=ParseMode.HTML)
    elif query.data.startswith('cal_'):
        date_str = query.data.replace('cal_', '')
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
        await query.edit_message_text(f"🔄 Fetching fixtures for {date_str}...")
        msg = await fetch_fixtures_for_date(date_str)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔥 Scan Top 3 Bets", callback_data=f"scan_{date_str}")],[InlineKeyboardButton("🔙 Back to Calendar", callback_data='show_cal')]])
        try: await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception: await query.message.reply_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data.startswith('scan_'):
        date_str = query.data.replace('scan_', '')
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
        await query.edit_message_text(f"🔄 Scanning all matches for {date_str}...", parse_mode=ParseMode.HTML)
        msg, kb = await scan_top_3_bets(date_str, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data.startswith('all_'):
        parts = query.data.split('_')
        date_str = parts[1]
        page = int(parts[2])
        msg, kb = await show_all_predictions(date_str, page, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data.startswith('cs_'):
        parts = query.data.split('_')
        date_str = parts[1]
        page = int(parts[2])
        msg, kb = await show_correct_scores(date_str, page, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data == 'admin_login':
        if query.from_user.id != TELEGRAM_ALLOWED_USER_ID:
            await query.answer("⛔ Unauthorized. You are not the bot owner.", show_alert=True)
            return
        if context.user_data.get('is_admin'):
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Update Database", callback_data='admin_update_db'), InlineKeyboardButton("👥 Manage Users", callback_data='admin_users')],[InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')]])
            await query.edit_message_text("✅ <b>Already Logged In as Admin</b>", reply_markup=kb, parse_mode=ParseMode.HTML)
        else:
            if not ADMIN_PASSWORD:
                await query.edit_message_text(
                    "❌ Admin login is unavailable. Set the ADMIN_PASSWORD environment variable."
                )
            else:
                context.user_data['awaiting_admin_password'] = True
                cancel_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel & Back to Dashboard", callback_data='back_dash')]])
                await query.edit_message_text("🔐 <b>Admin Login</b>\n\nPlease enter the admin password (or click Cancel):", reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
    elif query.data == 'admin_panel':
        if context.user_data.get('is_admin'):
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Update Database", callback_data='admin_update_db')],[InlineKeyboardButton("👥 Manage Users", callback_data='admin_users'), InlineKeyboardButton("📋 List Users", callback_data='admin_list_users')],[InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')]])
            await query.edit_message_text("⚙️ <b>Admin Panel</b>\n\nWhat would you like to do?", reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data == 'admin_update_db':
        if context.user_data.get('is_admin'): await update_database_task(update, context, query)
    elif query.data == 'admin_users':
        if context.user_data.get('is_admin'):
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("➕ Add User", callback_data='admin_add_user'), InlineKeyboardButton("➖ Remove User", callback_data='admin_remove_user')],[InlineKeyboardButton("📋 List Users", callback_data='admin_list_users')],[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data='admin_panel')]])
            await query.edit_message_text("👥 <b>User Management</b>\n\nManage who can access this bot.", reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data == 'admin_add_user':
        if context.user_data.get('is_admin'):
            context.user_data['awaiting_user_add_id'] = True
            await query.edit_message_text("➕ <b>Add User</b>\n\nPlease send the numeric Telegram ID of the user you want to allow.", parse_mode=ParseMode.HTML)
    elif query.data == 'admin_remove_user':
        if context.user_data.get('is_admin'):
            context.user_data['awaiting_user_remove_id'] = True
            await query.edit_message_text("➖ <b>Remove User</b>\n\nPlease send the numeric Telegram ID of the user you want to remove.", parse_mode=ParseMode.HTML)
    elif query.data == 'admin_list_users':
        if context.user_data.get('is_admin'): await list_users(query)
    elif query.data == 'back_dash':
        keyboard = [[InlineKeyboardButton("📅 Fixtures Calendar", callback_data='show_cal'), InlineKeyboardButton("🔴 Live Matches", callback_data='live')],[InlineKeyboardButton("🚨 Recent Alerts", callback_data='alerts'), InlineKeyboardButton("🟢 Bot Status", callback_data='status')],[InlineKeyboardButton("🔮 How to Predict", callback_data='predict_help')]]
        if query.from_user.id == TELEGRAM_ALLOWED_USER_ID: keyboard.append([InlineKeyboardButton("🔐 Admin Login", callback_data='admin_login')])
        await query.edit_message_text("⚽ <b>LFI BOT Dashboard</b>\nSelect an option:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)
    elif query.data == 'live':
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
        await query.edit_message_text("🔄 Fetching live matches...")
        back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')]])
        await query.edit_message_text(await fetch_live_msg(), reply_markup=back_kb, parse_mode=ParseMode.HTML)
    elif query.data == 'alerts':
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
        await query.edit_message_text("🔄 Fetching recent alerts...")
        back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')]])
        await query.edit_message_text(await fetch_alerts_msg(), reply_markup=back_kb, parse_mode=ParseMode.HTML)
    elif query.data == 'status':
        back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')]])
        await query.edit_message_text(await fetch_status_msg(), reply_markup=back_kb, parse_mode=ParseMode.HTML)
    elif query.data == 'predict_help':
        back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Dashboard", callback_data='back_dash')]])
        await query.edit_message_text("To run a prediction, type:\n<code>/predict HomeTeam AwayTeam</code>", reply_markup=back_kb, parse_mode=ParseMode.HTML)

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    await update.message.reply_text(await fetch_status_msg(), parse_mode=ParseMode.HTML)

async def live_matches(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
    msg = await update.message.reply_text("🔄 Fetching...")
    await msg.edit_text(await fetch_live_msg(), parse_mode=ParseMode.HTML)

async def view_alerts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
    msg = await update.message.reply_text("🔄 Fetching...")
    await msg.edit_text(await fetch_alerts_msg(), parse_mode=ParseMode.HTML)

async def today_fixtures(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    date_str = datetime.now().strftime("%Y-%m-%d")
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
    msg = await update.message.reply_text("🔄 Fetching...")
    await msg.edit_text(await fetch_fixtures_for_date(date_str), parse_mode=ParseMode.HTML)

async def list_teams(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    with get_connection() as conn:
        teams = conn.execute("SELECT home_team AS team FROM matches UNION SELECT away_team FROM matches ORDER BY team").fetchall()
    team_names = [row["team"] for row in teams]
    response = "🏟 <b>Available Teams:</b>\n\n" + ", ".join(team_names[:50]) + "..."
    await update.message.reply_text(response, parse_mode=ParseMode.HTML)

async def analyze_team_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    if not context.args: return await update.message.reply_text("Usage: <code>/analyze TeamName</code>", parse_mode=ParseMode.HTML)
    team_name = " ".join(context.args)
    analysis = await asyncio.to_thread(analyze_team, team_name, 20)
    if not analysis: return await update.message.reply_text(f"❌ No data found for {team_name}.", parse_mode=ParseMode.HTML)
    msg = f"📊 <b>{analysis['team']} - Last {analysis['matches_played']} Matches</b>\n\n"
    msg += f"<b>Form:</b> {analysis['form']} (W:{analysis['wins']} D:{analysis['draws']} L:{analysis['losses']})\n"
    msg += f"<b>Goals:</b> Scored: {analysis['goals_scored']} | Conceded: {analysis['goals_conceded']}\n\n"
    msg += f"<b>Markets:</b>\n🔹 BTTS: {analysis['btts_rate']}%\n🔹 Over 1.5: {analysis['over_15_rate']}%\n🔹 Over 2.5: {analysis['over_25_rate']}%\n"
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

async def predict_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    if len(context.args) < 2: return await update.message.reply_text("Usage: <code>/predict HomeTeam AwayTeam</code>", parse_mode=ParseMode.HTML)
    home, away = context.args[0], context.args[1]
    pred = await asyncio.to_thread(predict_match, home, away)
    if not pred: return await update.message.reply_text(f"❌ Not enough data for {home} or {away}.", parse_mode=ParseMode.HTML)
    fair_15 = round(100 / pred['over_15_prob'], 2) if pred['over_15_prob'] > 0 else 0
    fair_25 = round(100 / pred['over_25_prob'], 2) if pred['over_25_prob'] > 0 else 0
    fair_btts = round(100 / pred['btts_prob'], 2) if pred['btts_prob'] > 0 else 0
    msg = f"🔮 <b>Prediction: {pred['home_team']} vs {pred['away_team']}</b>\n\n"
    msg += f"📈 <b>xG:</b> {pred['home_team']}: {pred['home_xg']} | {pred['away_team']}: {pred['away_xg']}\n\n"
    msg += f"🏆 <b>Result:</b>\nHome: {pred['home_win_prob']}% | Draw: {pred['draw_prob']}% | Away: {pred['away_win_prob']}%\n\n"
    msg += f"⚽ <b>Markets:</b>\nOver 1.5: {pred['over_15_prob']}% (Fair Odds: <b>{fair_15}</b>)\nOver 2.5: {pred['over_25_prob']}% (Fair Odds: <b>{fair_25}</b>)\nBTTS: {pred['btts_prob']}% (Fair Odds: <b>{fair_btts}</b>)\n\n"
    msg += f"🎯 <b>Correct Scores:</b>\n"
    for score, prob in pred.get('top_scores', []):
        msg += f"• Score: <b>{score}</b> | Chance: {prob}%\n"
    msg += f"\n<i>💡 Tip: If bookmaker odds are HIGHER than Fair Odds, it's a Value Bet.</i>"
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

async def h2h_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update): return
    if len(context.args) < 2: return await update.message.reply_text("Usage: <code>/h2h Team1 Team2</code>", parse_mode=ParseMode.HTML)
    team1, team2 = context.args[0], context.args[1]
    matches = await asyncio.to_thread(get_h2h, team1, team2)
    if not matches: return await update.message.reply_text(f"❌ No historical matches found between {team1} and {team2}.", parse_mode=ParseMode.HTML)
    msg = f"⚔️ <b>Head-to-Head: {team1} vs {team2}</b>\n\n"
    team1_wins, team2_wins, draws = 0, 0, 0
    for m in matches:
        date = m['kickoff'].split(' ')[0] if m['kickoff'] else "Unknown"
        home, away = m['home_team'], m['away_team']
        hs, aws = m['home_score'], m['away_score']
        if hs > aws:
            if home.lower() == team1.lower(): team1_wins += 1
            else: team2_wins += 1
        elif aws > hs:
            if away.lower() == team1.lower(): team1_wins += 1
            else: team2_wins += 1
        else: draws += 1
        msg += f"📅 {date} | {m['competition']}\n⚽ {home} {hs} - {aws} {away}\n➖➖➖➖➖➖➖➖\n"
    msg += f"📊 <b>Last {len(matches)} Matches Summary:</b>\n{team1}: {team1_wins} Wins\nDraws: {draws}\n{team2}: {team2_wins} Wins\n"
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

def main():
    initialize_database()
    seed_admin(TELEGRAM_ALLOWED_USER_ID)
    request = HTTPXRequest(connect_timeout=30.0, read_timeout=30.0)
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).request(request).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("dashboard", dashboard))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("teams", list_teams))
    app.add_handler(CommandHandler("analyze", analyze_team_command))
    app.add_handler(CommandHandler("live", live_matches))
    app.add_handler(CommandHandler("alerts", view_alerts))
    app.add_handler(CommandHandler("predict", predict_command))
    app.add_handler(CommandHandler("h2h", h2h_command))
    app.add_handler(CommandHandler("today", today_fixtures))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_handler))
    if app.job_queue:
        app.job_queue.run_repeating(monitor_live_matches, interval=120, first=10)
    print("LFI BOT is running... Live monitoring active.")
    app.run_polling()

if __name__ == "__main__":
    main()
 
 