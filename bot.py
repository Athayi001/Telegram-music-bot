
bot.py
100%
import os
import re
import sqlite3
import time
import uuid

import yt_dlp
from telegram import (
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

TOKEN = os.environ.get("BOT_TOKEN", "")
# Bot owner's Telegram user ID (get it with /id). Only the owner can /gban.
OWNER_ID = int(os.environ.get("OWNER_ID", "0") or 0)
ASSISTANT_USERNAME = os.environ.get("ASSISTANT_USERNAME", "").lstrip("@")
BASE = os.path.dirname(__file__)
DOWNLOAD_DIR = os.path.join(BASE, "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
DB = os.path.join(BASE, "bot.db")
MAX_MB = 45  # Telegram bots can send files up to about 50 MB


def db():
    conn = sqlite3.connect(DB)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS history "
        "(user_id INTEGER, title TEXT, url TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS warnings "
        "(chat_id INTEGER, user_id INTEGER, count INTEGER, "
        "PRIMARY KEY (chat_id, user_id))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS group_settings "
        "(chat_id INTEGER PRIMARY KEY, rules TEXT, welcome TEXT, log_chat_id INTEGER)"
    )
    try:
        conn.execute(
            "ALTER TABLE group_settings ADD COLUMN log_chat_id INTEGER"
        )
    except sqlite3.OperationalError:
        pass
    conn.execute(
        "CREATE TABLE IF NOT EXISTS federations "
        "(fed_id TEXT PRIMARY KEY, name TEXT, owner_id INTEGER)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS fed_chats "
        "(chat_id INTEGER PRIMARY KEY, fed_id TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS fed_admins "
        "(fed_id TEXT, user_id INTEGER, PRIMARY KEY (fed_id, user_id))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS fed_bans "
        "(fed_id TEXT, user_id INTEGER, reason TEXT, "
        "PRIMARY KEY (fed_id, user_id))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS gbans "
        "(user_id INTEGER PRIMARY KEY, reason TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS bot_chats (chat_id INTEGER PRIMARY KEY)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS user_history "
        "(user_id INTEGER, field TEXT, old_value TEXT, new_value TEXT, "
        "at TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS contacts "
        "(user_id INTEGER PRIMARY KEY, phone TEXT, name TEXT, "
        "at TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS user_seen "
        "(user_id INTEGER PRIMARY KEY, name TEXT, username TEXT, "
        "first_seen TEXT DEFAULT CURRENT_TIMESTAMP, "
        "last_seen TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    return conn


def save_history(user_id, title, url):
    conn = db()
    conn.execute(
        "INSERT INTO history (user_id, title, url) VALUES (?, ?, ?)",
        (user_id, title, url),
    )
    conn.commit()
    conn.close()


def get_history(user_id, limit=10):
    conn = db()
    rows = conn.execute(
        "SELECT title, url FROM history WHERE user_id = ? ORDER BY at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    conn.close()
    return rows


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎵 Music Bot\n\n"
        "Send a song name — I will show the top 5 results.\n"
        "Tap one and I send the audio.\n"
        "Or send a YouTube link directly.\n\n"
        "Commands:\n"
        "/history — your recent songs\n"
        "/help — how to use\n"
        "/grouphelp — group management commands\n\n"
        "Only download music you own or have permission to save."
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "1. Send a song name, e.g. Perfect Ed Sheeran\n"
        "2. Tap the result you want\n"
        "3. Choose quality: 128 / 192 / 320 kbps\n"
        "4. I send the MP3\n\n"
        "Or paste a YouTube link to download directly.\n"
        "/history shows your recent songs."
    )


async def history_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = get_history(update.effective_user.id)
    if not rows:
        await update.message.reply_text("No songs yet. Send a song name to start.")
        return
    text = "🕘 Your recent songs:\n\n" + "\n".join(
        f"{i + 1}. {title}" for i, (title, url) in enumerate(rows)
    )
    await update.message.reply_text(text)


def search_songs(query, count=5):
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{count}:{query}", download=False)
    results = []
    for entry in info.get("entries") or []:
        if not entry:
            continue
        duration = entry.get("duration") or 0
        mins, secs = divmod(int(duration), 60)
        results.append(
            {
                "title": entry.get("title") or "Unknown",
                "url": entry.get("url")
                or f"https://www.youtube.com/watch?v={entry.get('id')}",
                "duration": f"{mins}:{secs:02d}" if duration else "",
            }
        )
    return results


def download_audio(url, quality="192"):
    job = uuid.uuid4().hex
    opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(DOWNLOAD_DIR, job + ".%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_MB * 1024 * 1024,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": quality,
            }
        ],
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = re.sub(r'[\\/:*?"<>|]+', "_", info.get("title") or "song")[:80]
        duration = info.get("duration")
    path = os.path.join(DOWNLOAD_DIR, job + ".mp3")
    if not os.path.exists(path):
        matches = [
            os.path.join(DOWNLOAD_DIR, f)
            for f in os.listdir(DOWNLOAD_DIR)
            if f.startswith(job + ".")
        ]
        if not matches:
            raise RuntimeError("Download finished but the audio file was not found.")
        path = matches[0]
    return path, title, duration


async def send_song(message, user_id, url, quality="192"):
    await message.reply_text("⬇️ Downloading, please wait...")
    path = None
    try:
        path, title, duration = download_audio(url, quality)
        with open(path, "rb") as audio:
            await message.reply_audio(
                audio=audio,
                title=title,
                duration=duration,
                caption=f"🎵 {title} ({quality} kbps)",
            )
        save_history(user_id, title, url)
    except Exception as e:
        await message.reply_text(
            "Sorry, I could not download that song.\n"
            "Try another result or song name.\n\n"
            f"Error: {e}"
        )
    finally:
        if path and os.path.exists(path):
            os.remove(path)


async def play_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args).strip()
    if not query:
        await update.message.reply_text("Use: /download song name")
        return
    update.message.text = query
    await music(update, context)


