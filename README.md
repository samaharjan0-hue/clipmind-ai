![alt text](image.png)# ClipMind AI — Autonomous Gemini Clipping Studio

**ClipMind AI** is a dedicated AI-powered YouTube clipping website (with **1-click app creation** for desktop & Android) where Gemini AI handles the entire workflow:

- **Gmail Login + YouTube Channel + Gmail Storage**: Sign in with your Google/Gmail account to automatically link your YouTube channel and optionally back up every rendered clip to your own Google Drive (`ClipMind AI Clips` folder).
- **Trending Video Discovery**: Continuously scans YouTube trending charts and AI-learned search keywords, ranking videos by view velocity, engagement, and Gemini's prediction of what viewers want to watch.
- **Automatic OR Manual Selection**: Switch anytime between **Auto AI** (Gemini picks & clips top trending videos on its own) and **Manual** (you choose which trending video to clip or paste any YouTube link).
- **Unique Style + Animated Subtitles + Clear Audio**: Every clip gets a non-repeating visual combination (palette, Google display font, caption animation, vertical/landscape layout, color grade, progress bar) plus studio-cleaned, `-14 LUFS` normalized voice audio.
- **Peak-Time Auto Posting**: Learns your audience's highest-activity hours via a 7×24 heatmap (and adjusts from your real YouTube views) to schedule uploads at peak viewer time.
- **Daily Self-Training AI Brain**: Every day, Gemini searches the live internet for fresh trends, viral hook formulas, title styles, and editing trends — combining them with your channel's performance into a growing memory.
- **Dedicated Gemini AI Chat**: Built-in assistant that knows your channel and can trigger trend scans, clip URLs, switch Auto/Manual mode, or start daily training directly from chat.
- **1-Click App Creation**: Install instantly from Chrome/Edge/Android as a PWA app, or double-click `build-app.bat` to generate a standalone Android APK (`dist/ClipMind-AI.apk`).

---

## 1. Quick Setup (5 Minutes)

