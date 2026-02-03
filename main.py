import telebot
from telebot import types
import sqlite3
import time
import threading
import os
from fastapi import FastAPI
import uvicorn

# --- 🔥 CONFIGURATION ---
API_TOKEN = 'YOUR_BOT_TOKEN_HERE' 
ADMIN_ID = 8186955396
DB_PATH = 'nexus_final.db'

bot = telebot.TeleBot(API_TOKEN, parse_mode="HTML")
app = FastAPI()

# --- 🗄️ DATABASE SYSTEM ---
def init_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, name TEXT, balance REAL DEFAULT 0.0, 
        ref_id INTEGER, ref_count INTEGER DEFAULT 0, total_withdrawn REAL DEFAULT 0.0,
        wallet TEXT DEFAULT 'Not Set', join_date TEXT, last_bonus TEXT, banned INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS channels (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, url TEXT, chat_id TEXT)''')
    
    defaults = {"bonus": "0.10", "min_wd": "0.50", "ref_bonus": "0.20", "maint": "False"}
    for k, v in defaults.items():
        c.execute("INSERT OR IGNORE INTO config (key, value) VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()

init_db()

# --- 🛠️ HELPERS (SAME AS BEFORE) ---
def get_user(uid):
    conn = sqlite3.connect(DB_PATH); row = conn.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone(); conn.close()
    return row

def get_conf(key):
    conn = sqlite3.connect(DB_PATH); res = conn.execute("SELECT value FROM config WHERE key=?", (key,)).fetchone(); conn.close()
    return res[0] if res else "0"

def is_joined(uid):
    if uid == ADMIN_ID: return True
    conn = sqlite3.connect(DB_PATH); chans = conn.execute("SELECT chat_id FROM channels").fetchall(); conn.close()
    for ch in chans:
        try:
            stat = bot.get_chat_member(ch[0], uid).status
            if stat in ['left', 'kicked', 'restricted']: return False
        except: continue
    return True

# --- 🏠 START ---
@bot.message_handler(commands=['start'])
def start(message):
    uid = message.from_user.id
    if get_conf("maint") == "True" and uid != ADMIN_ID:
        return bot.send_message(uid, "🚧 <b>Bot is under Maintenance.</b>")

    user = get_user(uid)
    if not user:
        ref_id = None
        args = message.text.split()
        if len(args) > 1 and args[1].isdigit() and int(args[1]) != uid: ref_id = int(args[1])
        conn = sqlite3.connect(DB_PATH)
        conn.execute("INSERT INTO users (user_id, name, ref_id, join_date) VALUES (?, ?, ?, ?)", 
                     (uid, message.from_user.first_name, ref_id, time.strftime("%Y-%m-%d")))
        conn.commit(); conn.close()
    
    if user and user[9] == 1: return bot.send_message(uid, "🚫 <b>You are Banned.</b>")
    
    if is_joined(uid): main_menu(message)
    else: send_join_page(message)

def send_join_page(message):
    conn = sqlite3.connect(DB_PATH); chans = conn.execute("SELECT name, url FROM channels").fetchall(); conn.close()
    markup = types.InlineKeyboardMarkup(row_width=1)
    for c in chans: markup.add(types.InlineKeyboardButton(f"👉 Join {c[0]}", url=c[1]))
    markup.add(types.InlineKeyboardButton("✅ Verify Join", callback_data="verify"))
    bot.send_message(message.chat.id, "🛑 <b>Join all channels to continue:</b>", reply_markup=markup)

def main_menu(message):
    uid = message.chat.id
    user = get_user(uid)
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(types.InlineKeyboardButton("🎁 Bonus", callback_data="bonus"),
               types.InlineKeyboardButton("👥 Invite", callback_data="invite"),
               types.InlineKeyboardButton("💰 Wallet", callback_data="wallet"),
               types.InlineKeyboardButton("🏦 Withdraw", callback_data="withdraw"),
               types.InlineKeyboardButton("📊 Stats", callback_data="user_stats"),
               types.InlineKeyboardButton("🏆 Leaderboard", callback_data="top_users"))
    if uid == ADMIN_ID: markup.add(types.InlineKeyboardButton("👑 ADMIN PANEL", callback_data="admin_main"))
    
    bot.send_message(uid, f"👋 <b>Welcome!</b>\n💰 Balance: <b>${user[2]:.4f}</b>", reply_markup=markup)

# --- 🎮 CALLBACKS (FULL LOGIC) ---
@bot.callback_query_handler(func=lambda call: True)
def callback_logic(call):
    uid = call.from_user.id
    user = get_user(uid)
    
    if call.data == "verify":
        if is_joined(uid):
            bot.delete_message(uid, call.message.message_id)
            if user and user[3]: 
                bonus = float(get_conf("ref_bonus"))
                conn = sqlite3.connect(DB_PATH)
                conn.execute("UPDATE users SET balance=balance+?, ref_count=ref_count+1 WHERE user_id=?", (bonus, user[3]))
                conn.commit(); conn.close()
                try: bot.send_message(user[3], f"🎉 <b>New Ref Verified!</b> +${bonus}")
                except: pass
            main_menu(call.message)
        else: bot.answer_callback_query(call.id, "❌ Join all first!", show_alert=True)

    elif call.data == "bonus":
        today = time.strftime("%Y-%m-%d")
        if user[8] == today: bot.answer_callback_query(call.id, "⏳ Come back tomorrow!", show_alert=True)
        else:
            amt = float(get_conf("bonus"))
            conn = sqlite3.connect(DB_PATH); conn.execute("UPDATE users SET balance=balance+?, last_bonus=? WHERE user_id=?", (amt, today, uid)); conn.commit(); conn.close()
            bot.answer_callback_query(call.id, f"✅ +${amt} Bonus!", show_alert=True)
            main_menu(call.message)

    elif call.data == "top_users":
        conn = sqlite3.connect(DB_PATH)
        top = conn.execute("SELECT name, balance FROM users ORDER BY balance DESC LIMIT 10").fetchall()
        conn.close()
        msg = "🏆 <b>TOP 10 RICH LIST</b> 🏆\n\n"
        for i, u in enumerate(top):
            msg += f"{i+1}. {u[0]} - <b>${u[1]:.2f}</b>\n"
        bot.send_message(uid, msg)

    elif call.data == "user_stats":
        conn = sqlite3.connect(DB_PATH)
        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        payouts = conn.execute("SELECT SUM(total_withdrawn) FROM users").fetchone()[0] or 0
        conn.close()
        bot.answer_callback_query(call.id, f"👥 Total Users: {total}\n💸 Total Paid: ${payouts:.2f}", show_alert=True)

    elif call.data == "invite":
        link = f"https://t.me/{bot.get_me().username}?start={uid}"
        bot.send_message(uid, f"🚀 <b>Invite & Earn ${get_conf('ref_bonus')}</b>\nLink: <code>{link}</code>")

    elif call.data == "wallet":
        msg = bot.send_message(uid, "✏️ <b>Send your TRX Wallet Address:</b>")
        bot.register_next_step_handler(msg, lambda m: [sqlite3.connect(DB_PATH).execute("UPDATE users SET wallet=? WHERE user_id=?", (m.text, uid)).connection.commit(), bot.send_message(uid, "✅ Wallet Saved!")])

    elif call.data == "withdraw":
        min_wd = float(get_conf("min_wd"))
        if user[2] < min_wd: bot.answer_callback_query(call.id, f"⚠️ Min: ${min_wd}", show_alert=True)
        elif user[6] == "Not Set": bot.answer_callback_query(call.id, "⚠️ Set Wallet First!", show_alert=True)
        else:
            msg = bot.send_message(uid, f"💵 <b>Enter Amount:</b> (Max: ${user[2]})")
            bot.register_next_step_handler(msg, process_wd)

    elif call.data == "admin_main" and uid == ADMIN_ID:
        admin_panel(call.message)
    elif call.data == "adm_maint" and uid == ADMIN_ID:
        new_val = "True" if get_conf("maint") == "False" else "False"
        sqlite3.connect(DB_PATH).execute("UPDATE config SET value=? WHERE key='maint'", (new_val,)).connection.commit()
        admin_panel(call.message)
    elif call.data == "adm_add_ch" and uid == ADMIN_ID:
        msg = bot.send_message(uid, "Enter Name | Link | @ID\nExample: News | https://t.me/xx | @xx")
        bot.register_next_step_handler(msg, add_ch_db)

def process_wd(message):
    try:
        amt = float(message.text); uid = message.chat.id; user = get_user(uid)
        if amt > user[2] or amt < float(get_conf("min_wd")): return bot.send_message(uid, "❌ Invalid Amount.")
        conn = sqlite3.connect(DB_PATH); conn.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (amt, uid)); conn.commit(); conn.close()
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("✅ PAY", callback_data=f"ap_{uid}_{amt}"), types.InlineKeyboardButton("❌ REFUND", callback_data=f"rj_{uid}_{amt}"))
        bot.send_message(ADMIN_ID, f"🔔 <b>Withdraw Request:</b>\nUser: {uid}\nAmt: ${amt}\nWallet: {user[6]}", reply_markup=markup)
        bot.send_message(uid, "⏳ Request Sent to Admin.")
    except: pass

def admin_panel(message):
    m_stat = "✅ ON" if get_conf("maint") == "True" else "❌ OFF"
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(types.InlineKeyboardButton("📢 Add Channel", callback_data="adm_add_ch"),
               types.InlineKeyboardButton(f"🛠 Maint: {m_stat}", callback_data="adm_maint"),
               types.InlineKeyboardButton("📡 Broadcast", callback_data="adm_bc"),
               types.InlineKeyboardButton("⚙️ Settings", callback_data="adm_set"))
    if isinstance(message, types.Message): bot.send_message(ADMIN_ID, "👑 <b>Admin Control</b>", reply_markup=markup)
    else: bot.edit_message_text("👑 <b>Admin Control</b>", ADMIN_ID, message.message_id, reply_markup=markup)

def add_ch_db(message):
    try:
        n, l, i = message.text.split("|")
        conn = sqlite3.connect(DB_PATH); conn.execute("INSERT INTO channels (name, url, chat_id) VALUES (?,?,?)", (n.strip(), l.strip(), i.strip())); conn.commit(); conn.close()
        bot.send_message(ADMIN_ID, "✅ Channel Added!")
    except: bot.send_message(ADMIN_ID, "❌ Format: Name | Link | @ID")

@bot.callback_query_handler(func=lambda c: c.data == "adm_bc")
def bc_call(call):
    msg = bot.send_message(ADMIN_ID, "📢 Send any message to Broadcast:")
    bot.register_next_step_handler(msg, bc_finish)

def bc_finish(message):
    conn = sqlite3.connect(DB_PATH); users = conn.execute("SELECT user_id FROM users").fetchall(); conn.close()
    bot.send_message(ADMIN_ID, f"🚀 Sending to {len(users)} users...")
    def run():
        for u in users:
            try: bot.copy_message(u[0], ADMIN_ID, message.message_id); time.sleep(0.05)
            except: pass
        bot.send_message(ADMIN_ID, "✅ Broadcast Done.")
    threading.Thread(target=run).start()

@bot.callback_query_handler(func=lambda c: c.data.startswith(("ap_", "rj_")))
def pay_action(call):
    act, uid, amt = call.data.split("_"); uid, amt = int(uid), float(amt)
    bot.delete_message(ADMIN_ID, call.message.message_id)
    if act == "ap":
        bot.send_message(uid, f"✅ <b>Withdraw Paid!</b>\nAmount: ${amt}")
        conn = sqlite3.connect(DB_PATH); conn.execute("UPDATE users SET total_withdrawn=total_withdrawn+? WHERE user_id=?", (amt, uid)); conn.commit(); conn.close()
    else:
        sqlite3.connect(DB_PATH).execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amt, uid)).connection.commit()
        bot.send_message(uid, f"❌ <b>Withdraw Refunded.</b>")

@bot.message_handler(commands=['ban'])
def ban_u(m):
    if m.from_user.id == ADMIN_ID:
        target = m.text.split()[1]
        sqlite3.connect(DB_PATH).execute("UPDATE users SET banned=1 WHERE user_id=?", (target,)).connection.commit()
        bot.reply_to(m, f"🚫 User {target} Banned.")

@bot.message_handler(commands=['addbal'])
def add_b(m):
    if m.from_user.id == ADMIN_ID:
        u, a = m.text.split()[1], m.text.split()[2]
        sqlite3.connect(DB_PATH).execute("UPDATE users SET balance=balance+? WHERE user_id=?", (a, u)).connection.commit()
        bot.reply_to(m, f"✅ Added ${a} to {u}")

# --- 🌐 FASTAPI SERVER ROUTE ---
@app.get("/")
def home():
    return {"status": "Bot Running"}

# --- 🔥 RUNNER ---
if __name__ == "__main__":
    print("--- NEXUS FASTAPI CORE ONLINE ---")
    
    # বট থ্রেডে রান হবে
    threading.Thread(target=bot.infinity_polling, kwargs={'skip_pending': True}).start()
    
    # FastAPI সার্ভার রান হবে
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
