# Getting started on Windows (no coding needed)

This takes about 15 minutes the first time. You only do the setup once.

## 1. Install the three tools

Open **PowerShell** (press the Windows key, type `PowerShell`, press Enter). Paste these one at a time and press Enter after each:

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg
winget install Git.Git
```

Then **close PowerShell and open it again** so Windows finds the new tools.

Check that they work:

```powershell
python --version
ffmpeg -version
git --version
```

Each one should print a version number.

## 2. Download clipcast

```powershell
cd $HOME\Documents
git clone https://github.com/cloverjat/clipcast.git
cd clipcast
```

## 3. Install it

```powershell
pip install -e ".[all]"
copy config.example.yaml config.yaml
copy .env.example .env
```

Check your setup:

```powershell
clipcast doctor
```

Ticks (✔) mean ready. Lines starting with • are optional.

## 4. Make your first clips (nothing gets posted)

Pick any YouTube, Twitch or Kick video link:

```powershell
clipcast clip "PASTE_A_VIDEO_LINK_HERE" -n 2 --no-queue
```

The first run downloads the speech-recognition model, so it takes a few extra minutes. Your clips appear in `clipcast_data\clips\`. Open them and check them.

## 5. Try the hands-off mode without posting

```powershell
clipcast go "PASTE_A_LINK_HERE" -n 3 --every 30m --angle funny --dry-run
```

`--dry-run` does everything except post. It prints what it would post and when.

## 6. Turn on posting

1. Open `config.yaml` in Notepad.
2. Find `platforms: []` and change it to the ones you set up, for example `platforms: [youtube, tiktok, instagram]`.
3. Put your keys in `.env` (see the table in the main README for each platform).
4. Run it for real:

```powershell
clipcast go "PASTE_A_LINK_HERE" -n 5 --every 1h --angle hype --layout zoom
```

Leave the PowerShell window open. It posts on schedule and finishes by itself. If your laptop sleeps, it pauses, so change your power settings to "never sleep" while it runs.

## Live streams

Same command. Use the channel link while the person is live:

```powershell
clipcast go "https://www.twitch.tv/channelname" -n 2 --every 30m
```

It clips every 10 minutes while the stream is live and stops when the stream ends.

## Common problems

- **"'clipcast' is not recognized"**: close and reopen PowerShell, then try again. If it still fails, run `python -m clipcast doctor`.
- **Nothing downloads from Kick or Twitch**: update the downloader with `pip install -U yt-dlp`.
- **It's slow**: change `whisper_model: small` to `tiny` in `config.yaml` for faster, less accurate captions.
- **Still stuck**: open an issue on GitHub and paste the error.

## Control it from Telegram

You can run everything from your phone instead of the terminal.

1. In Telegram, message **@BotFather**, send `/newbot`, pick a name, and copy the token it gives you.
2. Put it in `.env`: `TELEGRAM_BOT_TOKEN=123456:ABC...`
3. Run `clipcast bot`, then message your new bot once. It replies with your chat id.
4. Put that in `.env` as `TELEGRAM_CHAT_ID=...` and restart `clipcast bot`.

From then on, send the bot a YouTube, Twitch or Kick link. It shows buttons for how many clips, what kind of
moments, layout, which platforms and how often to post. Pick "Approve each" and it sends you every clip to tap
**Post it** or **Skip**, or pick "Auto-post" to let it run alone. `/status`, `/post` and `/stop` work too.
The bot only obeys the chat id you set.
