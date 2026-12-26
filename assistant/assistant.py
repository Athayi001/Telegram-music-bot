"""
Alicia Assistant - voice chat player (userbot).

Telegram bots cannot join voice chats. A normal Telegram *account*
(the assistant) joins the voice chat and plays the song.
The main bot (@aliciaxmusicbot) handles commands/management;
this assistant account sings in voice chat.

Commands in group (any member):
  /play <song name or YouTube link>
  /pause  /resume  /stop  /vcskip (stop = leave)

Environment variables (Railway Variables, never GitHub):
  API_ID          from https://my.telegram.org
  API_HASH        from https://my.telegram.org
  SESSION_STRING  Pyrogram session string for the assistant account.
                  Treat it like a password. Never share it.

Use a separate Telegram account for the assistant, not your main account.
Automated user accounts can be limited/banned by Telegram if abused.
Only play music you own or have permission to play.
"""

import asyncio
import os
import subprocess
import time
import uuid

import yt_dlp
from pyrogram import Client, filters
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream

API_ID = int(os.environ.get("API_ID", "0") or 0)
API_HASH = os.environ.get("API_HASH", "")
SESSION_STRING = os.environ.get("SESSION_STRING", "")

DOWNLOAD_DIR = os.path.join(os.path.dirname(__file__), "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

if not API_ID or not API_HASH or not SESSION_STRING:
    raise SystemExit(
        "Missing API_ID, API_HASH or SESSION_STRING. "
        "Set them in Railway Variables (never in GitHub)."
    )

app = Client(
    "alicia_assistant",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=SESSION_STRING,
)
calls = PyTgCalls(app)


def download_audio(query: str) -> tuple[str, str]:
    job = uuid.uuid4().hex
    is_link = query.startswith("http://") or query.startswith("https://")
    target = query if is_link else f"ytsearch1:{query}"
    opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(DOWNLOAD_DIR, job + ".%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=True)
        if info.get("entries"):
            info = info["entries"][0]
        title = info.get("title") or "song"
    path = os.path.join(DOWNLOAD_DIR, job + ".mp3")
    if not os.path.exists(path):
        matches = [
            os.path.join(DOWNLOAD_DIR, f)
            for f in os.listdir(DOWNLOAD_DIR)
            if f.startswith(job + ".")
        ]
        if not matches:
            raise RuntimeError("Audio file not found after download.")
        path = matches[0]
    return path, title


queues = {}  # chat_id -> list of (path, title)
now_playing = {}  # chat_id -> title
current_file = {}  # chat_id -> (path, title, started_at, offset_seconds)


async def play_next(chat_id):
    queue = queues.get(chat_id) or []
    if not queue:
        now_playing.pop(chat_id, None)
        return None
    path, title = queue.pop(0)
    await calls.play(chat_id, MediaStream(path))
    now_playing[chat_id] = title
    current_file[chat_id] = (path, title, time.time(), 0)
    return title


@app.on_message(filters.command(["play", "vcplay"]) & filters.group)
async def vcplay(client, message):
    query = " ".join(message.command[1:]).strip()
    if not query:
        await message.reply_text("Use: /play song name")
        return
    status = await message.reply_text(f"🔎 Alicia Assistant is finding: {query}")
    try:
        path, title = await asyncio.to_thread(download_audio, query)
        if now_playing.get(message.chat.id):
            queues.setdefault(message.chat.id, []).append((path, title))
            position = len(queues[message.chat.id])
            await status.edit_text(
                f"🎵 Added to queue #{position}: {title}\n"
                "Use /queue to see list, /skip for next song."
            )
        else:
            queues.setdefault(message.chat.id, []).append((path, title))
            await play_next(message.chat.id)
            await status.edit_text(
                f"🎤 Now playing in voice chat: {title}\n"
                "Commands: /pause  /resume  /skip  /stop  /queue"
            )
    except Exception as e:
        await status.edit_text(
            "Could not play in voice chat.\n"
            "Check: voice chat is started, assistant account is in the group, "
            "and assistant is not muted.\n\n"
            f"Error: {e}"
        )


@app.on_message(filters.command(["pause","vcpause"]) & filters.group)
async def vcpause(client, message):
    try:
        await calls.pause(message.chat.id)
        await message.reply_text("⏸️ Paused.")
    except Exception as e:
        await message.reply_text(f"Pause failed: {e}")


@app.on_message(filters.command(["resume","vcresume"]) & filters.group)
async def vcresume(client, message):
    try:
        await calls.resume(message.chat.id)
        await message.reply_text("▶️ Resumed.")
    except Exception as e:
        await message.reply_text(f"Resume failed: {e}")


@app.on_message(filters.command(["stop","leave","vcstop","vcleave"]) & filters.group)
async def vcstop(client, message):
    try:
        queues.pop(message.chat.id, None)
        now_playing.pop(message.chat.id, None)
        await calls.leave_call(message.chat.id)
        await message.reply_text("⏹️ Alicia Assistant left the voice chat.")
    except Exception as e:
        await message.reply_text(f"Stop failed: {e}")


@app.on_message(filters.command(["skip", "next"]) & filters.group)
async def skip_cmd(client, message):
    try:
        title = await play_next(message.chat.id)
        if title:
            await message.reply_text(f"⏭️ Now playing: {title}")
        else:
            now_playing.pop(message.chat.id, None)
            await calls.leave_call(message.chat.id)
            await message.reply_text("⏭️ Queue finished. Alicia Assistant left voice chat.")
    except Exception as e:
        await message.reply_text(f"Skip failed: {e}")


@app.on_message(filters.command(["queue", "playlist"]) & filters.group)
async def queue_cmd(client, message):
    current = now_playing.get(message.chat.id)
    queue = queues.get(message.chat.id) or []
    lines = [f"🎤 Now playing: {current or 'nothing'}"]
    if queue:
        lines.append("\nQueue:")
        lines += [f"{i + 1}. {title}" for i, (path, title) in enumerate(queue)]
    else:
        lines.append("\nQueue is empty. Add with /play song name")
    await message.reply_text("\n".join(lines))


@app.on_message(filters.command(["nowplaying", "np"]) & filters.group)
async def np_cmd(client, message):
    current = now_playing.get(message.chat.id)
    await message.reply_text(
        f"🎤 Now playing: {current}" if current else "Nothing is playing. Use /play song name"
    )


@app.on_message(filters.command(["volume", "vol"]) & filters.group)
async def volume_cmd(client, message):
    if len(message.command) < 2:
        await message.reply_text("Use: /volume 50  (0-200)")
        return
    try:
        volume = max(0, min(200, int(message.command[1])))
        await calls.change_volume_call(message.chat.id, volume)
        await message.reply_text(f"🔊 Volume set to {volume}.")
    except Exception as e:
        await message.reply_text(f"Volume failed: {e}")



def parse_time(text):
    """Accept seconds (90), mm:ss (1:30) or hh:mm:ss."""
    parts = text.strip().split(":")
    try:
        nums = [int(x) for x in parts]
    except ValueError:
        return None
    if len(nums) == 1:
        return nums[0]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None


def fmt_time(seconds):
    seconds = max(0, int(seconds))
    m, sec = divmod(seconds, 60)
    return f"{m}:{sec:02d}"


async def do_seek(message, target_seconds):
    chat_id = message.chat.id
    current = current_file.get(chat_id)
    if not current:
        await message.reply_text("Nothing is playing. Use /play song name")
        return
    path, title, started_at, offset = current
    if target_seconds < 0:
        target_seconds = 0
    trimmed = os.path.join(DOWNLOAD_DIR, f"seek_{uuid.uuid4().hex}.mp3")
    try:
        await asyncio.to_thread(
            subprocess.run,
            ["ffmpeg", "-y", "-ss", str(target_seconds), "-i", path,
             "-c", "copy", trimmed],
            check=True, capture_output=True,
        )
        await calls.play(chat_id, MediaStream(trimmed))
        current_file[chat_id] = (path, title, time.time(), target_seconds)
        await message.reply_text(
            f"⏩ Seeked to {fmt_time(target_seconds)} — {title}"
        )
    except Exception as e:
        await message.reply_text(f"Seek failed: {e}")


@app.on_message(filters.command(["seek"]) & filters.group)
async def seek_cmd(client, message):
    """ /seek 30  = forward 30s | /seek 1:30 = go to 1:30 """
    if len(message.command) < 2:
        await message.reply_text(
            "Use:\n/seek 30 — forward 30 seconds\n"
            "/seek 1:30 — go to 1 minute 30 seconds"
        )
        return
    arg = message.command[1]
    current = current_file.get(message.chat.id)
    if ":" in arg:
        target = parse_time(arg)
    else:
        seconds = parse_time(arg)
        if seconds is None or not current:
            target = seconds
        else:
            path, title, started_at, offset = current
            target = offset + int(time.time() - started_at) + seconds
    if target is None:
        await message.reply_text("Use /seek 30 or /seek 1:30")
        return
    await do_seek(message, target)


@app.on_message(filters.command(["seekback", "rewind"]) & filters.group)
async def seekback_cmd(client, message):
    seconds = 10
    if len(message.command) >= 2:
        parsed = parse_time(message.command[1])
        if parsed is not None:
            seconds = parsed
    current = current_file.get(message.chat.id)
    if not current:
        await message.reply_text("Nothing is playing. Use /play song name")
        return
    path, title, started_at, offset = current
    target = offset + int(time.time() - started_at) - seconds
    await do_seek(message, target)


async def main():
    await app.start()
    await calls.start()
    print("Alicia Assistant is running. Waiting for /play in groups...")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
