from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters
from telegram.constants import ParseMode, ChatAction
from telegram.request import HTTPXRequest
import asyncio
from datetime import datetime, timedelta

from .config import TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_USER_ID, ADMIN_PASSWORD
from .database import initialize_database, get_connection, seed_admin
from .team_analysis import analyze_team
from .sportmonks import get_live_fixtures, extract_teams, extract_scores, get_fixtures, get_real_date
from .alerts import monitor_live_matches
from .prediction_engine import predict_match
from .h2h import get_h2h
from .results_tracker import fetch_results, save_results, LEAGUES

async def check_access(update: Update):
    user_id = update.effective_user.id
    with get_connection() as conn:
        user = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not user:
            conn.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
            conn.commit()
    return True

def is_premium(user_id):
    with get_connection() as conn:
        user = conn.execute("SELECT is_premium, premium_expires_at FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if user and user['is_premium'] == 1:
            if user['premium_expires_at']:
                expires = datetime.strptime(user['premium_expires_at'], "%Y-%m-%d %H:%M:%S")
                if expires > datetime.now():
                    return True
    return False

def get_main_menu():
    keyboard = [
        [KeyboardButton("🔴 Live Matches"), KeyboardButton("📅 Fixtures Calendar")],
        [KeyboardButton("🔥 Value Bets"), KeyboardButton("🚨 Recent Alerts")],
        [KeyboardButton("📊 Dashboard"), KeyboardButton("📖 Help")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await check_access(update)
    await update.message.reply_text("⚽ Welcome to LFI BOT!\n\nUse the menu below to navigate.", reply_markup=get_main_menu())

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await check_access(update)
    text = (
        "📖 <b>LFI BOT Commands</b>\n\n"
        "/start - Show the main menu\n/status - Check bot status\n"
        "/predict &lt;home&gt; &lt;away&gt; - Predict probabilities\n/h2h &lt;team1&gt; &lt;team2&gt; - Head-to-Head history\n"
        "/today - Get today's fixtures\n/live - Get live matches"
    )
    await update.message.reply_text(text, reply_markup=get_main_menu(), parse_mode=ParseMode.HTML)

def get_calendar_keyboard():
    keyboard = []
    today = get_real_date()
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
    await update.message.reply_text("🗓 <b>Select a date to view fixtures:</b>", reply_markup=get_calendar_keyboard(), parse_mode=ParseMode.HTML)

# --- DATA FETCHERS ---
async def fetch_status_msg():
    with get_connection() as conn:
        match_count = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        team_count = conn.execute("SELECT COUNT(DISTINCT home_team) FROM matches").fetchone()[0]
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return f"🟢 <b>LFI BOT is online.</b>\n\nTotal Matches: {match_count}\nTotal Teams: {team_count}\nTotal Users: {user_count}"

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

# --- VALUE SCANNER & PREMIUM LOGIC ---
async def scan_value_bets(date_str, context):
    try:
        fixtures = await asyncio.to_thread(get_fixtures, date_str)
        if not fixtures: return f"😴 No matches scheduled for <b>{date_str}</b>.", None
        all_bets = []
        all_matches_data = []
        for f in fixtures:
            home, away = extract_teams(f)
            if not home or not away: continue
            pred = await asyncio.to_thread(predict_match, home, away)
            if not pred: continue
            
            all_matches_data.append((home, away, pred))
            
            markets = {
                "Over 1.5 Goals": pred['over_15_prob'], 
                "Over 2.5 Goals": pred['over_25_prob'], 
                "BTTS": pred['btts_prob']
            }
            for market_name, prob in markets.items():
                if prob >= 60.0:
                    all_bets.append({
                        "match": f"{home} vs {away}", "market": market_name, "prob": prob, 
                        "odds": round(100 / prob, 2) if prob > 0 else 0
                    })
                
        if not all_bets: return f"❌ No high-probability value bets found for {date_str}.", None
        
        all_bets.sort(key=lambda x: x["prob"], reverse=True)
        context.user_data[f"top_bets_{date_str}"] = all_bets[:10]
        context.user_data[f"preds_{date_str}"] = all_matches_data
        
        return await format_bets_msg(date_str, 3, context)
    except Exception as e: return f"⚠️ Error scanning: {str(e)}", None

async def format_bets_msg(date_str, limit, context):
    all_bets = context.user_data.get(f"top_bets_{date_str}", [])
    user_id = context._user_id
    premium = is_premium(user_id)

    if not premium and limit > 3:
        msg = "🔒 <b>Premium Required</b>\n\nYou need a Premium subscription to view the Top 5 and Top 10 mixed selections.\nContact the admin to upgrade."
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data=f"scan_{date_str}")]])
        return msg, kb

    display_bets = all_bets[:limit]
    msg = f"🔥 <b>Top {limit} Value Bets for {date_str}</b>\n\n"
    for i, bet in enumerate(display_bets, 1):
        msg += f"{i}️⃣ <b>{bet['match']}</b>\nMarket: {bet['market']}\nProbability: {bet['prob']}%\nFair Odds: <b>{bet['odds']}</b>\n➖➖➖➖➖➖➖➖\n"
    msg += "<i>💡 Tip: If bookmaker odds are HIGHER than Fair Odds, it's a Value Bet.</i>"
    
    kb_list = []
    if premium:
        nav = []
        if limit > 3: nav.append(InlineKeyboardButton("Top 3", callback_data=f"scan_{date_str}"))
        if limit != 5: nav.append(InlineKeyboardButton("Top 5", callback_data=f"top5_{date_str}"))
        if limit != 10: nav.append(InlineKeyboardButton("Top 10", callback_data=f"top10_{date_str}"))
        if nav: kb_list.append(nav)
    else:
        kb_list.append([InlineKeyboardButton("🔒 Unlock Top 5 & 10 (Premium)", callback_data="premium_info")])

    # See All Predictions is now a Premium feature
    kb_list.append([InlineKeyboardButton("📋 See All Predictions (Premium)", callback_data=f"all_{date_str}_1")])
    kb_list.append([InlineKeyboardButton("🔙 Back to Calendar", callback_data='show_cal')])
    return msg, InlineKeyboardMarkup(kb_list)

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
        markets = {"Over 1.5": pred['over_15_prob'], "Over 2.5": pred['over_25_prob'], "BTTS": pred['btts_prob']}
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

