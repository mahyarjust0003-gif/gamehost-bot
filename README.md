# 🎮 Telegram Game Host Bot

An automated Telegram bot for **"+☲‌ MAHYAR"**, owner of the
[**Game Host | فارسی ساز**](https://t.me/Game_host1) channel.

The bot receives game release details, uses **Cohere Command R+** combined
with **web search** to fetch game specifications (PC specs, playtime,
score, size, story), and generates **3 distinct Telegram posts** with
cinematic Persian gamer tone and proper blockquote formatting.

---

## 📁 Project Structure

```
telegram-game-bot/
├── main.py                      # Bot entry point (asyncio polling)
├── config.py                    # Environment configuration (pydantic-settings)
├── middlewares.py               # Admin access-control middleware
├── .env.example                 # Template for environment variables
├── requirements.txt             # Python dependencies
├── README.md                    # This file
│
├── handlers/
│   ├── __init__.py
│   └── admin.py                 # /start, /post, FSM wizard, callbacks
│
├── services/
│   ├── __init__.py
│   ├── search_service.py        # Async DuckDuckGo web search
│   └── llm_service.py           # Cohere Command R+ integration + system prompt
│
└── utils/
    ├── __init__.py
    └── formatter.py             # HTML/blockquote sanitization
```

---

## 🚀 Quick Start

### 1. Prerequisites

- **Python 3.10+** (3.11 or 3.12 recommended)
- A Telegram bot token (from [@BotFather](https://t.me/BotFather))
- A Cohere API key (from [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys))
- Your Telegram user ID (find it via [@userinfobot](https://t.me/userinfobot))

### 2. Clone & Enter the Project

```bash
cd telegram-game-bot
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
source venv/bin/activate        # Linux / macOS
# venv\Scripts\activate         # Windows
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure Environment

```bash
cp .env.example .env
```

Edit `.env` and fill in your values:

```env
BOT_TOKEN=your_actual_bot_token
COHERE_API_TOKEN=your_actual_cohere_key
ADMIN_IDS=your_telegram_user_id
# Optional: CHANNEL_ID=@Game_host1
# Optional: COHERE_MODEL=command-r-plus
```

### 6. Run the Bot

```bash
python main.py
```

You should see:

```
Bot online → @YourBotUsername (id=123456789)
Send /post to start generating game posts.
```

Open Telegram, message your bot, and send `/start`.

---

## 📝 Usage

### Interactive Wizard

```
/post
```

The bot will ask for:
1. **Game name** (e.g., `Cyberpunk 2077`)
2. **Source info** (e.g., `FitGirl | https://fitgirl.repacks.com/cp2077`)

Then it searches the web, generates 3 posts with Cohere Command R+, and
sends them with copy buttons.

### One-Shot Mode

```
/post Cyberpunk 2077 | FitGirl | https://fitgirl.repacks.com/cp2077
```

Skips the wizard and generates immediately.

### Source Info Formats

All of these work:

| Format | Example |
|--------|---------|
| `Team \| Link` | `FitGirl \| https://example.com` |
| `Team (Link)` | `FitGirl (https://example.com)` |
| `Team - Link` | `FitGirl - https://example.com` |
| `Team` only | `FitGirl` (no link) |
| Multi-line | `FitGirl`<br>`https://example.com` |

### Commands

| Command | Description |
|---------|-------------|
| `/start` | Welcome message |
| `/post` | Start the posting wizard |
| `/post Game \| Team \| Link` | One-shot generation |
| `/help` | Show usage guide |
| `/cancel` | Abort the current wizard |

### Inline Buttons

After generation, each post comes with a **📋 Copy** button that copies
the raw template text (with `> ` blockquote markers intact) to your
clipboard. Paste it directly into a channel post.

If `CHANNEL_ID` is configured in `.env`, a **📡 Publish to Channel**
button also appears to auto-post all three messages.

---

## 🎭 Generated Post Templates

### POST 1 — Poster & Source

```
فارسی ساز بازی : [Game Name]
به درخواست خودتون در کانال قرار گرفت🤝
🟣 S⊕URCΞ : [Team Name] ([Source Link])

فارسی ساز های درخواستیتون رو برامون زیر همین پست کامنت کنید👇
🎮 𝑪𝒉𝒂𝒕 𝑯𝒐𝒔𝒕 (https://t.me/Chat_Host1)
📢 𝑮𝒂𝒎𝒆 𝑯𝒐𝒔𝒕 | فارسی ساز (https://t.me/Game_host1)
```

### POST 2 — Game Intro (with Blockquote)

```
[Emoji] [Hook Headline] [Emoji]
> [5-7 lines of Persian story/gameplay intro]
>
> ⚙️ حداقل سیستم مورد نیاز :
> Processor: [CPU]
> RAM: [RAM] GB
> Graphics: [GPU]
>
> 📥 حجم دانلود : [Size] گیگابایت
>
> 💯 پلی تایم : [Playtime] ساعت
>
> ⭐️ نمره بازیکنان : [Score]
>
> 🏷 #[Genre1] #[Genre2] #[GameName]
>
> 🎮 Chat Host
> 📢 Game Host | فارسی ساز
```

### POST 3 — File & Password

```
راهنمای نصب داخل فایل موجوده📨
با ری اکشن و فوروارد پست ها از ما حمایت کنید🙏

PASSWORD🗝 : @Game_Host1
🎮 𝑪𝒉𝒂𝒕 𝑯𝒐𝒔𝒕 (https://t.me/Chat_Host1)
📢 𝑮𝒂𝒎𝒆 𝑯𝒐𝒔𝒕 | فارسی ساز (https://t.me/Game_host1)
```

---

## 🏗 Architecture

```
User sends /post
       │
       ▼
┌─────────────┐     ┌──────────────────┐
│  handlers/  │────▶│  services/       │
│  admin.py   │     │  search_service  │── DuckDuckGo async search
│  (FSM)      │     └────────┬─────────┘
└──────┬──────┘              │
       │                     ▼
       │            ┌──────────────────┐
       │            │  services/       │
       │            │  llm_service     │── Cohere Command R+ (preamble)
       │            └────────┬─────────┘
       │                     │
       ▼                     ▼
┌─────────────┐     ┌──────────────────┐
│  utils/     │◀────│  GeneratedPosts  │
│  formatter  │     │  (dataclass)     │
│  (→ HTML)   │     └──────────────────┘
└─────────────┘
       │
       ▼
  Telegram API (aiogram)
```

### Key Design Decisions

- **HTML parse mode** over MarkdownV2: HTML is far more forgiving with
  Persian text, emojis, and mixed content. The formatter converts `> `
  blockquotes to `<blockquote>` tags and escapes all HTML entities.
- **FSM (Finite State Machine)**: The interactive wizard uses aiogram's
  built-in FSM with `MemoryStorage`. State is per-user-per-chat.
- **Admin middleware**: A single middleware enforces access control.
  Non-admin updates are silently dropped before reaching any handler.
- **In-memory post cache**: Generated posts are cached by user ID so the
  "publish to channel" callback can retrieve them without re-running the
  LLM. For multi-admin deployments, replace with Redis or a database.
- **Graceful degradation**: If web search fails, the LLM still generates
  from training data. If a post is missing from LLM output, a fallback
  message is shown.

---

## 🔧 Configuration Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `BOT_TOKEN` | ✅ | — | Telegram bot token from @BotFather |
| `COHERE_API_TOKEN` | ✅ | — | Cohere API key |
| `ADMIN_IDS` | ✅ | — | Comma-separated Telegram user IDs |
| `COHERE_MODEL` | ❌ | `command-r-plus` | Cohere model (`command-r` is lighter) |
| `COHERE_TEMPERATURE` | ❌ | `0.7` | LLM creativity (0.0–1.0) |
| `COHERE_MAX_TOKENS` | ❌ | `2500` | Max response tokens |
| `SEARCH_MAX_RESULTS` | ❌ | `5` | Results per search query |
| `CHANNEL_ID` | ❌ | `""` | Auto-post target (e.g. `@Game_host1`) |

---

## 🛠 Troubleshooting

### Bot doesn't respond

- Check that your `ADMIN_IDS` contains your actual Telegram user ID
  (numeric, not username).
- Check the console for `Blocked update from non-admin user` logs.
- Make sure you messaged the bot directly (not in a group).

### Cohere API errors

- Verify your API key is valid (get one from
  [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys)).
- Check your usage limits on the Cohere dashboard.
- Check for rate-limit errors in the console.
- The bot logs the full error before sending a user-friendly message.
- **Trial keys** have lower rate limits — for production use a
  production key.

### "command nighty" / model not found

- Cohere's production models are `command-r-plus` (best quality) and
  `command-r` (faster). There is no model called "command nightly".
- Check available models at
  [docs.cohere.com/docs/models](https://docs.cohere.com/docs/models).
- Set the model in `.env`: `COHERE_MODEL=command-r-plus`

### Web search returns no results

- DuckDuckGo may rate-limit frequent requests. Wait a minute and retry.
- The bot falls back to LLM training data if search fails.

### Blockquotes don't render

- The bot uses HTML `<blockquote>` tags (not MarkdownV2 `>`).
- Make sure you're using the **copy button** to get raw text for channel
  posting (the copy text preserves `> ` markers).

### Copy button doesn't work

- `CopyTextButton` requires aiogram ≥ 3.7 and Bot API ≥ 7.4.
- Update: `pip install --upgrade aiogram`

---

## ☁️ Deploy to Render.com (Free Tier)

This bot is configured for **Render's free Web Service** plan. The
`main.py` starts a tiny HTTP health-check server (on `$PORT`) alongside
the Telegram polling loop, so Render's deploy health check passes.

### Step 1 — Push the code to GitHub

The most common error is:

> ⚠️ Your service has not been deployed because the GitHub repository
> is empty. Make a commit before retrying.

This means you haven't pushed the code yet. Fix it:

```bash
cd telegram-game-bot

# Initialize git (skip if you already cloned from GitHub)
git init
git add .
git commit -m "Initial commit: Telegram Game Host Bot"

# Push to your GitHub repo (replace with YOUR repo URL)
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/gamehost-bot.git
git push -u origin main
```

### Step 2 — Set environment variables in Render

In your Render dashboard → **gamehost-bot** → **Environment**, add:

| Key | Value |
|-----|-------|
| `BOT_TOKEN` | Your Telegram bot token from @BotFather |
| `COHERE_API_TOKEN` | Your Cohere API key |
| `ADMIN_IDS` | Your Telegram user ID (e.g. `123456789`) |
| `COHERE_MODEL` | `command-r-plus` (optional, this is the default) |
| `CHANNEL_ID` | `@Game_host1` (optional, for auto-posting) |

### Step 3 — Deploy

1. In Render, click **Manual Deploy** → **Deploy latest commit**.
2. Watch the **Logs** tab — you should see:
   ```
   Health check server listening on 0.0.0.0:10000
   Bot online → @YourBotUsername (id=123456789)
   ```
3. Message your bot on Telegram → `/start` → `/post`.

### Step 4 — Keep the free instance alive (IMPORTANT)

Render's free tier **spins down after 15 minutes of no inbound HTTP
requests**. A polling bot doesn't receive HTTP traffic, so it would
sleep. To prevent this, set up a free uptime monitor that pings your
service every 10 minutes:

1. Go to [UptimeRobot](https://uptimerobot.com) (free).
2. Add a new monitor → **HTTP(s)** type.
3. URL: `https://gamehost-bot.onrender.com/health`
4. Interval: **10 minutes**.

This keeps your bot online 24/7 for free.

### Deploy files included

| File | Purpose |
|------|---------|
| `Procfile` | Tells Render the start command: `python main.py` |
| `runtime.txt` | Pins the Python version (3.11.9) |
| `render.yaml` | Blueprint for auto-configuring the service |

---

## 🔮 Future Extensibility

The modular architecture supports easy extension:

- **Database (SQLite/PostgreSQL)**: Add a `DATABASE_URL` to `config.py`
  and create a `database/` module. Store post history, game metadata.
- **Channel auto-posting**: Already supported via `CHANNEL_ID`. Add the
  bot as admin in your channel.
- **Admin panel**: Add a `/panel` command with inline keyboards for
  managing settings, viewing history, etc.
- **Scheduled posts**: Use APScheduler to queue posts for future times.
- **Multi-channel support**: Extend `CHANNEL_ID` to a list and add a
  channel selector.
- **Image generation**: Add a poster image generation step using a
  diffusion model before sending POST 1.
- **Analytics**: Track which games get the most requests.

---

## 📜 License

Private project for **"+☲‌ MAHYAR"** and the
**Game Host | فارسی ساز** channel.
