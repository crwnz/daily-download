# The Daily Download

A free, cloud-run pipeline for a faceless YouTube channel about tech, AI and internet stories.
It finds stories, researches and writes them (with sources), voices them, builds word-timed
videos for long-form and Shorts, checks them, and uploads them to YouTube **as private**.
Nothing goes public until you approve it.

## How it works

| Step | Where it runs | Cost |
|---|---|---|
| Find and score trending stories (4x a day) | GitHub Actions `Trends` | free |
| Pick stories, research, write script + Short, fact-check | Scheduled Claude session, commits `stories/<id>/pack.json` | your existing Claude plan |
| Voice (Kokoro), word timing (Whisper), visuals (Pixabay, Wikimedia Commons, original graphics), render, QC | GitHub Actions `Produce` | free |
| Upload as private, open a review issue | GitHub Actions `Produce` | free |
| You watch it in YouTube Studio and comment `/approve` on the issue | you, on GitHub (phone works) | free |
| Publish or schedule | GitHub Actions `Approve or reject` | free |
| Analytics at 24h / 72h / 7 days | GitHub Actions `Analytics` | free |
| Agent Town dashboard: every worker's status, activity, views by platform ([docs](docs/DASHBOARD.md)) | GitHub Actions `Agent Town` → Cloudflare Pages | free |

## Folders

```
config/        channel.yaml (pillars, series, scoring), sources.yaml (feeds)
ddl/           the Python package
  trends/      collectors + scoring
  render/      scene graphics, backgrounds, composer
  pack.py      story pack format + validation
  voice.py     narration (per scene, cached)
  align.py     word timings
  assets.py    licensed visuals + rights info
  qc.py        automated quality checks
  metadata.py  title, description, credits, chapters
  youtube.py   private upload, approval-gated publish, analytics
  cli.py       `python -m ddl.cli ...`
stories/       one folder per story, each with pack.json (written by the writing session)
state/         SQLite database + current shortlist (committed by the workflows; this is the backup)
assets/music/  music beds you add (YouTube Audio Library), one is picked per video
dashboard/     Agent Town page template + fonts/logo (built by ddl/dashboard.py)
docs/          setup guide, writing-session instructions, adding sources
tests/         `python -m pytest -q`
```

## Scam or Nah

The second channel runs on the same pipeline with its own writers' room:

| Piece | Where |
|---|---|
| Show format, verdict rules, freshness + honesty rules | `config/scam_or_nah/show.yaml` |
| The 13 hosts: job, joke engine, rules, "never" list | `config/scam_or_nah/writers_room.yaml` |
| 148-topic backlog with hooks, angles, research leads | `config/scam_or_nah/backlog.yaml` |
| Scout: fresh, dated cases from FTC, FBI/IC3, security press, Google News, Reddit (3x a day) | `python -m ddl.son.cli scout` → `state/son_shortlist.md` |
| Writer's brief for a topic | `python -m ddl.son.cli brief <topic-id>` |
| Pack validator (dated sources, punchy lines, honest verdicts) | `python -m ddl.son.cli validate <pack>` |
| Real photos, logos, screenshots, recreated scam texts as exhibit cards | `python -m ddl.son.cli exhibits <pack>`, policy in [docs/SCAM_OR_NAH_VISUALS.md](docs/SCAM_OR_NAH_VISUALS.md) |
| Writing session instructions | [docs/SCAM_OR_NAH_WRITING.md](docs/SCAM_OR_NAH_WRITING.md) |

Start with **[docs/SETUP.md](docs/SETUP.md)**.
