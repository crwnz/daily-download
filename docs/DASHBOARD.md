# Agent Town (the dashboard)

One page that shows every worker in the pipeline as a character in a little town, with live status,
recent activity, channel stats and views by platform.

| Townsperson | Job | Wakes up on |
|---|---|---|
| Scout | trend scout | `Trends` workflow |
| Quill | scriptwriter | the daily Claude writing session |
| Ledger | fact-checker | every new script (claims + sources ledger) |
| Echo | voice (Kokoro + Whisper) | `Produce` |
| Reel | video editor | `Produce` |
| Hawk | quality control | `Produce` |
| Dispatch | uploader / poster | `Produce`, `Approve or reject` |
| Tally | analyst | `Analytics` + the dashboard's own YouTube pull |
| Boss | manager (you) | review issues waiting for `/approve` |
| Bolt | test runner | `Tests` |

Statuses: **Working** (its workflow is running right now), **Needs you**, **Trouble** (failed in the last 2 days),
**All good**, **Asleep** (nothing for 3+ days).

Views by platform: YouTube long-form vs Shorts come from the YouTube Analytics API (`creatorContentType`),
using the same `YT_*` secrets as the uploader. TikTok and Instagram Reels have reserved slots.

## How it updates

`.github/workflows/dashboard.yml` rebuilds the page whenever another workflow starts or finishes, and every
6 hours. It only reads the state file; it never commits. Each run keeps the full private page as a download
(`agent-town`) on the run's page.

Build it yourself: `python -m ddl.dashboard` (writes `site/index.html`), `--public` for the shareable version,
`--offline` to skip GitHub and YouTube calls.

## Free hosting: Cloudflare Pages (one-time, ~5 minutes)

Cloudflare Pages is free with unlimited bandwidth. GitHub Pages would need a paid plan for a private repo,
and Railway has no lasting free tier.

1. Make a free account at dash.cloudflare.com. Copy your **Account ID** (Workers & Pages overview, right side).
2. My Profile → API Tokens → Create Token → *Custom token* → permission **Account · Cloudflare Pages · Edit** → create, copy it.
3. In GitHub: repo Settings → Secrets and variables → Actions → add secrets
   `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`.
4. Run the **Agent Town** workflow once (Actions tab → Agent Town → Run workflow). The site appears at
   `https://daily-download-town.pages.dev` (change the name with the repo variable `DASHBOARD_CF_PROJECT`).

By default the hosted page is the **public view**: counts, statuses, and only published or scheduled videos.
Unreleased story titles, the shortlist and workflow links are left out, and no secret is ever on the page.

Want the full private view online? In Cloudflare, Zero Trust → Access → add an application for the
`*.pages.dev` hostname that only allows your email (free for up to 50 users), then set the repo variable
`DASHBOARD_FULL=true`.
