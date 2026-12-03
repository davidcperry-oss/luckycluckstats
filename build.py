#!/usr/bin/env python3
"""Builds the luckycluckstats.com pages from public Powerball draw history.

Run with no arguments to download the latest data from data.ny.gov, or pass
--csv path/to/file.csv to build from a local copy. Standard library only.

Writes: index.html, powerball-number-frequency/index.html, sitemap.xml
"""
import argparse
import csv
import hashlib
import io
import json
import sys
import urllib.request
from datetime import date, datetime
from html import escape
from pathlib import Path

SITE = "https://luckycluckstats.com"
APP_ID = "6800080580"
APP_URL = "https://apps.apple.com/us/app/lucky-cluck-lottery-stats/id6800080580"
DATA_URL = "https://data.ny.gov/resource/d6yy-54nr.csv?$limit=50000"
MM_URL = "https://data.ny.gov/resource/5xaw-6ayf.csv?$order=draw_date%20DESC&$limit=5"
SOURCE_PAGE = "https://data.ny.gov/d/d6yy-54nr"

# Powerball has used 5 of 69 white balls plus 1 of 26 red balls since this date.
# Earlier drawings used different number ranges, so they are left out.
FORMAT_START = date(2015, 10, 7)
WHITE_MAX, RED_MAX = 69, 26
ROOT = Path(__file__).resolve().parent
# Changes whenever styles.css changes, so browsers never pair new pages with an old cached stylesheet.
CSS_VERSION = hashlib.md5((ROOT / "styles.css").read_bytes()).hexdigest()[:8]


def parse_date(text):
    text = text.strip()
    for fmt, size in (("%Y-%m-%d", 10), ("%m/%d/%Y", 10)):
        try:
            return datetime.strptime(text[:size], fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unrecognized date: {text!r}")


def load_draws(raw):
    """Returns [(date, [w1..w5], powerball)] newest first, current format only."""
    reader = csv.reader(io.StringIO(raw))
    header = [h.strip().lower().replace(" ", "_") for h in next(reader)]
    d_col, n_col = header.index("draw_date"), header.index("winning_numbers")
    draws = {}
    for row in reader:
        if len(row) <= max(d_col, n_col) or not row[d_col].strip():
            continue
        day = parse_date(row[d_col])
        if day < FORMAT_START:
            continue
        nums = [int(n) for n in row[n_col].split()]
        if len(nums) != 6:
            raise ValueError(f"{day}: expected 6 numbers, got {row[n_col]!r}")
        white, red = nums[:5], nums[5]
        if len(set(white)) != 5 or not all(1 <= n <= WHITE_MAX for n in white):
            raise ValueError(f"{day}: bad white balls {white}")
        if not 1 <= red <= RED_MAX:
            raise ValueError(f"{day}: bad Powerball {red}")
        draws[day] = (day, white, red)
    ordered = sorted(draws.values(), key=lambda d: d[0], reverse=True)
    if len(ordered) < 1000:
        raise ValueError(f"only {len(ordered)} drawings parsed; refusing to publish")
    return ordered


def load_latest_mega(raw):
    """Returns (date, [w1..w5], mega_ball) for the newest Mega Millions drawing."""
    reader = csv.reader(io.StringIO(raw))
    header = [h.strip().lower().replace(" ", "_") for h in next(reader)]
    d_col, n_col, m_col = header.index("draw_date"), header.index("winning_numbers"), header.index("mega_ball")
    rows = []
    for row in reader:
        if len(row) <= max(d_col, n_col, m_col) or not row[d_col].strip():
            continue
        white, mega = [int(n) for n in row[n_col].split()], int(row[m_col])
        if len(set(white)) != 5 or not all(1 <= n <= 70 for n in white) or not 1 <= mega <= 25:
            raise ValueError(f"bad Mega Millions row {row}")
        rows.append((parse_date(row[d_col]), white, mega))
    if not rows:
        raise ValueError("no Mega Millions drawings found")
    return max(rows, key=lambda r: r[0])


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "luckycluckstats-build"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8")


def tally(draws, top, pick):
    """Per number: times drawn, date last drawn, drawings since last drawn."""
    stats = {n: {"count": 0, "last": None, "since": None} for n in range(1, top + 1)}
    for i, draw in enumerate(draws):
        for n in pick(draw):
            s = stats[n]
            s["count"] += 1
            if s["last"] is None:
                s["last"], s["since"] = draw[0], i
    return stats


def long_date(d):
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def heat_style(count, low, high):
    t = 0.5 if high == low else (count - low) / (high - low)
    a, b = (233, 234, 249), (30, 27, 110)
    rgb = [round(a[i] + (b[i] - a[i]) * t) for i in range(3)]
    text = "#fff" if t > 0.45 else "#15173d"
    return f"background:rgb({rgb[0]},{rgb[1]},{rgb[2]});color:{text}"


def head(title, description, path, prefix, extra=""):
    url = f"{SITE}{path}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description)}">
<link rel="canonical" href="{url}">
<meta name="apple-itunes-app" content="app-id={APP_ID}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Lucky Cluck Stats">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE}/img/social-card.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="628">
<meta property="og:image:alt" content="Lucky Cluck: Lottery Stats app icon with a Download on the App Store badge">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,700;12..96,800&family=Figtree:wght@400;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{prefix}styles.css?v={CSS_VERSION}">
{extra}</head>
<body>
<header class="site-header">
  <div class="wrap">
    <a class="brand" href="{prefix or './'}">Lucky Cluck</a>
    <nav class="site-nav" aria-label="Main">
      <a href="{prefix}powerball-number-frequency/">Powerball frequency</a>
      <a href="{APP_URL}">Get the app</a>
    </nav>
  </div>