# --- MENU HANDLERS ---
async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await check_access(update)
    text = update.message.text

    if context.user_data.get('awaiting_premium_id'):
        try:
            target_id = int(text)
            context.user_data['target_premium_id'] = target_id
            context.user_data['awaiting_premium_id'] = False
            context.user_data['awaiting_premium_days'] = True
            await update.message.reply_text(f"Enter the number of days to grant premium access to <code>{target_id}</code>:", parse_mode=ParseMode.HTML)
        except ValueError:
            await update.message.reply_text("❌ Invalid ID. Please send a numeric Telegram ID.")
        return

    if context.user_data.get('awaiting_premium_days'):
        try:
            days = int(text)
            target_id = context.user_data['target_premium_id']
            expires_at = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
            with get_connection() as conn:
                conn.execute("UPDATE users SET is_premium = 1, premium_expires_at = ? WHERE user_id = ?", (expires_at, target_id))
                conn.commit()
            await update.message.reply_text(f"✅ User <code>{target_id}</code> is now Premium until {expires_at}.", parse_mode=ParseMode.HTML)
        except ValueError:
            await update.message.reply_text("❌ Invalid number. Please send a number of days.")
        context.user_data['awaiting_premium_days'] = False
        return

    if text == "🔴 Live Matches":
        msg = await update.message.reply_text("🔄 Fetching...")
        await msg.edit_text(await fetch_live_msg(), parse_mode=ParseMode.HTML)
    elif text == "📅 Fixtures Calendar":
        await show_calendar(update, context)
    elif text == "🔥 Value Bets":
        date_str = get_real_date().isoformat()
        msg = await update.message.reply_text("🔄 Scanning for Value Bets...")
        res, kb = await scan_value_bets(date_str, context)
        await msg.edit_text(res, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif text == "🚨 Recent Alerts":
        msg = await update.message.reply_text("🔄 Fetching...")
        with get_connection() as conn:
            alerts = conn.execute("SELECT a.market, a.odds, a.created_at, m.home_team, m.away_team FROM alerts a JOIN matches m ON a.match_id = m.id ORDER BY a.id DESC LIMIT 10").fetchall()
        msg_text = "📭 No alerts yet." if not alerts else "🚨 <b>Alerts</b>\n\n" + "".join([f"⚽ {a['home_team']} vs {a['away_team']}\n{a['market']} | Odds: {a['odds']}\n➖➖➖\n" for a in alerts])
        await msg.edit_text(msg_text[:4000], parse_mode=ParseMode.HTML)
    elif text == "🟢 Bot Status":
        await update.message.reply_text(await fetch_status_msg(), parse_mode=ParseMode.HTML)
    elif text == "📊 Dashboard":
        await dashboard(update, context)
    elif text == "📖 Help":
        await help_command(update, context)

async def dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📅 Fixtures Calendar", callback_data='show_cal'), InlineKeyboardButton("🔥 Scan Today", callback_data='scan_today')],
        [InlineKeyboardButton("🟢 Bot Status", callback_data='status')],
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
    elif query.data == 'scan_today':
        date_str = get_real_date().isoformat()
        await query.edit_message_text(f"🔄 Scanning today's matches...")
        msg, kb = await scan_value_bets(date_str, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data.startswith('cal_'):
        date_str = query.data.replace('cal_', '')
        await query.edit_message_text(f"🔄 Fetching fixtures for {date_str}...")
        try:
            fixtures = await asyncio.to_thread(get_fixtures, date_str)
            msg = f"📅 <b>Fixtures for {date_str} ({len(fixtures)})</b>\n\n"
            for f in fixtures[:10]:
                h, a = extract_teams(f)
                msg += f"⚽ {h} vs {a}\n"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔥 Scan Top 3", callback_data=f"scan_{date_str}")],[InlineKeyboardButton("🔙 Back", callback_data='show_cal')]])
            await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception as e:
            await query.edit_message_text(f"Error: {e}")
    elif query.data.startswith('scan_'):
        date_str = query.data.replace('scan_', '')
        await query.edit_message_text(f"🔄 Scanning for value bets...")
        msg, kb = await scan_value_bets(date_str, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data.startswith('top5_'):
        date_str = query.data.replace('top5_', '')
        msg, kb = await format_bets_msg(date_str, 5, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data.startswith('top10_'):
        date_str = query.data.replace('top10_', '')
        msg, kb = await format_bets_msg(date_str, 10, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data.startswith('all_'):
        if not is_premium(query.from_user.id):
            await query.answer("🔒 Premium Required! Subscribe to view all predictions.", show_alert=True)
            return
        parts = query.data.split('_')
        date_str = parts[1]
        page = int(parts[2])
        msg, kb = await show_all_predictions(date_str, page, context)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif query.data == 'premium_info':
        await query.answer("Contact @YourUsername to subscribe to Premium!", show_alert=True)
    elif query.data == 'status':
        await query.edit_message_text(await fetch_status_msg(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='back_dash')]]), parse_mode=ParseMode.HTML)
    elif query.data == 'admin_login':
        if query.from_user.id != TELEGRAM_ALLOWED_USER_ID: return
        context.user_data['awaiting_admin_password'] = True
        await query.edit_message_text("🔐 Enter admin password:")
    elif query.data == 'admin_premium':
        if query.from_user.id != TELEGRAM_ALLOWED_USER_ID: return
        context.user_data['awaiting_premium_id'] = True
        await query.edit_message_text("⭐ <b>Grant Premium</b>\n\nSend the Telegram ID of the user:")
    elif query.data == 'back_dash':
        keyboard = [[InlineKeyboardButton("📅 Calendar", callback_data='show_cal'), InlineKeyboardButton("🔥 Scan Today", callback_data='scan_today')],[InlineKeyboardButton("🟢 Status", callback_data='status')]]
        if query.from_user.id == TELEGRAM_ALLOWED_USER_ID: keyboard.append([InlineKeyboardButton("🔐 Admin", callback_data='admin_login')])
        await query.edit_message_text("⚽ <b>Dashboard</b>", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

def main():
    initialize_database()
    seed_admin(TELEGRAM_ALLOWED_USER_ID)
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).request(HTTPXRequest(connect_timeout=30.0, read_timeout=30.0)).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("dashboard", dashboard))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_handler))
    if app.job_queue:
        app.job_queue.run_repeating(monitor_live_matches, interval=120, first=10)
    print("LFI BOT is running...")
    app.run_polling()
