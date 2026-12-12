#!/usr/bin/env python3
"""Builds the luckycluckstats.com pages from public Powerball and Mega Millions draw history.

Run with no arguments to download the latest data from data.ny.gov, or pass
--csv path/to/file.csv (and --mm-csv for Mega Millions) to build from local
copies. Standard library only.

Writes: index.html, powerball-number-frequency/index.html,
mega-millions-number-frequency/index.html, privacy/index.html, sitemap.xml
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
MM_DATA_URL = "https://data.ny.gov/resource/5xaw-6ayf.csv?$limit=50000"
SOURCE_PAGE = "https://data.ny.gov/d/d6yy-54nr"
MM_SOURCE_PAGE = "https://data.ny.gov/d/5xaw-6ayf"

# Powerball has used 5 of 69 white balls plus 1 of 26 red balls since this date.
# Earlier drawings used different number ranges, so they are left out.
FORMAT_START = date(2015, 10, 7)
WHITE_MAX, RED_MAX = 69, 26

# Mega Millions has drawn 5 of 70 white balls since this date. Earlier drawings
# used a different range (5 of 75), so they are left out.
MM_FORMAT_START = date(2017, 10, 31)
# From this drawing on, the gold Mega Ball is drawn from 1 to 24. Before it, from 1 to 25.
MM_BALL_CHANGE = date(2025, 4, 8)
MM_WHITE_MAX, MM_BALL_MAX, MM_OLD_BALL_MAX = 70, 24, 25
MM_PATH = "mega-millions-number-frequency"
# Set in main(): the nav, home page, and sitemap only point at the Mega Millions page once it exists.
HAS_MEGA_PAGE = False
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


def load_mega_draws(raw):
    """Returns [(date, [w1..w5], mega_ball)] newest first, 5-of-70 format only."""
    reader = csv.reader(io.StringIO(raw))
    header = [h.strip().lower().replace(" ", "_") for h in next(reader)]
    d_col, n_col, m_col = header.index("draw_date"), header.index("winning_numbers"), header.index("mega_ball")
    draws = {}
    for row in reader:
        if len(row) <= max(d_col, n_col, m_col) or not row[d_col].strip():
            continue
        day = parse_date(row[d_col])
        if day < MM_FORMAT_START:
            continue
        white, mega = [int(n) for n in row[n_col].split()], int(row[m_col])
        if len(white) != 5 or len(set(white)) != 5 or not all(1 <= n <= MM_WHITE_MAX for n in white):
            raise ValueError(f"{day}: bad Mega Millions white balls {white}")
        top = MM_BALL_MAX if day >= MM_BALL_CHANGE else MM_OLD_BALL_MAX
        if not 1 <= mega <= top:
            raise ValueError(f"{day}: bad Mega Ball {mega}")
        draws[day] = (day, white, mega)
    ordered = sorted(draws.values(), key=lambda d: d[0], reverse=True)
    if len(ordered) < 800:
        raise ValueError(f"only {len(ordered)} Mega Millions drawings parsed; refusing to publish")
    return ordered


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


def heat_grid(stats, cls=""):
    counts = [s["count"] for s in stats.values()]
    low, high = min(counts), max(counts)
    cells = "".join(
        f'<li><span class="ball" style="{heat_style(s["count"], low, high)}">{n}</span>'
        f'<span class="count">{s["count"]}</span></li>'
        for n, s in stats.items()
    )
    return f'<ul class="heat {cls}">{cells}</ul>'


def ranked(stats, total, reverse):
    order = sorted(stats.items(), key=lambda kv: (-kv[1]["count"] if reverse else kv[1]["count"], kv[0]))[:10]
    rows = "".join(
        f'<li><span class="ball">{n}</span><span>{s["count"] / total:.1%} of drawings</span>'
        f'<span class="n">{s["count"]} times</span></li>'
        for n, s in order
    )
    return f'<ol class="rank">{rows}</ol>', order


def stat_table(stats, total, expected, label):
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


def head(title, description, path, prefix, extra=""):
    url = f"{SITE}{path}"
    mega_link = f'\n      <a href="{prefix}{MM_PATH}/">Mega Millions</a>' if HAS_MEGA_PAGE else ""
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
      <a href="{prefix}powerball-number-frequency/">Powerball</a>{mega_link}
      <a href="{APP_URL}">Get the app</a>
    </nav>
  </div>
</header>
"""


