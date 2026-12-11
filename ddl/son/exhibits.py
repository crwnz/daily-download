"""Exhibits: real photos, logos, screenshots and recreations of the thing on trial, with a
rights basis recorded for every one.

Each `exhibit` visual in a Scam or Nah pack names a `source`:

  wikimedia   real photo from Wikimedia Commons; only CC0 / public domain / CC BY (credited)
  logo        a brand's logo, shown unaltered for identification (nominative fair use of a trademark):
              Wikimedia Commons logo files first (often PD-textlogo), then Simple Icons (CC0 SVG set)
  url         an image at a URL you vouch for, with `basis`:
                public_domain_us_gov  (FTC, FBI/IC3, FDA, CPSC, CBP... works of the US federal government)
                press_kit             (company media kit; give `terms_url`, editorial use only)
                license               (give `license` and `author`)
  screenshot  our own screenshot of a public web page (`page_url`) under fair use for commentary:
              we criticise or explain what's on it, show it briefly, credit it, blur private info.
              Never a live scam site: use `recreation` for those.
  recreation  our own mock-up of a scam text / email / pop-up / DM, drawn here (we own it); links
              and phone numbers are defanged automatically
  own_photo   a photo or capture we made ourselves, under stories/<id>/media/

Everything ends up as an "exhibit card" PNG (frame, EXHIBIT label, caption, credit line, badge),
which any renderer can show like an `image` scene. The rights basis goes into the ledger and the
video description. See docs/SCAM_OR_NAH_VISUALS.md for the policy.
"""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .. import assets, http
from ..render.style import font, wrap

log = logging.getLogger(__name__)

BASES = {
    "license": "Licensed (see license)",
    "public_domain_us_gov": "Public domain (US federal government work)",
    "nominative_trademark": "Trademark shown for identification only; no endorsement implied",
    "press_kit": "Company press/media kit, editorial use",
    "fair_use_commentary": "Screenshot used for commentary and criticism (fair use)",
    "original_recreation": "Original recreation by Scam or Nah",
    "original": "Original work by Scam or Nah",
}
SOURCES = ["wikimedia", "logo", "url", "screenshot", "recreation", "own_photo"]
US_GOV = re.compile(r"(^|\.)(ftc|fbi|ic3|fda|cpsc|cbp|usps|uspis|irs|ssa|fcc|cfpb|sec|cftc|dhs|va|studentaid|epa|fmcsa|dot|usa)\.gov$", re.I)
SIMPLE_ICONS = "https://raw.githubusercontent.com/simple-icons/simple-icons/develop/icons/{slug}.svg"

RED, AMBER, GREEN = (235, 64, 52), (255, 184, 28), (60, 200, 120)
PAPER, INKD, DIM = (250, 248, 242), (22, 24, 28), (120, 124, 130)


@dataclass
class Exhibit:
    source: str
    basis: str
    local_path: str
    credit: str = ""
    url: str = ""
    license: str = ""
    author: str = ""
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["basis_text"] = BASES.get(self.basis, self.basis)
        return d


class ExhibitError(ValueError):
    pass


# ------------------------------------------------------------------ text safety
_URL = re.compile(r"\b((?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?)", re.I)
_PHONE = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")


def defang(text: str) -> str:
    """Make links unclickable and unreadable-as-links (hxxps, [.]) and mask phone numbers."""
    def _u(m):
        u = m.group(1)
        if "@" in u:
            return u
        u = re.sub(r"^http", "hxxp", u, flags=re.I)
        return u.replace(".", "[.]")
    text = _URL.sub(_u, text)
    return _PHONE.sub(lambda m: re.sub(r"\d(?=(?:\D*\d){2})", "•", m.group(1)), text)


def gov_domain(url: str) -> bool:
    host = re.sub(r"^https?://", "", url or "").split("/")[0].lower()
    return bool(US_GOV.search(host))


