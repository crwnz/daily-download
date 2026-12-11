# Showing real photos, logos and screenshots on Scam or Nah

Viewers trust the verdict more when they can see the actual thing: the text message, the product,
the company, the warning. We can show real things for free, as long as every image has a reason we
are allowed to use it. The pipeline records that reason (the **basis**) for every exhibit in
`stories/son/<id>/exhibits/rights.json`, and `credits.txt` goes in the video description.

This is a practical policy, not legal advice. When something is borderline, use a recreation.

| What you want to show | How | Basis | Notes |
|---|---|---|---|
| The product, a place, a kind of machine | `source: wikimedia` | Licence (CC0, public domain, CC BY) | Credited automatically. Share-alike and non-commercial licences are skipped. |
| A company's logo | `source: logo` | Nominative trademark use | Only to identify who we're talking about. Unaltered, not as our branding, never implying they sponsor or endorse us. Wikimedia Commons first, then Simple Icons (a CC0 set of brand icons). |
| A US government warning (FTC, FBI/IC3, FDA, CPSC, CBP, USPS...) | `source: screenshot` with a `.gov` page, or `source: url` with `basis: public_domain_us_gov` | Public domain | Works of the US federal government aren't copyrighted. Watch for third-party photos embedded on their pages. State and foreign government sites are NOT automatically public domain. |
| A product page, an ad, a news headline, an app store listing | `source: screenshot` | Fair use (commentary and criticism) | We're reviewing or criticising exactly what's on screen. Keep it on screen only while the hosts talk about it, show only what's needed, credit the site, blur names, faces and numbers of private people (`blur` boxes). |
| A scam text, email, DM or pop-up | `source: recreation` | Our original work | We redraw it. Links become `hxxps://example[.]com`, phone numbers are masked. Never send viewers to a live scam site, and never screenshot one from the pipeline. |
| An official product photo | `source: url`, `basis: press_kit`, `terms_url` | Press kit / media terms | Only from the company's own newsroom/media page, and only if its terms allow editorial use. Save the terms URL. |
| Something we bought or filmed | `source: own_photo` | Ours | Best of all. Put files in `stories/son/<id>/media/`. |

Things we don't do:
- Use images from Google Images, Amazon listings, or someone's Instagram as standalone photos.
  (A screenshot of the listing *while reviewing it* is different: that's commentary.)
- Put a brand's logo on a thumbnail in a way that looks like their ad or a partnership.
- Show a private person's face, name or number, even if they were the scammer in a screenshot.
- Use a real person's likeness or voice in a joke (AI or otherwise). The cast is all original.

## How it runs

```
python -m ddl.son.cli exhibits stories/son/<id>/pack.json
```

For every `exhibit` scene it fetches or draws the image and frames it as an **exhibit card**: an
evidence-board backdrop, an `EXHIBIT A/B/C` tab in the verdict colour, a badge (`RECREATION`,
`SCREENSHOT`, `LOGO · FOR IDENTIFICATION`), the caption, and the credit line. Cards are 1920x1080
for long videos and 1080x1920 for Shorts, so the renderer can show them like any `image` scene.

The `Scam or Nah exhibits` GitHub workflow runs this automatically when a pack is pushed (it has the
network access and a headless browser for screenshots and logo rendering), and commits the cards,
`rights.json` and `credits.txt` next to the pack.