async def music(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = (update.message.text or "").strip()
    if not query:
        await update.message.reply_text("Send me a song name or a YouTube link.")
        return
    if query.startswith("http://") or query.startswith("https://"):
        context.user_data["url"] = query
        await ask_quality(update.message)
        return
    await update.message.reply_text(f"🔎 Searching: {query}")
    try:
        results = search_songs(query)
    except Exception as e:
        await update.message.reply_text(f"Search failed. Try again.\n\nError: {e}")
        return
    if not results:
        await update.message.reply_text("No results found. Try another song name.")
        return
    context.user_data["results"] = results
    buttons = [
        [
            InlineKeyboardButton(
                f"{i + 1}. {r['title'][:45]} {r['duration']}",
                callback_data=f"song:{i}",
            )
        ]
        for i, r in enumerate(results)
    ]
    await update.message.reply_text(
        "Choose a song:", reply_markup=InlineKeyboardMarkup(buttons)
    )


async def ask_quality(message):
    buttons = [
        [
            InlineKeyboardButton("128 kbps", callback_data="quality:128"),
            InlineKeyboardButton("192 kbps", callback_data="quality:192"),
            InlineKeyboardButton("320 kbps", callback_data="quality:320"),
        ]
    ]
    await message.reply_text(
        "Choose quality:", reply_markup=InlineKeyboardMarkup(buttons)
    )


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if data.startswith("song:"):
        index = int(data.split(":", 1)[1])
        results = context.user_data.get("results") or []
        if index >= len(results):
            await query.message.reply_text("That result expired. Search again.")
            return
        context.user_data["url"] = results[index]["url"]
        await ask_quality(query.message)
    elif data.startswith("quality:"):
        quality = data.split(":", 1)[1]
        url = context.user_data.get("url")
        if not url:
            await query.message.reply_text("Search for a song first.")
            return
        await send_song(query.message, update.effective_user.id, url, quality)


# ---------------- Group management ----------------

GROUP_HELP = (
    "👥 Group management commands\n\n"
    "Admin only (reply to a user's message):\n"
    "/ban — ban the user\n"
    "/unban — unban (reply, or /unban <user_id>)\n"
    "/kick — remove the user (they can rejoin)\n"
    "/mute [minutes] — mute, e.g. /mute 60\n"
    "/unmute — remove mute\n"
    "/warn — warn user (3 warnings = ban)\n"
    "/warnings — see warning count\n"
    "/pin — pin the replied message\n"
    "/unpin — unpin\n"
    "/setrules <text> — set group rules\n"
    "/setwelcome <text> — set welcome message\n\n"
    "Everyone:\n"
    "/rules — show group rules\n"
    "/admins — list admins\n"
    "/id — show your user id and chat id\n"
    "/userinfo — user info + name/username changes bot observed (reply)\n"
    "/admincheck — check bot admin rights\n\n"
    "🌐 Federation (like Rose):\n"
    "/newfed <name> — create a federation (private chat)\n"
    "/joinfed <fed_id> — join this group to a federation (group admin)\n"
    "/leavefed — remove this group from its federation (group admin)\n"
    "/fedinfo — federation info for this group\n"
    "/fban — fed-ban user from all federation groups (reply; fed admin)\n"
    "/unfban — remove fed-ban (reply or /unfban <user_id>; fed admin)\n"
    "/fedpromote — make user a federation admin (reply; fed owner)\n"
    "/feddemote — remove federation admin (reply; fed owner)\n\n"
    "🌍 Global ban (bot owner only):\n"
    "/gban — ban user from EVERY group with this bot (reply)\n"
    "/ungban — remove global ban (reply or /ungban <user_id>)\n"
    "/gbanlist — list globally banned users\n\n"
    "Make the bot an admin in the group with ban/delete/pin rights."
)


def remember_chat(chat_id):
    conn = db()
    conn.execute(
        "INSERT OR IGNORE INTO bot_chats (chat_id) VALUES (?)", (chat_id,)
    )
    conn.commit()
    conn.close()


def is_gbanned(user_id):
    conn = db()
    row = conn.execute(
        "SELECT reason FROM gbans WHERE user_id = ?", (user_id,)
    ).fetchone()
    conn.close()
    return row


async def grouphelp_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != ChatType.PRIVATE:
        remember_chat(update.effective_chat.id)
    await update.message.reply_text(GROUP_HELP)


async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        return False
    member = await context.bot.get_chat_member(chat.id, update.effective_user.id)
    return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


async def require_admin(update, context) -> bool:
    if update.effective_chat.type == ChatType.PRIVATE:
        await update.message.reply_text("Use this command inside a group.")
        return False
    if not await is_admin(update, context):
        await update.message.reply_text("Only group admins can use this command.")
        return False
    return True


def target_user(update):
    reply = update.message.reply_to_message
    return reply.from_user if reply else None


async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user's message with /ban.")
        return
    await context.bot.ban_chat_member(update.effective_chat.id, user.id)
    await update.message.reply_text(f"🚫 Banned {user.full_name}.")
    await send_log(context, update.effective_chat.id, f"🚫 Ban\nUser: {user.full_name} ({user.id})\nBy: {update.effective_user.full_name}")


async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    user = target_user(update)
    user_id = user.id if user else None
    if user_id is None and context.args:
        try:
            user_id = int(context.args[0])
        except ValueError:
            user_id = None
    if user_id is None:
        await update.message.reply_text("Reply to the user or use /unban <user_id>.")
        return
    await context.bot.unban_chat_member(
        update.effective_chat.id, user_id, only_if_banned=True
    )
    await update.message.reply_text("✅ User unbanned. They can join again.")


async def kick_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user's message with /kick.")
        return
    await context.bot.ban_chat_member(update.effective_chat.id, user.id)
    await context.bot.unban_chat_member(update.effective_chat.id, user.id)
    await update.message.reply_text(f"👢 Kicked {user.full_name}. They can rejoin.")
    await send_log(context, update.effective_chat.id, f"👢 Kick\nUser: {user.full_name} ({user.id})\nBy: {update.effective_user.full_name}")


async def mute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user with /mute or /mute 60.")
        return
    minutes = 60
    if context.args:
        try:
            minutes = max(1, int(context.args[0]))
        except ValueError:
            pass
    until = int(time.time()) + minutes * 60
    await context.bot.restrict_chat_member(
        update.effective_chat.id,
        user.id,
        permissions=ChatPermissions(can_send_messages=False),
        until_date=until,
    )
    await update.message.reply_text(f"🔇 Muted {user.full_name} for {minutes} minutes.")
    await send_log(context, update.effective_chat.id, f"🔇 Mute {minutes} min\nUser: {user.full_name} ({user.id})\nBy: {update.effective_user.full_name}")


async def unmute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user's message with /unmute.")
        return
    await context.bot.restrict_chat_member(
        update.effective_chat.id,
        user.id,
        permissions=ChatPermissions(
            can_send_messages=True,
            can_send_audios=True,
            can_send_documents=True,
            can_send_photos=True,
            can_send_videos=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
        ),
    )
    await update.message.reply_text(f"🔊 Unmuted {user.full_name}.")


async def warn_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user's message with /warn.")
        return
    conn = db()
    row = conn.execute(
        "SELECT count FROM warnings WHERE chat_id = ? AND user_id = ?",
        (update.effective_chat.id, user.id),
    ).fetchone()
    count = (row[0] if row else 0) + 1
    conn.execute(
        "INSERT OR REPLACE INTO warnings (chat_id, user_id, count) VALUES (?, ?, ?)",
        (update.effective_chat.id, user.id, count),
    )
    conn.commit()
    conn.close()
    if count >= 3:
        await context.bot.ban_chat_member(update.effective_chat.id, user.id)
        await update.message.reply_text(
            f"🚫 {user.full_name} reached 3 warnings and was banned."
        )
    else:
        await update.message.reply_text(
            f"⚠️ Warning {count}/3 for {user.full_name}."
        )


async def warnings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = target_user(update) or update.effective_user
    conn = db()
    row = conn.execute(
        "SELECT count FROM warnings WHERE chat_id = ? AND user_id = ?",
        (update.effective_chat.id, user.id),
    ).fetchone()
    conn.close()
    await update.message.reply_text(
        f"{user.full_name} has {row[0] if row else 0}/3 warnings."
    )


async def pin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    reply = update.message.reply_to_message
    if not reply:
        await update.message.reply_text("Reply to a message with /pin.")
        return
    await context.bot.pin_chat_message(update.effective_chat.id, reply.message_id)
    await update.message.reply_text("📌 Pinned.")


async def unpin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    await context.bot.unpin_chat_message(update.effective_chat.id)
    await update.message.reply_text("📌 Unpinned.")


async def send_log(context, chat_id, text):
    """Send an action log to the group's log channel, if set."""
    log_chat_id = get_setting(chat_id, "log_chat_id")
    if not log_chat_id:
        return
    try:
        await context.bot.send_message(log_chat_id, f"📋 Log\n\n{text}")
    except Exception:
        pass


def get_setting(chat_id, field):
    conn = db()
    row = conn.execute(
        f"SELECT {field} FROM group_settings WHERE chat_id = ?", (chat_id,)
    ).fetchone()
    conn.close()
    return row[0] if row else None


def set_setting(chat_id, field, value):
    conn = db()
    conn.execute(
        "INSERT INTO group_settings (chat_id, rules, welcome) VALUES (?, NULL, NULL) "
        "ON CONFLICT(chat_id) DO NOTHING",
        (chat_id,),
    )
    conn.execute(
        f"UPDATE group_settings SET {field} = ? WHERE chat_id = ?", (value, chat_id)
    )
    conn.commit()
    conn.close()


async def setrules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    text = " ".join(context.args).strip()
    if not text:
        await update.message.reply_text("Use: /setrules Be kind. No spam.")
        return
    set_setting(update.effective_chat.id, "rules", text)
    await update.message.reply_text("✅ Rules saved. Members can see them with /rules.")


async def rules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rules = get_setting(update.effective_chat.id, "rules")
    await update.message.reply_text(
        f"📜 Group rules:\n\n{rules}" if rules else "No rules set yet. Admin: /setrules <text>"
    )


async def setwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    text = " ".join(context.args).strip()
    if not text:
        await update.message.reply_text(
            "Use: /setwelcome Welcome {name}! Please read /rules."
        )
        return
    set_setting(update.effective_chat.id, "welcome", text)
    await update.message.reply_text("✅ Welcome message saved.")


async def welcome_new(update: Update, context: ContextTypes.DEFAULT_TYPE):
    remember_chat(update.effective_chat.id)
    for user in update.message.new_chat_members or []:
        if user.id == context.bot.id:
            await update.message.reply_text(
                "Thanks for adding me! 🎵👥\n\n"
                "Please make me an ADMIN in this group and give me these rights:\n"
                "✅ Delete messages\n"
                "✅ Ban users\n"
                "✅ Pin messages\n"
                "✅ Invite users (optional)\n\n"
                "Group Settings → Administrators → Add Admin → choose me → "
                "tick the rights above.\n\n"
                "Without admin rights, ban/mute/warn/pin will not work.\n"
                "After that, send /admincheck to confirm, and /grouphelp for commands."
            )
            continue
        if is_gbanned(user.id):
            try:
                await context.bot.ban_chat_member(update.effective_chat.id, user.id)
            except Exception:
                pass
            continue
        fed_id = chat_fed(update.effective_chat.id)
        if fed_id:
            conn = db()
            banned = conn.execute(
                "SELECT 1 FROM fed_bans WHERE fed_id = ? AND user_id = ?",
                (fed_id, user.id),
            ).fetchone()
            conn.close()
            if banned:
                try:
                    await context.bot.ban_chat_member(
                        update.effective_chat.id, user.id
                    )
                except Exception:
                    pass
                continue
        template = get_setting(update.effective_chat.id, "welcome")
        text = (
            template.replace("{name}", user.full_name)
            if template
            else f"Welcome {user.full_name}! 🎉 Please read /rules."
        )
        await update.message.reply_text(text)


async def admins_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == ChatType.PRIVATE:
        await update.message.reply_text("Use this command inside a group.")
        return
    admins = await context.bot.get_chat_administrators(update.effective_chat.id)
    text = "👑 Admins:\n\n" + "\n".join(
        f"• {a.user.full_name}" for a in admins
    )
    await update.message.reply_text(text)


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Your user ID: {update.effective_user.id}\n"
        f"Chat ID: {update.effective_chat.id}"
    )