</header>
"""


def footer(prefix):
    return f"""<footer class="site-footer">
  <div class="wrap">
    <p>Lottery drawings are random, independent events. Past results do not predict future outcomes, and no number is due. Draw history comes from public records published at <a href="{SOURCE_PAGE}">data.ny.gov</a>.</p>
    <p>Lucky Cluck is an independent tool from People Capital Management LLC. It is not affiliated with or endorsed by the Multi-State Lottery Association, the Mega Millions Consortium, or any state lottery. Powerball and Mega Millions are trademarks of their respective owners. For entertainment and informational purposes only. You must be 18 or older to play.</p>
    <p><a href="{prefix}privacy/">Privacy policy</a></p>
  </div>
</footer>
</body>
</html>
"""


def balls(white, special, cls="red", name="Powerball"):
    items = "".join(f'<li class="ball">{n}</li>' for n in white)
    return f'<ul class="balls">{items}<li class="ball {cls}" aria-label="{name} {special}">{special}</li></ul>'


SHOTS_SCRIPT = """<script>
(function () {
  var frame = document.querySelector('.shots-frame');
  if (!frame) return;
  var list = frame.querySelector('.shots'), prev = frame.querySelector('.prev'), next = frame.querySelector('.next');
  var calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function update() {
    var max = list.scrollWidth - list.clientWidth;
    var scrollable = max > 4;
    prev.hidden = next.hidden = !scrollable;
    prev.disabled = list.scrollLeft <= 4;
    next.disabled = list.scrollLeft >= max - 4;
    frame.classList.toggle('more-right', scrollable && !next.disabled);
    frame.classList.toggle('more-left', scrollable && !prev.disabled);
  }
  function slide(dir) {
    list.scrollBy({ left: dir * list.clientWidth * 0.8, behavior: calm ? 'auto' : 'smooth' });
  }
  prev.addEventListener('click', function () { slide(-1); });
  next.addEventListener('click', function () { slide(1); });
  list.addEventListener('scroll', update, { passive: true });
  window.addEventListener('resize', update);
  window.addEventListener('load', update);
  update();
})();
</script>"""


def build_home(draws, mega=None):
    day, white, red = draws[0]
    mega_html = ""
    if mega:
        mega_html = f"""
      <div class="draw">
        <p class="draw-label">Latest Mega Millions drawing in our data: {long_date(mega[0])}</p>
        {balls(mega[1], mega[2], "mega", "Mega Ball")}
      </div>"""
    schema = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "Lucky Cluck: Lottery Stats",
        "description": "Backtest your numbers against thousands of past Powerball and Mega Millions drawings. No ads, no subscriptions, one purchase.",
        "applicationCategory": "EntertainmentApplication",
        "operatingSystem": "iOS 18.6 or later, iPadOS 18.6 or later, macOS 15.6 or later",
        "url": f"{SITE}/",
        "downloadUrl": APP_URL,
        "offers": {"@type": "Offer", "price": "2.99", "priceCurrency": "USD"},
        "author": {"@type": "Organization", "name": "People Capital Management LLC"},
    }
    extra = f'<script type="application/ld+json">{json.dumps(schema)}</script>\n'
    features = [
        ("Backtest your numbers", "Enter birthdays, anniversaries, or any favorite numbers and see how often they hit and what they would have won."),
        ("Hot and cold heatmaps", "See which numbers have been drawn most often lately and which have gone months without appearing."),
        ("Strategy-based lines", "Generate lines built around momentum, overdue numbers, or high and low balance when you want something other than a Quick Pick."),
        ("Wheeling systems", "Choose 6 to 10 numbers and generate every possible 5-ball combination. Handy for office pools."),
        ("Jackpot map", "Explore historical jackpot wins across every participating state."),
        ("Pattern analytics", "Dig into odd and even splits, draw sum distributions, and number property ratios."),
        ("PDF reports", "Export your analysis to share with your pool or keep for your records."),
    ]
    shots = [
        ("backtest", "Backtest your numbers", "My Tickets screen showing a set of numbers checked against past Powerball drawings, showing how many wins and how much each would have paid"),
        ("dashboard", "Latest draw and prize tiers", "Dashboard showing the most recent Powerball drawing, estimated jackpot, and prize tiers"),
        ("frequency", "Number frequency", "Frequency screen showing how many times each Powerball number has been drawn"),
        ("trends", "Rolling trends", "Trends chart comparing how often three Mega Millions numbers appeared in the last 30 drawings"),
        ("strategies", "How strategies really performed", "Table comparing each number-picking strategy with a random baseline across past drawings"),
        ("jackpot-calculator", "Jackpot take-home calculator", "Calculator estimating lump sum and annuity payouts after federal and state tax"),
        ("draw-history", "Draw history and winners by state", "Map of Mega Millions jackpot wins by state above a list of recent drawings"),
    ]
    shots_html = "".join(
        f'<li><figure><img src="img/{name}.webp" alt="{escape(alt)}" width="600" height="1304" loading="lazy">'
        f"<figcaption>{escape(cap)}</figcaption></figure></li>"
        for name, cap, alt in shots
    )
    feature_html = "".join(f"<li><h3>{escape(t)}</h3><p>{escape(d)}</p></li>" for t, d in features)
    return head(
        "Lucky Cluck: Powerball and Mega Millions Stats App",
        "Would your lucky numbers have ever won? Backtest them against thousands of past Powerball and Mega Millions drawings. One purchase, no ads, no subscriptions.",
        "/", "", extra,
    ) + f"""<main>