def footer(prefix, source=SOURCE_PAGE):
    return f"""<footer class="site-footer">
  <div class="wrap">
    <p>Lottery drawings are random, independent events. Past results do not predict future outcomes, and no number is due. Draw history comes from public records published at <a href="{source}">data.ny.gov</a>.</p>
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


def build_home(draws, mega=None, mega_total=None):
    day, white, red = draws[0]
    mega_stat_link = ""
    if HAS_MEGA_PAGE:
        span = f"How often each number has been drawn across {mega_total:,} drawings" if mega_total else "How often each number has been drawn"
        mega_stat_link = f"""
      <li><a href="{MM_PATH}/"><strong>Mega Millions number frequency</strong><span>{span}</span></a></li>"""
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
      <li><a href="powerball-number-frequency/"><strong>Powerball number frequency</strong><span>How often each number has been drawn across {len(draws):,} drawings</span></a></li>{mega_stat_link}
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

    most_html, most = ranked(white, total, True)
    least_html, least = ranked(white, total, False)

    more_stats = ""
    if HAS_MEGA_PAGE:
        more_stats = f"""
<section class="section tint">
  <div class="wrap">
    <h2>More free stats</h2>
    <ul class="stat-links">
      <li><a href="../{MM_PATH}/"><strong>Mega Millions number frequency</strong><span>The same counts for the other big jackpot game</span></a></li>
    </ul>
  </div>
</section>
"""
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
    {heat_grid(white)}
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
    {heat_grid(red, "red-set")}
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
    {stat_table(white, total, expected_white, "Number")}
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>Every Powerball</h2>
    {stat_table(red, total, expected_red, "Powerball")}
  </div>
</section>
{more_stats}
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


def build_mega_frequency(draws):
    total = len(draws)
    latest, white_latest, mega_latest = draws[0]
    white = tally(draws, MM_WHITE_MAX, lambda d: d[1])
    gold = tally(draws, MM_OLD_BALL_MAX, lambda d: [d[2]])
    assert sum(s["count"] for s in white.values()) == total * 5
    assert sum(s["count"] for s in gold.values()) == total
    # Mega Ball 25 left the game on MM_BALL_CHANGE, so it is reported separately instead of ranked.
    retired = gold.pop(MM_OLD_BALL_MAX)
    new_era = sum(1 for d in draws if d[0] >= MM_BALL_CHANGE)
    old_era = total - new_era
    expected_white = total * 5 / MM_WHITE_MAX
    # Numbers 1 to 24 had a 1 in 25 chance in each older drawing and a 1 in 24 chance in each newer one.
    expected_gold = old_era / MM_OLD_BALL_MAX + new_era / MM_BALL_MAX

    most_html, most = ranked(white, total, True)
    least_html, least = ranked(white, total, False)
    top_n, top_s = most[0]
    low_n, low_s = least[0]
    gold_top = max(gold.items(), key=lambda kv: (kv[1]["count"], -kv[0]))
    gold_low = min(gold.items(), key=lambda kv: (kv[1]["count"], kv[0]))
    times = lambda n: "once" if n == 1 else f"{n} times"
    retired_note = (
        f"Mega Ball 25 came up {times(retired['count'])} in the {old_era:,} drawings it was part of, most recently on {long_date(retired['last'])}."
        if retired["last"] else
        f"Mega Ball 25 was never drawn in the {old_era:,} drawings it was part of."
    )
    description = (
        f"The most common Mega Millions numbers across {total:,} drawings since October 2017. "
        f"Most drawn: {top_n} ({top_s['count']} times). Updated through {long_date(latest)}."
    )
    return head(
        "Mega Millions Number Frequency: Most Common Numbers | Lucky Cluck",
        description, f"/{MM_PATH}/", "../",
    ) + f"""<main>
<section class="page-head">
  <div class="wrap">
    <p class="crumbs"><a href="../">Lucky Cluck</a> / Mega Millions number frequency</p>
    <h1>Mega Millions number frequency</h1>
    <p class="lede">The most common Mega Millions numbers, and the least common, counted across all {total:,} drawings since the game moved to 70 white balls on {long_date(MM_FORMAT_START)}. Updated through the {long_date(latest)} drawing.</p>
    <div class="draw">
      <p class="draw-label">Latest drawing in our data: {long_date(latest)}</p>
      {balls(white_latest, mega_latest, "mega", "Mega Ball")}
    </div>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>White balls, 1 to 70</h2>
    <p class="section-intro">The darker the ball, the more drawings it has appeared in. The count sits under each ball. If every number came up equally often, each would be at about {expected_white:.0f}.</p>
    {heat_grid(white)}
    <p class="scale"><span>Drawn least ({low_s['count']})</span><i></i><span>Drawn most ({top_s['count']})</span></p>

    <div class="two-up">
      <div><h3>Most common Mega Millions numbers</h3>{most_html}</div>
      <div><h3>Least common Mega Millions numbers</h3>{least_html}</div>
    </div>
  </div>