async def admincheck_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == ChatType.PRIVATE:
        await update.message.reply_text("Use /admincheck inside a group.")
        return
    me = await context.bot.get_chat_member(
        update.effective_chat.id, context.bot.id
    )
    if me.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER):
        await update.message.reply_text(
            "❌ I am not an admin yet.\n"
            "Group Settings → Administrators → Add Admin → choose me, "
            "and tick Delete messages, Ban users and Pin messages."
        )
        return
    checks = [
        ("Delete messages", getattr(me, "can_delete_messages", False)),
        ("Ban users", getattr(me, "can_restrict_members", False)),
        ("Pin messages", getattr(me, "can_pin_messages", False)),
    ]
    text = "🤖 My admin rights:\n\n" + "\n".join(
        f"{'✅' if ok else '❌'} {name}" for name, ok in checks
    )
    if not all(ok for _, ok in checks):
        text += "\n\nPlease tick the missing rights in Administrators settings."
    else:
        text += "\n\nAll good — group commands will work. Try /grouphelp."
    await update.message.reply_text(text)


# ---------------- Federation (like Rose) ----------------


def chat_fed(chat_id):
    conn = db()
    row = conn.execute(
        "SELECT fed_id FROM fed_chats WHERE chat_id = ?", (chat_id,)
    ).fetchone()
    conn.close()
    return row[0] if row else None


