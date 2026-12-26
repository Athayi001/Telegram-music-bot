# Telegram Music + Group Management Bot

Send the bot a song name or a YouTube link, and it sends the audio back.
In groups it also manages members. Send `/grouphelp` in Telegram for all commands.

Music: song name search (top 5 buttons), quality 128/192/320 kbps,
`/play <song>` in groups, `/history`.

Group (admin only, reply to a user): `/ban` `/unban` `/kick` `/mute [minutes]`
`/unmute` `/warn` (3 = ban) `/warnings` `/pin` `/unpin`
`/setrules <text>` `/setwelcome <text>`.
Everyone: `/rules` `/admins` `/id`. New members get a welcome message.

Make the bot a group admin with ban, delete and pin rights.
When added to a group, the bot asks for these admin rights.
`/admincheck` shows which rights it has.

Federation (like Rose): `/newfed <name>` creates one and gives a federation ID.
Group admins join groups with `/joinfed <fed_id>`, leave with `/leavefed`,
and see `/fedinfo`. Federation admins `/fban` a user (reply) to ban them
from every group in the federation, and `/unfban` to remove it.
The federation owner uses `/fedpromote` and `/feddemote` (reply).
Fed-banned users are auto-banned if they join a federation group.
Keep your federation ID safe.

Global ban: set `OWNER_ID` to your Telegram user ID (send `/id` to the bot).
Only the owner can `/gban` (reply to a user, or `/gban <user_id> [reason]`),
`/ungban`, and `/gbanlist`. A gbanned user is banned from every group the bot
knows, and auto-banned if they join any group where the bot is admin.

User info: `/userinfo` (reply to a user) shows name, user ID, username,
bio and profile-photo count when Telegram makes them visible to the bot,
plus name/username changes the bot has observed since it first saw the user.
Telegram does NOT give bots phone numbers, account creation dates, or
name/bio/photo history from before the bot saw the user — no bot can get
those from a user ID.

Phone numbers (official way): users send `/register` in private chat and tap
"Share my phone number". Only the bot owner (`OWNER_ID`) can list shared
numbers with `/numbers`. Users can delete theirs with `/deletemynumber`.

Only download music you own or have permission to save.

## 1. Create your bot on Telegram

1. Open Telegram and search for **@BotFather**.
2. Send `/newbot`.
3. Give your bot a name, then a username ending in `bot`.
4. BotFather gives you a **token**. Keep it secret — never share it or upload it to GitHub.

## 2. Run it on your laptop

You need Python and FFmpeg installed.

```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
set BOT_TOKEN=your-token-here
python bot.py
```

Then open your bot in Telegram, send `/start`, then send a song name.

Stop the bot with Ctrl+C.

## 3. Host it on Railway (later)

1. Upload this folder to a **private** GitHub repository. Never upload your token.
2. Railway → New Project → Deploy from GitHub repo.
3. Settings → Build → Builder: **Dockerfile** (this installs FFmpeg).
4. Variables → add `BOT_TOKEN` with your token value.
5. Deploy. No domain is needed — a bot does not need a website link.

Note: YouTube may block some hosting servers with a "not a bot" error.
Running on your laptop is the most reliable.