</section>

<section class="section tint">
  <div class="wrap">
    <h2>The gold Mega Ball, 1 to 24</h2>
    <p class="section-intro">The Mega Ball comes from a second, smaller set. So far {gold_top[0]} has been drawn most ({gold_top[1]['count']} times) and {gold_low[0]} least ({gold_low[1]['count']} times), against an even share of about {expected_gold:.0f}.</p>
    {heat_grid(gold, "mega-set")}
    <p class="note">{retired_note} It was removed from the game on {long_date(MM_BALL_CHANGE)}, so it is not ranked here.</p>
  </div>
</section>

<section class="section">
  <div class="wrap narrow">
    <h2>Why the count starts in 2017</h2>
    <p>Mega Millions has changed its number ranges several times since it began. Until October 2017 players chose from 75 white balls, so numbers 71 to 75 existed then and do not now. Mixing those years in would compare numbers that never had the same number of chances.</p>
    <p>Starting at {long_date(MM_FORMAT_START)} keeps the white ball counts fair: all 70 numbers have been in every one of these {total:,} drawings.</p>
    <p>The Mega Ball changed once more. From {long_date(MM_BALL_CHANGE)} it is drawn from 24 numbers instead of 25. Numbers 1 to 24 were in the machine for every drawing counted here, so they can still be compared with each other. Their average allows for the slightly better chance each has had since the change: 1 in 25 for {old_era:,} drawings, then 1 in 24 for {new_era:,}.</p>
  </div>
</section>

<section class="section tint">
  <div class="wrap narrow">
    <h2>Reading the numbers honestly</h2>
    <p>Each white ball has a 5 in 70 chance (about 7.1%) in any drawing. Across {total:,} drawings that comes to roughly {expected_white:.0f} appearances apiece, and the real counts scatter around that figure, from {low_s['count']} for number {low_n} up to {top_s['count']} for number {top_n}.</p>
    <p>That scatter is what chance looks like at this sample size. It is not evidence that {top_n} is favored or that {low_n} is overdue. The balls carry no memory from one Tuesday or Friday to the next, and the most common number so far is exactly as likely as any other in the next drawing.</p>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>Every white ball</h2>
    <p class="section-intro">Versus average is how far a number sits above or below the {expected_white:.0f} appearances an even split would give. Drawings since is how many drawings have gone by since it last came up.</p>
    {stat_table(white, total, expected_white, "Number")}
  </div>
</section>

<section class="section tint">
  <div class="wrap">
    <h2>Every Mega Ball</h2>
    {stat_table(gold, total, expected_gold, "Mega Ball")}
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>More free stats</h2>
    <ul class="stat-links">
      <li><a href="../powerball-number-frequency/"><strong>Powerball number frequency</strong><span>The same counts for the other big jackpot game</span></a></li>
    </ul>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <div class="callout">
      <h2>See what your numbers would have won</h2>
      <p>The Lucky Cluck app checks any line you enter against every past Mega Millions and Powerball drawing and adds up the prizes. $2.99 once, with no ads and no subscriptions.</p>
      <a class="badge" href="{APP_URL}"><img src="../img/app-store-badge.svg" alt="Download Lucky Cluck on the App Store" width="120" height="40"></a>
    </div>
  </div>
</section>
</main>
""" + footer("../", MM_SOURCE_PAGE)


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
    pages = ["/", "/powerball-number-frequency/"] + ([f"/{MM_PATH}/"] if HAS_MEGA_PAGE else []) + ["/privacy/"]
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
    global HAS_MEGA_PAGE
    mm_out = ROOT / MM_PATH
    mm_draws = None
    if args.mm_csv or not args.csv:
        try:  # Mega Millions is optional: skip it rather than fail the Powerball build
            mm_draws = load_mega_draws(Path(args.mm_csv).read_text(encoding="utf-8") if args.csv else fetch(MM_DATA_URL))
        except Exception as err:
            print(f"Mega Millions skipped: {err}", file=sys.stderr)
    mega = mm_draws[0] if mm_draws else None
    # If this run could not load Mega Millions, an earlier build's page stays up and stays linked.
    HAS_MEGA_PAGE = bool(mm_draws) or (mm_out / "index.html").exists()
    if mm_draws:
        mm_out.mkdir(exist_ok=True)
        (mm_out / "index.html").write_text(build_mega_frequency(mm_draws), encoding="utf-8")
    (ROOT / "index.html").write_text(build_home(draws, mega, len(mm_draws) if mm_draws else None), encoding="utf-8")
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