def fed_row(fed_id):
    conn = db()
    row = conn.execute(
        "SELECT fed_id, name, owner_id FROM federations WHERE fed_id = ?",
        (fed_id,),
    ).fetchone()
    conn.close()
    return row


def is_fed_admin(fed_id, user_id):
    row = fed_row(fed_id)
    if row and row[2] == user_id:
        return True
    conn = db()
    found = conn.execute(
        "SELECT 1 FROM fed_admins WHERE fed_id = ? AND user_id = ?",
        (fed_id, user_id),
    ).fetchone()
    conn.close()
    return bool(found)


async def newfed_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = " ".join(context.args).strip()
    if not name:
        await update.message.reply_text("Use: /newfed My Federation Name")
        return
    fed_id = uuid.uuid4().hex[:12]
    conn = db()
    conn.execute(
        "INSERT INTO federations (fed_id, name, owner_id) VALUES (?, ?, ?)",
        (fed_id, name, update.effective_user.id),
    )
    conn.commit()
    conn.close()
    await update.message.reply_text(
        f"🌐 Federation created: {name}\n\n"
        f"Federation ID: `{fed_id}`\n\n"
        "Keep this ID safe — anyone with it can join groups to your federation.\n"
        "In each group, an admin sends:\n"
        f"/joinfed {fed_id}",
        parse_mode="Markdown",
    )