<section class="hero">
  <div class="wrap">
    <h1>Would your lucky numbers have ever won?</h1>
    <p class="lede">Lucky Cluck checks your numbers against thousands of past Powerball and Mega Millions drawings and shows every hit and every dollar.</p>
    <div class="hero-actions">
      <a class="badge" href="{APP_URL}"><img src="img/app-store-badge.svg" alt="Download Lucky Cluck on the App Store" width="120" height="40"></a>
      <span class="price-note">$2.99 once. No ads, no subscriptions.</span>
    </div>
    <div class="draws">
      <div class="draw">
        <p class="draw-label">Latest Powerball drawing in our data: {long_date(day)}</p>
        {balls(white, red)}
      </div>{mega_html}
    </div>
  </div>
</section>

<section class="section shots-section">
  <div class="wrap">
    <h2>Inside the app</h2>
    <p class="section-intro">Real screens from Lucky Cluck on iPhone. Scroll sideways to see more.</p>
    <div class="shots-frame">
      <button class="shots-nav prev" type="button" aria-label="Previous screenshots" hidden><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
      <ul class="shots" tabindex="0" aria-label="App screenshots">{shots_html}</ul>
      <button class="shots-nav next" type="button" aria-label="More screenshots" hidden><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
    </div>
{SHOTS_SCRIPT}
  </div>