### Step A — Get Your Free Gemini API Key
1. Go to [Google AI Studio](https://aistudio.google.com/apikey) and click **Create API Key**.
2. Copy the key (`AIza...`).

### Step B — Set Up Gmail Login, YouTube Upload & Google Drive Storage
1. Open [Google Cloud Console](https://console.cloud.google.com/) and create (or select) a project.
2. Go to **APIs & Services → Library** and enable:
   - **YouTube Data API v3**
   - **Google Drive API**
3. Go to **APIs & Services → OAuth consent screen**:
   - Choose **External**, fill in App name (`ClipMind AI`) and your email.
   - Under **Test users**, add your Gmail address.
4. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Web application**
   - Authorized redirect URI:
     - Local: `http://localhost:8000/api/auth/callback`
     - Cloud (if hosted): `https://<your-domain>/api/auth/callback`
5. Copy the **Client ID** and **Client Secret**.

### Step C — Configure `server/.env`
Copy `server/.env.example` to `server/.env` and fill in your values:

```env
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GEMINI_API_KEY=your-gemini-api-key
PUBLIC_URL=http://localhost:8000
SESSION_SECRET=put-any-long-random-password-here
ALLOWED_EMAILS=yourname@gmail.com
```

---

## 2. Run the Website Locally

Double-click **`start-local.bat`** (or run `powershell -ExecutionPolicy Bypass -File .\start-local.ps1`).

Your browser will open **`http://localhost:8000`** automatically.
1. Click **Continue with Google (Gmail)** and grant YouTube + Drive permissions.
2. In **Settings**, set your niche, audience region, timezone, and turn on:
   - **Auto AI** or **Manual** video selection
   - **Auto-Post to YouTube at Peak Time** (when ready for hands-free posting)
   - **Automatically save every clip to my Gmail Google Drive storage** (if you want clips saved in your Gmail Drive)

---

## 3. Create the App in a Single Click

- **Option 1 — 1-Click Browser/Phone App (PWA)**: Open the website in Chrome or Edge and click **Install App (1-Click)** in the sidebar (or tap **Add to Home Screen** on your phone).
- **Option 2 — 1-Click Android APK**: Double-click **`build-app.bat`** (requires Java JDK + Android SDK installed). It builds the website, syncs Capacitor Android, and outputs **`dist\ClipMind-AI.apk`** ready to install on your phone.
  - To bake a cloud URL into the APK:
    ```powershell
    powershell -ExecutionPolicy Bypass -File .\build-app.ps1 -ServerUrl "https://your-app.onrender.com"
    ```

---

## 4. Make the Website Available Worldwide (24/7 Global Access)

ClipMind AI is built for worldwide use: it supports **55+ regions** (plus **Worldwide Global Mix**), **25+ languages with Unicode subtitle fonts**, automatic browser timezone detection, reverse-proxy HTTPS headers, and multi-user Gmail isolation.

### Option A — Free 24/7 Permanent Worldwide URL (Recommended: Render, Railway, or Fly.io)
Your website stays live anywhere on Earth even when your PC is turned off:

1. **Push `clipmind-ai` to a GitHub repository**:
   ```powershell
   cd D:\Antigravity\clipmind-ai
   git init
   git add .
   git commit -m "Initial ClipMind AI worldwide release"
   git branch -M main
   git remote add origin https://github.com/<your-username>/clipmind-ai.git
   git push -u origin main
   ```
2. **Deploy on your choice of global cloud host** (all configs are already included):
   - **Render (Free tier supported via `render.yaml`)**: Sign in at [render.com](https://render.com) → **New + → Blueprint** → connect your repo → enter `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GEMINI_API_KEY`. Leave `ALLOWED_EMAILS` empty so anyone worldwide can sign in with their own Gmail, YouTube channel, and Drive storage.
   - **Railway (`railway.json`)**: Sign in at [railway.app](https://railway.app) → **New Project → Deploy from GitHub Repo** → add the same env vars and generate a public domain.
   - **Fly.io (`fly.toml`)**: Run `fly launch --no-deploy`, set secrets with `fly secrets set GOOGLE_CLIENT_ID=... GOOGLE_CLIENT_SECRET=... GEMINI_API_KEY=... SESSION_SECRET=...`, then `fly deploy`.
3. **Update Google Cloud OAuth for Worldwide Users**:
   - In **Google Cloud Console → Credentials → OAuth Client**, add your live URL to **Authorized redirect URIs**:
     `https://<your-live-domain>/api/auth/callback`
   - In **OAuth consent screen**, click **Publish App** (change from *Testing* to *In Production*) so any Gmail user worldwide can sign in (otherwise only emails listed under *Test users* can log in).
4. *(Optional)* Keep your free Render instance awake 24/7 for autopilot schedules by pinging `https://<your-live-domain>/api/health` every 14 minutes on [UptimeRobot](https://uptimerobot.com) (free).

### Option B — Instant Worldwide Link From Your PC (No Cloud Account Needed)
Double-click **`share-worldwide.bat`** (or run `powershell -ExecutionPolicy Bypass -File .\share-worldwide.ps1`).
It starts ClipMind AI and opens a free **Cloudflare Quick Tunnel** (`https://....trycloudflare.com`) reachable from any phone or computer worldwide. Add `https://<that-domain>/api/auth/callback` to your Google OAuth Authorized Redirect URIs to sign in from anywhere.

---

## 5. Running 24/7 Even When Your PC Is Shut Down (5–10 Uploads/Day & Monetization)

### Why the `trycloudflare.com` Link Stopped Working When Your PC Was Off
`share-worldwide.bat` creates a temporary Cloudflare tunnel straight to your home PC. As soon as your PC sleeps, restarts, or shuts down, that tunnel dies and the `trycloudflare.com` link stops working.

To keep ClipMind AI discovering, clipping, and uploading **24/7 even when your PC is completely shut down**, use your permanent cloud deployment instead:

### Step 1 — Use the Permanent 24/7 Render Cloud URL + UptimeRobot Keep-Alive
1. Open your permanent cloud URL from any phone or computer:
   - **`https://clipmind-ai-91u9.onrender.com`**
2. Make sure `https://clipmind-ai-91u9.onrender.com/api/auth/callback` is added under **Authorized redirect URIs** in your Google Cloud OAuth Client, then sign in with your Gmail account.
3. Render's Free Tier puts idle services to sleep after ~15 minutes of inactivity (which pauses background autopilot ticks). Prevent sleeping for free with **[UptimeRobot](https://uptimerobot.com)**:
   - Create a free UptimeRobot account → **Add New Monitor** → **HTTP(s)**.
   - **URL**: `https://clipmind-ai-91u9.onrender.com/api/health`
   - **Monitoring Interval**: **10 minutes** (or 5 minutes).
   - That lightweight health ping keeps your cloud studio awake 24/7 with your PC turned off.

### Step 2 — Connect Gmail Google Drive Sync (Survive Cloud Restarts)
Render's Free Tier uses an ephemeral disk that resets whenever the service restarts or redeploys.
- Go to **Settings → Gmail Google Drive Storage** and click **Connect Google Drive**.
- ClipMind AI automatically stores rendered clips and a compact state backup (`clipmind_state.json`) inside your Drive's **`ClipMind AI Clips`** folder — preserving your **Clipped Video History**, **Settings**, **AI Brain memory**, and **Peak-Time heatmap stats**.
- You can also click **Sync History & Settings to Google Drive Now** anytime, and view every video ever clipped under your Gmail on the **History** (`/history`) page (with duplicate protection so no video is clipped twice unless you click **Allow Re-clip**).

### Step 3 — Optional Separate Download & Upload Proxy IPs
If you want source video downloads (`yt-dlp`) and YouTube API uploads to use separate user-provided network IPs (for example, a residential or VPS proxy):
1. Open **Settings → Download & Upload Network / Proxy IP (Optional)**.
2. Enter your own `Download Proxy URL` and/or `Upload Proxy URL` (`http://user:pass@host:port`, `https://...`, or `socks5://host:port`).
3. Click **Test IP** next to each field to verify connectivity and inspect the exit IP before clicking **Save Settings**.
4. Proxy URLs are stored masked on the server and never returned in API reads.

### Step 4 — Sustaining 5–10 Uploads per 24 Hours (Nepal Peak Hours & YouTube Quota Math)
Recommended settings for **5–10 Shorts per 24 hours** targeted at Nepal (`Asia/Kathmandu`):
- **Peak-Time Audience Timezone**: `Asia/Kathmandu` (Nepal prime windows: morning **7–9 AM**, lunch **12–2 PM**, evening **6–10 PM NPT**).
- **Auto Videos / Day**: `3` · **Clips / Video**: `3` · **Max Posts / Day**: `8` (configurable `1–12`) · **Gap Between Posts (h)**: `1`–`2`.
- **Mode**: **Auto AI** + **Auto-Post to YouTube at Peak Time** enabled.

**Important YouTube Data API v3 Quota Math:**
- Every new Google Cloud project starts with **10,000 API quota units/day** (free).
- Each YouTube video upload (`videos.insert`) costs **1,600 units**.
- `10,000 ÷ 1,600 = 6 uploads/day` on the default quota (plus a few hundred units for discovery/analytics).
- If the daily quota is reached, ClipMind AI pauses uploads cleanly and resumes automatically after quota resets at midnight Pacific Time (PT).
- **To consistently upload 8–10+ videos/day**: Go to **Google Cloud Console → APIs & Services → YouTube Data API v3 → Quotas & System Limits** and submit the free **YouTube API Services Audit / Quota Extension** request (requesting e.g. 25,000–50,000 units/day).

### Step 5 — YouTube Partner Program (YPP) Monetization Best Practices
Automated clipping alone does **not** guarantee monetization — YouTube rejects channels that simply re-upload unedited clips under its **Reused Content** policy. To actually earn money via YPP (Shorts ad revenue sharing, Watch Page ads, sponsorships):
1. **Stay Transformative**: Add genuine creative value — strong hooks, dynamic styled captions, tight narrative cuts, color grading, commentary/context, or curated thematic compilations (avoid dumping raw uncut segments).
2. **Use Safe Sources**: Keep **Creative Commons Only (Safer)** and **Credit Original Creator** enabled in Settings, or obtain written permission / clip podcasts & creators who explicitly welcome clip channels.
3. **Avoid Copyright Strikes & Repetitive Templates**: Vary topics, hooks, titles, and editing styles (ClipMind AI's non-repeating style engine + daily AI Brain help avoid repetitive-content flags).
4. **Know YPP Eligibility Thresholds**:
   - **Full Monetization (Ad Revenue Sharing)**: **1,000 subscribers** + either **10M valid public Shorts views (last 90 days)** or **4,000 public watch hours (last 12 months)**.
   - **Early Fan Funding Tier**: **500 subscribers** + **3 valid public uploads in 90 days** + (**3M Shorts views** or **3,000 watch hours**).
5. **Consistency Wins**: Posting **5–8 high-retention Shorts/day** during Nepal & regional peak windows gives the YouTube Shorts algorithm steady data to test and scale breakout winners.