async def joinfed_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    if not context.args:
        await update.message.reply_text("Use: /joinfed <fed_id>")
        return
    fed_id = context.args[0].strip()
    row = fed_row(fed_id)
    if not row:
        await update.message.reply_text("Federation not found. Check the ID.")
        return
    conn = db()
    conn.execute(
        "INSERT OR REPLACE INTO fed_chats (chat_id, fed_id) VALUES (?, ?)",
        (update.effective_chat.id, fed_id),
    )
    bans = conn.execute(
        "SELECT user_id FROM fed_bans WHERE fed_id = ?", (fed_id,)
    ).fetchall()
    conn.commit()
    conn.close()
    banned = 0
    for (user_id,) in bans:
        try:
            await context.bot.ban_chat_member(update.effective_chat.id, user_id)
            banned += 1
        except Exception:
            pass
    await update.message.reply_text(
        f"🌐 This group joined federation: {row[1]}\n"
        f"Existing fed-banned users banned here: {banned}"
    )


async def leavefed_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    conn = db()
    conn.execute(
        "DELETE FROM fed_chats WHERE chat_id = ?", (update.effective_chat.id,)
    )
    conn.commit()
    conn.close()
    await update.message.reply_text("This group left its federation.")


async def fedinfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fed_id = chat_fed(update.effective_chat.id)
    if not fed_id:
        await update.message.reply_text(
            "This group is not in a federation.\n"
            "Create one with /newfed <name>, then /joinfed <fed_id> here."
        )
        return
    row = fed_row(fed_id)
    conn = db()
    chats = conn.execute(
        "SELECT COUNT(*) FROM fed_chats WHERE fed_id = ?", (fed_id,)
    ).fetchone()[0]
    bans = conn.execute(
        "SELECT COUNT(*) FROM fed_bans WHERE fed_id = ?", (fed_id,)
    ).fetchone()[0]
    conn.close()
    await update.message.reply_text(
        f"🌐 Federation: {row[1]}\n"
        f"ID: `{fed_id}`\n"
        f"Groups: {chats}\n"
        f"Fed-banned users: {bans}",
        parse_mode="Markdown",
    )


async def fban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fed_id = chat_fed(update.effective_chat.id)
    if not fed_id:
        await update.message.reply_text("This group is not in a federation.")
        return
    if not is_fed_admin(fed_id, update.effective_user.id):
        await update.message.reply_text("Only federation admins can /fban.")
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user's message with /fban.")
        return
    reason = " ".join(context.args).strip()
    conn = db()
    conn.execute(
        "INSERT OR REPLACE INTO fed_bans (fed_id, user_id, reason) VALUES (?, ?, ?)",
        (fed_id, user.id, reason),
    )
    chats = conn.execute(
        "SELECT chat_id FROM fed_chats WHERE fed_id = ?", (fed_id,)
    ).fetchall()
    conn.commit()
    conn.close()
    banned = 0
    for (chat_id,) in chats:
        try:
            await context.bot.ban_chat_member(chat_id, user.id)
            banned += 1
        except Exception:
            pass
    await update.message.reply_text(
        f"🌐🚫 Fed-banned {user.full_name} in {banned} group(s)."
        + (f"\nReason: {reason}" if reason else "")
    )


async def unfban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fed_id = chat_fed(update.effective_chat.id)
    if not fed_id:
        await update.message.reply_text("This group is not in a federation.")
        return
    if not is_fed_admin(fed_id, update.effective_user.id):
        await update.message.reply_text("Only federation admins can /unfban.")
        return
    user = target_user(update)
    user_id = user.id if user else None
    if user_id is None and context.args:
        try:
            user_id = int(context.args[0])
        except ValueError:
            user_id = None
    if user_id is None:
        await update.message.reply_text("Reply to the user or use /unfban <user_id>.")
        return
    conn = db()
    conn.execute(
        "DELETE FROM fed_bans WHERE fed_id = ? AND user_id = ?", (fed_id, user_id)
    )
    chats = conn.execute(
        "SELECT chat_id FROM fed_chats WHERE fed_id = ?", (fed_id,)
    ).fetchall()
    conn.commit()
    conn.close()
    for (chat_id,) in chats:
        try:
            await context.bot.unban_chat_member(chat_id, user_id, only_if_banned=True)
        except Exception:
            pass
    await update.message.reply_text("✅ Fed-ban removed.")


