# Alicia Assistant (voice chat player)

Telegram bots cannot join voice chats. This is a **userbot**: a normal
Telegram account (Alicia Assistant) that joins the group voice chat and
plays songs. The main bot @aliciaxmusicbot handles download/management.

## Commands (in group)

- `/vcplay <song name or YouTube link>` — assistant joins voice chat and plays
- `/vcpause` `/vcresume` `/vcstop`

Start the voice chat in the group first, and add the assistant account
to the group (admin is best, so it is not muted).

## Setup

1. Use a **separate Telegram account** for the assistant, not your main account.
   Automated accounts can be limited/banned if abused.
2. Get `API_ID` and `API_HASH` from https://my.telegram.org
   (API development tools). Never share them.
3. Generate a Pyrogram **session string** for the assistant account on your
   own laptop. Treat it like a password. Never share it or upload it.
4. Deploy this folder as a **second Railway service** (Builder: Dockerfile).
5. Railway Variables: `API_ID`, `API_HASH`, `SESSION_STRING`.

Only play music you own or have permission to play.
