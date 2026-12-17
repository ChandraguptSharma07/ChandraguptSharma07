"""Link the single animated README cave to a lightweight, interactive date view."""

import calendar
from datetime import date
from itertools import pairwise
from math import ceil


def picture(login, total, *, local=False):
    # SVGs inside <img> do not receive pointer events. Open the standalone
    # calendar only on demand, so the profile never loads the daily hit targets.
    url = "assets/world/contributions.svg"
    if not local:
        url = f"https://raw.githubusercontent.com/{login}/{login}/main/{url}"
    return (
        f'<a href="{url}" title="View daily contribution counts">'
        '<picture id="mine">'
        '<source media="(max-width:600px)" srcset="assets/world/mine-mobile.svg">'
        '<img width="100%" src="assets/world/mine.svg" '
        f'alt="{total:,} contributions in the last year. Open the daily calendar.">'
        "</picture></a>"
    )


# GitHub's raw SVG viewer allows inline styling but blocks embedded images.
# Keep this view vector-only, with no scripts or external fonts. Use orientation
# because mobile browsers sometimes open a standalone SVG at a wide layout width.
STYLE = """<style>
:root{background:#111b24;color-scheme:dark}
text{font:600 12px ui-monospace,monospace;fill:#bac9cb;pointer-events:none;text-anchor:middle}
.heading{font:bold 22px system-ui,sans-serif;fill:#ecf5ee}
.hint{font:14px system-ui,sans-serif}
.range,.detail{font:bold 15px system-ui,sans-serif;fill:#e8ebdc}
.detail{visibility:hidden;fill:#9aebe6}
.day{cursor:pointer;outline:none}
.day rect{rx:3;stroke:#ffffff20}
.day text.count{fill:#122028;font-weight:bold}
.level0 rect{fill:#263541}.level0 text.count{fill:#87979f}
.level1 rect{fill:#98acae}
.level2 rect{fill:#e5ae8c}
.level3 rect{fill:#ffcf6e}
.level4 rect{fill:#76e0d7}
.day:hover rect,.day:focus rect{stroke:white;stroke-width:2}
.day:hover .detail,.day:focus .detail{visibility:visible}
.panel:has(.day:hover,.day:focus) .range,
.panel:has(.day:hover) .day:focus:not(:hover) .detail{visibility:hidden}
.wide{display:none}
@media (orientation:landscape){
.portrait{display:none}
.wide{display:inline}
}
</style>"""


def panel(index, weeks, activity_level):
    """Show counts even without hover. Focus or tap a block for the full date."""
    days = [day for week in weeks for day in week["contributionDays"]]
    if not days:
        return ""
    first, last = (date.fromisoformat(d["date"]) for d in (days[0], days[-1]))
    parts = [
        f'<g class="panel" id="p{index}">',
        f'<text class="range" x="205" y="18">{first:%b} {first.day}, {first.year} – {last:%b} {last.day}, {last.year}</text>',
    ]
    for weekday in range(7):
        name = calendar.day_abbr[(weekday - 1) % 7]
        parts.append(f'<text x="22" y="{58 + weekday * 24}">{name}</text>')

    previous_month = None
    for col, week in enumerate(weeks):
        x = 42 + col * 26 + (14 - len(weeks)) * 13
        start = date.fromisoformat(week["contributionDays"][0]["date"])
        if previous_month != start.month:
            parts.append(f'<text x="{x + 11}" y="36">{start:%b}</text>')
            previous_month = start.month
        for day in week["contributionDays"]:
            d = date.fromisoformat(day["date"])
            count = day["contributionCount"]
            unit = "contribution" if count == 1 else "contributions"
            caption = f"{d:%a, %b} {d.day}, {d.year} · {count:,} {unit}"
            y = 43 + day["weekday"] * 24
            fit = (
                ' textLength="18" lengthAdjust="spacingAndGlyphs"'
                if count >= 100
                else ""
            )
            parts.append(
                f'<g class="day level{activity_level(count)}" tabindex="0" aria-label="{caption}" data-date="{d}">'
                f'<rect x="{x}" y="{y}" width="22" height="21"/>'
                f'<text class="count" x="{x + 11}" y="{y + 15}"{fit}>{count}</text>'
                f'<text class="detail" x="205" y="18">{caption}</text></g>'
            )
    return "".join(parts) + "</g>"


def daily_counts(cal, activity_level):
    weeks = cal["weeks"]
    # Split the year into four similarly sized bands, without cutting a week.
    edges = [ceil(len(weeks) * i / 4) for i in range(5)]
    panels = "".join(
        panel(i, weeks[start:end], activity_level)
        for i, (start, end) in enumerate(pairwise(edges))
    )

    def layout(name, columns):
        width = 410 * columns
        height = 74 + 220 * (4 // columns)
        bands = "".join(
            f'<use href="#p{i}" x="{410 * (i % columns)}" y="{64 + 220 * (i // columns)}"/>'
            for i in range(4)
        )
        return f'<svg class="{name}" viewBox="0 0 {width} {height}"><use href="#header" x="{width // 2}"/>{bands}</svg>'

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" role="group">'
        "<title>Daily contributions</title>" + STYLE + '<defs><g id="header">'
        f'<text class="heading" y="29">{cal["totalContributions"]:,} contributions in the last year</text>'
        '<text class="hint" y="52">Tap or hover over a block to see its date.</text></g>'
        + panels
        + "</defs>"
        + layout("portrait", 1)
        + layout("wide", 2)
        + "</svg>\n"
    )