async def fedpromote_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fed_id = chat_fed(update.effective_chat.id)
    row = fed_row(fed_id) if fed_id else None
    if not row:
        await update.message.reply_text("This group is not in a federation.")
        return
    if row[2] != update.effective_user.id:
        await update.message.reply_text("Only the federation owner can promote.")
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user with /fedpromote.")
        return
    conn = db()
    conn.execute(
        "INSERT OR IGNORE INTO fed_admins (fed_id, user_id) VALUES (?, ?)",
        (fed_id, user.id),
    )
    conn.commit()
    conn.close()
    await update.message.reply_text(f"🌐 {user.full_name} is now a federation admin.")


async def feddemote_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fed_id = chat_fed(update.effective_chat.id)
    row = fed_row(fed_id) if fed_id else None
    if not row:
        await update.message.reply_text("This group is not in a federation.")
        return
    if row[2] != update.effective_user.id:
        await update.message.reply_text("Only the federation owner can demote.")
        return
    user = target_user(update)
    if not user:
        await update.message.reply_text("Reply to the user with /feddemote.")
        return
    conn = db()
    conn.execute(
        "DELETE FROM fed_admins WHERE fed_id = ? AND user_id = ?",
        (fed_id, user.id),
    )
    conn.commit()
    conn.close()
    await update.message.reply_text(f"{user.full_name} removed as federation admin.")


# ---------------- Global ban (gban) ----------------


def require_owner(update) -> bool:
    return OWNER_ID != 0 and update.effective_user.id == OWNER_ID


async def gban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_owner(update):
        await update.message.reply_text(
            "Only the bot owner can /gban. "
            "Owner: set OWNER_ID (your ID from /id) and restart the bot."
        )
        return
    user = target_user(update)
    user_id = user.id if user else None
    args = list(context.args)
    if user_id is None and args:
        try:
            user_id = int(args[0])
            args = args[1:]
        except ValueError:
            user_id = None
    if user_id is None:
        await update.message.reply_text(
            "Reply to the user with /gban, or use /gban <user_id> [reason]."
        )
        return
    reason = " ".join(args).strip()
    conn = db()
    conn.execute(
        "INSERT OR REPLACE INTO gbans (user_id, reason) VALUES (?, ?)",
        (user_id, reason),
    )
    chats = conn.execute("SELECT chat_id FROM bot_chats").fetchall()
    conn.commit()
    conn.close()
    banned = 0
    for (chat_id,) in chats:
        try:
            await context.bot.ban_chat_member(chat_id, user_id)
            banned += 1
        except Exception:
            pass
    name = user.full_name if user else str(user_id)
    await update.message.reply_text(
        f"🌍🚫 Globally banned {name} in {banned} known group(s).\n"
        "They will be auto-banned if they join any group with this bot."
        + (f"\nReason: {reason}" if reason else "")
    )


async def ungban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_owner(update):
        await update.message.reply_text("Only the bot owner can /ungban.")
        return
    user = target_user(update)
    user_id = user.id if user else None
    if user_id is None and context.args:
        try:
            user_id = int(context.args[0])
        except ValueError:
            user_id = None
    if user_id is None:
        await update.message.reply_text(
            "Reply to the user or use /ungban <user_id>."
        )
        return
    conn = db()
    conn.execute("DELETE FROM gbans WHERE user_id = ?", (user_id,))
    chats = conn.execute("SELECT chat_id FROM bot_chats").fetchall()
    conn.commit()
    conn.close()
    for (chat_id,) in chats:
        try:
            await context.bot.unban_chat_member(chat_id, user_id, only_if_banned=True)
        except Exception:
            pass
    await update.message.reply_text("✅ Global ban removed.")


async def gbanlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not require_owner(update):
        await update.message.reply_text("Only the bot owner can see /gbanlist.")
        return
    conn = db()
    rows = conn.execute("SELECT user_id, reason FROM gbans").fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("No globally banned users.")
        return
    await update.message.reply_text(
        "🌍 Globally banned:\n\n"
        + "\n".join(
            f"• {user_id}" + (f" — {reason}" if reason else "")
            for user_id, reason in rows
        )
    )


# ---------------- User info / history tracking ----------------
# Telegram Bot API limits: bots CANNOT get a user's phone number,
# account creation date, or name/bio/photo history from before the bot
# first saw the user. This bot records changes it observes from now on.


def track_user(user):
    if not user or user.is_bot:
        return
    conn = db()
    row = conn.execute(
        "SELECT name, username FROM user_seen WHERE user_id = ?", (user.id,)
    ).fetchone()
    name = user.full_name
    username = user.username or ""
    if row is None:
        conn.execute(
            "INSERT INTO user_seen (user_id, name, username) VALUES (?, ?, ?)",
            (user.id, name, username),
        )
    else:
        if row[0] != name:
            conn.execute(
                "INSERT INTO user_history (user_id, field, old_value, new_value) "
                "VALUES (?, 'name', ?, ?)",
                (user.id, row[0], name),
            )
        if (row[1] or "") != username:
            conn.execute(
                "INSERT INTO user_history (user_id, field, old_value, new_value) "
                "VALUES (?, 'username', ?, ?)",
                (user.id, row[1] or "", username),
            )
        conn.execute(
            "UPDATE user_seen SET name = ?, username = ?, "
            "last_seen = CURRENT_TIMESTAMP WHERE user_id = ?",
            (name, username, user.id),
        )
    conn.commit()
    conn.close()


