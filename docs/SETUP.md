# Setup guide (no installs needed)

Everything runs on GitHub's free cloud computers. You only click through a few websites.
Never paste keys into chat; they go into GitHub "secrets", which nobody can read back.

## 1. Pixabay key (stock footage)
1. Make a free account at https://pixabay.com and open https://pixabay.com/api/docs/.
2. Your key is shown in the "Parameters" section once you're logged in.
3. In this repo on GitHub: **Settings > Secrets and variables > Actions > New repository secret**.
   Name `PIXABAY_API_KEY`, paste the key, save.

Wikimedia Commons needs no key. A Pexels key is optional (`PEXELS_API_KEY`).

## 2. YouTube channel
1. Create a new Google account just for the channel. Turn on 2-Step Verification.
2. Go to youtube.com, create a channel on that account.
3. Verify the phone number at https://www.youtube.com/verify (needed for custom thumbnails).

## 3. Connect YouTube to the pipeline (about 10 minutes, all in the browser)
Signed in as the channel's Google account:
1. Open https://console.cloud.google.com, create a project called `daily-download`.
2. **APIs & Services > Library**: enable **YouTube Data API v3** and **YouTube Analytics API**.
3. **APIs & Services > OAuth consent screen** (or "Google Auth Platform"): External, app name "Daily Download",
   your email as support and developer contact. Add yourself as a test user, then **Publish app**
   (Production). If it stays in Testing, the sign-in stops working after 7 days.
4. **Credentials > Create credentials > OAuth client ID**: type **Web application**. Under
   "Authorized redirect URIs" add `https://developers.google.com/oauthplayground`. Save, and keep the
   Client ID and Client secret open.
5. Open https://developers.google.com/oauthplayground. Click the gear (top right), tick
   "Use your own OAuth credentials", paste the Client ID and secret.
6. In "Step 1", paste these three scopes into the box, then **Authorize APIs**:
   ```
   https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/yt-analytics.readonly
   ```
   Choose the channel's account. Google warns the app isn't verified: that's expected for your own
   app. Click Advanced > Go to Daily Download.
7. "Step 2": **Exchange authorization code for tokens**. Copy the **Refresh token**.
8. Add three GitHub secrets: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.

Why three scopes: `youtube.upload` uploads videos and thumbnails; `youtube` is needed to switch a
video from private to public or scheduled after you approve; `yt-analytics.readonly` reads stats.

## 4. Publishing switch
Publishing is off until you add a repository **variable** (not secret):
**Settings > Secrets and variables > Actions > Variables > New**: `DDL_ALLOW_PUBLISH` = `true`.
Until then, `/approve` records your approval but refuses to publish.

## 5. Day to day
* New review issues appear under **Issues**. Each has a private YouTube Studio link, the script's
  claims and sources, and the quality report.
* Reply `/approve` to publish now, `/approve 2026-12-12T15:00-05:00` to schedule,
  `/changes <what to fix>` to send it back, `/reject <why>` to drop it.
* Only the repo owner's comments count.

## Backups and recovery
* `state/ddl.sqlite` (topics, sources, rights ledger, uploads, analytics) is committed after every run,
  so git history is the backup. To restore, check out an older version of that file.
* Rendered videos are kept as run artifacts for 14 days and on YouTube (private) after upload.
* Secrets live only in GitHub. If one leaks, revoke it at the provider and replace the secret.

## Test vs production
Runs without YouTube secrets render and check videos but never upload. Use that (or a second,
test channel with its own secrets in a fork) to try changes safely.