</section>

<section class="section tint">
  <div class="wrap">
    <h2>What the app does</h2>
    <p class="section-intro">Every feature works for both Powerball and Mega Millions, on iPhone, iPad, and Mac.</p>
    <ul class="features">{feature_html}</ul>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>Free stats on this site</h2>
    <p class="section-intro">Rebuilt from public draw records, no app required.</p>
    <ul class="stat-links">
      <li><a href="powerball-number-frequency/"><strong>Powerball number frequency</strong><span>How often each number has been drawn across {len(draws):,} drawings</span></a></li>
    </ul>
  </div>
</section>

<section class="section tint">
  <div class="wrap narrow">
    <h2>Honest by design</h2>
    <p>Lottery drawings are random, independent events. Past results do not predict future outcomes, and no formula can guarantee a win.</p>
    <p>Lucky Cluck exists to make historical data transparent, interactive, and fun to explore. It will never tell you a number is due.</p>
  </div>
</section>
</main>
""" + footer("")


def build_frequency(draws):
    total = len(draws)
    latest, white_latest, red_latest = draws[0]
    white = tally(draws, WHITE_MAX, lambda d: d[1])
    red = tally(draws, RED_MAX, lambda d: [d[2]])
    assert sum(s["count"] for s in white.values()) == total * 5
    assert sum(s["count"] for s in red.values()) == total
    expected_white = total * 5 / WHITE_MAX
    expected_red = total / RED_MAX

    def grid(stats, cls=""):
        counts = [s["count"] for s in stats.values()]
        low, high = min(counts), max(counts)
        cells = "".join(
            f'<li><span class="ball" style="{heat_style(s["count"], low, high)}">{n}</span>'
            f'<span class="count">{s["count"]}</span></li>'
            for n, s in stats.items()
        )
        return f'<ul class="heat {cls}">{cells}</ul>'

    def ranked(stats, reverse):
        order = sorted(stats.items(), key=lambda kv: (-kv[1]["count"] if reverse else kv[1]["count"], kv[0]))[:10]
        rows = "".join(
            f'<li><span class="ball">{n}</span><span>{s["count"] / total:.1%} of drawings</span>'
            f'<span class="n">{s["count"]} times</span></li>'
            for n, s in order
        )
        return f'<ol class="rank">{rows}</ol>', order

    most_html, most = ranked(white, True)
    least_html, least = ranked(white, False)

    def table(stats, expected, label):
        rows = "".join(
            f'<tr><th scope="row">{n}</th><td>{s["count"]}</td><td>{s["count"] / total:.1%}</td>'
            f'<td>{(round(s["count"] - expected) or 0):+d}</td>'
            f'<td>{long_date(s["last"]) if s["last"] else "Not yet"}</td>'
            f'<td>{s["since"] if s["since"] is not None else total}</td></tr>'
            for n, s in stats.items()
        )
        return (
            '<div class="table-scroll"><table><thead><tr>'
            f'<th scope="col">{label}</th><th scope="col">Times drawn</th><th scope="col">Share of drawings</th>'
            '<th scope="col">Versus average</th><th scope="col">Last drawn</th><th scope="col">Drawings since</th>'
            f'</tr></thead><tbody>{rows}</tbody></table></div>'
        )

    top_n, top_s = most[0]
    low_n, low_s = least[0]
    description = (
        f"How often each Powerball number has been drawn in {total:,} drawings since October 2015. "
        f"Most common: {top_n} ({top_s['count']} times). Updated through {long_date(latest)}."
    )
    return head(
        "Powerball Number Frequency: Most Common Numbers | Lucky Cluck",
        description, "/powerball-number-frequency/", "../",
    ) + f"""<main>