async def track_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user:
        track_user(update.effective_user)
    if update.effective_chat and update.effective_chat.type != ChatType.PRIVATE:
        remember_chat(update.effective_chat.id)


async def userinfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = target_user(update) or update.effective_user
    track_user(user)
    bio = None
    photo_count = None
    try:
        chat = await context.bot.get_chat(user.id)
        bio = chat.bio
    except Exception:
        pass
    try:
        photos = await context.bot.get_user_profile_photos(user.id, limit=1)
        photo_count = photos.total_count
    except Exception:
        pass
    conn = db()
    seen = conn.execute(
        "SELECT first_seen, last_seen FROM user_seen WHERE user_id = ?",
        (user.id,),
    ).fetchone()
    changes = conn.execute(
        "SELECT field, old_value, new_value, at FROM user_history "
        "WHERE user_id = ? ORDER BY at DESC LIMIT 10",
        (user.id,),
    ).fetchall()
    conn.close()
    lines = [
        f"👤 {user.full_name}",
        f"User ID: {user.id}",
        f"Username: @{user.username}" if user.username else "Username: none",
        f"Bio: {bio}" if bio else "Bio: not visible to bot",
        f"Profile photos: {photo_count}"
        if photo_count is not None
        else "Profile photos: not visible",
        f"First seen by bot: {seen[0] if seen else 'now'}",
        f"Last seen by bot: {seen[1] if seen else 'now'}",
        "",
        "Phone number: Telegram does not give phone numbers to bots.",
        "Account created date: Telegram does not give this to bots.",
    ]
    if changes:
        lines.append("\n🕘 Changes this bot observed:")
        for field, old, new, at in changes:
            lines.append(f"• {at} {field}: {old or '(none)'} → {new or '(none)'}")
    else:
        lines.append("\nNo name/username changes observed by this bot yet.")
    await update.message.reply_text("\n".join(lines))


async def register_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != ChatType.PRIVATE:
        await update.message.reply_text(
            "Use /register in private chat with me, not in a group."
        )
        return
    button = KeyboardButton("📱 Share my phone number", request_contact=True)
    await update.message.reply_text(
        "Tap the button below to share your phone number with the bot owner.\n"
        "Only the bot owner can see shared numbers. "
        "You can delete yours anytime with /deletemynumber.",
        reply_markup=ReplyKeyboardMarkup(
            [[button]], resize_keyboard=True, one_time_keyboard=True
        ),
    )