# ------------------------------------------------------------------ resolvers
def _wikimedia(query: str, dest: Path, used: set[str], drawing: bool = False, min_w: int = 600) -> assets.Asset | None:
    r = http.get("https://commons.wikimedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 20,
        "gsrsearch": f"{query} filetype:{'drawing' if drawing else 'bitmap'}", "prop": "imageinfo",
        "iiprop": "url|extmetadata|size", "iiurlwidth": 1600})
    pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    for pg in pages:
        ii = (pg.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        lic = (meta.get("LicenseShortName") or {}).get("value", "").strip()
        pid = f"wikimedia-{pg.get('pageid')}"
        if pid in used or not assets.WIKI_OK.match(lic) or (not drawing and ii.get("width", 0) < min_w):
            continue
        artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip() or "Unknown"
        url = ii.get("thumburl") or ii.get("url")
        path = assets._download(url, dest, ".png" if drawing else (Path(url.split("?")[0]).suffix or ".jpg"))
        used.add(pid)
        pd = lic.lower().startswith(("cc0", "public domain", "pd"))
        return assets.Asset("image", "wikimedia", lic, str(path), pid, ii.get("descriptionurl", ""), artist,
                            attribution_required=not pd,
                            attribution_text=f"{pg.get('title', '').removeprefix('File:')} by {artist}, {lic}, via Wikimedia Commons")
    return None


def _svg_to_png(svg: str, out: Path, color: str = "#ffffff", size: int = 600) -> Path:
    """Render an SVG with headless Chromium (Playwright). Used for Simple Icons logos."""
    from playwright.sync_api import sync_playwright
    svg = re.sub(r"<svg ", f'<svg fill="{color}" width="{size}" height="{size}" ', svg, count=1)
    html = f"<html><body style='margin:0;background:transparent'>{svg}</body></html>"
    with sync_playwright() as p:
        b = _launch(p)
        pg = b.new_page(viewport={"width": size, "height": size})
        pg.set_content(html)
        pg.locator("svg").screenshot(path=str(out), omit_background=True)
        b.close()
    return out


def _launch(p):
    import os
    exe = os.environ.get("CHROMIUM_PATH") or ("/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists() else None)
    try:
        return p.chromium.launch()
    except Exception:  # noqa: BLE001
        if not exe:
            raise
        return p.chromium.launch(executable_path=exe, args=["--no-sandbox"])


def simple_icon_slug(brand: str) -> str:
    s = brand.lower().replace("+", "plus").replace(".", "dot").replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", s)


def resolve_logo(v: dict, dest: Path, used: set[str]) -> Exhibit:
    brand = v.get("brand") or v.get("query")
    if not brand:
        raise ExhibitError("logo exhibit needs 'brand'")
    try:
        a = _wikimedia(f"{brand} logo", dest, used, drawing=True)
    except Exception as exc:  # noqa: BLE001
        log.warning("wikimedia logo %r failed: %s", brand, exc)
        a = None
    if a:
        return Exhibit("logo", "nominative_trademark", a.local_path, credit=f"{brand} logo: {a.attribution_text or a.license}",
                       url=a.url, license=a.license, author=a.author,
                       notes=["Shown unaltered, for identification. Trademark belongs to its owner."])
    slug = v.get("simple_icons_slug") or simple_icon_slug(brand)
    svg = http.get(SIMPLE_ICONS.format(slug=slug), retries=1).text
    if "<svg" not in svg:
        raise ExhibitError(f"no logo found for {brand!r}")
    out = dest / f"logo-{slug}.png"
    dest.mkdir(parents=True, exist_ok=True)
    _svg_to_png(svg, out, v.get("color", "#ffffff"))
    return Exhibit("logo", "nominative_trademark", str(out), credit=f"{brand} logo via Simple Icons (CC0)",
                   url=SIMPLE_ICONS.format(slug=slug), license="CC0-1.0 (icon file); trademark of its owner",
                   notes=["Shown unaltered, for identification. Trademark belongs to its owner."])


def resolve_url(v: dict, dest: Path) -> Exhibit:
    url, basis = v.get("image_url"), v.get("basis")
    if not url or basis not in ("public_domain_us_gov", "press_kit", "license"):
        raise ExhibitError("url exhibit needs image_url and basis public_domain_us_gov | press_kit | license")
    if basis == "public_domain_us_gov" and not gov_domain(v.get("page_url") or url):
        raise ExhibitError(f"{url} is not on a US federal .gov domain; pick another basis")
    if basis == "press_kit" and not v.get("terms_url"):
        raise ExhibitError("press_kit exhibit needs terms_url (the page that grants media use)")
    if basis == "license" and not v.get("license"):
        raise ExhibitError("license exhibit needs license")
    path = assets._download(url, dest, Path(url.split("?")[0]).suffix or ".jpg")
    who = v.get("author") or re.sub(r"^https?://(www\.)?", "", v.get("page_url") or url).split("/")[0]
    credit = {"public_domain_us_gov": f"Source: {who} (public domain)",
              "press_kit": f"Image: {who} press kit",
              "license": f"{who} / {v.get('license')}"}[basis]
    return Exhibit("url", basis, str(path), credit=v.get("credit") or credit, url=v.get("page_url") or url,
                   license=v.get("license", ""), author=v.get("author", ""),
                   notes=[f"terms: {v['terms_url']}"] if v.get("terms_url") else [])


def resolve_screenshot(v: dict, dest: Path, fmt: str) -> Exhibit:
    page_url = v.get("page_url")
    if not page_url:
        raise ExhibitError("screenshot exhibit needs page_url")
    if v.get("live_scam"):
        raise ExhibitError("never screenshot a live scam site from the pipeline; use a recreation")
    out = dest / f"shot-{hashlib.sha1(page_url.encode()).hexdigest()[:12]}.png"
    dest.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        from playwright.sync_api import sync_playwright
        vw = (1280, 1600) if fmt == "short" else (1440, 900)
        with sync_playwright() as p:
            b = _launch(p)
            pg = b.new_page(viewport={"width": vw[0], "height": vw[1]}, device_scale_factor=1.5)
            pg.goto(page_url, wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(1500)
            for sel in ["#onetrust-accept-btn-handler", "button:has-text('Accept')", "button:has-text('I agree')"]:
                try:
                    pg.locator(sel).first.click(timeout=800)
                except Exception:  # noqa: BLE001
                    pass
            if v.get("selector"):
                pg.locator(v["selector"]).first.screenshot(path=str(out))
            else:
                pg.screenshot(path=str(out))
            b.close()
    img = Image.open(out).convert("RGB")
    if v.get("crop"):                      # [x, y, w, h] fractions: zoom to the part we talk about
        x, y, w, h = v["crop"]
        img = img.crop((int(x * img.width), int(y * img.height), int((x + w) * img.width), int((y + h) * img.height)))
    for box in v.get("blur", []):          # [x, y, w, h] as fractions 0-1 of the image
        x, y, w, h = [int(c * s) for c, s in zip(box, (img.width, img.height, img.width, img.height))]
        region = img.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(max(8, w // 12)))
        img.paste(region, (x, y))
    out = out.with_name(out.stem + ("-" + hashlib.sha1(repr(v.get("crop")).encode()).hexdigest()[:6] if v.get("crop") or v.get("blur") else "") + ".png") if (v.get("crop") or v.get("blur")) else out
    img.save(out)
    host = re.sub(r"^https?://(www\.)?", "", page_url).split("/")[0]
    basis = "public_domain_us_gov" if gov_domain(page_url) else "fair_use_commentary"
    return Exhibit("screenshot", basis, str(out), credit=v.get("credit") or f"Screenshot: {host}", url=page_url,
                   notes=["Shown briefly while the hosts discuss it."] if basis == "fair_use_commentary" else [])


def resolve(v: dict, fmt: str, dest: Path, used: set[str], story_dir: Path | None = None) -> Exhibit:
    src = v.get("source")
    if src == "wikimedia":
        a = _wikimedia(v.get("query", ""), dest, used)
        if not a:
            raise ExhibitError(f"no reusable Wikimedia image for {v.get('query')!r}")
        return Exhibit("wikimedia", "license", a.local_path, credit=a.attribution_text or f"{a.author}, {a.license}, via Wikimedia Commons",
                       url=a.url, license=a.license, author=a.author)
    if src == "logo":
        return resolve_logo(v, dest, used)
    if src == "url":
        return resolve_url(v, dest)
    if src == "screenshot":
        return resolve_screenshot(v, dest, fmt)
    if src == "recreation":
        out = dest / f"rec-{hashlib.sha1(repr(sorted(v.items())).encode()).hexdigest()[:12]}.png"
        dest.mkdir(parents=True, exist_ok=True)
        recreation(v).save(out)
        return Exhibit("recreation", "original_recreation", str(out), credit="Recreation by Scam or Nah")
    if src == "own_photo":
        p = (story_dir or Path(".")) / v.get("path", "")
        if not v.get("path") or not p.exists():
            raise ExhibitError(f"own_photo not found: {p}")
        return Exhibit("own_photo", "original", str(p), credit=v.get("credit", "Scam or Nah"))
    raise ExhibitError(f"unknown exhibit source {src!r}")


# ------------------------------------------------------------------ recreations (we draw these)
def _rr(d: ImageDraw.ImageDraw, box, r, **kw):
    d.rounded_rectangle(box, r, **kw)


def recreation(v: dict, size=(1200, 1200)) -> Image.Image:
    """Draw a clean mock-up of a scam message. Text is defanged; sender is masked."""
    kind = v.get("kind", "sms")
    text = defang(v.get("text", ""))
    sender = defang(v.get("sender", "Unknown"))
    w, h = size
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if kind in ("sms", "dm", "chat"):
        pw = int(w * 0.7)
        f_b = font(40, "regular")
        msgs = v.get("messages") or [{"from": "them", "text": v.get("text", "")}]
        laid = []
        for m in msgs:
            lines = wrap(d, defang(m["text"]), f_b, int(pw * 0.68))
            laid.append((m.get("from") == "me", lines, 26 + len(lines) * 52 + 20))
        content = sum(b[2] + 24 for b in laid)
        ph = min(h, max(int(pw * 1.15), 300 + content + 90))
        x0, y0 = (w - pw) // 2, (h - ph) // 2
        _rr(d, (x0, y0, x0 + pw, y0 + ph), 70, fill=(18, 18, 22), outline=(70, 70, 78), width=6)
        _rr(d, (x0 + 18, y0 + 18, x0 + pw - 18, y0 + ph - 18), 54, fill=(245, 245, 247))
        d.ellipse((w // 2 - 40, y0 + 64, w // 2 + 40, y0 + 144), fill=(170, 175, 185))
        d.text((w // 2, y0 + 166), sender, font=font(36, "semibold"), fill=INKD, anchor="ma")
        d.text((w // 2, y0 + 212), v.get("meta", "Text Message · Today 9:41 AM"), font=font(26, "regular"), fill=DIM, anchor="ma")
        y = y0 + 280
        for mine, lines, bh in laid:
            bw = int(max(d.textlength(l, font=f_b) for l in lines) + 56)
            bx = x0 + pw - 50 - bw if mine else x0 + 50
            _rr(d, (bx, y, bx + bw, y + bh), 34, fill=(10, 132, 255) if mine else (229, 229, 234))
            for i, l in enumerate(lines):
                d.text((bx + 28, y + 24 + i * 52), l, font=f_b, fill=(255, 255, 255) if mine else INKD)
            y += bh + 24
    elif kind == "email":
        bw_, bh_ = int(w * 0.92), int(h * 0.8)
        x0, y0 = (w - bw_) // 2, (h - bh_) // 2
        _rr(d, (x0, y0, x0 + bw_, y0 + bh_), 26, fill=PAPER, outline=(200, 200, 205), width=3)
        _rr(d, (x0, y0, x0 + bw_, y0 + 70), 26, fill=(232, 232, 236))
        for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            d.ellipse((x0 + 28 + i * 34, y0 + 24, x0 + 50 + i * 34, y0 + 46), fill=c)
        f_h, f_l = font(30, "semibold"), font(26, "regular")
        d.text((x0 + 40, y0 + 100), f"From: {sender}", font=f_l, fill=DIM)
        d.text((x0 + 40, y0 + 145), defang(v.get("subject", "")), font=f_h, fill=INKD)
        d.line((x0 + 40, y0 + 200, x0 + bw_ - 40, y0 + 200), fill=(215, 215, 220), width=2)
        for i, l in enumerate(wrap(d, text, f_l, bw_ - 80)[:16]):
            d.text((x0 + 40, y0 + 230 + i * 38), l, font=f_l, fill=INKD)
    else:  # popup / ad
        bw_, bh_ = int(w * 0.86), int(h * 0.56)
        x0, y0 = (w - bw_) // 2, (h - bh_) // 2
        _rr(d, (x0, y0, x0 + bw_, y0 + bh_), 22, fill=(255, 255, 255), outline=RED, width=8)
        _rr(d, (x0, y0, x0 + bw_, y0 + 96), 22, fill=RED)
        d.text((w // 2, y0 + 48), defang(v.get("subject", "WARNING")), font=font(40, "black"), fill=(255, 255, 255), anchor="mm")
        f_l = font(34, "semibold")
        for i, l in enumerate(wrap(d, text, f_l, bw_ - 90)[:8]):
            d.text((w // 2, y0 + 150 + i * 48), l, font=f_l, fill=INKD, anchor="ma")
        if v.get("button"):
            _rr(d, (w // 2 - 200, y0 + bh_ - 120, w // 2 + 200, y0 + bh_ - 40), 16, fill=(10, 132, 255))
            d.text((w // 2, y0 + bh_ - 80), v["button"], font=font(32, "bold"), fill=(255, 255, 255), anchor="mm")
    bbox = img.getbbox()
    return img.crop(bbox) if bbox else img


# ------------------------------------------------------------------ the card
def card(ex: Exhibit, size: tuple[int, int], label: str = "EXHIBIT A", caption: str = "",
         verdict_hint: str | None = None) -> Image.Image:
    """Frame an exhibit for the screen: evidence-board backdrop, the image, label tab, caption,
    credit line and a basis badge (RECREATION / SCREENSHOT / LOGO)."""
    w, h = size
    portrait = h > w
    bg = Image.new("RGB", size, (20, 22, 30))
    d = ImageDraw.Draw(bg)
    for y in range(0, h, 6):              # subtle scanlines so it reads as "on the screen"
        d.line((0, y, w, y), fill=(24, 27, 36))
    pad = int(min(w, h) * 0.06)
    cap_h = int(h * (0.16 if portrait else 0.17))
    box = (pad, pad + int(h * 0.05), w - pad, h - pad - cap_h)
    bw, bh = box[2] - box[0], box[3] - box[1]
    src = Image.open(ex.local_path).convert("RGBA")
    inner = (bw - 60, bh - 60)
    cut_out = src.getextrema()[3][0] < 250            # has transparency: logos, recreations
    if ex.source == "logo":
        src = ImageOps.contain(src, (int(inner[0] * 0.5), int(inner[1] * 0.6)))
        tile = Image.new("RGBA", (int(inner[0] * 0.9), inner[1]), (34, 38, 50, 255))
        tile.alpha_composite(src, ((tile.width - src.width) // 2, (tile.height - src.height) // 2))
        src, cut_out = tile, False
    if cut_out:
        mat = ImageOps.contain(src, inner)
    else:
        src = ImageOps.contain(src, (inner[0] - 28, inner[1] - 28))
        mat = Image.new("RGBA", (src.width + 28, src.height + 28), PAPER + (255,))   # paper mat, like a pinned photo
        mat.alpha_composite(src, (14, 14))
        tilt = -1.2 if sum(map(ord, ex.local_path)) % 2 else 1.2
        mat = mat.rotate(tilt, expand=True, resample=Image.BICUBIC)
    shadow = Image.new("RGBA", mat.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 150), mask=mat.split()[3])
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    ox = box[0] + (bw - mat.width) // 2
    oy = box[1] + (bh - mat.height) // 2
    bg.paste(shadow, (ox + 12, oy + 16), shadow)
    bg.paste(mat, (ox, oy), mat)
    # label tab
    f_label = font(int(min(w, h) * 0.04), "black")
    tw = int(d.textlength(label, font=f_label)) + 48
    accent = {"scam": RED, "sus": AMBER, "nah": GREEN}.get((verdict_hint or "").lower(), AMBER)
    _rr(d, (pad, pad - 10, pad + tw, pad + int(h * 0.05) + 6), 10, fill=accent)
    d.text((pad + 24, pad + int(h * 0.025) - 2), label, font=f_label, fill=(15, 15, 18), anchor="lm")
    badge = {"recreation": "RECREATION", "screenshot": "SCREENSHOT", "logo": "LOGO · FOR IDENTIFICATION",
             "own_photo": "OUR PHOTO"}.get(ex.source)
    if badge:
        f_b = font(int(min(w, h) * 0.024), "bold")
        bwid = int(d.textlength(badge, font=f_b)) + 48
        _rr(d, (w - pad - bwid, pad - 4, w - pad, pad + int(h * 0.04)), 8, outline=(230, 230, 230), width=3)
        d.text((w - pad - bwid // 2, pad + int(h * 0.018)), badge, font=f_b, fill=(230, 230, 230), anchor="mm")
    # caption + credit
    f_cap = font(int(min(w, h) * (0.05 if portrait else 0.045)), "bold")
    cy = h - pad - cap_h + int(cap_h * 0.12)
    for i, line in enumerate(wrap(d, caption, f_cap, w - 2 * pad)[:2]):
        d.text((pad, cy + i * int(f_cap.size * 1.15)), line, font=f_cap, fill=(245, 245, 240))
    f_cr = font(int(min(w, h) * 0.022), "regular")
    credit = ex.credit + (f" · {BASES[ex.basis]}" if ex.basis in ("fair_use_commentary", "nominative_trademark") else "")
    for i, line in enumerate(wrap(d, credit, f_cr, w - 2 * pad)[:2]):
        d.text((pad, h - pad - int(f_cr.size * 1.3) * (2 - i) + 6), line, font=f_cr, fill=(160, 165, 175))
    return bg
