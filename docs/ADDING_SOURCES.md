# Adding sources, pillars and formats

* **New RSS feed:** add a line to `config/sources.yaml` under `rss:` with a name, url and credibility (0-1).
* **New collector:** write a function in `ddl/trends/collect.py` that returns `Item`s and add it to `COLLECTORS`.
* **New pillar or keywords:** edit `pillars` in `config/channel.yaml`; set `active: true` to let it win.
* **New series:** add it under `series` in `config/channel.yaml` and to the `series` enum in `ddl/pack.py`.
* **New scene type:** add an `Overlay` subclass in `ddl/render/scenes.py`, register it in `OVERLAYS`,
  and add its required fields in `ddl/pack.py`.
* **Music:** put YouTube Audio Library tracks (no-attribution ones) in `assets/music/` as .mp3.
Run `python -m pytest -q` after any change.