<section class="page-head">
  <div class="wrap">
    <p class="crumbs"><a href="../">Lucky Cluck</a> / Powerball number frequency</p>
    <h1>Powerball number frequency</h1>
    <p class="lede">How often each number has come up in the {total:,} drawings since the current game format began on {long_date(FORMAT_START)}. Updated through the {long_date(latest)} drawing.</p>
    <div class="draw">
      <p class="draw-label">Latest drawing in our data: {long_date(latest)}</p>
      {balls(white_latest, red_latest)}
    </div>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>Main numbers, 1 to 69</h2>
    <p class="section-intro">Darker balls have been drawn more often. The figure under each ball is the number of drawings it has appeared in. An average number has appeared about {expected_white:.0f} times.</p>
    {grid(white)}
    <p class="scale"><span>Drawn least ({low_s['count']})</span><i></i><span>Drawn most ({top_s['count']})</span></p>

    <div class="two-up">
      <div><h3>Most common Powerball numbers</h3>{most_html}</div>
      <div><h3>Least common Powerball numbers</h3>{least_html}</div>
    </div>
  </div>
</section>

<section class="section tint">
  <div class="wrap">
    <h2>The red Powerball, 1 to 26</h2>
    <p class="section-intro">The Powerball is drawn from its own set of 26. An average Powerball number has come up about {expected_red:.0f} times.</p>
    {grid(red, "red-set")}
  </div>
</section>

<section class="section">
  <div class="wrap narrow">
    <h2>What these counts can and cannot tell you</h2>
    <p>Every drawing picks 5 of 69 main numbers, so each number has the same 5 in 69 chance (about 7.2%) every time. Over {total:,} drawings that works out to about {expected_white:.0f} appearances each.</p>
    <p>Real results never land exactly on the average. The gap between {top_n} ({top_s['count']} times) and {low_n} ({low_s['count']} times) is the kind of spread that random drawings produce by themselves. A number that has come up often is not hot, and a number that has been missing is not due. The next drawing does not know about the last one.</p>
    <p>Drawings before {long_date(FORMAT_START)} are left out because the game used a different range of numbers then, which would make the counts unfair to compare.</p>
  </div>
</section>

<section class="section tint">
  <div class="wrap">
    <h2>Every main number</h2>
    <p class="section-intro">Versus average shows how many more or fewer times a number has been drawn than the {expected_white:.0f} expected. Drawings since counts how many drawings have passed since it last appeared.</p>
    {table(white, expected_white, "Number")}
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>Every Powerball</h2>
    {table(red, expected_red, "Powerball")}
  </div>
</section>

<section class="section">
  <div class="wrap">
    <div class="callout">
      <h2>Check your own numbers</h2>
      <p>Lucky Cluck backtests any set of numbers against every past Powerball and Mega Millions drawing and shows what they would have won. $2.99 once, with no ads and no subscriptions.</p>
      <a class="badge" href="{APP_URL}"><img src="../img/app-store-badge.svg" alt="Download Lucky Cluck on the App Store" width="120" height="40"></a>
    </div>
  </div>
</section>
</main>
""" + footer("../")


PRIVACY_UPDATED = date(2026, 12, 2)
CONTACT_EMAIL = "support@peoplecapitalmgt.com"


def build_privacy():
    return head(
        "Privacy Policy | Lucky Cluck",
        "Privacy policy for the Lucky Cluck app and luckycluckstats.com. The app does not collect your data.",
        "/privacy/", "../",
    ) + f"""<main>