async def contact_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    contact = update.message.contact
    if not contact:
        return
    if contact.user_id != update.effective_user.id:
        await update.message.reply_text(
            "Please share your own number using the /register button.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    conn = db()
    conn.execute(
        "INSERT OR REPLACE INTO contacts (user_id, phone, name) VALUES (?, ?, ?)",
        (contact.user_id, contact.phone_number, update.effective_user.full_name),
    )
    conn.commit()
    conn.close()
    await update.message.reply_text(
        "✅ Thanks, your number is saved. Only the bot owner can see it.\n"
        "Delete it anytime with /deletemynumber.",
        reply_markup=ReplyKeyboardRemove(),
    )


async def deletemynumber_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = db()
    conn.execute(
        "DELETE FROM contacts WHERE user_id = ?", (update.effective_user.id,)
    )
    conn.commit()
    conn.close()
    await update.message.reply_text("🗑️ Your shared number was deleted.")


async def numbers_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Owner only: shared phone numbers are never shown to anyone else.
    if not require_owner(update):
        await update.message.reply_text("Only the bot owner can see shared numbers.")
        return
    conn = db()
    rows = conn.execute(
        "SELECT user_id, phone, name, at FROM contacts ORDER BY at DESC"
    ).fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text(
            "No numbers shared yet. Users share with /register in private chat."
        )
        return
    await update.message.reply_text(
        "📱 Shared numbers (owner only):\n\n"
        + "\n".join(
            f"• {name} ({user_id}): {phone}" for user_id, phone, name, at in rows
        )
    )


async def setlog_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Run inside the log channel/group: /setlog <group_chat_id>
    Or in the group: /setlog <log_channel_id>"""
    if not context.args:
        await update.message.reply_text(
            "How to set logs:\n"
            "1. Create a private channel for logs, add me as admin.\n"
            "2. In your group send: /setlog <log_channel_id>\n"
            "Get IDs with /id. Channel IDs start with -100."
        )
        return
    try:
        log_chat_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Log ID must be a number, e.g. -1001234567890")
        return
    if update.effective_chat.type != ChatType.PRIVATE and not await is_admin(
        update, context
    ):
        await update.message.reply_text("Only group admins can set the log channel.")
        return
    set_setting(update.effective_chat.id, "log_chat_id", log_chat_id)
    await update.message.reply_text(
        f"✅ Log channel set to {log_chat_id}.\n"
        "Ban/kick/mute/warn actions will be logged there. "
        "Make sure I am admin in that channel."
    )
    await send_log(
        context,
        update.effective_chat.id,
        f"Logs connected for group {update.effective_chat.title or update.effective_chat.id}.",
    )


async def removelog_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_admin(update, context):
        return
    set_setting(update.effective_chat.id, "log_chat_id", None)
    await update.message.reply_text("Log channel removed for this group.")


async def welcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show current welcome message. Set it with /setwelcome <text>."""
    template = get_setting(update.effective_chat.id, "welcome")
    if template:
        await update.message.reply_text(
            f"Current welcome message:\n\n{template}\n\n"
            "Change it: /setwelcome Welcome {name}! Please read /rules."
        )
    else:
        await update.message.reply_text(
            "No custom welcome set. Default is used.\n"
            "Set one: /setwelcome Welcome {name}! Please read /rules."
        )




async def inviteassistant_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Invite Alicia Assistant account to this group.
    Bots cannot force-add a user account; this sends her profile link
    so a group admin can add her in one tap."""
    if not ASSISTANT_USERNAME:
        await update.message.reply_text(
            "Assistant username not set. Owner: add Railway Variable "
            "ASSISTANT_USERNAME with Alicia Assistant account username "
            "(without @), then redeploy."
        )
        return
    # Check if assistant is already in the group
    try:
        member = await context.bot.get_chat_member(
            update.effective_chat.id, f"@{ASSISTANT_USERNAME}"
        )
        if member.status not in ("left", "kicked"):
            await update.message.reply_text(
                f"✅ Alicia Assistant (@{ASSISTANT_USERNAME}) is already in this group.\n"
                "Start voice chat and send /play song name."
            )
            return
    except Exception:
        pass
    button = InlineKeyboardMarkup(
        [[InlineKeyboardButton(
            "➕ Add Alicia Assistant",
            url=f"https://t.me/{ASSISTANT_USERNAME}?startgroup=true",
        )]]
    )
    await update.message.reply_text(
        f"🎤 Alicia Assistant (@{ASSISTANT_USERNAME}) is not in this group yet.\n"
        "Group admin: tap the button, choose this group, add her, "
        "make her admin, start voice chat, then /play song name.",
        reply_markup=button,
    )


async def ping_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    import time
    start = time.time()
    msg = await update.message.reply_text("🏓 Pinging...")
    ms = int((time.time() - start) * 1000)
    await msg.edit_text(f"🏓 Pong! Alicia is alive ✅\n⏱️ Response: {ms} ms")


def main():
    if not TOKEN:
        raise SystemExit(
            "BOT_TOKEN is missing. Set it first, for example:\n"
            "Windows:  set BOT_TOKEN=your-token-here\n"
            "Then run: python bot.py"
        )
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ping", ping_cmd))
    app.add_handler(CommandHandler(["inviteassistant", "assistant"], inviteassistant_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("history", history_cmd))
    app.add_handler(CommandHandler("grouphelp", grouphelp_cmd))
    app.add_handler(CommandHandler("ban", ban_cmd))
    app.add_handler(CommandHandler("unban", unban_cmd))
    app.add_handler(CommandHandler("kick", kick_cmd))
    app.add_handler(CommandHandler("mute", mute_cmd))
    app.add_handler(CommandHandler("unmute", unmute_cmd))
    app.add_handler(CommandHandler("warn", warn_cmd))
    app.add_handler(CommandHandler("warnings", warnings_cmd))
    app.add_handler(CommandHandler("pin", pin_cmd))
    app.add_handler(CommandHandler("unpin", unpin_cmd))
    app.add_handler(CommandHandler("setrules", setrules_cmd))
    app.add_handler(CommandHandler("rules", rules_cmd))
    app.add_handler(CommandHandler("setwelcome", setwelcome_cmd))
    app.add_handler(CommandHandler("welcome", welcome_cmd))
    app.add_handler(CommandHandler("setlog", setlog_cmd))
    app.add_handler(CommandHandler("removelog", removelog_cmd))
    app.add_handler(CommandHandler("admins", admins_cmd))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CommandHandler("admincheck", admincheck_cmd))
    app.add_handler(CommandHandler("newfed", newfed_cmd))
    app.add_handler(CommandHandler("joinfed", joinfed_cmd))
    app.add_handler(CommandHandler("leavefed", leavefed_cmd))
    app.add_handler(CommandHandler("fedinfo", fedinfo_cmd))
    app.add_handler(CommandHandler("fban", fban_cmd))
    app.add_handler(CommandHandler("unfban", unfban_cmd))
    app.add_handler(CommandHandler("fedpromote", fedpromote_cmd))
    app.add_handler(CommandHandler("feddemote", feddemote_cmd))
    app.add_handler(CommandHandler("gban", gban_cmd))
    app.add_handler(CommandHandler("ungban", ungban_cmd))
    app.add_handler(CommandHandler("gbanlist", gbanlist_cmd))
    app.add_handler(CommandHandler("userinfo", userinfo_cmd))
    app.add_handler(CommandHandler("register", register_cmd))
    app.add_handler(CommandHandler("deletemynumber", deletemynumber_cmd))
    app.add_handler(CommandHandler("numbers", numbers_cmd))
    app.add_handler(MessageHandler(filters.CONTACT, contact_received))
    app.add_handler(
        MessageHandler(filters.ALL, track_message), group=-1
    )
    app.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new)
    )
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(CommandHandler(["download", "song"], play_cmd))
    # Plain text song search only in private chat; in groups use /play
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, music
        )
    )
    print("Music bot is running. Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    main()
Displaying bot.py. 