<section class="page-head">
  <div class="wrap">
    <p class="crumbs"><a href="../">Lucky Cluck</a> / Privacy policy</p>
    <h1>Privacy policy</h1>
    <p class="lede">This policy covers the Lucky Cluck app and the luckycluckstats.com website, both provided by People Capital Management LLC. Last updated {long_date(PRIVACY_UPDATED)}.</p>
  </div>
</section>

<section class="section">
  <div class="wrap narrow policy">
    <h2>The short version</h2>
    <p>We do not collect, store, sell, or share personal information from the Lucky Cluck app. There are no accounts, no ads, and no tracking.</p>

    <h2>The app</h2>
    <p>Lucky Cluck does not ask you to create an account and does not send the numbers, tickets, or reports you create to us. What you enter stays on your device, and deleting the app removes it.</p>
    <p>The app downloads public lottery results over the internet. As with any internet request, the services that deliver those results can see technical details such as your IP address. We do not receive or keep that information.</p>
    <p>If you turn on notifications, they are delivered through Apple using your device settings, and you can turn them off at any time in Settings.</p>
    <p>If you scan a ticket, the app uses your camera only to read the numbers on that ticket. Camera access is controlled by you in Settings.</p>
    <p>The app is sold through the Apple App Store. Apple handles your purchase and payment details under its own privacy policy, and we never see your payment information.</p>

    <h2>This website</h2>
    <p>This website does not use cookies, analytics, or advertising trackers, and it has no forms or accounts.</p>
    <p>The site is hosted by GitHub Pages and loads its typefaces from Google Fonts. Those providers receive standard technical information, such as your IP address and browser type, when your browser requests a page or a font. Their handling of that information is covered by the GitHub and Google privacy policies.</p>

    <h2>Children</h2>
    <p>Lucky Cluck is intended for adults aged 18 and over. We do not knowingly collect information from children.</p>

    <h2>Changes to this policy</h2>
    <p>If this policy changes, the new version will be posted on this page with a new date.</p>

    <h2>Contact</h2>
    <p>Questions about this policy can be sent to People Capital Management LLC at <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>
  </div>
</section>
</main>
""" + footer("../")


def build_sitemap(latest):
    pages = ["/", "/powerball-number-frequency/", "/privacy/"]
    urls = "".join(f"<url><loc>{SITE}{p}</loc><lastmod>{latest.isoformat()}</lastmod></url>" for p in pages)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", help="build from a local CSV instead of downloading")
    parser.add_argument("--mm-csv", help="local Mega Millions CSV (only used with --csv)")
    args = parser.parse_args()
    if args.csv:
        raw = Path(args.csv).read_text(encoding="utf-8")
    else:
        raw = fetch(DATA_URL)
    draws = load_draws(raw)
    mega = None
    try:  # the Mega Millions line is optional: leave it off rather than fail the build
        mega = load_latest_mega(Path(args.mm_csv).read_text(encoding="utf-8") if args.csv else fetch(MM_URL)) if (args.mm_csv or not args.csv) else None
    except Exception as err:
        print(f"Mega Millions latest drawing skipped: {err}", file=sys.stderr)
    (ROOT / "index.html").write_text(build_home(draws, mega), encoding="utf-8")
    out = ROOT / "powerball-number-frequency"
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text(build_frequency(draws), encoding="utf-8")
    priv = ROOT / "privacy"
    priv.mkdir(exist_ok=True)
    (priv / "index.html").write_text(build_privacy(), encoding="utf-8")
    (ROOT / "sitemap.xml").write_text(build_sitemap(draws[0][0]), encoding="utf-8")
    print(f"Built from {len(draws)} drawings, latest {draws[0][0]}; Mega Millions latest {mega[0] if mega else 'none'}")


if __name__ == "__main__":
    try:
        main()
    except Exception as err:  # leave the published pages untouched on any failure
        print(f"Build failed: {err}", file=sys.stderr)
        sys.exit(1)
