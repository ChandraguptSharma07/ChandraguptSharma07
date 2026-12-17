"""Build the four profile layers from public GitHub data. Run from the repository root."""

import calendar
import json
import math
import random
import subprocess
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from html import escape
from pathlib import Path
from textwrap import wrap

if __package__:
    from . import cave_calendar, dragon, svg_layers
else:
    import cave_calendar
    import dragon
    import svg_layers

LOGIN = "ChandraguptSharma07"
ASSETS = Path("assets/world")
PROFILE = """query($login:String!){user(login:$login){
pinnedItems(first:6,types:REPOSITORY){nodes{... on Repository{name url isPrivate}}}
contributionsCollection{contributionCalendar{totalContributions weeks{
contributionDays{date weekday contributionCount contributionLevel}}}}}}"""
PULLS = """query($login:String!,$after:String){user(login:$login){pullRequests(first:100,after:$after){
pageInfo{hasNextPage endCursor} nodes{state repository{isPrivate owner{__typename login}}}}}}"""


def query(document, **variables):
    payload = json.dumps(
        {"query": document, "variables": {"login": LOGIN, **variables}}
    )
    result = json.loads(
        subprocess.check_output(
            ["gh", "api", "graphql", "--input", "-"], input=payload, text=True
        )
    )
    return result["data"]["user"]


def contributions():
    counts = defaultdict(Counter)
    cursor = None
    while True:
        page = query(PULLS, after=cursor)["pullRequests"]
        for pr in page["nodes"]:
            repo = pr["repository"]
            if (
                repo
                and not repo["isPrivate"]
                and repo["owner"]["__typename"] == "Organization"
            ):
                counts[repo["owner"]["login"]][pr["state"]] += 1
        if not page["pageInfo"]["hasNextPage"]:
            return counts
        cursor = page["pageInfo"]["endCursor"]


def rect(x, y, w, h, color, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}" {extra}/>'


def path(d, color, extra=""):
    return f'<path d="{d}" fill="{color}" {extra}/>'


def label(x, y, value, size=16, color="#f3efdc", anchor="start", weight=600):
    return (
        f'<text x="{x}" y="{y}" font-family="system-ui,sans-serif" font-size="{size}" '
        f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>'
    )


def group(content, transform="", motion=""):
    return f'<g transform="{transform}" class="{motion}">{content}</g>'


MOTION = """<style>
.float{animation:tileFloat 3.2s cubic-bezier(.37,0,.63,1) infinite alternate}
@keyframes tileFloat{from{transform:translateY(4.5px)}to{transform:translateY(-4.5px)}}
.drift{animation:drift 9s ease-in-out infinite alternate}.leaf{animation:leaf 4s ease-in-out infinite}
.swing{animation:swing 1.5s ease-in-out infinite;transform-origin:65px 111px}
.spark{animation:spark 1.5s ease-out infinite}.lava{animation:lava 4s ease-in-out infinite alternate}
.ghost{opacity:.36;animation:ghost 3.6s ease-in-out infinite}.glint{animation:glint 3s ease-in-out infinite alternate}
@keyframes drift{to{transform:translateX(12px)}}@keyframes leaf{0%,100%{opacity:0;transform:translate(0,0)}40%{opacity:1}85%{transform:translate(8px,12px);opacity:0}}
@keyframes swing{0%,48%,100%{transform:rotate(-28deg)}65%,76%{transform:rotate(23deg)}}
@keyframes spark{0%,66%,100%{opacity:0}72%{opacity:1}95%{transform:translate(5px,7px);opacity:0}}
@keyframes lava{to{opacity:.42}}@keyframes ghost{0%,100%{opacity:.18}50%{opacity:.60}}@keyframes glint{to{opacity:.25}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
</style>"""


def svg(w, h, title, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img">'
        f"<title>{escape(title)}</title>{MOTION}{body}</svg>\n"
    )


# Sky and terrain use world coordinates. Linked SVGs are adjoining viewports.
CHUNK = 160
WORLD_HEIGHT = 245
BIOMES = [
    ("Taiga", "pine", "#375c50", "#779060", "#b0b67b", "#72614c"),
    ("Cherry grove", "cherry", "#aa7184", "#e8a7ae", "#acb77c", "#846854"),
    ("Badlands", "mesa", "#a66349", "#d88c5d", "#edb67b", "#a36c50"),
    ("Snowy peaks", "snow", "#516e79", "#a7c0c5", "#e5dfcc", "#7c8590"),
    ("Mushroom fields", "cap", "#9e585a", "#cc7670", "#a78c9d", "#756579"),
    ("Desert", "cactus", "#54816e", "#94a974", "#e8c992", "#aa865f"),
]


def terrain(rng, width, baseline, roughness, color, step=8):
    points = [f"M0 112 V{baseline}"]
    height = baseline
    for x in range(step, width + step, step):
        height = max(
            baseline - roughness,
            min(baseline + roughness, height + rng.choice([-4, -2, 0, 2, 4])),
        )
        points.append(f"H{x} V{height}")
    return path(" ".join(points) + " V112 Z", color)


# Orthographic camera. World coordinates are measured in blocks; y is elevation.
BLOCK = 8.3
CAMERA_BASELINE = 99
PITCH = math.radians(15)
YAW = math.radians(32)
COS_YAW, SIN_YAW = math.cos(YAW), math.sin(YAW)


def project(x, z, y):
    across = x * COS_YAW - z * SIN_YAW
    depth = x * SIN_YAW + z * COS_YAW
    return (
        BLOCK * across,
        CAMERA_BASELINE + BLOCK * (depth * math.sin(PITCH) - y * math.cos(PITCH)),
    )


def facet(points, color, extra=""):
    coords = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    return f'<polygon points="{coords}" fill="{color}" stroke="{color}" stroke-width=".35" {extra}/>'


def tone(color, factor):
    return "#" + "".join(
        f"{min(255, round(int(color[i : i + 2], 16) * factor)):02x}" for i in (1, 3, 5)
    )


def block(x, z, base, top, w, d, color, *, camera=project):
    corners = [(x, z), (x + w, z), (x + w, z + d), (x, z + d)]
    roof = [camera(a, b, top) for a, b in corners]
    floor = [camera(a, b, base) for a, b in corners]
    return (
        facet([roof[1], roof[2], floor[2], floor[1]], tone(color, 0.65))
        + facet([roof[2], roof[3], floor[3], floor[2]], tone(color, 0.83))
        + facet(roof, color)
    )


def vegetation(kind, x, z, h, scale):
    def part(dx, dz, base, top, w, d, color):
        return block(
            x + dx * scale,
            z + dz * scale,
            h + base * scale,
            h + top * scale,
            w * scale,
            d * scale,
            color,
        )

    if kind in ("pine", "snow"):
        result = part(-0.2, -0.2, 0, 2.8, 0.4, 0.4, "#785841")
        for level, size in enumerate([2.45, 1.9, 1.3, 0.64]):
            y = 1.2 + level * 0.94
            color = (
                ["#4d7865", "#548570", "#60937a", "#79a087"]
                if kind == "pine"
                else ["#728f91", "#c5dcda", "#d3e7e3", "#ebf5ed"]
            )[level]
            result += part(-size / 2, -size / 2, y, y + 1.05, size, size, color)
        return result
    if kind == "cherry":
        result = part(-0.22, -0.22, 0, 3.1, 0.44, 0.44, "#795a5a")
        for dx, dz, base, w, d, c in [
            (-1.45, -1.1, 2.45, 2.2, 1.8, "#da96aa"),
            (0.12, -0.75, 3, 1.65, 1.9, "#efb3bf"),
            (-0.9, 0.48, 2.6, 1.65, 1.2, "#f6c8c6"),
            (-0.65, -0.65, 3.65, 1.32, 1.25, "#fbd4cf"),
        ]:
            result += part(dx, dz, base, base + 0.9, w, d, c)
        return result
    if kind == "cap":
        result = part(-0.22, -0.22, 0, 2.1, 0.44, 0.44, "#e1cab1")
        result += part(-1.05, -1.05, 2, 2.53, 2.1, 2.1, "#bd625d")
        result += part(-0.7, -0.7, 2.53, 2.86, 1.4, 1.4, "#df8074")
        for dx, dz in [(-0.55, -0.45), (0.15, 0.18)]:
            result += part(dx, dz, 2.86, 2.89, 0.32, 0.34, "#f6d7b3")
        return result
    if kind == "cactus":
        return (
            part(-0.28, -0.28, 0, 2.8, 0.56, 0.56, "#539373")
            + part(-0.83, -0.18, 0.98, 1.36, 0.58, 0.4, "#659e79")
            + part(-0.85, -0.18, 1.36, 2.0, 0.34, 0.4, "#79af82")
        )
    # An eroded, banded sandstone hoodoo.
    result = ""
    for base, top, size, color in [
        (0, 1.2, 1.9, "#c88053"),
        (1.2, 2.1, 1.5, "#df9a66"),
        (2.1, 2.6, 1.6, "#f3bc85"),
        (2.6, 3.5, 1.24, "#bd7656"),
    ]:
        result += part(-size / 2, -size / 2, base, top, size, size, color)
    return result


def world_mesh(width, biome_count):
    rng = random.Random(86)
    # Cover the entire projected strip, including props whose crowns cross a crop.
    # Extend the ground past the foreground, including elevated tree crowns.
    across_min, across_max = -30 / BLOCK, (width + 30) / BLOCK
    near_depth = (
        (WORLD_HEIGHT - CAMERA_BASELINE) / BLOCK + 12 * math.cos(PITCH)
    ) / math.sin(PITCH) + 2
    far_depth = -4
    cells = {}
    for x in range(
        math.floor(across_min * COS_YAW + far_depth * SIN_YAW),
        math.ceil(across_max * COS_YAW + near_depth * SIN_YAW) + 1,
    ):
        for z in range(
            math.floor(-across_max * SIN_YAW + far_depth * COS_YAW),
            math.ceil(-across_min * SIN_YAW + near_depth * COS_YAW) + 1,
        ):
            across, depth = x * COS_YAW - z * SIN_YAW, x * SIN_YAW + z * COS_YAW
            u = across * BLOCK
            if not (
                across_min < across < across_max
                and -2 + 1.1 * math.sin(u / 54) < depth < near_depth
            ):
                continue
            i = max(
                0,
                min(
                    biome_count - 1,
                    int(
                        (u + 10 * math.sin(depth * 0.45) + rng.uniform(-3, 3)) // CHUNK
                    ),
                ),
            )
            mountain = 11 * math.exp(-(((u - 552) / 45) ** 2) - ((depth - 6) / 6) ** 2)
            mesa = 5 * math.exp(-(((u - 408) / 53) ** 2) - ((depth - 8) / 5) ** 2)
            height = round(
                2.6
                + 1.5 * math.sin(u / 44 + depth * 0.19)
                + 0.9 * math.cos(depth * 0.65)
                + mountain
                + mesa
            )
            river = abs(depth - (8 + 4.6 * math.sin(u / 75) + 1.5 * math.sin(u / 28)))
            wet = river < 1.3
            bank = max(0, min(1, (river - 1.3) / 4))
            height = round(height * bank)
            cells[x, z] = (max(0, height), i, wet, depth)
    colors = ["#84ab74", "#a3b87e", "#dba073", "#c8dddc", "#a58e9e", "#e6c98d"]
    draws = []
    for (x, z), (h, i, wet, depth) in sorted(
        cells.items(), key=lambda cell: cell[1][3]
    ):
        u = project(x, z, h)[0]
        color = "#70b3b3" if wet else colors[i]
        if i == 3 and h > 7:
            color = "#eef0df"
        color = tone(color, rng.uniform(0.955, 1.045))
        corners = [(x, z), (x + 1, z), (x + 1, z + 1), (x, z + 1)]
        roof = [project(a, b, h) for a, b in corners]
        faces = ""
        for neighbor, a, b, shade in [
            ((x + 1, z), 1, 2, 0.70),
            ((x, z + 1), 2, 3, 0.85),
        ]:
            adjacent = cells.get(neighbor)
            if adjacent is None or adjacent[0] >= h:
                continue
            face = [
                roof[a],
                roof[b],
                project(*corners[b], adjacent[0]),
                project(*corners[a], adjacent[0]),
            ]
            faces += facet(face, tone(color, shade))
        faces += facet(roof, color)
        glint = ""
        if wet and rng.random() < 0.18:
            glint = facet(
                [
                    project(x + 0.2, z + 0.42, h),
                    project(x + 0.8, z + 0.42, h),
                    project(x + 0.8, z + 0.52, h),
                    project(x + 0.2, z + 0.52, h),
                ],
                "#b1d8cb",
                'class="glint"',
            )
        draws.append((u - 12, u + 12, faces, glint))
    occupied = set()
    for (x, z), (h, i, wet, depth) in sorted(
        cells.items(), key=lambda cell: cell[1][3]
    ):
        if (
            wet
            or (i == 3 and h > 8)
            or rng.random() > [0.16, 0.13, 0.046, 0.085, 0.095, 0.065][i]
        ):
            continue
        if any((x + dx, z + dz) in occupied for dx in (-1, 0, 1) for dz in (-1, 0, 1)):
            continue
        occupied.add((x, z))
        scale = rng.uniform(0.62, 1.18)
        u = project(x, z, h)[0]
        shadow = facet(
            [
                project(x + a, z + b, h + 0.03)
                for a, b in [(-0.45, -0.5), (1.45, -0.3), (1.55, 1.1), (0.25, 1.3)]
            ],
            "#455745",
            'opacity=".19"',
        )
        draws.append(
            (
                u - 26,
                u + 26,
                shadow + vegetation(BIOMES[i][1], x + 0.5, z + 0.5, h, scale),
                "",
            )
        )
    return draws


def cloud_heading(width):
    # The faces of the letters and the smaller clouds share the same sunlit palette.
    glyphs = {
        "P": ("11110", "11001", "11001", "11110", "11000", "11000", "11000"),
        "i": ("11", "00", "11", "11", "11", "11", "11"),
        "n": ("00000", "00000", "11110", "11001", "11001", "11001", "11001"),
        "e": ("00000", "00000", "01110", "11001", "11111", "11000", "01111"),
        "d": ("00011", "00011", "01111", "10011", "10011", "10011", "01111"),
        "r": ("0000", "0000", "1111", "1100", "1100", "1100", "1100"),
        "o": ("00000", "00000", "01110", "11001", "11001", "11001", "01110"),
        "j": ("0011", "0000", "0011", "0011", "0011", "0011", "0011", "0011", "1110"),
        "c": ("0000", "0000", "0111", "1100", "1100", "1100", "0111"),
        "t": ("0000", "0100", "1111", "0110", "0110", "0110", "0011"),
        "s": ("0000", "0000", "0111", "1100", "0110", "0011", "1110"),
    }
    left = 0
    runs = []
    for char in "Pinned Projects":
        if char == " ":
            left += 3
            continue
        glyph = glyphs[char]
        for row, bits in enumerate(glyph):
            for start in range(len(bits)):
                if bits[start] == "1" and (start == 0 or bits[start - 1] == "0"):
                    length = len(bits[start:].split("0", 1)[0])
                    runs.append(f"M{left + start} {row}h{length}v1h-{length}z")
        left += len(glyph[0]) + 1
    scale = min(4.3, (width - 40) / (left + 1))
    face = " ".join(runs)
    letters = group(path(face, "#7799a7"), "translate(.6 .95)")
    letters += group(path(face, "#cedddb"), "translate(.33 .52)")
    letters += path(face, "#fff7e3")
    # Exclude the trailing letter spacing and include the shadow's overhang.
    length = (left - 1 + 0.6) * scale
    origin = (width - length) / 2
    return (
        origin,
        origin + length,
        group(letters, f"translate({origin:.2f} -86) scale({scale})"),
    )


def overworld(pins):
    width = CHUNK * len(pins)
    if not width:
        return []
    defs = (
        '<defs><linearGradient id="mist" x2="0" y2="1">'
        '<stop stop-color="#517989"/><stop offset=".34" stop-color="#a3bec2"/><stop offset=".55" stop-color="#cbd2c4"/>'
        '<stop offset="1" stop-color="#8a9f9e"/></linearGradient></defs>'
        "<style>.cloud-pass{animation:cloudPass linear infinite}"
        "@keyframes cloudPass{from{transform:translateX(var(--start))}"
        "to{transform:translateX(var(--end))}}</style>"
    )
    sky_height = 120
    frame_height = WORLD_HEIGHT + sky_height
    layers = [(0, width, rect(0, -sky_height, width, frame_height, "url(#mist)"))]
    cloud = path("M0 10h12V6h17V0h18v3h14v5h15v3h11v5H9v-2H0z", "#f3f0df")
    cloud += path("M9 14h60v-3h18v5H9z", "#cbdbda")
    rng = random.Random(203)
    cloud_count = max(2, round(width / 144))
    for i in range(cloud_count):
        scale = rng.uniform(0.36, 0.82)
        # Upper and lower flight paths clear the heading even as a cloud crosses it.
        y = rng.uniform(-118, -109) if i % 3 == 1 else rng.uniform(-36, -11)
        start = -math.ceil(87 * scale) - rng.randint(8, 24)
        end = width + rng.randint(8, 24)
        duration = (end - start) / rng.uniform(14, 24)
        phase = (i + rng.uniform(0.12, 0.88)) / cloud_count
        resting_x = start + phase * (end - start)
        style = (
            f"--start:{start}px;--end:{end}px;"
            f"animation-duration:{duration:.3f}s;animation-delay:-{phase * duration:.3f}s"
        )
        wisp = group(cloud, f"translate(0 {y:.2f}) scale({scale:.3f})")
        moving = f'<g class="cloud-pass" transform="translate({resting_x:.2f} 0)" style="{style}">{wisp}</g>'
        # Each linked slice shares the full flight path in world coordinates.
        layers.append((0, width, moving))

    mesh = world_mesh(width, len(pins))
    for left in range(0, width, CHUNK):
        terrain = svg_layers.Stack()
        for start, end, surface, glint in mesh:
            if start < left + CHUNK and end > left:
                terrain.append(surface)
                if glint:
                    terrain.animate(glint)
        layer = terrain.render(bounds=(left, -sky_height, CHUNK, frame_height))
        layers.append((left, left + CHUNK, layer))
    layers.append(cloud_heading(width))
    for i, pin in enumerate(pins):
        name = pin["name"]
        lines = wrap(name, width=15)
        lines = [line.rstrip("-") or line for line in lines[:-1]] + lines[-1:]
        # Size SVG text and its padding in the same units across font renderers.
        advance = 8.2
        padding = 11
        tile_width = round(max(map(len, lines)) * advance + 2 * padding)
        x = i * CHUNK + (CHUNK - tile_width) / 2
        y = 22 if i % 2 == 0 else 54
        h = 29 + 16 * (len(lines) - 1)
        tile = rect(1, 3, tile_width, h, "#15262a", 'opacity=".24"') + rect(
            0, 0, tile_width, h, "#203338", 'opacity=".96"'
        )
        tile += rect(0, 0, tile_width, 2, BIOMES[i][4])
        for row, line in enumerate(lines):
            tile += (
                f'<text x="{tile_width / 2}" y="{19 + row * 16}" text-anchor="middle" '
                f'font-family="ui-monospace, monospace" font-size="14" font-weight="600" '
                f'textLength="{len(line) * advance:.1f}" lengthAdjust="spacingAndGlyphs" '
                f'fill="#f5f1db">{escape(line)}</text>'
            )
        tile += path(f"M{tile_width / 2 - 4} {h}h8l-4 4z", "#203338")
        bob = f'<g class="float" style="animation-delay:-{i * 1.17:.2f}s">{tile}</g>'
        layers.append((x, x + tile_width + 2, group(bob, f"translate({x} {y})")))
    crops = []
    for i, pin in enumerate(pins):
        left = i * CHUNK
        content = "".join(
            markup
            for start, end, markup in layers
            if start < left + CHUNK and end > left
        )
        crops.append(
            svg(
                CHUNK,
                frame_height,
                pin["name"] + " — " + BIOMES[i][0],
                defs + group(content, f"translate({-left} {sky_height})"),
            )
        )
    return crops


ORE_THRESHOLDS = (1, 4, 10, 25)
ORE_TIERS = (None, "coal", "iron", "gold", "diamond")


def activity_level(count):
    return bisect_right(ORE_THRESHOLDS, count)


MINE_MOTION = """<style>
.day-tip{visibility:hidden;pointer-events:none}
.day-hit:hover .day-tip,.day-hit:focus .day-tip{visibility:visible}
.day-hit:focus{outline:none}
.day-hit:hover .hit-area,.day-hit:focus .hit-area{stroke:#f0f3e7;stroke-width:1}
.day-hits:has(.day-hit:hover) .day-hit:focus:not(:hover) .day-tip{visibility:hidden}
.molten-streaks{animation:wallFlow 1.45s linear infinite}
@keyframes wallFlow{to{transform:translateY(12px)}}
.pool-ripples{animation:poolLight 2.7s ease-in-out infinite alternate}
@keyframes poolLight{from{opacity:.46}to{opacity:.95}}
.cave-vine{animation:vineSway 4.6s ease-in-out infinite alternate}
@keyframes vineSway{from{transform:rotate(-2deg)}to{transform:rotate(3deg)}}
.blossom-spore{opacity:0;animation:sporeFall 6s linear infinite}
@keyframes sporeFall{0%{opacity:0}18%{opacity:.78}48%{transform:translate(-4px,14px)}100%{opacity:0;transform:translate(4px,31px)}}
.axolotl-swim{animation:springSwim var(--lap) linear var(--phase) infinite}
@keyframes springSwim{
0%,100%{transform:translate(-12px,-1.8px)}30%{transform:translate(12px,-1.8px)}
35%{transform:translate(17px,-1.3px)}40%{transform:translate(19px,0)}45%{transform:translate(17px,1.3px)}
50%{transform:translate(12px,1.8px)}80%{transform:translate(-12px,1.8px)}
85%{transform:translate(-17px,1.3px)}90%{transform:translate(-19px,0)}95%{transform:translate(-17px,-1.3px)}}
.axolotl-view{animation:swimHeading var(--lap) var(--turn-steps) var(--phase) infinite}
@keyframes swimHeading{0%,30%{transform:translateX(0)}50%,80%{transform:translateX(var(--half-turn))}100%{transform:translateX(var(--full-turn))}}
.axolotl-tail{animation:tailFlick var(--flick) ease-in-out var(--phase) infinite alternate}
@keyframes tailFlick{from{transform:rotate(-12deg)}to{transform:rotate(13deg)}}
.bat-flight{animation:batFlight var(--flight) linear var(--phase) infinite}
@keyframes batFlight{0%,100%{transform:translate(-22px,3px) rotate(-16deg) scale(.86)}
19%{transform:translate(0,-8px) rotate(-7deg) scale(.91)}34%{transform:translate(22px,-10px) rotate(12deg)}
42%{transform:translate(27px,-4px) rotate(25deg)}59%{transform:translate(10px,7px) rotate(11deg) scale(1.07)}
75%{transform:translate(-7px,1px) rotate(-19deg)}88%{transform:translate(-18px,-2px) rotate(-13deg)}}
.bat-wing{animation:batFlap var(--beat) ease-in-out var(--phase) infinite alternate}
@keyframes batFlap{from{transform:rotate(-24deg) scaleY(.94)}to{transform:rotate(34deg) scaleY(.67)}}
</style>"""


# Day counts determine the mineral. Progressively lighter host stone reinforces the scale.
ACTIVITY_STONE = ("#394247", "#59676a", "#758880", "#9cafa1", "#c9d9bc")
MINERALS = {
    "coal": ("#37393b", "#26292b", "#474a4a"),
    "iron": ("#886e5d", "#c29b82", "#ead0b4"),
    "gold": ("#9c742c", "#e6b544", "#ffe6a1"),
    "diamond": ("#43898e", "#62d5cf", "#c2fff4"),
}


def ore_tiles(levels, variants=range(3)):
    # Original pixel motifs, drawn on a 16-square stone face. Only the silhouette is rounded.
    deposits = {
        "coal": [
            "     xx         ",
            "    x++x  xx    ",
            "     xox  x+x   ",
            "          xx    ",
            "  xx            ",
            " x+ox     xx    ",
            "  xx     x++x   ",
            "        x+ox    ",
            "        xx      ",
            "    xx       xx ",
            "   x++x     x+x ",
            "   xox       xx ",
            "    x           ",
        ],
        "iron": [
            "          xx    ",
            "   xx    x**x   ",
            "  x**+   x+o    ",
            "  x+o           ",
            "        xx      ",
            "       x**+     ",
            "       x+o   xx ",
            "            x*+ ",
            "   xxx      xo  ",
            "  x**+x         ",
            "  x++o   xx     ",
            "        x*+     ",
            "         o      ",
        ],
        "gold": [
            "    xx      x   ",
            "   x**+    x*+  ",
            "    ++     x+   ",
            "         xx     ",
            "  xx    x**+    ",
            " x**+   x++o    ",
            "  +o      o     ",
            "            xx  ",
            "    xxx    x**+ ",
            "   x**++    +o  ",
            "    ++o         ",
            "        x*+     ",
            "         +o     ",
        ],
        "diamond": [
            "        xxx     ",
            "   xx  x**++    ",
            "  x**+ x++oo    ",
            "  x++o  oo      ",
            "   oo       xx  ",
            "        xx x**+ ",
            "  xx   x**+ ++o ",
            " x**+  x++o  o  ",
            " x++o   oo      ",
            "  oo       xx   ",
            "     xx   x**+  ",
            "    x**+  ++oo  ",
            "     +o    o    ",
        ],
    }
    tiles = [
        '<clipPath id="ore-face"><rect width="12" height="11" rx="1.65"/></clipPath>'
    ]
    for mineral, (shadow, ore, shine) in MINERALS.items():
        if not any(ORE_TIERS[i] == mineral for i in levels):
            continue
        marks = []
        for char, color in {
            "x": shadow,
            "+": ore,
            "*": shine,
            "o": tone(ore, 0.79),
        }.items():
            pixels = [
                f"M{x} {y + 1}h1v1h-1z"
                for y, line in enumerate(deposits[mineral])
                for x, pixel in enumerate(line)
                if pixel == char
            ]
            if pixels:
                marks.append(path("".join(pixels), color))
        tiles.append(f'<g id="flecks-{mineral}">{"".join(marks)}</g>')
    for level in levels:
        stone = ACTIVITY_STONE[level]
        for variant in variants:
            rng = random.Random(level * 100 + variant)
            grain = []
            for _ in range(28):
                x, y = rng.randrange(16), rng.randrange(16)
                grain.append(
                    rect(
                        x,
                        y,
                        min(16 - x, rng.randint(2, 5)),
                        min(16 - y, rng.randint(1, 2)),
                        tone(stone, rng.choice([0.85, 0.92, 1.08, 1.14])),
                    )
                )
            orientation = [
                "",
                "translate(16 0) rotate(90)",
                "translate(16 16) rotate(180)",
            ][variant]
            surface = group(group("".join(grain), orientation), "scale(.75 .6875)")
            bevel = path("M0 0h12v1H2v1H0z", tone(stone, 1.22))
            bevel += path("M0 10h10V9h1V2h1v9H0z", tone(stone, 0.63))
            tile_id = f"cobble-{level}" + (f"-v{variant}" if variant else "")
            mineral = ORE_TIERS[level]
            if mineral:
                surface += group(
                    group(f'<use href="#flecks-{mineral}"/>', orientation),
                    "scale(.75 .6875)",
                )
            tiles.append(
                f'<g id="{tile_id}"><g clip-path="url(#ore-face)">'
                + rect(0, 0, 12, 11, stone)
                + surface
                + bevel
                + "</g></g>"
            )
    return "".join(tiles)


# The cutaway uses the same approximate block size as a day in the calendar.
ROOF_BLOCK = 13


def roof_textures():
    # Paint on a 16-pixel grid. Short overlapping runs give each material a grain.
    palettes = {
        "stone": ("#787b7b", "#6b6e70", "#828586", "#737779", "#8b8c89"),
        "andesite": ("#707575", "#5e6668", "#898d89", "#7c8280", "#686e70"),
        "dirt": ("#79604a", "#644f41", "#876b4f", "#947656", "#574b43"),
    }
    rng = random.Random(927)
    tiles = []
    for material, colors in palettes.items():
        for variant in range(4):
            texture = rect(0, 0, 16, 16, colors[0])
            for _ in range(34):
                x, y = rng.randrange(16), rng.randrange(16)
                w = min(
                    16 - x,
                    rng.randint(2, 6) if material == "stone" else rng.randint(1, 4),
                )
                h = min(16 - y, rng.randint(1, 3))
                texture += rect(x, y, w, h, rng.choice(colors[1:]))
            tiles.append(f'<g id="roof-{material}-{variant}">{texture}</g>')
    for ore, dark, ore_face, glint in [
        ("coal", "#464749", "#343537", "#565555"),
        ("copper", "#735245", "#ba7960", "#98a28c"),
    ]:
        flecks = ""
        for x, y, w in [(2, 4, 3), (8, 2, 2), (10, 8, 3), (5, 10, 2), (1, 13, 2)]:
            flecks += path(f"M{x} {y}h1v-1h{w}v2h-1v2h-{w}z", dark)
            flecks += rect(x + 1, y, w, 2, ore_face) + rect(x + 1, y - 1, 1, 1, glint)
        tiles.append(f'<g id="roof-{ore}">{flecks}</g>')
    return "<defs>" + "".join(tiles) + "</defs>"


def rock_ceiling(width):
    rng = random.Random(431)
    block = ROOF_BLOCK
    cols = math.ceil(width / block)
    heights = []
    tiles = []
    # An asymmetric cross-section, sampled in blocks for each viewport.
    # Shelves taper into a recessed central chamber and a shorter broken ledge.
    outline = [
        (0, 6),
        (0.045, 5.5),
        (0.075, 5),
        (0.17, 4.5),
        (0.24, 5),
        (0.27, 6),
        (0.30, 5),
        (0.335, 4.5),
        (0.405, 4),
        (0.51, 3.5),
        (0.555, 4),
        (0.57, 5),
        (0.64, 5.5),
        (0.71, 5),
        (0.735, 4),
        (0.81, 4.5),
        (0.875, 5),
        (0.935, 5.5),
        (0.97, 5),
    ]
    segment = 0
    for col in range(cols):
        u = (col + 0.5) / cols
        while segment + 1 < len(outline) and outline[segment + 1][0] <= u:
            segment += 1
        rows = outline[segment][1]
        # Leave enough rock directly behind each carved inscription.
        if col * block < 245 or (col + 1) * block > width - 157:
            rows = max(rows, 4.5)
        courses = math.ceil(rows)
        heights.append(round(rows * block))
        dirt_rows = 1 + int(math.sin(col * 0.31) + 0.54 * math.cos(col * 0.69) > 0.62)
        for row in range(courses):
            material = "stone"
            if row < dirt_rows:
                material = "dirt"
            elif (
                math.sin(col * 0.58 + row * 0.84)
                + 0.6 * math.cos(col * 0.29 - row * 0.9)
                > 1.03
            ):
                material = "andesite"
            tile = f'<use href="#roof-{material}-{rng.randrange(4)}"/>'
            # Deposits span adjacent blocks in the clear stone between the inscriptions.
            if (col - cols // 2, row) in {(-1, 2), (0, 2), (0, 3), (1, 3)}:
                tile += '<use href="#roof-copper"/>'
            elif material != "dirt" and (
                (col, row) in {(2, 1), (3, 1)}
                or (col - cols * 3 // 4, row) in {(0, 1), (1, 1), (1, 2)}
            ):
                tile += '<use href="#roof-coal"/>'
            tiles.append(
                group(
                    tile, f"translate({col * block} {row * block}) scale({block / 16})"
                )
            )
    edge = (
        "M0 0"
        + "".join(f"V{h}H{(i + 1) * block}" for i, h in enumerate(heights))
        + "V0z"
    )
    art = roof_textures() + group(path(edge, "#2d3337"), "translate(4 4)")
    art += f'<defs><clipPath id="ceiling-cut">{path(edge, "#fff")}</clipPath></defs>'
    art += (
        '<g clip-path="url(#ceiling-cut)" shape-rendering="crispEdges">'
        + "".join(tiles)
        + "</g>"
    )
    for col, h in enumerate(heights):
        x = col * block
        art += path(f"M{x} {h}h{block}l4 3h-{block}z", "#545755")
        if col + 1 < cols and heights[col + 1] < h:
            top = heights[col + 1]
            art += path(f"M{x + block} {h}V{top}l4 3v{h - top}z", "#42474a")
    # A small warm dripstone cluster breaks the lip at the mouth of the deep recess.
    for u, length, base in [(0.49, 12, 7), (0.51, 7, 4), (0.69, 9, 5)]:
        col = min(cols - 1, int(cols * u))
        x, y = col * block + block // 2, heights[col]
        tip = path(
            f"M{-base} 0h{base * 2}v3h-2v3h-2l-{max(1, base - 3)} {length - 5}v-{length - 6}h-2v-3h-2z",
            "#806b59",
        )
        art += group(
            tip + path(f"M-2 1h3v3H0v{length - 5}l-2-4z", "#a0866c"),
            f"translate({x} {y})",
        )
    # The inscription projects out of the ceiling. Paint the two stone layers
    # together and attach vines to the lower edge of the nearer one.
    ledge = carving_ledge(width, heights)
    return "".join(svg_layers.paint([art, ledge])), heights


def carving_ledge(width, heights):
    block = ROOF_BLOCK
    center = width // 2
    rng = random.Random(973)
    tiles, edge, bevels = [], [], []
    # Keep a strip of dirt at the surface. Step the underside around the two
    # lines of lettering, with extra depth beneath the yearly total.
    start = (center - 124) // block
    stop = math.ceil((center + 124) / block)
    for col in range(start, stop):
        x = col * block
        distance = abs(x + block / 2 - center)
        foot = 78 if distance < 68 else 72 if distance < 108 else 65
        if distance < 58 and col % 7 in (2, 3, 4):
            foot -= 6
        heights[col] = foot
        edge.append(f"M{x} {block}h{block}V{foot}h-{block}Z")
        for y in range(block, foot, block):
            tile = "andesite" if rng.random() < 0.25 else "stone"
            tiles.append(
                f'<use href="#roof-{tile}-{rng.randrange(4)}" transform="translate({x} {y}) scale({block / 16})"/>'
            )
        bevels.append(path(f"M{x} {foot}h{block}l4 3h-{block}z", "#515452"))
        if col > start and heights[col - 1] > foot:
            bevels.append(
                path(f"M{x} {foot}l4 3v{heights[col - 1] - foot}l-4 -3z", "#434747")
            )
    art = roof_textures()
    art += f'<defs><clipPath id="carving"><path d="{"".join(edge)}"/></clipPath></defs>'
    art += f'<g clip-path="url(#carving)" shape-rendering="crispEdges">{"".join(tiles)}</g>'
    art += "".join(bevels)
    for dx, dy in ((0, 2), (0, 3), (1, 2), (2, 1)):
        art += f'<use href="#roof-copper" transform="translate({(width // block - 6 + dx) * block} {dy * block}) scale({block / 16})"/>'
    return art


def carved_heading(width, total):
    # Filled pixel runs share edges so antialiasing cannot split the letters into dots.
    glyphs = {
        "A": (14, 17, 17, 31, 17, 17, 17),
        "B": (30, 17, 17, 30, 17, 17, 30),
        "C": (15, 24, 24, 24, 24, 24, 15),
        "E": (31, 24, 24, 30, 24, 24, 31),
        "H": (17, 17, 17, 31, 17, 17, 17),
        "I": (7, 2, 2, 2, 2, 2, 7),
        "L": (24, 24, 24, 24, 24, 24, 31),
        "N": (17, 25, 29, 21, 23, 19, 17),
        "O": (14, 27, 27, 27, 27, 27, 14),
        "R": (30, 19, 19, 30, 28, 22, 19),
        "S": (15, 24, 24, 14, 3, 3, 30),
        "T": (31, 12, 12, 12, 12, 12, 12),
        "U": (27, 27, 27, 27, 27, 27, 14),
        "Y": (17, 17, 10, 4, 4, 4, 4),
        "0": (14, 17, 19, 21, 25, 17, 14),
        "1": (2, 6, 2, 2, 2, 2, 7),
        "2": (14, 17, 1, 2, 4, 8, 31),
        "3": (30, 1, 1, 14, 1, 1, 30),
        "4": (2, 6, 10, 18, 31, 2, 2),
        "5": (31, 16, 16, 30, 1, 1, 30),
        "6": (14, 16, 16, 30, 17, 17, 14),
        "7": (31, 1, 2, 4, 8, 8, 8),
        "8": (14, 17, 17, 14, 17, 17, 14),
        "9": (14, 17, 17, 15, 1, 1, 14),
        ",": (0, 0, 0, 0, 0, 2, 4),
    }

    def cut(text, key, scale):
        offset = 0
        runs = []
        for char in text:
            if char == " ":
                offset += 3
                continue
            rows = glyphs[char]
            advance = max(rows).bit_length()
            for row, bits in enumerate(rows):
                for i in range(advance):
                    if bits & (1 << (advance - i - 1)):
                        runs.append(f"M{offset + i} {row}h1v1h-1z")
            offset += advance + 1
        outline = f'<defs><path id="{key}" d="{"".join(runs)}"/></defs>'
        layers = "".join(
            f'<use href="#{key}" transform="translate({dx} {dy})" fill="{color}" stroke="{color}" stroke-width="{stroke}"/>'
            for dx, dy, color, stroke in [
                (0, 0.38, "#b4b2a7", 0.25),
                (0, -0.18, "#343639", 0.35),
                (0, 0.02, "#242628", 0.12),
            ]
        )
        return group(outline + layers, f"scale({scale})"), (offset - 1) * scale

    title, title_width = cut("CONTRIBUTIONS", "cut-title", 3.08)
    count, count_width = cut(f"{total:,}", "cut-count", 1.63)
    period, period_width = cut("IN THE LAST YEAR", "cut-period", 1.42)
    advance = count_width + 8
    x = (width - advance - period_width) / 2
    return (
        group(title, f"translate({(width - title_width) / 2:.2f} 23)")
        + group(count, f"translate({x:.2f} 49)")
        + group(period, f"translate({x + advance:.2f} 50.4)")
    )


def lava_vent(x, y, foot, width, phase):
    length = foot - y
    # Both the molten core and its travelling highlights emerge under the stone lip.
    glow = f'<ellipse cx="0" cy="{length / 2}" rx="{width * 4}" ry="{length * 0.8}" fill="url(#ember-light)"/>'
    mouth = path("M-8 1v-7h4v-3h11v3h5v8H6v3H-5V1z", "#525052")
    mouth += path("M-8 0v-5h5v-3H7v3h3v6H4v3H-5V0z", "#111a22")
    flow = rect(0, 0, width, length, "#cc5229")
    flow += rect(1, 0, width - 2, length, "#ed822f")
    marks = ""
    for i in range(-12, length + 1, 12):
        marks += rect(1, i, max(1, width // 2), 5, "#ffc15c")
        marks += rect(width - 2, i + 7, 1, 3, "#953c2b")
    clip_id = f"flow-{x}"
    flow += f'<defs><clipPath id="{clip_id}"><rect width="{width}" height="{length}"/></clipPath></defs>'
    flow += f'<g clip-path="url(#{clip_id})"><g class="molten-streaks" style="animation-delay:-{phase}s">{marks}</g></g>'
    splash = path(f"M-5 {length}h3v-2h{width + 3}v2h4v2H-5z", "#ffae4c")
    return group(
        glow + mouth + group(flow + splash, f"translate({-width / 2} 0)"),
        f"translate({x} {y})",
    )


def cave_canopy(width, left, rim_heights):
    # Roots follow the actual ceiling. Long strands grow in the open side chamber.
    vines = [
        (11, 47),
        (22, 23),
        (left - 25, 31),
        (left - 14, 13),
        (width // 2, 13),
        (width // 2 + 12, 7),
        (width - 13, 18),
    ]
    if width > 600:
        vines += [(width - 125, 12), (width - 117, 9)]
    art = ""
    for i, (x, length) in enumerate(vines):
        y = rim_heights[x // ROOF_BLOCK]
        stem = ""
        for j, h in enumerate(range(0, length, 6)):
            offset = (0, 1, 1, 0)[j % 4]
            stem += rect(offset, h, 2, 7, "#587549")
            leaf = path("M0 0h5v2h-1v2H2V3H0z", "#639052") + rect(1, 0, 3, 1, "#9eb56b")
            stem += group(
                leaf, f"translate({offset + 1} {h + 1}) scale({1 if j % 2 else -1} 1)"
            )
            if j % 3 == 1 and i % 3 != 1:
                stem += group(
                    '<circle r="7" fill="url(#berry-glow)"/>'
                    + rect(-1.8, -1.8, 3.6, 4, "#e9a344")
                    + rect(-1.8, -1.8, 2, 2, "#ffe696"),
                    f"translate({offset - 1} {h + 4})",
                )
        strand = (
            f'<g class="cave-vine" style="animation-delay:-{i * 1.7:.1f}s">{stem}</g>'
        )
        root = path("M-9-2h4v-2h6v1h7v3H5v2H0v-1h-6v-1h-3z", "#506e48")
        art += group(
            strand + root + rect(-4, -3, 6, 1, "#88a66a"), f"translate({x} {y})"
        )
    x = left - 42
    y = rim_heights[x // ROOF_BLOCK]
    bloom = path("M-8 0h5v1h6v-1h5v3H5v2H2v2h-4V5h-4V3h-2z", "#9a516e")
    bloom += path("M-8 0h4v2h3v2h-3V3h-4zm11 1h5v2H5v2H2V3h1z", "#da93a9")
    bloom += rect(-1, 4, 3, 2, "#f1b584") + rect(-3, -2, 6, 2, "#62835c")
    for i, dx in enumerate([-6, 2, 6]):
        bloom += rect(
            dx,
            8,
            1.5,
            1.5,
            "#d8d998",
            f'class="blossom-spore" style="animation-delay:-{1.9 * i}s"',
        )
    return art + group(bloom, f"translate({x} {y})")


def cave_bats(left):
    wing = path("M1-1h2v-2h2v-2h3v-1h2v5H8v-1H6v2H4v1H2z", "#845f70")
    wing += path("M2-1h2v-2h2v-2h3v1H7v2H5v2H2z", "#b58c8b")
    flap = group(wing, motion="bat-wing")
    bat = group(flap, "scale(-1 1)") + flap
    bat += path("M-3-5h1v1h1v1h2v-1h1v-1h1v7H2v2h-4V2h-1z", "#644e5a")
    bat += rect(-2, -2, 1, 1, "#dcc7ad") + rect(1, -2, 1, 1, "#dcc7ad")
    art = ""
    for x, y, scale, flight, beat, phase in [
        (0.58, 112, 0.86, 1.85, 0.084, 1.1),
        (0.32, 145, 0.68, 1.57, 0.10, 0.6),
    ]:
        art += f'<g transform="translate({left * x:.1f} {y}) scale({scale})" style="--flight:{flight}s;--beat:{beat}s;--phase:-{phase}s">{group(bat, motion="bat-flight")}</g>'
    return art


AXOLOTL_VIEWS = 32
POSE_WIDTH = 32


def axolotl_pose(angle):
    """Project a block model from above, sorting its parts from back to front."""
    sin_a, cos_a = math.sin(angle), math.cos(angle)
    sin_p, cos_p = math.sin(PITCH), math.cos(PITCH)
    parts = []

    def point(x, z, h):
        depth = x * sin_a + z * cos_a
        return (x * cos_a - z * sin_a, depth * sin_p - h * cos_p)

    def panel(vertices, color):
        coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in vertices)
        return f'<polygon points="{coords}" fill="{color}"/>'

    def cuboid(x, z, h, length, width, height, material, tail=False):
        corners = [(x, z), (x + length, z), (x + length, z + width), (x, z + width)]
        top = [point(a, b, h + height) for a, b in corners]
        base = [point(a, b, h) for a, b in corners]
        side, end, cap = material
        faces = ""
        for normal, i, j, color in [
            (sin_a, 1, 2, end),
            (-sin_a, 3, 0, end),
            (cos_a, 2, 3, side),
            (-cos_a, 0, 1, side),
        ]:
            if normal > 1e-6:
                faces += panel([top[i], top[j], base[j], base[i]], color)
        faces += panel(top, cap)
        if tail:
            px, py = point(-4, 0, 1)
            faces = f'<g class="axolotl-tail" style="transform-origin:{px:.2f}px {py:.2f}px">{faces}</g>'
        depth = ((x + length / 2) * sin_a + (z + width / 2) * cos_a) * cos_p + (
            h + height / 2
        ) * sin_p
        parts.append((depth, faces))

    body = ("var(--skin)", "var(--cheek)", "var(--shine)")
    fins = ("var(--gill)", "var(--fin)", "var(--gill)")
    cuboid(-12, -0.65, 0.8, 8.5, 1.3, 2.7, fins, tail=True)
    cuboid(-5, -2.25, 0, 8, 4.5, 3.6, body)
    cuboid(2.7, -3.9, 0.3, 6.8, 7.8, 4.3, body)
    for sign in (-1, 1):
        for x in (-3.6, 1.5):
            cuboid(x, 2 if sign > 0 else -3.6, -0.6, 1.7, 1.6, 1.25, fins)
        cuboid(3.1, 3.8 if sign > 0 else -5.5, 2.2, 1.6, 1.7, 3, fins)
        cuboid(2.4, 4.7 if sign > 0 else -6.1, 4.5, 2, 1.4, 1.9, fins)
        cuboid(2.1, 5.3 if sign > 0 else -7.4, 2.0, 2.3, 2.1, 1.35, fins)
        if sin_a > 0:
            z = 2.9 if sign > 0 else -3.9
            eye = [
                point(9.51, z + dz, 2.4 + dh)
                for dz, dh in [(0, 0), (1, 0), (1, 1.3), (0, 1.3)]
            ]
            # Keep markings on the face they belong to when the animal turns away.
            head_depth = (6.1 * sin_a) * cos_p + 2.45 * sin_p
            parts.append((head_depth + 0.01, panel(eye, "#443b4a")))
        if sign * cos_a > 0:
            eye = [
                point(8.3 + dx, sign * 3.91, 2.4 + dh)
                for dx, dh in [(0, 0), (1.2, 0), (1.2, 1.3), (0, 1.3)]
            ]
            parts.append(
                (6.1 * sin_a * cos_p + 2.45 * sin_p + 0.01, panel(eye, "#443b4a"))
            )
    return "".join(shape for _, shape in sorted(parts, key=lambda part: part[0]))


def axolotl_views():
    # One reusable strip supplies all three palettes. The last frame closes the turn.
    poses = [
        group(
            axolotl_pose(math.tau * i / AXOLOTL_VIEWS), f"translate({i * POSE_WIDTH} 0)"
        )
        for i in range(AXOLOTL_VIEWS)
    ]
    poses.append(f'<use href="#axolotl-first" x="{AXOLOTL_VIEWS * POSE_WIDTH}"/>')
    poses[0] = f'<g id="axolotl-first">{poses[0]}</g>'
    return '<g id="axolotl-views">' + "".join(poses) + "</g>"


def limestone_shelf(x, y, scale):
    # Use the Overworld camera for the worn blocks exposed at the waterline.
    stones = [
        (0, -0.6, -0.1, 0.8, 1.8, 1.2, "#61736f"),
        (1.8, -0.5, -0.2, 0.5, 0.8, 1, "#536766"),
        (-1, 0.35, -0.3, 0.45, 1.1, 0.8, "#536465"),
        (0.2, 0.6, -0.2, 0.3, 1.4, 0.55, "#64746e"),
    ]
    rock = "".join(block(*stone) for stone in stones)
    return group(
        group(rock, f"translate(0 {-CAMERA_BASELINE})"),
        f"translate({x:.1f} {y:.1f}) scale({scale})",
    )


def cave_spring(width, height):
    # Project only the shoreline horizontally. The plants and animal keep their scale.
    y = height - 37
    span = width / 330
    pool = "M24 0h9v-3h22v-3h30v-3h35v2h22v-2h22v2h31v2h26v3h13v3h-8v3h-19v2h-23v3h-33v2h-30v-2H88v2H59V8H38V6H27V4H16V2h8z"
    water = group(path(pool, "#426458"), "translate(-3 2) scale(1.024 1.2)")
    water += path(pool, "url(#spring-water)")
    for x, h, length in [
        (39, 1, 13),
        (63, -3, 18),
        (108, -5, 12),
        (139, -3, 7),
        (168, 1, 18),
        (191, 4, 10),
        (77, 6, 11),
        (119, 7, 18),
    ]:
        water += rect(x, h, length, 1, "#70aa9c", 'class="pool-ripples"')
    art = group(water, f"translate(0 {y}) scale({span:.3f} 1)")

    art += limestone_shelf(width * 0.073, y + 5, 0.86)
    art += limestone_shelf(width * 0.67, y - 1, 0.65)
    near_bank = ""
    rng = random.Random(71)
    for x, h, size in [
        (0.075, 3, 1.0),
        (0.225, -6, 0.7),
        (0.545, 11, 0.85),
        (0.69, 1, 1.0),
    ]:
        bank = path("M-15 0h5v-2h9v-1h9v2h8v3h-6v2H-8V3h-7z", "#4b6e51")
        bank += path("M-14 0h6v-1h10v-1h6v2H3v1H-8v1h-6z", "#859963")
        for i in range(3):
            dx = i * 7 - 8
            stem = rng.randrange(6, 18)
            bank += rect(dx, -stem, 2, stem, "#527652")
            leaf = path("M-6 0v-2h3v-2h8v1h3v3H5v2H0V1h-3v-1z", "#638c62")
            leaf += path("M-4-2h3v-1h5v1H1v2h-5z", "#91ae73")
            bank += group(
                leaf, f"translate({dx + 1} {-stem}) scale({1 if i % 2 else -1} 1)"
            )
        plants = group(bank, f"translate({x * width:.1f} {y + h}) scale({size})")
        if h > 0:
            near_bank += plants
        else:
            art += plants

    # Offset the turns and tail flicks so each swimmer patrols its own stretch.
    swimmers = [
        (0.17, 3, 0.81, 8.6, 0.68, 2.5, "#f0c470", "#ce8e51", "#ffe3a1"),
        (0.38, 1, 1.0, 11, 0.8, 0, "#e0a6aa", "#c87390", "#f4c1b2"),
        (0.60, 2, 0.87, 13.1, 0.93, 8.2, "#b6d9d5", "#72a6ba", "#e4eece"),
    ]
    for x, depth, size, lap, flick, phase, skin, gills, highlight in swimmers:
        shadow = (
            '<ellipse cx="1" cy="2.8" rx="7" ry="1.4" fill="#214d54" opacity=".58"/>'
        )
        animal = '<svg x="-16" y="-11" width="32" height="22" viewBox="-16 -11 32 22" overflow="hidden"><g class="axolotl-view"><use href="#axolotl-views"/></g></svg>'
        palette = f"--skin:{skin};--shine:{highlight};--cheek:{tone(skin, 0.87)};--gill:{gills};--fin:{tone(gills, 0.8)}"
        timing = f"--turn-steps:steps({AXOLOTL_VIEWS // 2},end);--half-turn:-{POSE_WIDTH * AXOLOTL_VIEWS // 2}px;--full-turn:-{POSE_WIDTH * AXOLOTL_VIEWS}px"
        swimmer = group(shadow + animal, motion="axolotl-swim")
        art += f'<g transform="translate({width * x:.1f} {y + depth}) scale({size})" style="{palette};{timing};--lap:{lap}s;--flick:{flick}s;--phase:-{phase}s">{swimmer}</g>'
    return art + near_bank


def cavern_scenery(width, height, left, total):
    rng = random.Random(193)
    body = rect(0, 0, width, height, "url(#tunnel)")
    # Receding rock strata meet the far shore. Its finer texture sets the scale.
    for y, color in [
        (88, "#302f39"),
        (113, "#3a3740"),
        (148, "#494047"),
        (164, "#39343d"),
    ]:
        edge = f"M0 {y}"
        for x in range(0, width, 14):
            edge += f"V{y + rng.randrange(-6, 7)}H{x + 14}"
        body += path(edge + f"V{height}H0z", color)
    for _ in range(width // 2):
        x, y = rng.randrange(width), rng.randrange(82, height)
        body += rect(
            x,
            y,
            rng.randrange(3, 13),
            rng.choice([1, 1, 2]),
            rng.choice(["#49414a", "#50454a", "#30313b"]),
        )

    # The two streams land on the far shore of one shallow, foreshortened pool.
    basin = path(
        "M15 171h76v2h16v2h-26v2H58v2h36v2h36v3h-18v2H71v3H44v3h57v2h58v4h-23v2H62v-3H34v-2H18v-4h17v-2h23v-3H34v-3h-9v-3h9v-2h13v-2H20v-2h-9z",
        "url(#molten-pool)",
    )
    basin += path(
        "M20 173h41v1H20zm49 1h22v1H69zm-17 8h35v1H52zm-5 11h36v1H47zm46 3h38v1H93z",
        "#f99b46",
        'class="pool-ripples"',
    )
    body += f'<ellipse cx="{left * 0.49:.1f}" cy="179" rx="{left * 0.57:.1f}" ry="26" fill="url(#ember-light)"/>'
    body += group(basin, f"scale({left / 145:.4f} 1)")
    body += lava_vent(round(left * 0.27), 98, 173, 6, 0.15)
    body += lava_vent(round(left * 0.57), 132, 173, 4, 0.86)

    # A nearer, uneven shelf cuts across the lake, below the miner's footing.
    shore = "M0 189h5v4h8v3h10v5h16v4h17v6h24v4"
    body += path(shore + f"H{width}V{height}H0z", "#29353e")
    lip = "M0 189h5v4h8v3h10v5h16v4h17v6h24v4"
    body += path(lip + "h32l-13 5H74v-3H52v-5H32v-5H17v-4H8v-3H0z", "#505e60")
    body += path(
        "M0 200h8v3h9v4h15v5h20v5h22v3h25v5H68v-4H43v-4H27v-5H13v-5H0z", "#394950"
    )
    for x in range(0, width, 9):
        y = 224 + round(5 * math.sin(x / 43)) + rng.randrange(6)
        body += rect(x, y, rng.randrange(5, 12), 2, "#39454f")
    for _ in range(width // 5):
        x, y = rng.randrange(width), rng.randrange(228, height)
        body += rect(x, y, rng.randrange(3, 10), 2, rng.choice(["#33404a", "#232f39"]))

    ceiling, rim_heights = rock_ceiling(width)
    body += ceiling
    body += cave_bats(left)
    body += cave_canopy(width, left, rim_heights)
    body += cave_spring(width, height)
    body += carved_heading(width, total)
    return body


# Steve's neutral silhouette is 32 drawing units from crown to sole.
STONE_HEIGHT = 11 * 1.13
STEVE_SCALE = 1.8 * STONE_HEIGHT / 32
ROW_PITCH = 13.7
MINING_STEP = 4.0


CHEST_WIDTH = 22
CHEST_X = -30.5
UNLOAD_X = -13


def lid_planes(degrees):
    # Rotate a solid lid about its back hinge, projected at the cave camera pitch.
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    dy, hy = math.sin(PITCH), -math.cos(PITCH)
    dx, dz = -0.34 * c, dy * c + hy * s
    hx, hz = 0.34 * s, hy * c - dy * s
    x, y = 1.5 - CHEST_WIDTH / 2, -9
    return {
        "lid-top": (1, 0, dx, dz, x + 2.6 * hx, y + 2.6 * hz),
        "lid-end": (dx, dz, hx, hz, x + CHEST_WIDTH, y),
        "lid-front": (1, 0, hx, hz, x + 10 * dx, y + 10 * dz),
        "lid-lining": (1, 0, dx, dz, x, y),
    }


def chest():
    w = CHEST_WIDTH
    body = path(f"M-3.4 2.6 0 0h{w}v6.7l-3.4 2.7h-{w}z", "#302923")
    body += rect(-2.8, 3.1, w - 1.2, 5.5, "#a36734")
    body += path(f"M{w - 3.3} 2.9l2.8-2.2v5.6l-2.8 2.1z", "#734727")
    body += path(f"M-3.4 2.6 0 0h{w}l-3.4 2.6z", "#d19750")
    body += path(f"M-1.6 2.1l2-1.5h{w - 2.1}l-2 1.5z", "#302320")
    body += rect(-2, 4.4, w - 2.4, 0.65, "#bd8450") + rect(
        -2, 7.6, w - 2.4, 0.6, "#87532f"
    )
    body += rect(w / 2 - 3.4, 3.1, 0.55, 5.5, "#925b32")
    body = group(body, f"translate({1.5 - w / 2} -9)")
    panels = {
        "lid-top": rect(0, 0, w, 10, "#6c482f") + rect(0.5, 0.8, w - 1, 8.4, "#cc9453"),
        "lid-end": rect(0, 0, 10, 2.6, "#80532f"),
        "lid-front": rect(0, 0, w, 2.6, "#513824")
        + rect(0.5, 0.3, w - 1, 1.9, "#bc8243")
        + rect(w / 2 - 0.95, -1.8, 1.9, 3, "#e0b76e"),
        "lid-lining": rect(0, 0, w, 10, "#af7c43")
        + rect(0.8, 1, w - 1.6, 8, "#553c2b"),
    }
    for name, matrix in lid_planes(0).items():
        panel = panels[name]
        if name == "lid-lining":
            panel = f'<g class="open-lining" opacity="0">{panel}</g>'
        body += group(panel, "matrix(" + " ".join(map(str, matrix)) + ")", name)
    return body


def loot_cube(level, name):
    mineral = ORE_TIERS[level]
    stone = ACTIVITY_STONE[level]
    ore, shine = (
        MINERALS[mineral][1:] if mineral else (tone(stone, 0.88), tone(stone, 1.12))
    )
    cube = path("M-3-1l2-1.4h4L1-.9z", tone(stone, 1.18))
    cube += path("M-3-1h4v3.2h-4z", stone)
    cube += path("M1-1l2-1.4V.8L1 2.2z", tone(stone, 0.66))
    cube += rect(-2.4, -0.3, 1.3, 0.8, ore) + rect(-0.6, 0.6, 1, 0.7, shine)
    return f'<g class="{name}-loot" opacity="0">{cube}</g>'


def loot_frames(col, row, index, columns, step, impact, home, release):
    # In scene units, from the broken day to the shelf, then into Steve's inventory.
    x = col * step
    upper = row == 5
    source_y = -6.2 - (ROW_PITCH if upper else 0)
    floor_x = x + (7 if upper else 12)
    start = col * MINING_STEP
    end = columns * MINING_STEP
    pickup = start + (3.33 if upper else 3.57)
    carry_dx = -5.3 - index % 2 * 1.8
    carry_y = -12.3 - (index // 2) * 1.35

    def pose(t, px, py, size=1, alpha=1, tilt=0):
        return (
            t,
            f"opacity:{alpha};transform:translate({px:.2f}px,{py:.2f}px) rotate({tilt}deg) scale({size})",
        )

    hit = start + impact
    fall = 0.49 if upper else 0.32
    ground_y = -1.1
    frames = [
        pose(0, x + 13, source_y, 0, 0),
        pose(hit - 0.01, x + 13, source_y, 0, 0),
        pose(hit, x + 13, source_y, 0.82),
        pose(hit + 0.10, x + 11, source_y - 2.5, 1, 1, -12),
    ]
    for f in (0.32, 0.65, 1):
        frames.append(
            pose(
                hit + 0.10 + fall * f,
                x + 11 + (floor_x - x - 11) * f,
                source_y - 2.5 + (ground_y - source_y + 2.5) * f * f,
                tilt=8 * (f - 1),
            )
        )
    landed = hit + 0.10 + fall
    frames += [
        pose(landed + 0.10, floor_x, ground_y - 2.1),
        pose(landed + 0.21, floor_x, ground_y - 0.2),
        pose(pickup, floor_x, ground_y - 1.1),
    ]
    hand_x = x + step * (pickup + 0.22 - start - 2.86) / 1.04 + 2
    frames += [
        pose(pickup + 0.13, (floor_x + hand_x) / 2, -5.5, 0.92),
        pose(pickup + 0.22, hand_x, -10, 0.40),
        pose(pickup + 0.24, hand_x, -10, 0, 0),
    ]
    # Equip the stack, carry it back at the walking speed, then empty it into the chest.
    frames += [
        pose(end + 0.32, columns * step + carry_dx, carry_y, 0, 0),
        pose(end + 0.35, columns * step + carry_dx, carry_y, 0.76),
        pose(home, UNLOAD_X + carry_dx, carry_y, 0.76),
        pose(release, UNLOAD_X + carry_dx, carry_y, 0.76),
        pose(release + 0.15, CHEST_X + 2, -15, 0.82),
        pose(release + 0.27, CHEST_X, -13, 0.79),
        pose(release + 0.41, CHEST_X, -7.4, 0.59),
        pose(release + 0.44, CHEST_X, -7.1, 0, 0),
    ]
    return frames


STEVE_TURN_STEPS = 12
STEVE_FRAME_WIDTH = 56


def steve_pivot(angle):
    """Render a planted turn from the same camera pitch as the cave."""
    c, s = math.cos(angle), math.sin(angle)
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    parts = []

    def project_part(x, z, height):
        return (x * c - z * s, (x * s + z * c) * sp - height * cp)

    def face(corners, color):
        points = " ".join(
            f"{px:.2f},{py:.2f}" for px, py in (project_part(*v) for v in corners)
        )
        return f'<polygon points="{points}" fill="{color}"/>'

    def box(x, z, y, length, width, height, side, front, top, head=False):
        x1, z1, y1 = x + length, z + width, y + height
        # Front is the face Steve looks out of. Attach the eyes and hair to that face.
        end = x1 if s >= 0 else x
        art = face([(end, z, y), (end, z1, y), (end, z1, y1), (end, z, y1)], front)
        if head:

            def feature(z0, z2, h0, h2, color):
                return face(
                    [(end, z0, h0), (end, z2, h0), (end, z2, h2), (end, z0, h2)], color
                )

            art += feature(z, z1, y1 - 2, y1, "#463329")
            for eye in [-2.7, 1.1]:
                art += feature(eye, eye + 1.6, 26.4, 27.6, "#eee6d6")
                art += feature(eye + 0.55, eye + 1.35, 26.4, 27.6, "#585386")
            art += feature(-2, 2, 23.2, 24.4, "#69473b")
        near = z1 if c >= 0 else z

        def side_face(a, b, h0, h1, color):
            return face(
                [(a, near, h0), (b, near, h0), (b, near, h1), (a, near, h1)], color
            )

        art += side_face(x, x1, y, y1, side)
        if head:
            art += side_face(x, x1, y1 - 2, y1, "#463329")
            art += side_face(x, x + 2.8, y + 2, y1 - 1, "#503a2d")
        art += face([(x, z, y1), (x1, z, y1), (x1, z1, y1), (x, z1, y1)], top)
        depth = ((x + length / 2) * s + (z + width / 2) * c) * cp + (
            y + height / 2
        ) * sp
        parts.append((depth, art))

    for sign in [-1, 1]:
        # Stagger the feet slightly as Steve transfers his weight through the pivot.
        z = -4 if sign < 0 else 0
        foot = -2.4 + sign * (0.9 + 0.6 * s)
        box(foot, z, 0.5, 4.8, 4, 11.5, "#485d95", "#5366a7", "#536698")
        box(foot - 0.15, z, 0, 5.2, 4, 2, "#49515f", "#525967", "#64707d")
    box(-3.2, -4.2, 12, 6.4, 8.4, 11.4, "#218d93", "#36aca9", "#46b9b5")
    for arm_z, reach in [(-6.9, 0), (4.2, 1.8)]:
        box(-1.8, arm_z, 18.4, 4, 2.8, 4.9, "#228d93", "#38aba7", "#51bcb4")
        box(-1.1, arm_z, 14.6, 3.3 + reach, 2.7, 4, "#bb876b", "#d5a17d", "#dca781")
        if reach:
            box(2.3, arm_z, 14.8, 5.6, 2.7, 3.0, "#c28e6f", "#d9a47e", "#e2af8a")
    box(-4.7, -4.5, 23.1, 9.4, 9, 8.7, "#b18066", "#c48f70", "#4c362b", head=True)
    return "".join(art for _, art in sorted(parts))


def mine_worker():
    def leg(color, boot, x, motion):
        return group(
            rect(x, -12, 5, 10, color) + rect(x, -2, 6, 2, boot), motion=motion
        )

    far_leg = leg("#374779", "#424957", -4, "far-leg")
    near_leg = leg("#5366a7", "#545966", 0, "near-leg")
    shirt = path("M-4-23h8v11H2v1h-6z", "#208c92") + rect(1, -23, 3, 10, "#36b7b4")
    far_arm = group(
        rect(-5, -22, 4, 5, "#20888e") + rect(-5, -17, 4, 6, "#ab765e"),
        motion="far-arm",
    )
    head = group(
        rect(-5, -32, 10, 9, "#bd896b")
        + path("M-5-32H5v2H2v1h-4v3h-3z", "#463329")
        + rect(-5, -26, 3, 3, "#a87058")
        + rect(2, -28, 3, 1.5, "#e9e6d9")
        + rect(3.5, -28, 1.5, 1.5, "#57558a")
        + path("M0-25h2v1h2v-1h1v2H0z", "#69473b"),
        motion="steve-head",
    )
    pick = path("M7-17l-2-2 11-12 2 2z", "#805332")
    pick += path("M8-18l-1-1 10-11 1 1z", "#d5a369")
    pick += path("M10-31h7v1h3v2h2v4h-2v-2h-2v-2h-4v-1h-4z", "#8ab4b8")
    pick += path("M10-31h7v1h3v2h-2v-1h-5v-1h-3z", "#d9e8d8")
    hand = path("M0-23h4v2h4v1h3v4H6v-2H2z", "#dcaa82")
    sleeve = path("M-2-23h5l2 2-2 4-5-2z", "#3eb7b2")
    torso = group(
        far_arm
        + shirt
        + head
        + group(group(pick, motion="pick-tool") + hand + sleeve, motion="pick-arm"),
        motion="steve-torso",
    )
    # The endpoint drawings retain their articulated walk and pickaxe rig.
    # During the pivot we display one projected yaw at a time in a clipped strip.
    profile = far_leg + near_leg + torso
    views = [profile]
    for i in range(1, STEVE_TURN_STEPS):
        views.append(
            group(
                steve_pivot(math.pi * i / STEVE_TURN_STEPS),
                f"translate({i * STEVE_FRAME_WIDTH} 0)",
            )
        )
    last_x = STEVE_TURN_STEPS * STEVE_FRAME_WIDTH
    views.append(group(profile, f"translate({last_x} 0) scale(-1 1)"))
    return (
        '<svg x="-28" y="-44" width="56" height="48" viewBox="-28 -44 56 48" overflow="hidden">'
        + group("".join(views), motion="steve-facing")
        + "</svg>"
    )


def mining_animation(target_rows, step):
    # Every moving part uses one clock, including the dated stones and their debris.
    columns = len(target_rows)
    end = columns * MINING_STEP
    item_count = sum(map(len, target_rows))
    home = end + 1.2 + 0.7 * columns
    first_release = home + 0.89
    closed = first_release + 0.16 * (item_count - 1) + 1.20
    duration = closed + 1.65
    item_index = 0
    tracks = defaultdict(dict)

    def set_frames(track, start, frames):
        for seconds, value in frames:
            tracks[track][round(start + seconds, 3)] = value

    def stride(start, length, count):
        for i in range(4 * count + 1):
            angle = (0, 23, 0, -23)[i % 4]
            t = start + length * i / (4 * count)
            set_frames("near-leg", t, [(0, angle)])
            set_frames("far-leg", t, [(0, -angle)])
            set_frames("far-arm", t, [(0, -angle * 0.8)])

    for col in range(columns):
        start = col * MINING_STEP
        set_frames(
            "travel",
            start,
            [(0, col * step), (2.86, col * step), (3.9, (col + 1) * step)],
        )
        for row, first, impact, angle in [(5, 0.65, 1.29, -8), (6, 2.01, 2.65, 46)]:
            if row not in target_rows[col]:
                continue
            set_frames(
                "pick-arm",
                start,
                [
                    (first - 0.55, -16),
                    (first - 0.17, -59),
                    (first, angle),
                    (first + 0.09, angle),
                    (impact - 0.16, -53),
                    (impact, angle),
                    (impact + 0.08, angle),
                    (impact + 0.19, -16),
                ],
            )
            for t in (first, impact):
                set_frames(
                    "steve-torso", start, [(t - 0.17, -7), (t, 5), (t + 0.16, 0)]
                )
                set_frames(
                    "steve-head",
                    start,
                    [(t - 0.17, -3), (t, 4 if row == 5 else 12), (t + 0.16, 0)],
                )
            cell = f"d{col}-{row}"
            release = first_release + 0.16 * item_index
            set_frames(
                cell + "-loot",
                0,
                loot_frames(col, row, item_index, columns, step, impact, home, release),
            )
            item_index += 1
            restore = closed + 0.12 + (columns - 1 - col) * 0.08
            set_frames(
                cell,
                0,
                [
                    (0, 1),
                    (start + impact - 0.01, 1),
                    (start + impact, 0),
                    (restore, 0),
                    (restore + 0.23, 1),
                    (duration, 1),
                ],
            )
            set_frames(
                cell + "-crack",
                start,
                [(first - 0.01, 0), (first, 1), (impact - 0.01, 1), (impact, 0)],
            )
            set_frames(
                cell + "-chips",
                start,
                [
                    (impact - 0.01, "opacity:0;transform:translate(0,0)"),
                    (impact, "opacity:1;transform:translate(0,0)"),
                    (impact + 0.12, "opacity:1;transform:translate(-3px,-2px)"),
                    (impact + 0.39, "opacity:0;transform:translate(-6px,4px)"),
                ],
            )
        stride(start + 2.86, 1.04, 1)

    set_frames(
        "travel",
        0,
        [
            (end + 0.35, columns * step),
            (home, UNLOAD_X),
            (closed + 0.30, UNLOAD_X),
            (closed + 1.28, 0),
            (duration, 0),
        ],
    )
    half_turn = -STEVE_TURN_STEPS * STEVE_FRAME_WIDTH
    set_frames(
        "steve-facing",
        0,
        [
            (0, 0),
            (end + 0.03, 0),
            (end + 0.32, half_turn),
            (closed, half_turn),
            (closed + 0.29, 0),
            (duration, 0),
        ],
    )
    stride(end + 0.35, home - end - 0.35, columns + 1)
    stride(closed + 0.30, 0.98, 1)
    set_frames(
        "pick-tool",
        0,
        [
            (0, 1),
            (end - 0.15, 1),
            (end + 0.03, 0),
            (closed + 0.3, 0),
            (closed + 0.55, 1),
            (duration, 1),
        ],
    )
    set_frames(
        "pick-arm",
        0,
        [
            (end, -16),
            (end + 0.35, 6),
            (home, 6),
            (home + 0.20, -24),
            (home + 0.53, -40),
            (first_release, 1),
            (closed - 0.49, 16),
            (closed, -16),
        ],
    )
    set_frames(
        "steve-head",
        0,
        [(home, 0), (home + 0.23, 11), (closed - 0.48, 14), (closed, 0)],
    )
    set_frames(
        "steve-torso", 0, [(home, 0), (home + 0.23, 7), (closed - 0.48, 9), (closed, 0)]
    )
    for t, angle in [
        (0, 0),
        (home + 0.12, 0),
        (home + 0.28, 25),
        (home + 0.50, 74),
        (home + 0.66, 100),
        (closed - 0.49, 100),
        (closed - 0.23, 58),
        (closed - 0.08, 15),
        (closed, 0),
        (duration, 0),
    ]:
        for panel, values in lid_planes(angle).items():
            matrix = ",".join(f"{v:.4f}" for v in values)
            set_frames(panel, 0, [(t, f"transform:matrix({matrix})")])
    set_frames(
        "open-lining",
        0,
        [
            (0, 0),
            (home + 0.24, 0),
            (home + 0.28, 1),
            (closed - 0.1, 1),
            (closed - 0.08, 0),
            (duration, 0),
        ],
    )
    origins = {
        "pick-arm": "1px -22px",
        "steve-torso": "0 -12px",
        "steve-head": "0 -23px",
        "near-leg": "2px -12px",
        "far-leg": "-2px -12px",
        "far-arm": "-3px -22px",
    }
    css = []
    for name, frames in tracks.items():
        if name in origins:
            prop = "transform:rotate({:.2f}deg)"
            idle = -16 if name == "pick-arm" else 0
            frames.setdefault(0, idle)
            frames.setdefault(duration, idle)
        elif name in ("travel", "steve-facing"):
            prop = "transform:translateX({:.2f}px)"
        else:
            prop = (
                "{}"
                if name.endswith(("-chips", "-loot")) or name.startswith("lid-")
                else "opacity:{}"
            )
        keys = "".join(
            f"{t / duration * 100:.3f}%{{{prop.format(val)}}}"
            for t, val in sorted(frames.items())
        )
        origin = f"transform-origin:{origins[name]};" if name in origins else ""
        easing = (
            f"steps({STEVE_TURN_STEPS},end)" if name == "steve-facing" else "linear"
        )
        css.append(
            f".{name}{{{origin}animation:{name} {duration:.3f}s {easing} infinite}}@keyframes {name}{{{keys}}}"
        )
    return "<style>" + "".join(css) + "</style>"


def mined_stone(tile_id, col, weekday):
    name = f"d{col}-{weekday}"
    return (
        f'<use href="#{tile_id}" class="{name}"/>'
        + path(
            "M1 5h2V4h2V2m-2 3 2 1v2h2v2m-2-4h3l2-2",
            "none",
            f'class="{name}-crack" opacity="0" stroke="#202831" stroke-width=".95"',
        )
        + f'<g class="{name}-chips" opacity="0">'
        + rect(1, 3, 1.8, 1.6, "#c4d9c7")
        + rect(4, 6, 2, 2, "#81938b")
        + rect(1, 8, 1.5, 1.3, "#91aaa6")
        + "</g>"
    )


def daily_description(day):
    count = day["contributionCount"]
    d = date.fromisoformat(day["date"])
    unit = "contribution" if count == 1 else "contributions"
    return f"{count:,} {unit} on {calendar.month_name[d.month]} {d.day}, {d.year}"


def day_hit(day, x, y, step, width):
    # The hit area stays on the calendar even while Steve temporarily removes a stone.
    caption = daily_description(day)
    tip_width = 234
    left = min(max(4, x + step / 2 - tip_width / 2), width - tip_width - 4)
    target = rect(
        round(x, 2),
        round(y, 2),
        round(step - 1, 2),
        round(STONE_HEIGHT, 2),
        "transparent",
        'rx="1.5" class="hit-area"',
    )
    tip = rect(
        round(left, 1),
        round(y - 25, 1),
        tip_width,
        21,
        "#171d23",
        'rx="4" stroke="#778181" stroke-width=".6"',
    )
    tip += label(
        round(left + tip_width / 2, 1),
        round(y - 10, 1),
        caption,
        11.5,
        "#f1f3ec",
        "middle",
        600,
    )
    return f'<g class="day-hit" tabindex="0" aria-label="{caption}">{target}<g class="day-tip" aria-hidden="true">{tip}</g></g>'


def cave(cal, mobile=False):
    weeks = cal["weeks"]
    width = 440 if mobile else 860
    columns = min(27, len(weeks)) if mobile else len(weeks)
    rows = math.ceil(len(weeks) / columns)
    height = 276 + (rows - 1) * 128
    left = 87 if mobile else 145
    step = min(14, (width - left - 21) / columns)
    # Open a two-block-high drift at the left edge of the first calendar band.
    target_rows = []
    for week in weeks[: min(columns, 3)]:
        available = {day["weekday"] for day in week["contributionDays"]} & {5, 6}
        if not available:
            break
        target_rows.append(available)
    ground = 109 + 6 * ROW_PITCH + STONE_HEIGHT
    start_x = left - 9.5
    defs = (
        '<defs><linearGradient id="tunnel" x2="0" y2="1"><stop stop-color="#19212d"/>'
        '<stop offset=".75" stop-color="#28343e"/><stop offset="1" stop-color="#141d28"/></linearGradient>'
        '<radialGradient id="ember-light"><stop stop-color="#f58a3c" stop-opacity=".34"/>'
        '<stop offset="1" stop-color="#ed712e" stop-opacity="0"/></radialGradient>'
        '<linearGradient id="molten-pool" x2=".1" y2="1"><stop stop-color="#ffae4f"/>'
        '<stop offset=".42" stop-color="#d96e36"/><stop offset="1" stop-color="#9b4431"/></linearGradient>'
        '<radialGradient id="berry-glow"><stop stop-color="#ffc65e" stop-opacity=".42"/>'
        '<stop offset="1" stop-color="#ffbe4a" stop-opacity="0"/></radialGradient>'
        '<linearGradient id="spring-water" x2="0" y2="1"><stop stop-color="#294e53"/>'
        '<stop offset=".6" stop-color="#386d70"/><stop offset="1" stop-color="#52867c"/></linearGradient>'
        + axolotl_views()
        + ore_tiles(range(len(ORE_TIERS)))
        + "</defs>"
    )
    body = (
        defs
        + MINE_MOTION
        + cavern_scenery(width, height, left, cal["totalContributions"])
    )
    if target_rows:
        body += mining_animation(target_rows, step)
    hits = []
    drops = []
    for r in range(rows):
        y0 = 109 + r * 128
        backing_width = columns * step + 6
        body += path(f"M{left - 4} {y0 - 3}l5-4h{backing_width}l-5 4z", "#68747a")
        body += path(f"M{left - 4 + backing_width} {y0 - 3}l5-4v99l-5 4z", "#394651")
        body += rect(left - 4, y0 - 3, columns * step + 6, 99, "#17232c")
        last_month = None
        for col, week in enumerate(weeks[r * columns : (r + 1) * columns]):
            x = left + col * step
            first = date.fromisoformat(week["contributionDays"][0]["date"])
            if (col == 0 or first.month != last_month) and col <= columns - 2:
                body += label(
                    round(x, 1), y0 - 9, calendar.month_abbr[first.month], 10, "#ccc8b9"
                )
            last_month = first.month
            for day in week["contributionDays"]:
                y = y0 + day["weekday"] * ROW_PITCH
                level = activity_level(day["contributionCount"])
                hits.append(day_hit(day, x, y, step, width))
                # Keep each day's texture stable across desktop, mobile and calendar refreshes.
                day_number = date.fromisoformat(day["date"]).toordinal()
                variant = random.Random(day_number).randrange(3)
                tile_id = f"cobble-{level}" + (f"-v{variant}" if variant else "")
                tile = f'<use href="#{tile_id}"/>'
                if (
                    r == 0
                    and col < len(target_rows)
                    and day["weekday"] in target_rows[col]
                ):
                    tile = mined_stone(tile_id, col, day["weekday"])
                    drops.append(loot_cube(level, f"d{col}-{day['weekday']}"))
                body += (
                    f'<g data-date="{day["date"]}" data-count="{day["contributionCount"]}" '
                    f'transform="translate({x:.2f} {y:.1f}) scale({(step - 1) / 12:.4f} 1.13)">'
                    f"{tile}</g>"
                )
    # The shelf projects out from the dated wall, with a shadow below its front lip.
    for r in range(rows):
        ledge_x = start_x + CHEST_X - CHEST_WIDTH / 2 - 4 if r == 0 else start_x - 14
        shelf_y = ground + r * 128
        edge = width - 20
        body += path(
            f"M{ledge_x - 5:.1f} {shelf_y + 9:.1f}H{edge - 5}l8 -3v4l-8 4H{ledge_x - 5:.1f}z",
            "#202a32",
        )
        body += path(
            f"M{ledge_x:.1f} {shelf_y:.1f}H{edge}l-8 4H{ledge_x - 8:.1f}z", "#61736e"
        )
        body += path(
            f"M{ledge_x - 8:.1f} {shelf_y + 4:.1f}H{edge - 8}v5H{ledge_x - 8:.1f}z",
            "#405157",
        )
        body += path(f"M{edge - 8} {shelf_y + 4:.1f}l8 -4v5l-8 4z", "#35444b")
        for seam in range(round(ledge_x) + 9, edge - 10, 15):
            body += path(
                f"M{seam} {shelf_y + 0.6:.1f}l-6 3v3",
                "none",
                'stroke="#465756" stroke-width=".7"',
            )

    steve = group(mine_worker(), f"scale({STEVE_SCALE:.6f})")
    mining = group(chest(), f"translate({CHEST_X} 0)")
    mining += group(steve, motion="travel") + "".join(drops)
    body += group(mining, f"translate({start_x:.2f} {ground:.2f})")
    body += label(width - 179, height - 10, "Less", 10, "#d4d2bf")
    for i in range(len(ORE_TIERS)):
        body += (
            f'<use href="#cobble-{i}" x="{width - 148 + i * 17}" y="{height - 21}"/>'
        )
    body += label(width - 58, height - 10, "More", 10, "#d4d2bf")
    body += group("".join(hits), motion="day-hits")
    return svg(
        width,
        height,
        "Yearly contributions. Stone: 0. Coal: 1–3. Iron: 4–9. Gold: 10–24. Diamond: 25 or more.",
        body,
    ).replace('role="img"', 'role="group"', 1)


def read_skills():
    data = json.loads(Path("skills.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("skills.json must map section names to lists of skills")
    sections = {}
    for heading, skills in data.items():
        if not isinstance(skills, list) or any(not isinstance(s, str) for s in skills):
            raise TypeError(f"Expected a list of skill names under {heading!r}")
        items = list(dict.fromkeys(s.strip() for s in skills if s.strip()))
        if heading.strip() and items:
            sections[heading.strip()] = items
    return sections


def skills_description(sections):
    return "Skills: " + ". ".join(
        f"{title} — {', '.join(skills)}" for title, skills in sections.items()
    )


def fungus_model(warped):
    stem, bark, cap, crown, light = (
        ("#306661", "#3c8781", "#246e6d", "#339289", "#53a79a")
        if warped
        else ("#67334d", "#8e435c", "#96384f", "#bd4a59", "#d36664")
    )
    art = block(-0.45, -0.45, 0, 5, 0.9, 0.9, stem)
    art += block(-0.3, 0.46, 0.45, 3.8, 0.2, 0.05, bark)
    for bx, bz, base, top, w, d, color in [
        (-1.5, -1.6, 4.4, 6, 3.3, 3, cap),
        (-1.95, -0.8, 4.1, 5.55, 1, 2.05, cap),
        (-0.85, 0.8, 4.45, 5.6, 2.25, 1.05, crown),
        (-1.15, -1.35, 5.65, 6.4, 2.35, 2.3, light),
        (0.85, 1.86, 4.48, 5.08, 0.46, 0.16, "#ffbd73"),
        (-1.2, 1.28, 4.3, 4.78, 0.4, 0.12, "#f19c61"),
    ]:
        art += block(bx, bz, base, top, w, d, color)
    if not warped:
        for bx, bz, length in [(-1.7, 1.24, 1.3), (0.7, 1.8, 0.85)]:
            art += block(bx, bz, 4.15 - length, 4.45, 0.13, 0.15, "#bf4055")
    return group(art, f"translate(0 {-CAMERA_BASELINE})")


def nether_fungus(x, y, scale, warped=False):
    return f'<use href="#fungus-{int(warped)}" transform="translate({x} {y}) scale({scale})"/>'


def block_letters(text):
    """Return the outline and visible width of a block inscription in glyph cells."""
    glyphs = {
        "C": ("01111", "11000", "11000", "11000", "11000", "11000", "01111"),
        "E": ("11111", "11000", "11000", "11110", "11000", "11000", "11111"),
        "N": ("11001", "11101", "11101", "11111", "11011", "11011", "11001"),
        "O": ("01110", "11011", "11011", "11011", "11011", "11011", "01110"),
        "P": ("11110", "11011", "11011", "11110", "11000", "11000", "11000"),
        "R": ("11110", "11011", "11011", "11110", "11100", "11010", "11011"),
        "U": ("11011", "11011", "11011", "11011", "11011", "11011", "01110"),
        "S": ("01111", "11000", "11000", "01110", "00011", "00011", "11110"),
        "K": ("11011", "11011", "11110", "11100", "11110", "11011", "11011"),
        "I": ("1111", "0110", "0110", "0110", "0110", "0110", "1111"),
        "L": ("11000", "11000", "11000", "11000", "11000", "11000", "11111"),
    }
    runs = []
    x = 0
    for char in text:
        if char == " ":
            x += 3
            continue
        for y, bits in enumerate(glyphs[char]):
            for i, bit in enumerate(bits):
                if bit == "1" and (i == 0 or bits[i - 1] == "0"):
                    length = len(bits[i:].split("0", 1)[0])
                    runs.append(f"M{x + i} {y}h{length}v1h-{length}z")
        x += len(glyphs[char][0]) + 1
    return "".join(runs), x - 1


def fortress_gate():
    # A stepped opening leaves a view through to the far shore. The two
    # piers sink into the existing battlements, behind the other keystones.
    wall = "url(#brick)"
    facade = "M-77 92V18H77V92H57V77H49V69H37V63H-37V69H-49V77H-57V92Z"
    art = path(facade, "#190e1c", 'transform="translate(5 3)"')
    art += path(facade, wall)
    art += path(
        "M-56 92V76H-48V68H-36V62H36V68H48V76H56V92H49V80H42V73H30V68H-30V73H-42V80H-49V92Z",
        "#190e1a",
    )
    art += path(
        "M-57 89V76H-49V68H-37V62H37V68H49V76H57V89",
        "none",
        'stroke="#903d46" stroke-width="2"',
    )

    # Cornice and battlement caps use the same rake as the bridge roof.
    def coping(x, y, length, depth=4):
        return (
            path(f"M{x} {y}l6 -3h{length}l-6 3z", "#a34d4c")
            + rect(x, y, length, depth, "#4e2535")
            + rect(x, y, length, 1.4, "#813a44")
            + rect(x, y + depth - 1, length, 1, "#281424")
            + path(f"M{x + length} {y}l6 -3v{depth}l-6 3z", "#261420")
        )

    art += coping(-78, 17, 154)
    for n in range(-3, 4):
        x = n * 22 - 7
        art += rect(x, 10, 14, 7, wall) + coping(x, 10, 14, 3)
    for x in (-78, 64):
        art += rect(x, 17, 14, 74, wall)
        art += rect(x, 18, 2, 67, "#7e3944")
        art += rect(x + 11, 18, 3, 68, "#301827")
        art += coping(x - 2, 14, 18, 7) + coping(x - 2, 57, 18, 6)
        art += rect(x + 3, 29, 8, 21, "#180e1c")
        art += rect(x + 5, 31, 4, 17, "#bd4226")
        art += rect(x + 5, 31, 2, 17, "#ffb337")
        art += path(
            f"M{x + 7} 32v15",
            "none",
            'class="pour" stroke="#ffdf7c" stroke-width="1.8" stroke-dasharray="2 4"',
        )
    art += rect(-62, 23, 124, 33, "#210f19", 'opacity=".52"')
    art += rect(-63, 56, 126, 2, "#73303a") + rect(-63, 58, 126, 2, "#1e111f")
    art += path("M-11 58H11V64H6V68H-6V64H-11Z", "#793343")
    art += path("M-6 60H6V64H3V66H-3V64H-6Z", "#391a29")
    art += rect(-2, 61, 4, 3, "#ff9e46")
    # The lettering is cut through the brick, with hot material in the cuts.
    glyph, cells = block_letters("SKILLS")
    art += f"""<defs>
    <linearGradient id="incandescence" x2="0" y2="1">
    <stop stop-color="#ffbe55"/><stop offset=".36" stop-color="#fff0a4"/>
    <stop offset=".7" stop-color="#ffb642"/><stop offset="1" stop-color="#ff652e"/>
    </linearGradient>
    <path id="forge-cut" d="{glyph}"/></defs>
    <ellipse class="brazier-glow" style="--delay:-.72s" cy="42" rx="89" ry="40" fill="url(#firelight)" opacity=".42"/>
    <g transform="translate({-cells * 3.5 / 2} 27) scale(3.5)">
    <use href="#forge-cut" y="0.5" stroke="#a64a36" stroke-width=".52" fill="#c66336"/>
    <use href="#forge-cut" stroke="#1f0d1a" stroke-width=".65" fill="#311624"/>
    <use href="#forge-cut" y=".37" fill="#ba431d" />
    <use href="#forge-cut" y=".13" fill="url(#incandescence)"/>
    </g>"""
    return art


# Each bay has a lit keystone above its arch and a matching tint in the brickwork.
BAY_LIGHTS = ("#ffbd79", "#dcafff", "#77e5d6")


def keystone(index, x, y):
    variant = index % len(BAY_LIGHTS)
    color = BAY_LIGHTS[variant]
    glow = f'<ellipse rx="47" ry="37" fill="url(#aura-{variant})" class="pulse"/>'
    if variant == 0:
        # An open book. A sliver of the opposite cover shows under the pages.
        icon = path(
            "M-17-7h6v-2h5v2h4v2h4v-2h5v-2h5v2h5V9H7v2H3v2h-6v-2h-4V9h-10z", "#602439"
        )
        icon += path(
            "M-16-6h12v2h8v-2h12V7h-6v1H5v2H2v2h-4v-2h-4V8h-5V7h-5z", "#d76840"
        )
        icon += path("M-14-10h5v1h5v2h4V8h-4V6h-5V5h-5z", "#ffd78c")
        icon += path("M14-10H8v1H4v2H0V8h4V6h5V5h5z", "#fff2ba")
        icon += path(
            "M-12-6h5v1h3v1h-4v-1h-4zm0 4h4v1h4v1h-5v-1h-3zM4-4h4v-1h4v1H9v1H4zm0 4h4v-1h4v1H9v1H4z",
            "#bc744a",
        )
        icon += rect(-1, -7, 2, 15, "#de8945") + rect(5, 2, 2, 8, "#fa6246")
    elif variant == 1:
        # Pairs of angled facets catch different light as the crystal floats.
        icon = path(
            "M-12-5h3v-3h3v-3h4v-3h4v3h4v3h3v3h3V5H9v3H6v3H2v3h-4v-3h-4V8h-3V5h-3z",
            "#7738a9",
        )
        icon += path("M0-14h2v3h4v3h3v3h3v4H7v-2H3v-2H0z", "#cf86ff")
        icon += path("M0-14v9h-3v2h-4v2h-5v-4h3v-3h3v-3h4v-3z", "#f5dfff")
        icon += path("M-12-1h5v-2h4v-2H0v18h-2v-3h-4V7h-3V4h-3z", "#b86aff")
        icon += path("M0-5h3v2h4v2H4v5H2v4H0z", "#8d41df")
        icon += path("M-6-3h2v-2h2v7h-2v-3h-2zM7 0h3v3H7z", "#fff3ff")
    else:
        icon = path(
            "M-5-11H5v8h3v2h3V9H8v3H-8V9h-3V-1h3v-2h3z",
            "#205261",
            'stroke="#9bcfc8" stroke-width="1.5"',
        )
        icon += path("M-9 2h5V0h8v2h5v6H6v2H-6V8h-3z", "#2bb7b4")
        icon += path("M-9 2h5V0h8v2h5v2H2V2h-4v2h-7z", "#81fff1")
        icon += rect(-4, -15, 8, 5, "#bd7552") + rect(-4, -15, 8, 2, "#f8c080")
        icon += rect(-7, -11, 14, 3, "#c2e3db") + rect(-7, -2, 2, 8, "#e5fff8")
        icon += rect(3, 5, 3, 2, color)
    bob = f'<g class="relic" style="animation-delay:-{variant * 1.8}s">{icon}</g>'
    return group(glow + bob, f"translate({x} {y})")


# Draw the inventory symbols on a 16-unit grid. New skills receive a cut gem.
def skill_symbol(name, color):
    key = name.casefold()
    if key == "c++":
        return (
            path(
                "M7 0h2v1h2v1h2v1h2v10h-2v1h-2v1H9v1H7v-1H5v-1H3v-1H1V3h2V2h2V1h2z",
                "#599ecf",
            )
            + path("M1 8h14v5h-2v1h-2v1H9v1H7v-1H5v-1H3v-1H1z", "#2c6594")
            + path(
                "M5 4h4v2H5v4h4v2H5v-1H3V5h2zM9 7h1V6h1v1h1v1h-1v1h-1V8H9zM13 7h1V6h1v1h1v1h-1v1h-1V8h-1z",
                "#fff",
            )
        )
    if key == "java":
        # A steaming cup with a two-pixel handle and a blue saucer.
        return (
            path("M7 0h2v2H7v2h2v2H6V5H5V2h2zM11 2h2v1h-1v2h-2V3h1z", "#ff8453")
            + path(
                "M2 7h13v4h-2v1h-2v1H4v-1H3v-2H2zM11 8v2h2V8z",
                "#68b9e9",
                'fill-rule="evenodd"',
            )
            + path("M2 7h9v1H2zM4 9h2v2H4z", "#d3ecff")
            + path("M0 14h15v1h-3v1H3v-1H0z", "#5497ca")
        )
    if key in ("javascript", "typescript", "go"):
        background, letters = {
            "javascript": ("#eed262", "JS"),
            "typescript": ("#4585d6", "TS"),
            "go": ("#378fa6", "Go"),
        }[key]
        ink = "#292231" if key == "javascript" else "#f3fcff"
        return rect(0, 0, 16, 16, background, 'rx="1"') + label(
            8, 12, letters, 10, ink, "middle", 800
        )
    if key == "python":
        return (
            path("M4 1h7v1h1v4h-1v1H4v5H1v-1H0V6h1V5h6V4H4z", "#6aa8e2")
            + path("M12 15H5v-1H4v-4h1V9h7V4h3v1h1v5h-1v1H9v1h3z", "#fdd367")
            + path("M5 2h2v1H5zm4 11h2v1H9z", "#292539")
        )
    if key == "computer vision":
        return (
            path("M0 7h2V5h2V3h8v2h2v2h2v2h-2v2h-2v2H4v-2H2V9H0z", "#ffdeb2")
            + rect(5, 5, 6, 6, "#5fbcb9")
            + rect(7, 6, 3, 4, "#294355")
            + rect(6, 5, 2, 2, "#ecffed")
        )
    if key in ("machine learning", "cheminformatics", "rdkit"):
        if key == "machine learning":
            nodes, edges, pigment = (
                [(2, 4), (2, 12), (8, 2), (8, 8), (8, 14), (14, 8)],
                "M2 4L8 2L14 8L8 14L2 12L8 8L2 4M8 8H14",
                "#ffc47e",
            )
        elif key == "cheminformatics":
            nodes, edges, pigment = (
                [(2, 5), (8, 2), (14, 5), (14, 11), (8, 14), (2, 11)],
                "M2 5L8 2L14 5V11L8 14L2 11zM5 6L8 4",
                "#f6a4a0",
            )
        else:
            nodes, edges, pigment = (
                [(3, 4), (2, 12), (8, 9), (11, 2), (14, 13)],
                "M3 4L8 9L2 12M11 2L8 9L14 13",
                "#9be2c2",
            )
        art = path(edges, "none", f'stroke="{pigment}" stroke-width="1.4"')
        return art + "".join(rect(x - 1.5, y - 1.5, 3, 3, pigment) for x, y in nodes)
    if key == "signal processing":
        return path(
            "M0 8H3V5h2v6h2V2h2v12h2V7h2v2h3",
            "none",
            'stroke="#f88e7d" stroke-width="1.8"',
        )
    if key == "medical imaging":
        return (
            rect(1, 1, 14, 14, "#a7d6eb")
            + rect(3, 3, 10, 10, "#43526e")
            + path("M6 4h4v1h2v5h-2v2H6v-2H4V5h2z", "#e3edf7")
            + rect(7, 4, 1, 7, "#537590")
            + rect(9, 6, 2, 3, "#db705e")
        )
    if key == "geospatial analysis":
        return (
            path("M0 4l5-2 6 2 5-2v10l-5 2-6-2-5 2z", "#96c889")
            + path("M5 2l6 2v10l-6-2z", "#5d9885")
            + path("M0 11h3V9h3V7h3V5h2v3H8v2H5v2H2v1H0z", "#ffe2a3")
        )
    if key == "rust":
        return path(
            "M1 5h2V3h2V1h6v2h2v2h2v6h-2v2h-2v2H5v-2H3v-2H1z", "#e8997d"
        ) + label(8, 12, "R", 11, "#382130", "middle", 900)
    if key == "pytorch":
        return path("M9 0v4L4 9v3l2 1h4l2-2V7l3 3v3l-3 3H5l-4-4V8z", "#ff815e") + rect(
            11, 3, 3, 3, "#ffad7d"
        )
    if key == "opencv":
        return "".join(
            path(
                "M-2 3H-4V-2H-3V-4H3V-2H4V3H2V2H1V-1H-1V2H-2Z",
                pigment,
                f'transform="translate({x} {y}) rotate({angle}) scale(.93)"',
            )
            for x, y, angle, pigment in [
                (8, 4, 0, "#fa6058"),
                (4, 12, 240, "#83d26a"),
                (12, 12, 118, "#5aa1fb"),
            ]
        )
    if key == "scipy":
        return (
            '<circle cx="8" cy="8" r="7.7" fill="#67b6de"/>'
            + path(
                "M0 13h3v-2h2V9h2V7h2V5h2V3h2V1h2v3h-2v2h-2v2H9v2H7v2H5v2H0z", "#e1f8fa"
            )
            + path("M2 3h5v2h2v6h2v1h3v2h-4v-2H8v-2H7V6H5V5H2z", "#224474")
        )
    if key == "scikit-learn":
        return '<circle cx="5" cy="9" r="5" fill="#619bcc"/><circle cx="10.5" cy="6.5" r="5.5" fill="#f3ac57"/>'
    if key == "react":
        return '<circle cx="8" cy="8" r="1.6" fill="#6ed5ed"/>' + "".join(
            f'<ellipse cx="8" cy="8" rx="7.5" ry="2.8" transform="rotate({a} 8 8)" stroke="#6ed5ed" fill="none"/>'
            for a in (0, 60, 120)
        )
    if key == "flask":
        return path(
            "M5 1h6M6 1v6l-4 6v1h12v-1l-4-6V1",
            "none",
            'stroke="#b1dfdb" stroke-width="1.6"',
        ) + path("M6 10h4l2 3H4z", "#62d1c3")
    return path("M6 1h4v2h2v2h2v5h-2v2h-2v2H6v-2H4v-2H2V5h2V3h2z", color) + rect(
        5, 4, 3, 3, "#fff8dc"
    )


def skill_text(x, y, text, size, color="#fff0e4", anchor="start", weight=500):
    return (
        f'<text x="{x}" y="{y}" font-family="ui-monospace,monospace" font-size="{size}" '
        f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(text)}</text>'
    )


def skill_advance(name, font):
    # Keep the same conservative glyph width when wrapping and centering.
    wide = any(unicodedata.east_asian_width(c) in ("W", "F") for c in name)
    return font * (1.12 if wide else 0.62)


def skill_lines(name, available, font):
    limit = max(1, int(available / skill_advance(name, font)))
    return wrap(name, width=limit, break_on_hyphens=False)


def responsive_label_style(width, selector, relative_size=1, limit=1):
    """Scale SVG labels with the displayed image while keeping small text legible."""
    if width == 860:
        return ""
    # In an embedded SVG, 100vw is the displayed image width. Allow 30% of
    # the type size to track that width and keep 70% at the 700px layout size.
    ratio = width / 860 * relative_size
    fixed = 700 * 0.7 * ratio
    fluid = 0.3 * ratio
    return (
        f"<style>.{selector}{{transform:scale("
        f"clamp({ratio:.5f},calc({fluid:.5f} + {fixed:.3f}px / 100vw),{limit})"
        ")}</style>"
    )


def compact_title(art, width, *, anchor_y=0):
    """Keep both headings the same visible size across different SVG viewBoxes."""
    # Scale the lettering and its support together. Cap the width of the
    # whole sign on phones, and provide a fixed scale for older SVG viewers.
    style = responsive_label_style(width, "scene-title", limit=min(0.95, width / 520))
    fallback = min(0.83, width / 600)
    return (
        f'{style}<g class="scene-title" transform="scale({fallback:.3f})" '
        f'transform-origin="0 {anchor_y}">{art}</g>'
    )


def skill_list(title, names, index, width, mobile, *, scale=1):
    """Lay out one alcove from its actual contents, returning the art and its depth."""

    def fit(content, x, y):
        if scale == 1:
            return content
        # Keep row positions and column alignment fixed. The SVG transform
        # supplies a fallback for viewers without CSS length division.
        return (
            f'<g class="skill-label" transform="scale({scale})" '
            f'transform-origin="{x:.2f} {y:.2f}">{content}</g>'
        )

    color = BAY_LIGHTS[index % len(BAY_LIGHTS)]
    font = 16 if mobile else 15
    heading_size = font + 2
    heading_y = 31 if mobile else 32
    row_pitch = 24 if mobile else 26
    heading = skill_lines(title, width - 64, heading_size)
    art = "".join(
        skill_text(0, heading_y + i * 22, line, heading_size, color, "middle", 700)
        for i, line in enumerate(heading)
    )
    top = heading_y + 22 * (len(heading) - 1)
    art = fit(art, 0, (heading_y + top) / 2 - 6)
    # Use the space inside the pillars for a second column when both
    # the icon and the longest label fit. Longer lists can still reflow.
    inner = width - (32 if mobile else 44)
    icon_space = 22 if mobile else 25
    gutter = 8 if mobile else 10
    longest = max(len(s) * skill_advance(s, font) for s in names)
    preferred = max(145, longest + icon_space + gutter)
    columns = min(3, max(1, int(inner / preferred)), max(1, math.ceil(len(names) / 2)))
    cell = inner / columns
    rows = []
    for start in range(0, len(names), columns):
        rows.append(
            [
                (name, skill_lines(name, cell - icon_space - 4, font))
                for name in names[start : start + columns]
            ]
        )
    # Align each column to its longest entry. Center a partial final row as a unit.
    widths = [
        max(
            len(line) * skill_advance(line, font)
            for row in rows
            if i < len(row)
            for line in row[i][1]
        )
        for i in range(columns)
    ]
    baseline = top + row_pitch + 4
    for row in rows:
        for i, (name, lines) in enumerate(row):
            text_width = (
                widths[i]
                if len(row) == columns
                else len(name) * skill_advance(name, font)
            )
            inset = max(0, (cell - icon_space - text_width) / 2)
            x = round((i - len(row) / 2) * cell + inset)
            item = group(skill_symbol(name, color), f"translate({x} {baseline - 13})")
            for line_no, line in enumerate(lines):
                item += skill_text(x + icon_space, baseline + line_no * 20, line, font)
            cell_center = (i + 0.5 - len(row) / 2) * cell
            art += fit(item, cell_center, baseline - 5 + 10 * (len(lines) - 1))
        baseline += row_pitch + 20 * (max(len(lines) for _, lines in row) - 1)
    return art, baseline - (6 if mobile else 7)


@lru_cache(maxsize=1)
def nether_defs():
    defs = """<defs>
<linearGradient id="haze" x2="0" y2="1"><stop stop-color="#241628"/><stop offset=".42" stop-color="#833041"/><stop offset=".79" stop-color="#c34731"/><stop offset="1" stop-color="#ff9750"/></linearGradient>
<linearGradient id="gold" x2="0" y2="1"><stop stop-color="#fff6be"/><stop offset=".55" stop-color="#ffdf92"/><stop offset="1" stop-color="#ffa14f"/></linearGradient>
<linearGradient id="lake" x2="0" y2="1"><stop stop-color="#ffd472"/><stop offset=".16" stop-color="#ff9741"/><stop offset=".6" stop-color="#e96636"/><stop offset="1" stop-color="#a33735"/></linearGradient>
<linearGradient id="horizon" x2="0" y2="1"><stop stop-color="#5d263e"/><stop offset=".7" stop-color="#ba473b"/><stop offset="1" stop-color="#ff9447"/></linearGradient>
<radialGradient id="firelight"><stop stop-color="#ffbd52" stop-opacity=".8"/><stop offset=".45" stop-color="#ff7a29" stop-opacity=".33"/><stop offset="1" stop-color="#ff5826" stop-opacity="0"/></radialGradient>
<clipPath id="lava-surface"><path d="M-22-32H22V-1H12V0H7V1H-5V0H-13V-1H-22Z"/></clipPath>
<pattern id="brick" width="36" height="16" patternUnits="userSpaceOnUse">
<rect width="36" height="16" fill="#261827"/>
<path d="M0 1h15v6H0zM17 1h19v6H17zM0 9h6v6H0zM8 9h13v6H8zM23 9h13v6H23z" fill="#462838"/>
<path d="M17 1h19v6H17zM8 9h13v6H8z" fill="#392333"/><path d="M0 1h15v1H0zm18 0h9v1h-9zM9 9h8v1H9zm14 0h13v1H23z" fill="#603342"/>
<path d="M9 4h5v2H9zm13-1h9v1h-9zM24 12h3v2h-3z" fill="#2d1e2d"/></pattern>
"""
    defs += f'<g id="wader-model">{lava_wader_head()}</g>'
    trees = svg_layers.paint([fungus_model(False), fungus_model(True)])
    for i, tree in enumerate(trees):
        defs += f'<g id="fungus-{i}">{tree}</g>'
    for i, color in enumerate(BAY_LIGHTS):
        defs += f"""<radialGradient id="aura-{i}"><stop stop-color="{color}" stop-opacity=".64"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient>
<linearGradient id="room-{i}" x2="0" y2="1"><stop stop-color="{tone(color, 0.28)}"/><stop offset=".48" stop-color="{tone(color, 0.14)}"/><stop offset="1" stop-color="#1d1725"/></linearGradient>
"""
    return (
        defs
        + """</defs><style>
.relic{animation:floatItem 5s ease-in-out infinite}
.pulse{animation:glow 2.4s ease-in-out infinite alternate}
.ghast-flight{animation:glide 9.5s ease-in-out -2.8s infinite alternate}
.ghast-bob{animation:levitate 5.6s ease-in-out -1s infinite}
.distant .ghast-flight{animation-duration:13s;animation-delay:-16s}
.distant .ghast-bob{animation-duration:7.3s;animation-delay:-4.4s}
.tendril{animation:sway 1.6s ease-in-out var(--lag) infinite alternate}
.tendril-tip{animation:sway 1.6s ease-in-out infinite alternate;animation-delay:calc(var(--lag) + .35s)}
.distant .tendril,.distant .tendril-tip{animation-duration:1.95s}
.flame{transform-origin:0 -8px;animation:flicker 1.1s steps(2) var(--delay) infinite}
.flame-core{animation:glow .66s ease-in-out var(--delay) infinite alternate}
.brazier-glow{animation:glow 1.25s ease-in-out var(--delay) infinite alternate}
.cinder{opacity:0;animation:rise 4.6s linear infinite}
.pour{animation:pour 1.65s linear infinite}
.current{animation:ripple 3.7s ease-in-out infinite alternate}
.bubble,.droplet,.ring{opacity:0;animation:blister var(--period) ease-in-out var(--delay) infinite}
.droplet{animation-name:spatter}
.ring{animation-name:ring}
@keyframes floatItem{0%,100%{transform:translateY(-2.5px)}50%{transform:translateY(2.5px)}}
@keyframes glow{from{opacity:.48}to{opacity:.94}}
@keyframes glide{from{transform:translateX(calc(0px - var(--range)))}to{transform:translateX(var(--range))}}
@keyframes levitate{
  0%,100%{transform:translateY(-6.5px) rotate(-2deg)}
  50%{transform:translateY(6.5px) rotate(2deg)}
}
@keyframes sway{from{transform:rotate(-13deg)}to{transform:rotate(15deg)}}
@keyframes flicker{
  0%,100%{transform:scaleY(.92)}
  18%{transform:scaleY(1.12) skewX(5deg)}
  42%{transform:scaleY(.8) skewX(-3deg)}
  63%{transform:scaleY(1.06) skewX(-7deg)}
  82%{transform:scaleY(.88) skewX(2deg)}
}
@keyframes rise{0%,100%{opacity:0}30%{opacity:.88}100%{transform:translate(8px,-35px)}}
@keyframes pour{to{stroke-dashoffset:-24}}
@keyframes ripple{from{transform:translateX(-6px);opacity:.46}to{transform:translateX(6px);opacity:1}}
@keyframes blister{
  0%,10%,100%{opacity:0;transform:scale(.3)}
  6%,8%{opacity:1;transform:scale(1)}
}
@keyframes spatter{
  0%,7%,20%,100%{opacity:0;transform:translateY(0)}
  8%{opacity:1;transform:translateY(-2px);animation-timing-function:ease-out}
  13%{opacity:1;transform:translateY(-13px);animation-timing-function:ease-in}
  19%{opacity:.8;transform:translateY(0)}
}
@keyframes ring{
  0%,18%{opacity:0;transform:scaleX(.3)}
  20%{opacity:1;transform:scaleX(.6)}
  30%,100%{opacity:0;transform:scaleX(1.55)}
}
/* The burst, crouch, star jump and landing share one clock. */
.geyser,.scout-jump,.scout-arm,.scout-prop,.scout-leg,.gasp,.startle,.jump-shadow{
  animation:surprise 6.8s ease-in-out infinite
}
.geyser{opacity:0;animation-name:burst}
.scout-arm{animation-name:reach}
.scout-prop{animation-name:carry}
.scout-leg{animation-name:kick}
.gasp,.startle{opacity:0;animation-name:gasp}
.startle{animation-name:surpriseMarks}
.jump-shadow{animation-name:shadow}
.scout-head{animation:look 6.8s ease-in-out infinite}
.landing{opacity:0;animation:dust 6.8s ease-out infinite}
@keyframes burst{
  0%,12%,29%,100%{opacity:0;transform:scale(.3,.05)}
  14%{opacity:1;transform:scale(1,.25)}
  17%{opacity:1;transform:scale(1,1.2)}
  25%{opacity:.86;transform:scale(1.3,.2)}
}
@keyframes surprise{
  0%,15%,43%,100%{transform:translateY(0)}
  18%{transform:translateY(0) scale(1.06,.88)}
  19%{transform:translateY(-1px);animation-timing-function:cubic-bezier(.18,.7,.48,1)}
  27%{transform:translateY(-25px);animation-timing-function:cubic-bezier(.53,0,.82,.32)}
  35%{transform:translateY(0)}
  36.8%{transform:scale(1.08,.84)}
  39.5%{transform:scale(.98,1.04)}
}
@keyframes reach{
  0%,14%,44%,100%{transform:rotate(-8deg)}
  18%{transform:rotate(9deg)}
  24%,30%{transform:rotate(-121deg)}
  35%{transform:rotate(-40deg)}
  39%{transform:rotate(-3deg)}
}
@keyframes carry{
  0%,16%,42%,100%{transform:rotate(0)}
  18%{transform:rotate(-9deg)}
  24%,30%{transform:rotate(54deg)}
  36%{transform:rotate(-6deg)}
}
@keyframes kick{
  0%,19%,35%,100%{transform:rotate(0)}
  24%,30%{transform:rotate(-50deg)}
}
@keyframes shadow{
  0%,19%,35%,100%{transform:scale(1);opacity:.7}
  27%{transform:scale(.72);opacity:.28}
}
@keyframes look{
  0%,10%,45%,100%{transform:rotate(0)}
  14%{transform:rotate(7deg)}
  20%,32%{transform:translateY(-1px) rotate(-4deg)}
  57%,68%{transform:translateY(1px) rotate(8deg)}
  77%{transform:rotate(-5deg)}
}
@keyframes gasp{0%,14%,39%,100%{opacity:0}16%,35%{opacity:1}}
@keyframes dust{
  0%,34%,44%,100%{opacity:0}
  35%{opacity:1;transform:translate(6px,0)}
  43%{opacity:0;transform:translate(18px,-6px)}
}
@keyframes surpriseMarks{
  0%,18%,34%,100%{opacity:0}
  22%,29%{opacity:1;transform:translateY(-3px)}
}
@keyframes breeze{from{transform:rotate(-9deg)}to{transform:rotate(13deg)}}
.boar-breathe{animation:breathe 1.9s ease-in-out infinite alternate}
.forage{animation:root 5.4s ease-in-out infinite}
.ear-twitch{animation:twitch 2.9s ease-in-out infinite}
.tail-twitch{animation:breeze .78s ease-in-out infinite alternate}
.piglet .boar-breathe{animation-duration:1.3s}
.piglet .ear-twitch{animation-duration:2.2s;animation-delay:-.75s}
.piglet .tail-twitch{animation-duration:.48s}
.piglet .forage{animation-name:lookUp}
@keyframes lookUp{
  0%,14%,58%,100%{transform:rotate(0)}
  27%,41%{transform:rotate(-16deg)}
  33%,48%{transform:rotate(-9deg)}
  68%,80%{transform:rotate(8deg)}
}
.vine{animation:swayVine 3.2s ease-in-out infinite alternate}
@keyframes swayVine{from{transform:rotate(-3deg)}to{transform:rotate(4deg)}}
.paw{animation:paw 5.4s ease-in-out infinite}
@keyframes breathe{to{transform:translateY(-1.2px)}}
@keyframes root{
  0%,16%,80%,100%{transform:rotate(0)}
  29%,40%,53%{transform:rotate(17deg)}
  34%,46%{transform:rotate(9deg)}
  67%{transform:rotate(-11deg)}
}
@keyframes twitch{0%,55%,74%,100%{transform:rotate(0)}61%,69%{transform:rotate(-24deg)}66%{transform:rotate(5deg)}}
@keyframes paw{
  0%,18%,30%,43%,100%{transform:translate(0,0)}
  23%,36%{transform:translate(3px,-2px)}
  25%,38%{transform:translate(4px,0)}
}
.wader{transform:translateX(var(--rest));animation:cross var(--cross) linear var(--lead) infinite}
.wader-head{animation:rock var(--step) ease-in-out var(--offset) infinite}
.wake{opacity:.65;animation:spread var(--step) ease-out var(--offset) infinite}
.wake-back{animation-delay:calc(var(--offset) - var(--step) / 2)}
@keyframes cross{from{transform:translateX(var(--start))}to{transform:translateX(var(--end))}}
@keyframes rock{
  0%,50%,100%{transform:translate(0,0) rotate(0)}
  25%{transform:translate(.9px,-1.15px) rotate(5deg)}
  75%{transform:translate(-.9px,-1.15px) rotate(-5deg)}
}
@keyframes spread{
  0%{opacity:0;transform:translate(0,0) scale(.82,.65)}
  15%{opacity:.9}
  100%{opacity:0;transform:translate(-11px,0) scale(1.35,1.35)}
}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
</style>"""
    )


def floating_ghast(x, y, travel, scale, distant=False):
    # Each joint turns about its attachment point. The ends trail behind.
    ghast = ""
    for dx, dy, length, lag in [
        (-7, 4, 7, -1.4),
        (-3, 5, 9, -0.8),
        (4, 4, 7, -2.7),
        (8, 1, 8, -2),
    ]:
        tip = group(rect(-1, -1, 2, 4, "#bb9999"), motion="tendril-tip")
        strand = rect(-1, 0, 2, length, "#a4868c") + group(
            tip, f"translate(0 {length - 1})"
        )
        joint = f'<g class="tendril" style="--lag:{lag}s">{strand}</g>'
        ghast += group(joint, f"translate({dx + 1} {dy})")
    ghast += path("M-10-10l5-3h15l-4 3z", "#e7c6bb")
    ghast += path("M6-10l4-3v16L6 6z", "#a7868c") + rect(-10, -10, 16, 16, "#d6b5b0")
    ghast += path("M-8-3h4v2h-4zm8 0h4v2H0zm-4 5h4v1h-4z", "#705867")
    ghast += rect(-7, 0, 1, 3, "#b79399") + rect(2, 0, 1, 2, "#b79399")
    # Independent vertical and lateral cycles keep the return trip from retracing the ascent.
    facing = -scale if distant else scale
    sprite = group(group(ghast, motion="ghast-bob"), f"scale({facing} {scale})")
    return (
        f'<g transform="translate({x} {y})" class="{"distant" if distant else "near"}" '
        f'opacity="{0.74 if distant else 1}" style="--range:{travel}px">'
        + group(sprite, motion="ghast-flight")
        + "</g>"
    )


def nether_sky(width, lake, mobile):
    rng = random.Random(862)
    body = rect(0, 0, width, lake + 2, "url(#haze)")
    for level, color, step in [
        (55, "#59263b", 18),
        (79, "#873440", 13),
        (115, "#9d393a", 10),
    ]:
        contour = f"M0 {lake + 1}V{level}"
        for x in range(0, width + step, step):
            h = int(level + 9 * math.sin(x / 43 + level) + rng.randrange(-8, 9))
            contour += f"H{x}V{h}"
        body += path(contour + f"V{lake + 1}H0z", color)
    # The distant shores give the lavafalls a source high above the lake.
    ledge = 69 if mobile else 42 + round(30 * width / 860)
    banks = [(0.09, ledge + 15), (0.90, 70)]
    if not mobile:
        banks += [(0.32, 57), (0.65, 65)]
    for fraction, top in banks:
        x = round(width * fraction)
        bluff = path(
            "M-32 0l8-4h44l8 4v6h-6v9h-7v13H8v14H-6v-8h-9V17h-8V8h-9z", "#613041"
        )
        bluff += path("M-32 0l8-4h44l8 4-7 2h-44z", "#a94549")
        body += group(bluff, f"translate({x} {top})")
        for dx, scale in [(-14, 0.27), (4, 0.42), (13, 0.23)]:
            tree = nether_fungus(x + dx, top - 2, scale, fraction > 0.5)
            body += f'<g opacity=".83">{tree}</g>'
        body += rect(x - 7, top, 6, 100, "#e4633b") + rect(
            x - 6, top, 3, 100, "#ffb457"
        )
        body += path(
            f"M{x - 4} {top}v98",
            "none",
            'class="pour" stroke="#ffda7b" stroke-width="2" stroke-dasharray="5 7"',
        )
    # The ceiling tapers towards the lettering.
    for shade, offset in [("#492133", 8), ("#291929", 0)]:
        contour = "M0 0"
        for x in range(0, width + 12, 12):
            outer = abs(x - width / 2) / (width / 2)
            contour += f"V{offset + int(24 * outer**3) + rng.randrange(1, 8)}H{x + 12}"
        body += path(contour + "V0z", shade)
    # The left lavafall emerges from a lower ledge on the cliff.
    left, right, w = (5, width - 9, 6) if mobile else (23, width - 36, 12)
    body += path(f"M0 {ledge}v-13h{left + w + 14}v6h-6v7z", "#492133")
    body += path(f"M0 {ledge}v-7h{left + w + 8}v4h-6v5z", "#291929")
    for edge, start in [(left, ledge), (right, 24)]:
        glow_top = ledge if edge == left else 0
        body += f'<ellipse cx="{edge + 3}" cy="{(lake + glow_top) / 2}" rx="{w * 4}" ry="{(lake - glow_top) * 0.7}" fill="url(#firelight)"/>'
        body += rect(edge, start, w, lake + 2 - start, "#e64c23") + rect(
            edge + 2, start, w - 3, lake + 4 - start, "#ff912d"
        )
        body += path(
            f"M{edge + w // 2} {start}V{lake + 3}",
            "none",
            'class="pour" stroke="#ffd169" stroke-width="3" stroke-dasharray="6 6 3 9"',
        )
        body += rect(edge - 3, start - 5, w + 6, 6, "#271826")
    # Give each ghast room to glide on its own side of the gate.
    body += floating_ghast(
        round(width * 0.207),
        35,
        20 if mobile else round(width * 0.054),
        0.78,
        distant=True,
    )
    if mobile:
        body += floating_ghast(round(width * 0.8), 35, 20, 1.14)
    else:
        body += floating_ghast(round(width * 0.775), 39, round(width * 0.06), 1.14)
    return body


def fortress_window(width, height, index):
    """A view through the lower arcade under a shorter skills list."""
    rng = random.Random(28 + index)
    body = rect(0, 0, width, height, "url(#haze)")
    for color, level in [("#743043", 0.55), ("#a43d3a", 0.74), ("#d95836", 0.90)]:
        ridge = f"M0 {height}"
        for x in range(0, width, 11):
            ridge += f"V{int(height * level) - rng.randrange(10)}H{min(width, x + 11)}"
        body += path(ridge + f"V{height}z", color)
    x = int(width * (0.26, 0.49, 0.74)[index % 3])
    body += f'<ellipse cx="{x}" cy="{height / 2}" rx="34" ry="{height / 2}" fill="url(#firelight)"/>'
    body += rect(x - 3, 0, 6, height, "#ed6329") + rect(x - 2, 0, 3, height, "#ffac47")
    body += path(
        f"M{x} 0V{height}",
        "none",
        'class="pour" stroke="#ffdb72" stroke-width="2" stroke-dasharray="7 5"',
    )
    body += rect(0, height - 10, width, 10, "url(#lake)")
    for j in range(4):
        tree_x = int(width * (0.63 if x < width / 2 else 0.17)) + j * 12
        tree_size = min(height / 180, rng.uniform(0.27, 0.60))
        body += nether_fungus(tree_x, height - 10, tree_size, index % 3 == 2)
    # A dark parapet in front of the distant shore.
    body += rect(0, height - 3, width, 3, "#331c2c")
    body += rect(0, height - 15, width, 3, "#3e2032")
    for x in range(3, width - 6, 17):
        body += rect(x, height - 19, 5, 19, "#3e2032")
        body += rect(x, height - 19, 5, 2, "#a55347")
    body += path(
        f"M0 {height}V0H{width}V{height}h-9V24h-8V14h-10V8H27v6H17v10H9V{height}z",
        "url(#brick)",
    )
    return body


def bastion_bay(center, top, width, depth, index, listing, spare):
    half = width // 2
    tint = index % len(BAY_LIGHTS)
    # Stepped vaults, inset from a shared front wall. Buttresses cover their joins.
    arch = f"M{-half + 8} {depth}V29h7V20h10V12h14V5H{half - 39}v7h14v8h10v9h7V{depth}z"
    art = rect(-half - 1, 0, width + 2, depth + 2, "url(#brick)")
    art += path(arch, "#201420", 'stroke="#622e3e" stroke-width="3"')
    art += path(
        arch,
        f"url(#room-{tint})",
        'transform="translate(0 3)" stroke="#291926" stroke-width="3"',
    )
    art += path(
        f"M{-half + 10} {depth}V32h6v-9h10v-8h13V8H{half - 39}v7h13v8h10v9h6V{depth}z",
        "url(#brick)",
        'opacity=".09"',
    )
    art += path(f"M{-half - 2} 0l10-5h{width}l-10 5z", "#8e4351")
    for x in range(-half + 15, half - 6, 20):
        art += path(f"M{x} 0l10-5", "none", 'stroke="#592e40"')
    for x in range(-half + 14, half - 18, 34):
        if abs(x + 8) < 29:
            continue
        art += path(f"M{x} -2v-9h16v9z", "#422435")
        art += path(f"M{x} -11l7-4h16l-7 4z", "#a75454")
        art += path(f"M{x + 16} -11l7-4v8l-7 5z", "#301c2b")
        art += rect(x, -11, 16, 2, "#763745")
    art += rect(-half - 1, 0, width + 2, 2, "#ab5456")
    art += rect(-half - 1, 2, width + 2, 2, "#472030")
    art += path("M-23 0h46v6h-5v4h-36V6h-5z", "#4a2939")
    art += rect(-15, 6, 30, 2, tone(BAY_LIGHTS[tint], 0.69))
    art += listing
    if spare >= 62:
        viewport = fortress_window(width - 16, spare, index)
        art += group(viewport, f"translate({8 - half} {depth - spare})")
    art += keystone(index, 0, -8)
    return group(art, f"translate({center} {top})")


def bastion_pillar(x, top, bottom):
    h = bottom - top
    pillar = rect(-8, 0, 16, h, "url(#brick)") + rect(-8, 0, 3, h, "#77404a")
    pillar += rect(5, 0, 4, h, "#281827")
    for y in [0, h - 13]:
        pillar += rect(-11, y, 22, 12, "#482537") + rect(-11, y, 22, 2, "#894251")
        pillar += rect(-11, y + 9, 22, 3, "#2a1727")
    pillar += path("M-11 0l9-5h21l-8 5z", "#a65552")
    pillar += path("M11 0l8-5v11l-8 6z", "#391c2c")
    pillar += rect(-7, -8, 13, 7, "#673341") + rect(-6, -6, 12, 3, "#351e2d")
    delay = round(random.Random(f"{x}:{top}").uniform(0, 4.6), 2)
    fire = '<circle cy="-12" r="24" fill="url(#firelight)" class="brazier-glow"/>'
    fire += path("M-5-8v-9h2v3h2v-8h3v6h3v8z", "#fc7530", 'class="flame"')
    fire += path("M-3-8v-5h2v-4h2v3h2v6z", "#ffdf72", 'class="flame-core"')
    fire += rect(
        -2,
        -17,
        2,
        2,
        "#ffde74",
        'class="cinder" style="animation-delay:var(--delay);animation-duration:2.3s"',
    )
    pillar += f'<g style="--delay:-{delay}s">{fire}</g>'
    return group(pillar, f"translate({x} {top})")


def lava_pop(x, y, period, delay):
    # A small dome bursts, throws a hot fleck up, and leaves a widening ripple.
    bubble = path("M-5 0v-3h2v-2h6v2h2v3z", "#ffcd57") + rect(-3, -4, 4, 2, "#ffed9e")
    drop = rect(-1, -2, 3, 3, "#ffec92") + rect(3, 2, 2, 2, "#ffbc45")
    ring = path("M-9 0h6v1h-6zm12 0h6v1H3z", "#ffdc83")
    return (
        f'<g transform="translate({x} {y})" style="--period:{period}s;--delay:-{delay}s">'
        + group(bubble, motion="bubble")
        + group(drop, motion="droplet")
        + group(ring, motion="ring")
        + "</g>"
    )


# A single grid for the shoreline, stems and crowns. Each tile is defined once
# in its own local coordinates, using the Overworld camera.
SHORE_ORIGIN = 120
SHORE_UNIT = 13
SHORE_SCALE = SHORE_UNIT / BLOCK


def shore_point(x, z, y):
    px, py = project(x, z, y)
    return round(SHORE_ORIGIN + px * SHORE_SCALE, 2), round(
        (py - CAMERA_BASELINE) * SHORE_SCALE, 2
    )


def forest_tile(material, color, stone, variant):
    rng = random.Random(f"{material}/{color}/{variant}")
    # Each of the three visible faces has its own texture and lighting.
    corners = [
        shore_point(x, z, 0)
        for x, z in [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    ]
    down = (0, SHORE_UNIT * math.cos(PITCH))

    def vector(i, j):
        return (corners[j][0] - corners[i][0], corners[j][1] - corners[i][1])

    tile = ""
    for corner, u, v, light in [
        (3, vector(3, 2), down, 0.8),
        (2, vector(2, 1), down, 0.58),
        (0, vector(0, 1), vector(0, 3), 1),
    ]:
        face = stone if material == "ground" and corner else color
        ink = tone(face, light)
        texture = rect(-0.09, -0.09, 8.18, 8.18, ink)
        for _ in range(11 if material == "crown" else 7):
            x, y = rng.randrange(7), rng.randrange(7)
            h = min(8 - y, rng.randint(2, 5)) if material == "stem" and corner else 1
            texture += rect(
                x,
                y,
                1 if h > 1 else rng.randint(1, 2),
                h,
                tone(ink, rng.choice([0.76, 0.87, 1.17, 1.28])),
            )
        if material == "ground" and corner:
            texture += rect(0, 0, 8, 1.3, tone(color, light))
            for x in range(0, 8, 2):
                texture += rect(
                    x, 1, 2, rng.choice([0.5, 1, 2]), tone(color, light * 0.88)
                )
        if material == "light":
            texture += path("M1 1h3v2H1zm4 3h2v3H5zM2 5h1v1H2z", "#ffe795")
        px, py = corners[corner]
        matrix = f"matrix({u[0] / 8:.4f} {u[1] / 8:.4f} {v[0] / 8:.4f} {v[1] / 8:.4f} {px - SHORE_ORIGIN:.2f} {py})"
        tile += group(texture, matrix)
    return tile


def shore_terrain(warped, rng):
    # Heights are integer block layers. The open patch at (0, 0) is the
    # ground plane beneath the animal. Lava covers the lowest block edges.
    ground = {}
    for x in range(-14, 10):
        for z in range(-9, 16):
            u, y = shore_point(x, z, 0)
            if u < -32 or u > 189 or y < -24 or y > 49:
                continue
            extent = 165 + 12 * math.sin(y * 0.21 + (2 if warped else 0.8))
            if (
                u > extent + rng.randint(-5, 5)
                or (y < -13 and u > 110)
                or (y > 28 and u > 130)
            ):
                continue
            level = 0
            if u < 76 and y < 3:
                level = 1
            if u < 36 and y < -8:
                level = 2
            if u > 154 or (u > 103 and y > 17):
                level = -1
            if u < 85 and y > 10 and rng.random() < 0.28:
                level += 1
            ground[x, z] = level

    # Low shelves of bare basalt break up the glowing shoreline.
    shelves = [
        (2, -6),
        (3, -6),
        (3, -5),
        (4, -5),
        (4, -2),
        (5, -2),
        (5, 0),
        (5, 1),
        (6, 0),
    ]
    if warped:
        shelves = [
            (2, -5),
            (3, -5),
            (3, -4),
            (4, -4),
            (4, -3),
            (5, -3),
            (6, -3),
            (6, 1),
            (6, 2),
        ]
    ground.update(dict.fromkeys(shelves, -1))
    blocks = {}
    for (x, z), level in ground.items():
        blocks[x, z, level] = "rock" if (x, z) in shelves else "ground"
        for h in range(level - 1, -2, -1):
            if ground.get((x + 1, z), -2) < h or ground.get((x, z + 1), -2) < h:
                blocks[x, z, h] = "rock" if h < 0 else "soil"

    return ground, blocks


def grow_forest(ground, blocks, groves, turf, cap, bright, rng):
    """Grow stems from the terrain, keeping vines and roots in depth order."""
    plants = {}
    shaded = set()
    for x, z, trunk, radius in groves:
        floor = ground[x, z]
        roof = floor + trunk
        for h in range(floor + 1, roof):
            blocks[x, z, h] = "stem"
        for dx in range(-radius, radius + 1):
            for dz in range(-radius, radius + 1):
                if radius == 2 and abs(dx) + abs(dz) == 4:
                    continue
                i, j = x + dx, z + dz
                shaded.add((i, j))
                rim = max(abs(dx), abs(dz)) == radius
                top = roof if radius == 1 else roof + (1 if rim else 2)
                bottom = roof - (rng.randint(0, 1) if rim and radius == 2 else 0)
                for h in range(bottom, top + 1):
                    if h > ground.get((i, j), -4):
                        blocks.setdefault((i, j, h), "crown")
                if radius == 2 and ((dx == 1 and dz == 2) or (dx == 2 and dz == -1)):
                    blocks[i, j, bottom] = "light"
                elif radius == 2 and (dx, dz) in [(0, 2), (2, 0), (2, 1), (-1, 2)]:
                    gap = bottom - 1 - ground.get((i, j), -3)
                    if gap > 0:
                        length = min(rng.randint(12, 31), gap * 11)
                        strand = rect(-1, -1, 2, length + 1, cap)
                        for step in range(2, length - 3, 6):
                            strand += rect(-2 if step % 4 else 0, step, 3, 4, turf)
                        strand += rect(0, length - 4, 2, 3, bright)
                        plants[i, j, bottom - 1] = (group(strand, motion="vine"), True)

    for (x, z), level in ground.items():
        u, v = shore_point(x, z, level)
        if (
            (x, z, level + 1) in blocks
            or blocks[x, z, level] == "rock"
            or (85 < u < 155 and abs(v) < 14)
        ):
            continue
        if u < 0 or v > 34 or rng.random() > 0.32:
            continue
        tuft = path("M-5 0l3-2h5l2 2-4 1h-4z", "#261f32", 'opacity=".38"')
        if rng.random() < 0.29:
            tuft += rect(-1, -6, 2, 6, "#eda36e")
            tuft += path("M-5-5v-3h2v-2h6v2h2v3z", bright)
            tuft += rect(-3, -9, 4, 1, "#ffe38a")
        else:
            for dx in [-3, 0, 3]:
                size = rng.randint(3, 8)
                tuft += path(
                    f"M{dx} 0v-{size}h2v{size}z", rng.choice([bright, turf, cap])
                )
                if rng.random() < 0.3:
                    tuft += rect(dx - 1, -size, 3, 2, bright)
        plants[x, z, level] = (tuft, False)

    return plants, shaded


@lru_cache(maxsize=2)
def nether_bank(warped):
    rng = random.Random(110 if warped else 84)
    biome = "warped" if warped else "crimson"
    if warped:
        stone, turf, bark, cap, bright = (
            "#573440",
            "#218b89",
            "#345565",
            "#156962",
            "#6bdfd0",
        )
        groves = [(-8, 1, 4, 2), (-5, 0, 5, 2), (-2, 4, 3, 1)]
    else:
        stone, turf, bark, cap, bright = (
            "#6a3037",
            "#ae354b",
            "#673247",
            "#a32340",
            "#f66c59",
        )
        groves = [(-7, 2, 5, 2), (-5, -1, 4, 1), (-2, 5, 3, 1)]

    ground, blocks = shore_terrain(warped, rng)
    plants, shaded = grow_forest(ground, blocks, groves, turf, cap, bright, rng)
    palettes = {
        "rock": "#604650",
        "soil": stone,
        "ground": turf,
        "crown": cap,
        "stem": bark,
        "light": "#ff983b",
    }
    # Trim the submerged part of each lowest block along its two visible
    # edges. Only faces that touch open lava get a strip of reflected light.
    waterline = [
        shore_point(x, z, -0.66) for x, z in [(-0.5, 0.5), (0.5, 0.5), (0.5, -0.5)]
    ]
    outline = " ".join(f"L{x - SHORE_ORIGIN:.2f} {y}" for x, y in waterline)
    clip = f"{biome}-shore"
    defs = {
        clip: f'<clipPath id="{clip}"><path d="M-12 -4{outline}L12 -4Z"/></clipPath>'
    }
    layers = svg_layers.Stack()
    # A nearer column can hide both the roots and lower canopy of the one behind it.
    for x, z, h in sorted(
        blocks.keys() | plants.keys(), key=lambda p: (p[0] + p[1], p[1], p[2])
    ):
        px, py = shore_point(x, z, h)
        if px < -11 or py > 39:
            continue
        material = blocks.get((x, z, h))
        if material:
            variant = rng.randrange(3)
            key = f"{biome}-{material}-{variant}"
            if key not in defs:
                base = tone(palettes[material], (0.94, 1, 1.07)[variant])
                defs[key] = (
                    f'<g id="{key}">{forest_tile(material, base, stone, variant)}</g>'
                )
            if h == -1:
                tile = f'<use href="#{key}" clip-path="url(#{clip})"/>'
                for side, neighbor in enumerate([(x, z + 1), (x + 1, z)]):
                    if neighbor in ground:
                        continue
                    (x1, y1), (x2, y2) = waterline[side : side + 2]
                    edge = f"M{x1 - SHORE_ORIGIN:.2f} {y1}L{x2 - SHORE_ORIGIN:.2f} {y2}"
                    tile += path(edge, "none", 'stroke="#fa7229" stroke-width="2.4"')
                    tile += path(edge, "none", 'stroke="#ffe074" stroke-width="1"')
                    tile += rect(1, y1 + 3, 6 + variant * 3, 1, "#ff993b")
                layers.append(group(tile, f"translate({px} {py})"))
            else:
                layers.append(f'<use href="#{key}" x="{px}" y="{py}"/>')
            if material == "ground" and (x, z) in shaded:
                shade = [
                    shore_point(x + a, z + b, h)
                    for a, b in [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
                ]
                layers.append(facet(shade, "#150f25", 'opacity=".33"'))
            if material == "light":
                layers.animate(
                    f'<circle cx="{px}" cy="{py + 6}" r="16" fill="url(#firelight)" class="pulse"/>'
                )
        if (x, z, h) in plants:
            plant, moving = plants[x, z, h]
            artwork = group(plant, f"translate({px} {py})")
            if moving:
                layers.animate(artwork)
            else:
                layers.append(artwork)
    return layers.render(definitions="".join(defs.values()))


def model_box(x, y, z, w, h, depth, color, front="", side="", yaw=22, top=""):
    """A cuboid with pixel details in local face coordinates, y down, z toward us."""
    angle = math.radians(yaw)
    c, s = math.cos(angle), math.sin(angle)
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    px, py = x * c + z * s, y * cp + (z * c - x * s) * sp

    def plane(a, b, c, d, ink, trim=""):
        transform = f"matrix({a:.4f} {b:.4f} {c:.4f} {d:.4f} {px:.2f} {py:.2f})"
        return group(ink + trim, transform)

    return (
        plane(
            -s, -c * sp, 0, cp, rect(-0.08, 0, depth + 0.16, h, tone(color, 0.69)), side
        )
        + plane(c, -s * sp, 0, cp, rect(0, 0, w, h, color), front)
        + plane(
            c,
            -s * sp,
            -s,
            -c * sp,
            rect(0, -0.1, w, depth + 0.1, tone(color, 1.21)),
            top,
        )
    )


def scout_crossbow():
    # A small, original pixel prop in the same local coordinates as the glove.
    shape = path("M-4-2H16V2H3V3H-4Z", "#331f2c")
    shape += path("M-3-1H15V1H-3Z", "#db9359")
    shape += path("M4-8L2 0 4 8", "none", 'stroke="#ffe5ac" stroke-width="1"')
    shape += path(
        "M3-9H7V-7H10V-5H12V-2H13V2H12V5H10V7H7V9H3V6H6V4H8V-4H6V-6H3Z",
        "#362032",
    )
    shape += path(
        "M4-8H6V-6H9V-4H11V4H9V6H6V8H4V7H5V5H8V3H9V-3H8V-5H5V-7H4Z", "#b7825a"
    )
    shape += path("M3-9H6V-7H3ZM3 7H6V9H3Z", "#d2bcca")
    shape += rect(8, -1.5, 3, 3, "#f0af56")
    return group(
        group(shape, motion="scout-prop"), "translate(1 12.3) rotate(18) skewX(-6)"
    )


def cliff_scout():
    # The two sides share the same poses. Invert only the joint rotation so
    # both limbs still have their lit faces turned towards the lava.
    def limb(art, name, sign, x, y):
        motion = group(group(art, f"scale({sign} 1)"), motion=name)
        return group(motion, f"translate({sign * x} {y}) scale({sign} 1)")

    leg = model_box(-2.5, -1, 2.5, 5, 10, 5, "#58404a")
    leg += model_box(-2.5, 7, 3.6, 5, 4, 6, "#3c2834", rect(0, 0, 5, 1.3, "#a86341"))
    arm = model_box(-2.5, -1, 2.5, 5, 14, 5, "#e89c79", rect(0, 8, 5, 2, "#b9664e"))
    arm += model_box(
        -2.6, -1.5, 2.6, 5.2, 5, 5.2, "#854533", rect(0, 3, 5, 2, "#be6940")
    )
    glove = model_box(
        -2.6, 10, 2.6, 5.2, 5, 5.2, "#693636", rect(0, 0, 5, 1.6, "#f6b753")
    )

    scout = "".join(limb(leg, "scout-leg", sign, 2.9, -10.7) for sign in (1, -1))
    scout += limb(arm + scout_crossbow() + glove, "scout-arm", 1, 7.7, -23)
    straps = path("M1 0h2v8H1zm7 0h2v8H8zM0 6h11v8H0z", "#69362d")
    straps += path("M0 10h11v3H0z", "#332136") + rect(4, 10, 3, 3, "#ffc05a")
    straps += path("M1 5h2v2H1zm7 0h2v2H8z", "#ffd67b")
    scout += model_box(-5.5, -25.5, 3.5, 11, 15, 7, "#eeab76", straps)
    scout += limb(arm + glove, "scout-arm", -1, 7.7, -22.1)

    # A small copper pit lamp sits over the brim of the miner's cap.
    ear = model_box(-2, 0, 1, 4, 5.5, 2.4, "#db8066", rect(1, 1, 2, 3, "#9d4e49"))
    head = group(ear, "translate(10 -10) rotate(-8)")
    eyes = path("M1 4h3v2.6H1zm9 0h3v2.6h-3z", "#412436")
    eyes += path("M1 4h1v2H1zm9 0h1v2h-1z", "#fff1c1")
    eyes += path("M1 8h3v2H1zm9 0h3v2h-3z", "#ea8465")
    head += model_box(
        -7, -13, 6, 14, 13, 12, "#f4aa83", eyes, rect(1, 8, 4, 2, "#bb6253")
    )
    head += group(ear, "translate(-8 -10) rotate(12)")
    nose = rect(0, 3.8, 8, 1.2, "#ba675a") + path("M1 1h2v2H1zm4 0h2v2H5z", "#793948")
    head += rect(1, -0.3, 4.5, 2.5, "#592533", 'class="gasp"')
    head += model_box(-4, -6.5, 9, 8, 5, 3.5, "#ee8969", nose)
    head += model_box(
        -7.5, -15, 6.5, 15, 3.2, 13, "#ac532d", rect(0, 2, 15, 1.2, "#63323a")
    )
    head += model_box(-8, -12.8, 8.3, 16, 1.3, 15, "#db8144")
    head += model_box(
        -2.5, -16, 8, 5, 5, 2, "#5c393a", rect(0.8, 0.8, 3.4, 3.4, "#fff2b4")
    )
    head += '<circle cx="3" cy="-11" r="6" fill="url(#firelight)" class="pulse"/>'
    scout += group(group(head, motion="scout-head"), "translate(0 -25.5)")
    rays = path("M-7 0v-5h2v5zm6-2v-6h2v6zm6 2v-5h2v5z", "#fff0a2")
    scout += group(group(rays, motion="startle"), "translate(-1 -46)")
    shadow = '<ellipse rx="13" ry="3" fill="#381a2a" class="jump-shadow"/>'
    dust = path("M0 0h3v-2H0zm5-3h2v-2H5z", "#ffb974", 'class="landing"')
    return (
        shadow + dust + group(dust, "scale(-1 1)") + group(scout, motion="scout-jump")
    )


def rock_boar(*, baby=False):
    # A long, low body. The bristles, ears and muzzle travel with their joints.
    art = '<ellipse rx="26" ry="4" fill="#17182a" opacity=".5"/>'

    def leg(color):
        hoof = model_box(-3, -12, 3, 6, 10, 6, color, yaw=60)
        hoof += model_box(-3, -4, 3.5, 6, 4, 6.5, "#321e28", yaw=60)
        return group(hoof, "scale(1 .78)") if baby else hoof

    for x in [-7, 13]:
        art += group(leg("#62333a"), f"translate({x} -2)")
    tail = path("M2 0h-7v6h-3v5h3V8h2V3h5z", "#572934")
    body = group(group(tail, motion="tail-twitch"), "translate(-16 -21)")
    flank = path("M2 3h6v2H2zM9 1h3v3H9zm-5 7h6v5H4z", "#8b4837")
    if baby:
        flank += path("M0 4H11V7H0ZM3 9H8V11H3Z", "#efb46e")
    body += model_box(-8, -24, -3, 16, 16, 15, "#a8593a", side=flank, yaw=60)
    fur = path("M0 0h5v9H3v2H0zM6 0h4v6H6zm6 0h3v4h-3z", "#6e3a33")
    fur += path("M4 12h5v4H4zm8-4h3v3h-3zM13 15h4v2h-4z", "#b86946")
    if baby:
        fur += path("M4 8H19V11H4ZM9 13H16V15H9Z", "#ffca80")
    body += model_box(-9, -28, 12, 18, 20, 19, "#ad5b3c", side=fur, yaw=60)
    for i in range(3 if baby else 6):
        body += model_box(-3, -29 - min(i, 3), -10 + 4 * i, 6, 6, 4, "#512c2d", yaw=60)
    body = group(body, motion="boar-breathe")
    art += group(body, "translate(0 2)") if baby else body
    for x in [-15, 5]:
        art += group(
            group(leg("#995137"), motion="paw" if x > 0 and not baby else ""),
            f"translate({x} 0)",
        )

    ear = model_box(-3, -5, 2, 6, 7, 3, "#844134", rect(1, 1, 4, 4, "#cb735c"), yaw=42)
    head = group(ear, "translate(10 -6) rotate(17)")
    mask = path("M0 1h15v3H0zm4 3h7v4H4z", "#aa5737")
    mask += path("M0 5h4v3H0zm11 0h4v3h-4z", "#402432")
    mask += path("M1 5h2v2H1zm11 0h2v2h-2z", "#ffda84")
    mask += path("M1 9h13v5H1z", "#e09160")
    head += model_box(
        -7.5, -9, 8, 15, 16, 14, "#e6985e" if baby else "#c4794b", mask, yaw=42
    )
    head += group(group(ear, motion="ear-twitch"), "translate(-7 -8) rotate(-20)")
    snout = path("M1 1h2v3H1zm5 0h2v3H6z", "#662e34") + rect(0, 5, 9, 1, "#793534")
    head += model_box(-4.5, 0.3, 13, 9, 6, 6, "#df8a6b", snout, yaw=42)
    if baby:
        # The piglet looks up as the adult dips its muzzle.
        art += group(group(head, motion="forage"), "translate(12 -14) scale(1.25)")
        return group(art, "scale(-.6 .6)", "piglet")

    for x, y in [(2, 5), (13, 1)]:
        head += group(
            path("M0 0h-3v-3h-2v-5h2v3h2v2h2z", "#ffe6b5"), f"translate({x} {y})"
        )
    art += group(group(head, motion="forage"), "translate(13 -14)")
    return group(art, "scale(-1 1)")


def lava_wader_head():
    # One broad head. The lower cheeks extend past the lava even at the top
    # of the bob, so rolling the head never lifts it out of the lake.
    front = path("M0 0H22V3H16V5H11V3H6V4H0Z", "#94313a")
    front += path("M0 4H3V6H0ZM8 3H11V5H8ZM18 3H22V5H18Z", "#ed6341")
    front += path("M0 11H5V13H0ZM15 12H22V15H19V14H15Z", "#aa2f31")
    for x in (2, 15):
        front += rect(x, 6, 5, 5, "#502133")
        front += rect(x + 1, 7, 3, 3, "#ffc657")
        front += rect(x + 2, 7, 2, 2, "#fff6b8")
    front += path("M6 13H16V15H6Z", "#591f2d")
    front += path("M2 17H9V19H2ZM12 16H22V20H12Z", "#ff7f32")
    side = path("M0 0H18V5H15V3H9V6H5V4H0Z", "#612038")
    side += path("M2 7H6V9H2ZM10 4H16V7H10ZM0 11H4V15H0ZM9 12H14V14H9Z", "#782138")
    side += path("M0 16H7V11H10V9H12V13H9V18H0ZM14 13H18V15H14Z", "#ec5930")
    side += path("M2 16H7V17H2ZM7 12H9V15H7Z", "#ffba4e")
    top = path("M0 0H22V18H0Z", "#ac3942")
    top += path("M0 4H7V7H12V11H8V15H0ZM15 3H22V9H17V7H15Z", "#842a3b")
    top += path("M4 0V3H11V8H14V11H16V7H13V2H7V0ZM0 11H4V13H0Z", "#ff813d")
    return model_box(-11, -20, 9, 22, 28, 18, "#d64632", front, side, yaw=33, top=top)


def lava_wader(width, y, scale, stride, phase, reverse=False):
    # Preserve the crossing speed and the alternating weight shifts below
    # the surface. Each cycle advances 22 local pixels.
    margin = 42  # Include the widest point of the trailing wake off screen.
    end = width + margin
    distance = end + margin
    period = distance * stride / (22 * scale)
    offset = (phase * period) % stride

    art = path("M-19-2H15V-1H18V1H13V3H-9V2H-19Z", "#a2332e", 'opacity=".7"')
    art += path("M-19-2H-8V-3H9V-2H16V0H-19Z", "#ffb534")
    art += path(
        "M-18-1H-12V-2H-18ZM-12-3H1V-4H-12ZM12 1H17V2H12Z",
        "#ffde70",
        'class="wake wake-back"',
    )
    # Keep the lava line level while the head tilts between the ripples.
    art += '<g clip-path="url(#lava-surface)"><g class="wader-head"><use href="#wader-model"/></g></g>'
    art += path("M-18-1H-13V0H-5V1H7V0H12V-1H18V1H13V2H8V3H-7V2H-14V1H-18Z", "#ffac32")
    art += path("M-15 0H-8V1H-15ZM-3 1H7V2H-3ZM12-1H17V.5H12Z", "#fff185")
    art += path("M-11 3H9V5H-11ZM-6 6H2V7H-6Z", "#932e32", 'opacity=".55"')
    art += path(
        "M-17 2H-10V3.5H-17ZM-11 5H3V6.5H-11ZM9 3H15V4H9Z", "#ffcf52", 'class="wake"'
    )
    facing = f"translate({width} {y}) scale(-1 1)" if reverse else f"translate(0 {y})"
    return (
        f'<g transform="{facing}" style="--cross:{period:.3f}s;--lead:-{phase * period:.3f}s;'
        f"--end:{end}px;--rest:{distance * phase - margin:.1f}px;--step:{stride}s;"
        f'--start:-{margin}px;--offset:-{offset:.5f}s">'
        + group(group(art, f"scale({scale})"), motion="wader")
        + "</g>"
    )


def shore_scene(width, lake, scale):
    foot = lake + 67 * scale
    scene = lava_wader(width, lake + 35 * scale, scale * 0.74, 1.35, 0.34, reverse=True)
    # The near pair stay half a lap apart at different sizes.
    scene += lava_wader(width, lake + 70 * scale, scale, 1.6, 0.41)
    scene += lava_wader(width, lake + 70 * scale, scale * 0.86, 1.6 * 0.86, 0.91)
    # One conspicuous burst by the scout drives the whole reaction.
    jet = '<ellipse rx="16" ry="4" fill="#ffd875"/>'
    jet += path("M-6 0v-7h2v-8h2v-6h3v9h3v6h2V0z", "#ffb627")
    jet += path("M-3 0v-8h2v-8h2v10h2v6z", "#fff18b")
    jet += rect(-7, -19, 2, 3, "#fff3ab") + rect(5, -15, 3, 3, "#ffda4a")
    scene += group(
        group(jet, motion="geyser"),
        f"translate({209 * scale} {foot + 3 * scale}) scale({scale})",
    )
    left = nether_bank(False) + group(cliff_scout(), "translate(125 0)")
    scene += group(left, f"translate(0 {foot}) scale({scale})")
    scene += group(
        nether_bank(True), f"translate({width} {foot}) scale({-scale} {scale})"
    )
    # Share the same ground line, with the piglet on the forest side.
    pair = rock_boar() + group(rock_boar(baby=True), "translate(49 0)")
    scene += group(pair, f"translate({width - 136 * scale} {foot}) scale({scale})")

    return scene


def distant_shore(margin, width, lake, spacing):
    """Show the far cliffs, lava and their reflections through the bridge openings."""
    rng = random.Random(38)
    right = width - margin
    shore = rect(margin, lake - 34, right - margin, 34, "url(#horizon)")
    for level, shade in [(18, "#81343d"), (10, "#9a3932")]:
        ridge = f"M{margin} {lake}"
        for x in range(margin, right, 9):
            ridge += f"V{lake - level + rng.randrange(-4, 5)}H{min(x + 9, right)}"
        shore += path(ridge + f"V{lake}z", shade)
    for x in range(margin + spacing, right - 10, spacing):
        if rng.random() < 0.52:
            streak = x + rng.randint(-7, 7)
            top = lake - rng.randrange(18, 31)
            shore += rect(streak, top, 4, lake - top, "#f56c28")
            shore += path(
                f"M{streak + 1} {top}V{lake}",
                "none",
                'class="pour" stroke="#ffc056" stroke-width="1.5" stroke-dasharray="5 7"',
            )
            shore += rect(streak - 3, top - 2, 10, 2, "#652238")
            shore += rect(streak - 4, lake - 1, 11, 3, "#ffe88a")
        shore += rect(x - 12, lake - 3, 24, 3, "#fc8132")
    return shore


def nether(sections, bays_per_floor=3):
    # A wider mobile viewBox makes the masonry smaller relative to the
    # responsive type while keeping the scene flush with the README edges.
    width, margin = {1: (480, 25), 2: (600, 48), 3: (860, 52)}[bays_per_floor]
    mobile = bays_per_floor == 1
    label_scale = {1: 0.95, 2: 0.9, 3: 1}[bays_per_floor]
    floor_gap = 43 if mobile else 50
    tiers = math.ceil(len(sections) / bays_per_floor)
    ordered = list(sections.items())
    top = 91
    fortress = ""
    # Split additional groups evenly between floors. Give each floor the depth
    # of its longest list, then position the next floor and the lava below it.
    for tier in range(tiers):
        start = tier * len(ordered) // tiers
        stop = (tier + 1) * len(ordered) // tiers
        bays = stop - start
        bay_width = (width - 2 * margin) // bays
        left = (width - bay_width * bays) // 2
        lists = [
            skill_list(*ordered[i], i, bay_width, mobile, scale=label_scale)
            for i in range(start, stop)
        ]
        depth = max(h for _, h in lists)
        for i, (listing, h) in enumerate(lists):
            center = left + (i + 0.5) * bay_width
            spare = depth - h
            offset = min(17, spare // 2) if spare < 62 else 0
            fortress += bastion_bay(
                center,
                top + offset,
                bay_width,
                depth - offset,
                start + i,
                listing,
                spare - offset,
            )
        for i in range(bays + 1):
            fortress += bastion_pillar(left + i * bay_width, top - 2, top + depth + 1)
        top += depth
        fortress += rect(left - 11, top, width - 2 * left + 22, 13, "url(#brick)")
        fortress += rect(left - 11, top, width - 2 * left + 22, 2, "#8c4051")
        fortress += rect(left - 11, top + 11, width - 2 * left + 22, 4, "#251629")
        if tier < tiers - 1:
            fortress += rect(
                left - 4, top + 15, width - 2 * left + 8, floor_gap - 12, "url(#brick)"
            )
            top += floor_gap

    scale = {1: 0.74, 2: 0.92, 3: 1.14}[bays_per_floor]
    lake = top + 48
    height = lake + round(104 * scale)
    rng = random.Random(86)
    # Match organization names on phones. Keep tablet labels a little
    # smaller to leave space for the two adjacent lists.
    label_style = responsive_label_style(
        width,
        "skill-label",
        19 / 16 if mobile else 17 / 15,
        limit=1.04 if mobile else 0.95,
    )
    body = nether_defs() + label_style + nether_sky(width, lake, mobile)
    gate = fortress_gate()
    if bays_per_floor < 3:
        gate = compact_title(gate, width, anchor_y=76)
    body += group(gate, f"translate({width / 2} 0)", "gate")
    body += rect(0, lake, width, height - lake, "url(#lake)")
    supports = 7 if mobile else 9
    spacing = (width - 2 * margin) // supports
    body += distant_shore(margin, width, lake, spacing)
    # The reflections darken as they break up beneath the bridge.
    for i in range(supports):
        x = margin + i * spacing + spacing // 2
        for row in range(8):
            length = rng.randrange(12, spacing - 19) - row
            body += rect(
                x - length // 2 + rng.randint(-6, 6),
                lake + 3 + 3 * row,
                length,
                3,
                "#89283a",
                f'opacity="{0.55 - row * 0.06:.2f}"',
            )
    currents = [[], [], []]
    for i in range(width // 2):
        y = rng.randrange(lake, height)
        streak = rect(
            rng.randrange(width),
            y,
            rng.randrange(4, 23),
            rng.choice([1, 1, 2]),
            rng.choice(["#ef7438", "#ffc75b", "#ff9542", "#ac3c32"])
            if y < height - 26
            else rng.choice(["#b93a2e", "#df5837", "#823039"]),
        )
        if i % 3 == 0:
            currents[(i // 3) % len(currents)].append(streak)
        else:
            body += streak
    for i, marks in enumerate(currents):
        body += f'<g class="current" style="animation-delay:-{i * 2.4}s">{"".join(marks)}</g>'
    for i in range(1, supports):
        body += lava_pop(
            margin + i * spacing + rng.randrange(-9, 10),
            lake + rng.randrange(12, height - lake - 6),
            round(rng.uniform(4, 7), 2),
            round(rng.uniform(0, 6), 2),
        )
    for i in range(supports):
        x = margin + i * spacing
        body += path(
            f"M{x} {top + 14}h{spacing + 1}v5h-9v5h-10v6h-6V{lake + 4}H{x + 25}V{top + 30}h-6v-6h-10v-5h-9z",
            "url(#brick)",
        )
        body += rect(x + 23, top + 30, 3, lake - top - 26, "#8b3d41")
        body += rect(x + 22, lake - 3, spacing - 44, 7, "#392034")
        body += rect(x + 22, lake - 3, spacing - 44, 2, "#733342")
        body += rect(x + 19, lake + 4, spacing - 39, 2, "#ffcb64")
    body += fortress
    body += shore_scene(width, lake, scale)
    for _ in range(width // 12):
        # Keep ember paths in the sky and along the banks, clear of the text.
        x = rng.randrange(width)
        y = (
            rng.randrange(25, 95)
            if margin <= x <= width - margin
            else rng.randrange(35, height)
        )
        spark = rect(
            0,
            0,
            2,
            2,
            "#ffc477",
            f'class="cinder" style="animation-delay:-{rng.random() * 4.6:.2f}s"',
        )
        body += group(spark, f"translate({x} {y})")
    return svg(width, height, skills_description(sections), body)


# The End uses the same orthographic camera as the Overworld. The origin
# of each island is the center of its top layer.
END_NAMES = {
    "opencv": "OpenCV",
    "Noble-Lab": "Noble Lab",
    "chemosim-lab": "ChemSenSim Lab",
    "theochem": "Theochem",
}

END_STYLES = """<style>
.parallax{animation:sway 8s ease-in-out infinite alternate}
@keyframes sway{from{transform:translateX(var(--start))}to{transform:translateX(var(--end))}}
.vacant{opacity:.36;animation:materialize 4.2s ease-in-out var(--phase) infinite}
.dust{animation:twinkle 3.7s ease-in-out var(--phase) infinite alternate}
.crystal{animation:levitate 1.55s ease-in-out var(--phase) infinite alternate}
.crystal path{animation:var(--spin) 5.4s linear var(--phase) infinite}
.halo{animation:twinkle 1.7s ease-in-out var(--phase) infinite alternate}
.orbit{animation:orbit 28s linear infinite}
.flame{animation:flicker .47s steps(3) var(--phase) infinite alternate}
@keyframes levitate{from{transform:translateY(-3px)}to{transform:translateY(3px)}}
@keyframes materialize{0%,100%{opacity:.14}48%,55%{opacity:.63}}
@keyframes twinkle{from{opacity:.35}to{opacity:1}}
@keyframes flicker{from{opacity:.72;transform:scale(1,.73)}to{opacity:1;transform:scale(1,1.12)}}
@keyframes orbit{to{stroke-dashoffset:-360}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
</style>"""


def end_stone_tiles(
    camera=project,
    prefix="stone",
    colors=("#fff3b9", "#e5ca91", "#c5a47f", "#99718b", "#705081"),
):
    # The same small set of pitted blocks is reused by every island. Deeper
    # strata pick up more violet light from the void.
    tiles = []
    for layer, color in enumerate(colors):
        for variation in range(3):
            rng = random.Random(31 * layer + variation)
            base = tone(color, (0.96, 1, 0.91)[variation])
            tile = block(-0.5, -0.5, -1, 0, 1, 1, base, camera=camera)
            for face in (0, 1, 2):
                for _ in range(3):
                    x, y = rng.randrange(6) / 8 - 0.5, rng.randrange(7) / 8
                    w = rng.choice([0.125, 0.25])
                    if face == 0:
                        points = [
                            camera(u, v - 0.5, 0)
                            for u, v in [
                                (x, y),
                                (x + w, y),
                                (x + w, y + 0.125),
                                (x, y + 0.125),
                            ]
                        ]
                    else:
                        points = [
                            camera(u, 0.5, -v) if face == 1 else camera(0.5, u, -v)
                            for u, v in [
                                (x, y),
                                (x + w, y),
                                (x + w, y + 0.125),
                                (x, y + 0.125),
                            ]
                        ]
                    shade = (1, 0.83, 0.65)[face] * rng.choice([0.78, 0.85, 1.14])
                    tile += facet(points, tone(base, shade))
            tiles.append(
                f'<g id="{prefix}-{layer}-{variation}" transform="translate(0 {-CAMERA_BASELINE})">{tile}</g>'
            )
    return "".join(tiles)


def end_plant(x, z, size, flip, camera):
    # Branches are small cuboids planted on the outermost solid cells.
    def stem(a, b, h, w, depth, color):
        return block(
            x + size * a * flip - size * w / 2,
            z - size * depth / 2,
            b * size,
            h * size,
            w * size,
            depth * size,
            color,
            camera=camera,
        )

    art = stem(0, 0, 2, 0.38, 0.38, "#9759ae")
    art += stem(-0.34, 0.64, 1, 0.93, 0.34, "#a460bc") + stem(
        -0.7, 0.64, 1.48, 0.34, 0.34, "#9b61b5"
    )
    art += stem(0.24, 1.64, 2, 0.78, 0.38, "#9b65be") + stem(
        0.54, 1.64, 2.76, 0.37, 0.37, "#b576cc"
    )
    for dx, h in [(-0.7, 1.46), (0.54, 2.75)]:
        art += stem(dx, h, h + 0.52, 0.64, 0.64, "#d391dd")
        art += stem(dx, h + 0.5, h + 0.63, 0.46, 0.46, "#fff0cd")
    return art


# The main island is sampled in two-block steps. The towers use the same
# coordinates at full resolution so their bases follow the uneven ground.
END_BLOCK = 3.2
SPIKE_RADIUS = 3
SPIKE_HEIGHT_SCALE = 0.90
SPIKE_CELLS = tuple(
    (x, z)
    for x in range(-SPIKE_RADIUS, SPIKE_RADIUS + 1)
    for z in range(-SPIKE_RADIUS, SPIKE_RADIUS + 1)
    if x * x + z * z <= SPIKE_RADIUS**2 + 1
)
SPIKE_RANKS = (0, 3, 6, 2, 4, 7, 9, 5, 8, 1)


def end_point(x, z, height):
    u, v = project(x, z, height)
    return END_BLOCK * u / BLOCK, END_BLOCK * (v - CAMERA_BASELINE) / BLOCK


def spike_ring():
    # A fixed shuffle keeps the silhouettes stable across refreshes.
    for i, rank in enumerate(SPIKE_RANKS):
        angle = math.tau * i / len(SPIKE_RANKS) + math.radians(1)
        yield round(42 * math.cos(angle)), round(42 * math.sin(angle)), rank


def central_terrain():
    rng = random.Random(173)
    ground = {}
    for x in range(-29, 30):
        for z in range(-29, 30):
            angle = math.atan2(z, x)
            radius = math.hypot(x, z)
            rim = (
                26.65
                + 1.75 * math.cos(3 * angle)
                + 1.35 * math.sin(7 * angle)
                + 1.02 * math.sin(13 * angle)
                + rng.uniform(-0.77, 0.77)
            )
            if radius > rim:
                continue
            relief = (
                0.85 * math.sin(x * 0.26 + z * 0.13)
                + 0.63 * math.cos(z * 0.38 - x * 0.18)
                + 0.46 * math.sin(x * 0.44 + z * 0.56)
                + 0.14 * math.cos(x - z * 0.5)
            )
            top = round(
                2
                - max(0, radius - 6) * 0.1
                - max(0, radius - 23) * 0.25
                + min(1, max(0, (radius - 5) / 6)) * relief
            )
            base = round(
                -13.3
                + 11 * (radius / rim) ** 1.2
                + 0.82 * math.sin(angle * 5 + radius * 0.9)
                + rng.uniform(-1, 1)
            )
            ground[x, z] = min(top - 1, base), top
    # Level the cells directly under a column so the whole footprint rests
    # on solid ground, even where the surrounding terrain steps down.
    for cx, cz, _ in spike_ring():
        u, v = round(cx / 2), round(cz / 2)
        top = ground[u, v][1]
        for x in range(u - 2, u + 3):
            for z in range(v - 2, v + 3):
                if (x, z) in ground and math.hypot(
                    2 * x - cx, 2 * z - cz
                ) < SPIKE_RADIUS + 1.5:
                    ground[x, z] = min(top - 1, ground[x, z][0]), top
    return ground


def spike_height(ground, cx, cz, rank):
    # Scale the exposed height from each footing, leaving the terrain in place.
    base = 2 * ground[round(cx / 2), round(cz / 2)][1]
    return (76 + 3 * rank - 64 - base) * SPIKE_HEIGHT_SCALE


def central_island(ground):
    # Cast shadows along the surface. The tallest pillars have the longest
    # shadows, with a deeper band of shade at the foot of each tower.
    shade = {}
    slope = 0.42
    for cx, cz, rank in spike_ring():
        reach = spike_height(ground, cx, cz, rank) * 0.45
        for x in range(round(cx / 2) - 3, round((cx + reach) / 2) + 4):
            for z in range(round(cz / 2) - 3, round((cz + reach * slope) / 2) + 4):
                dx, dz = 2 * x - cx, 2 * z - cz
                along = min(reach, max(0, (dx + slope * dz) / (1 + slope**2)))
                if math.hypot(dx - along, dz - along * slope) < SPIKE_RADIUS + 1.2:
                    shade[x, z] = 1
                if math.hypot(dx, dz) < SPIKE_RADIUS + 1.88:
                    shade[x, z] = 2

    rng = random.Random(15)
    blocks = []
    for (x, z), (base, top) in sorted(ground.items(), key=lambda v: sum(v[0])):
        neighbors = [ground.get(p) for p in ((x + 1, z), (x, z + 1))]
        for y in range(base + 1, top + 1):
            if y != top and all(n and n[0] < y <= n[1] for n in neighbors):
                continue
            u, v = project(x, z, y)
            layer = (
                shade.get((x, z), 0) if y == top else min(4, 1 + max(0, -y - 2) // 2)
            )
            blocks.append(
                f'<use href="#stone-{layer}-{rng.randrange(3)}" x="{u:.1f}" y="{v - CAMERA_BASELINE:.1f}"/>'
            )
    return group("".join(blocks), f"scale({2 * END_BLOCK / BLOCK:.4f})")


# Each slot keeps its own silhouette across refreshes. The two radii describe
# the top shelf. Below it, one or more (offset, depth) pairs form the crags.
END_ISLAND_SHAPES = (
    (9.3, 5.5, ((-2.6, 5.0),)),
    (8.4, 6.8, ((-3.9, 3.2), (2.8, 4.6))),
    (8.9, 5.2, ((-3.4, 4.1), (3.9, 2.5))),
    (8.3, 6.7, ((1.2, 5.5),)),
    (9.2, 5.1, ((-4.0, 2.4), (0.5, 4.6), (4.5, 2.7))),
    (8.6, 6.1, ((3.2, 4.5),)),
    (8.2, 6.5, ((-1.3, 5.3),)),
    (9.1, 5.7, ((-4.1, 3.8), (2.0, 3.3))),
)


def island_camera(seed, across, depth):
    # Each patch of terrain has its own viewing direction. Project its blocks
    # and vegetation together so the cliff walls, top and branches agree.
    yaw = YAW + math.radians(18 * across)
    pitch = math.radians(24 + 5 * depth)
    c, s = math.cos(yaw), math.sin(yaw)
    sin_p, cos_p = math.sin(pitch), math.cos(pitch)

    def camera(x, z, y):
        u = x * c - z * s
        v = (x * s + z * c) * sin_p - y * cos_p
        return BLOCK * u, CAMERA_BASELINE + BLOCK * v

    # The far edge takes on the violet haze of the void. Keep the top
    # faces warm, with progressively cooler, darker rock underneath.
    colors = ["#fff5bd", "#eec389", "#ba8276", "#905282", "#62346d", "#42224f"]
    if depth < -0.5:
        colors = ["#f5e8bd", "#dfb591", "#b58391", "#905784", "#613e76", "#48255e"]
    prefix = f"rim-{seed}"
    tiles = end_stone_tiles(camera, prefix, colors)
    mesh = end_island(seed, camera, prefix)
    return f"<defs>{tiles}</defs>{mesh}"


@lru_cache(maxsize=3)
def island_layers(bearings):
    meshes = [island_camera(i, x, z) for i, (x, z) in enumerate(bearings)]
    return "".join(
        f'<g id="island-{i}">{layer}</g>'
        for i, layer in enumerate(svg_layers.paint(meshes))
    )


def end_island(seed, camera, prefix):
    rng = random.Random(817 + seed)
    radius, span, crags = END_ISLAND_SHAPES[seed]
    limit = math.ceil(radius) + 1
    slope = 0.23 * math.sin(2.2 * seed - 1)
    ridge = (-1 if seed % 2 else 1) * radius * 0.38
    ground = {}
    for x in range(-limit, limit + 1):
        for z in range(-limit, limit + 1):
            u = x * COS_YAW - z * SIN_YAW
            d = x * SIN_YAW + z * COS_YAW - slope * u
            angle = math.atan2(d, u)
            rim = (
                1
                + 0.1 * math.sin(angle * 3 + seed * 2)
                + 0.06 * math.sin(angle * 5 + seed)
            )
            shelf = rim - math.hypot(u / radius, d / span)
            if shelf + rng.uniform(-0.08, 0.065) < 0:
                continue
            depth = max(h - 0.73 * math.hypot(u - center, d) for center, h in crags)
            foot = max(
                1, round(1.8 + 1.55 * shelf + max(0, depth) + rng.uniform(-0.65, 0.8))
            )
            # The stepped crest shifts from one side of the island to the other.
            distance = math.hypot((u - ridge) * 0.52, d + 2.4)
            top = int(distance < 2 + 0.32 * (seed % 4))
            if distance < (1.65 if seed % 3 == 1 else 1.05):
                top = 2
            ground[x, z] = foot, top

    blocks = []
    for (x, z), (depth, top) in sorted(ground.items(), key=lambda p: sum(p[0])):
        edge = min(ground.get(p, (0, 0))[0] for p in ((x + 1, z), (x, z + 1)))
        for level in range(1 - depth, top + 1):
            if level < 0 and 1 - level <= edge:
                continue
            u, v = camera(x, z, level)
            layer = min(5, max(0, -level))
            if level == top and any(
                ground.get(p, (0, 0))[1] > top for p in ((x - 1, z), (x, z - 1))
            ):
                layer = 1
            blocks.append(
                f'<use href="#{prefix}-{layer}-{rng.randrange(3)}" x="{u:.1f}" y="{v - CAMERA_BASELINE:.1f}"/>'
            )
    # Loose fragments fall below the projecting ridges.
    for _ in range(3 + seed % 3):
        u = rng.choice([-1, 1]) * rng.uniform(0.36, 0.84) * BLOCK * radius
        v = rng.uniform(42, 62)
        zoom = rng.choice([0.35, 0.5, 0.75])
        blocks.append(
            f'<use href="#{prefix}-{rng.randint(1, 3)}-1" transform="translate({u:.1f} {v:.1f}) scale({zoom})"/>'
        )
    plants = ""
    for side in [-1, 1]:
        if side == (1 if seed % 2 else -1) and seed % 3:
            continue
        # Root both plants on flat, solid cells near the irregular rim.
        for inset, size in [
            (1.5, rng.uniform(0.83, 1.06)),
            (3.8, rng.uniform(0.35, 0.63)),
        ]:
            x, z = min(
                (cell for cell, (_, top) in ground.items() if top == 0),
                key=lambda p: (
                    abs(p[0] * COS_YAW - p[1] * SIN_YAW - side * (radius - inset))
                    + abs(p[0] * SIN_YAW + p[1] * COS_YAW)
                ),
            )
            shadow = [
                camera(x + a * size, z + b * size, 0.02)
                for a, b in (
                    (-0.35, -0.22),
                    (0.28, -0.22),
                    (1.65, 0.65),
                    (1.65, 1.1),
                    (0.88, 0.97),
                    (-0.35, 0.23),
                )
            ]
            plants += facet(shadow, "#78526a", 'opacity=".42"')
            plants += end_plant(x, z, size, side, camera)
    # Fit the projected stone shelf to 18 blocks across. Exclude the loose
    # fragments and plants so they don't change the size of the island.
    edges = [
        camera(x + dx, z + dz, 0)[0]
        for x, z in ground
        for dx in (-0.5, 0.5)
        for dz in (-0.5, 0.5)
    ]
    left, right = min(edges), max(edges)
    scale = 18 * BLOCK / (right - left)
    return group(
        "".join(blocks) + group(plants, f"translate(0 {-CAMERA_BASELINE})"),
        f"scale({scale:.5f}) translate({-(left + right) / 2:.2f} 0)",
    )


def crystal_frame(angle):
    # Spin each cube around a tilted axis before projecting its vertices.
    # Keeping a constant path command sequence lets CSS interpolate the views.
    def cube(size, turn, tilt):
        points = []
        for h in (-1, 1):
            for a, b in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
                x, z = (a - b) / math.sqrt(2), (a + b) / math.sqrt(2)
                z, y = (
                    z * math.cos(tilt) - h * math.sin(tilt),
                    z * math.sin(tilt) + h * math.cos(tilt),
                )
                u, v = project(
                    x * math.cos(turn) - z * math.sin(turn),
                    x * math.sin(turn) + z * math.cos(turn),
                    y,
                )
                points.append(
                    (u * size / (2 * BLOCK), (v - CAMERA_BASELINE) * size / (2 * BLOCK))
                )
        return points

    def outline(points, order):
        return "M" + " ".join(f"{points[i][0]:.1f},{points[i][1]:.1f}" for i in order)

    def glass(points):
        return outline(points, (0, 1, 2, 3, 0, 4, 5, 6, 7, 4)) + "".join(
            outline(points, (i, i + 4)) for i in (1, 2, 3)
        )

    side = 13
    core = cube(side * 0.875**3, angle * 2, 0.73)
    layers = []
    # Opposite faces exchange visibility as they turn edge-on.
    for face in [
        (4, 5, 6, 7),
        (3, 2, 1, 0),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]:
        (a, b), (c, d), (e, f), _ = [core[i] for i in face]
        visible = (c - a) * (f - b) > (d - b) * (e - a)
        layers.append((outline(core, face) + "Z", int(visible)))
    layers.append((glass(cube(side * 0.875, -angle, 1.41)), 0.64))
    layers.append((glass(cube(side, angle, math.atan(math.sqrt(2)))), 1))
    return layers


def crystal_model():
    # Share the keyframes and SVG geometry across the ten independently
    # phased crystals. The first view also works with reduced motion.
    frames = [crystal_frame(i * math.tau / 32) for i in range(33)]
    colors = [
        "#ffabe8",
        "#da128c",
        "#ff2097",
        "#af116d",
        "#ff43c3",
        "#e10080",
        "none",
        "none",
    ]
    styles, faces = [], []
    for i, color in enumerate(colors):
        spin = f"crystal-{i}"
        poses = "".join(
            f'{100 * step / 32:g}%{{d:path("{frame[i][0]}");opacity:{frame[i][1]}}}'
            for step, frame in enumerate(frames)
        )
        styles.append(f"@keyframes {spin}{{{poses}}}")
        d, opacity = frames[0][i]
        stroke = "#ffc4ed" if i < 6 else "#c3e6ff" if i == 6 else "#fffaff"
        weight = 0.66 if i < 6 else 0.86 if i == 6 else 1.05
        faces.append(
            path(
                d,
                color,
                f'stroke="{stroke}" stroke-width="{weight}" opacity="{opacity}" style="--spin:{spin}"',
            )
        )
    return (
        "<style>" + "".join(styles) + "</style>"
        '<g id="end-crystal" class="crystal" stroke-linejoin="round">'
        '<circle r="29" fill="url(#rose-light)" class="halo"/>'
        + "".join(faces)
        + "</g>"
    )


@lru_cache(maxsize=1)
def bedrock():
    stone = block(-0.5, -0.5, -1, 0, 1, 1, "#787380")
    rng = random.Random(13)
    for face, shade in enumerate([1, 0.8, 0.57]):
        for _ in range(17):
            a, b = rng.randrange(7) / 8 - 0.5, rng.randrange(8) / 8
            width = rng.choice([0.125, 0.25])
            points = []
            for u, v in [
                (a, b),
                (a + width, b),
                (a + width, b + 0.125),
                (a, b + 0.125),
            ]:
                pos = [(u, v - 0.5, 0), (u, 0.5, -v), (0.5, u, -v)][face]
                points.append(project(*pos))
            stone += facet(
                points, tone(rng.choice(["#262434", "#393544", "#bbb6b8"]), shade)
            )
    tile = svg_layers.paint([group(stone, f"translate(0 {-CAMERA_BASELINE})")])[0]
    return f'<g id="bedrock">{tile}</g>'


def exit_fountain(elevation):
    # During the fight the seven-block bedrock bowl has an empty floor.
    # The exit surface and egg only appear once the fight ends.
    def stone(x, z, h):
        u, v = project(x, z, h)
        return f'<use href="#bedrock" x="{u:.1f}" y="{v - CAMERA_BASELINE:.1f}"/>'

    def torch(x, z):
        u, v = project(x, z, 3.2)
        shaft = path(
            f"M{-x * 3:.1f} 4L0 0", "none", 'stroke="#a86731" stroke-width="1.6"'
        )
        return group(
            shaft + '<use href="#fire" transform="scale(.46)"/>',
            f"translate({u:.1f} {v - CAMERA_BASELINE:.1f})",
        )

    cells = [(x, z) for x in range(-3, 4) for z in range(-3, 4) if x * x + z * z <= 12]
    floor = "".join(stone(x, z, 0) for x, z in cells if x * x + z * z <= 6)
    ring = sorted(((x, z) for x, z in cells if x * x + z * z > 6), key=sum)
    art = '<ellipse rx="39" ry="12" fill="#4d3948" opacity=".36"/>'
    art += "".join(stone(x, z, 1) for x, z in ring[:8]) + floor
    art += '<ellipse rx="22" ry="6" fill="#191524" opacity=".7"/>'
    art += torch(-1, 0) + torch(0, -1)
    art += "".join(stone(0, 0, h) for h in range(1, 5))
    art += torch(1, 0) + torch(0, 1)
    art += "".join(stone(x, z, 1) for x, z in ring[8:])
    rise = END_BLOCK * elevation * math.cos(PITCH)
    return group(art, f"translate(0 {-rise:.1f}) scale(.7)")


def iron_cage():
    # Draw the far walls behind the crystal and the near bars and roof in front.
    def line(a, b):
        u, v = project(*a)
        x, y = project(*b)
        return f"M{u:.1f} {v - CAMERA_BASELINE:.1f}L{x:.1f} {y - CAMERA_BASELINE:.1f}"

    walls = []
    # Leave room for the outer strokes so the bars sit within the pillar rim.
    r, h = 1.46, 4.67
    for k in [-r, r]:
        bars = ""
        for i in range(5):
            u = r * (i / 2 - 1)
            bars += line((u, k, 0), (u, k, h)) + line((k, u, 0), (k, u, h))
            if k > 0:
                bars += line((u, -r, h), (u, r, h)) + line((-r, u, h), (r, u, h))
        for y in [0, h * 0.34, h * 0.68, h]:
            bars += line((-r, k, y), (r, k, y)) + line((k, -r, y), (k, r, y))
        walls.append(
            path(bars, "none", 'stroke="#1f182c" stroke-width="1.95"')
            + path(bars, "none", 'stroke="#d2cddd" stroke-width="1.15"')
        )
    return f'<g id="bars-back" opacity=".74">{walls[0]}</g><g id="bars-front" opacity=".89">{walls[1]}</g>'


def obsidian_spike(height, depth):
    # Each pillar uses the same stepped circular footprint, including the
    # two with iron bars. Only the elevation of the summit changes.
    rng = random.Random(724 + height)
    sides, roof, paint = [], [], []
    for x, z in SPIKE_CELLS:
        a, b = x + 0.5, z + 0.5
        corners = [(a - 1, b - 1), (a, b - 1), (a, b), (a - 1, b)]
        roof.append(
            facet(
                [end_point(u, v, height) for u, v in corners],
                rng.choice(["#443652", "#52395f", "#433457", "#614465"]),
            )
        )
        for index, adjacent in [(1, (x + 1, z)), (2, (x, z + 1))]:
            if adjacent in SPIKE_CELLS:
                continue
            left, right = corners[index : index + 2]
            wall = [
                end_point(*left, 0),
                end_point(*right, 0),
                end_point(*right, height),
                end_point(*left, height),
            ]
            base = "#16112a" if index == 1 else "#271c39"
            sides.append(facet(wall, tone(base, rng.uniform(0.89, 1.09))))
            paint.append("M" + " ".join(f"{u:.1f},{v:.1f}" for u, v in wall) + "Z")
    texture = "".join(paint)
    art = "".join(sides) + path(texture, "url(#obsidian)") + "".join(roof)
    # A hint of violet haze separates the rear pillars from the front row.
    if depth < 0:
        art += path(texture, "#9c6fce", f'opacity="{-depth * 0.004:.3f}"')
    return art


@lru_cache(maxsize=1)
def main_island(seed):
    ground = central_terrain()
    layers, crystals = [], []
    for i, (cx, cz, rank) in enumerate(spike_ring()):
        base = 2 * ground[round(cx / 2), round(cz / 2)][1]
        x, y = end_point(cx, cz, base)
        height = spike_height(ground, cx, cz, rank)
        top = -END_BLOCK * height * math.cos(PITCH)
        caged = rank in (1, 2)
        cap = '<use href="#bedrock" transform="translate(0 -4.6) scale(.58)"/>'
        if caged:
            cap += '<use href="#bars-back"/>'
        cap += '<use href="#fire" y="-4.5"/><use href="#end-crystal" y="-20"/>'
        if caged:
            cap += '<use href="#bars-front"/>'
        depth = end_point(cx, cz, 0)[1]
        crystals.append(
            (
                x / END_BLOCK,
                depth / (END_BLOCK * math.sin(PITCH)),
                base + height + 20 * 0.68 / (END_BLOCK * math.cos(PITCH)),
            )
        )
        art = obsidian_spike(height, depth) + group(
            cap, f"translate(0 {top:.1f}) scale(.68)"
        )
        layers.append(
            (
                depth,
                f'<g class="spike" transform="translate({x:.1f} {y:.1f})" style="--phase:-{i * 0.89:.2f}s">{art}</g>',
            )
        )
    layers.append((0, exit_fountain(2 * ground[0, 0][1])))
    (terrain,) = svg_layers.paint(
        [central_island(ground)], definitions=end_stone_tiles()
    )
    flight, passes = dragon.flight(crystals, seed, END_BLOCK, YAW, PITCH)
    return terrain + flight + "".join(art for _, art in sorted(layers + passes))


def end_defs():
    return (
        """<defs>
<pattern id="obsidian" width="44" height="49" patternUnits="userSpaceOnUse" patternTransform="scale(.41)">
<path fill="#8664ab" opacity=".43" d="M3 2h7v4H3zM10 8h4v3h-4zM31 14h5v6h-5zM26 18h4v5h-4zM6 33h4v4H6zM25 40h6v3h-6z"/>
<path fill="#0b0717" opacity=".62" d="M2 6h6v6h4v5H2zM20 4h12v3H20zM14 26h7v10h-7zM36 29h6v7h-6zM5 42h6v3H5z"/>
</pattern>
<radialGradient id="firelight"><stop stop-color="#fff0b6"/><stop offset=".4" stop-color="#ff9839" stop-opacity=".7"/><stop offset="1" stop-color="#ff521a" stop-opacity="0"/></radialGradient>
<g id="fire">
<circle cy="-4" r="13" fill="url(#firelight)" class="halo"/>
<g class="flame">
<path d="M-5 0V-9H-3V-6H-1V-12H1V-7H3V-10H5V-3H4V0Z" fill="#ff6d17"/>
<path d="M-4 0V-6H-2V-3H0V-9H1V-5H3V-7H4V0Z" fill="#ffc729"/>
<path d="M-2 0V-4H0V-2H2V0Z" fill="#fffcd6"/>
</g></g>
<linearGradient id="void" x2="0" y2="1">
<stop stop-color="#110e24"/><stop offset=".54" stop-color="#271640"/><stop offset="1" stop-color="#100e23"/>
</linearGradient>
<linearGradient id="amethyst" x2="0" y2="1"><stop stop-color="#fff5ff"/><stop offset=".6" stop-color="#e5c3ff"/><stop offset="1" stop-color="#c185ff"/></linearGradient>
<radialGradient id="dusk"><stop stop-color="#a857c6" stop-opacity=".72"/><stop offset=".5" stop-color="#603090" stop-opacity=".55"/><stop offset="1" stop-color="#38155e" stop-opacity="0"/></radialGradient>
<radialGradient id="rose-light"><stop stop-color="#ffc6fc"/><stop offset=".3" stop-color="#f43ce7" stop-opacity=".48"/><stop offset="1" stop-color="#d051ff" stop-opacity="0"/></radialGradient>
<radialGradient id="shadow"><stop stop-color="#140c29" stop-opacity=".9"/><stop offset=".52" stop-color="#170d2c" stop-opacity=".62"/><stop offset="1" stop-color="#160b2c" stop-opacity="0"/></radialGradient>
<path id="star" d="M-1-4H1V-1H4V1H1V4H-1V1H-4V-1H-1Z"/>
<g id="far-island">
<path d="M-42 0H-33V-4H-10V-7H11V-4H29V-1H42V4H28V9H14V14H6V21H-8V16H-15V11H-25V7H-36V4H-42Z"/>
<path d="M-42 0H-33V-4H-10V-7H11V-4H29V-1H42V1H26V3H-24V1H-42Z" fill="#eab3ff" opacity=".21"/>
</g>
"""
        + bedrock()
        + iron_cage()
        + crystal_model()
        + "</defs>"
        + END_STYLES
    )


def shelf_camera(x, z, y):
    across = x * COS_YAW - z * SIN_YAW
    depth = x * SIN_YAW + z * COS_YAW
    return 7 * across, CAMERA_BASELINE + 7 * (depth * 0.32 - y * 0.947)


@lru_cache(maxsize=1)
def end_ledge():
    """Build a long, thin island in the same block space as the organization islands."""
    rng = random.Random(213)
    colors = ["#fff3b7", "#efc395", "#c98d7e", "#9b6388", "#703875", "#492956"]
    tiles = end_stone_tiles(shelf_camera, "shelf", colors)
    rock = {}
    for x in range(-20, 21):
        for z in range(-16, 17):
            u, v = shelf_camera(x, z, 0)
            lateral = u / 7
            forward = (v - CAMERA_BASELINE) / 2.24
            span = 16.45 if lateral < 0 else 19.75
            rim = 1 - (abs(lateral) / span) ** 4 - (forward / 4.25) ** 2
            if rim + rng.uniform(-0.13, 0.13) < 0:
                continue
            ridge = max(
                h - 0.66 * math.hypot(lateral - p, forward - d)
                for p, d, h in [
                    (-11, 0.8, 2.3),
                    (-4, -0.6, 1.2),
                    (3.7, 0.8, 3.7),
                    (14, -1, 2.7),
                ]
            )
            depth = 1.1 + 1.9 * rim + max(0, ridge) + rng.uniform(-0.65, 0.66)
            rock[x, z] = min(6, max(1, round(depth)))
    parts = []
    for (x, z), thickness in sorted(rock.items(), key=lambda kv: sum(kv[0])):
        side = min(rock.get((x + 1, z), 0), rock.get((x, z + 1), 0))
        for level in reversed(range(thickness)):
            if level and level < side:
                continue
            u, v = shelf_camera(x, z, -level)
            parts.append(
                f'<use href="#shelf-{level}-{rng.randrange(3)}" x="{u:.1f}" y="{v - CAMERA_BASELINE:.1f}"/>'
            )
    for x, y, s in [
        (-96, 23, 0.46),
        (-72, 34, 0.64),
        (-65, 40, 0.32),
        (24, 45, 0.56),
        (97, 30, 0.33),
    ]:
        parts.append(
            f'<use href="#shelf-4-0" transform="translate({x} {y}) scale({s})"/>'
        )
    for offset, side, size in [
        (17.7, -1, 0.94),
        (16.8, 1, 1.15),
        (18.5, 1, 0.57),
        (-15.8, -1, 0.54),
    ]:
        x, z = min(
            rock,
            key=lambda p: math.hypot(
                shelf_camera(*p, 0)[0] - 7 * offset,
                shelf_camera(*p, 0)[1] - CAMERA_BASELINE,
            ),
        )
        parts.append(
            group(
                end_plant(x, z, size, side, shelf_camera),
                f"translate(0 {-CAMERA_BASELINE})",
            )
        )
    (terrain,) = svg_layers.paint(["".join(parts)], definitions=f"<defs>{tiles}</defs>")
    return terrain


def end_monument():
    # The block letter shadows lie on the top surface.
    glyph, cells = block_letters("OPEN SOURCE")
    art = end_ledge()
    art += f"""<defs><path id="obelisk-text" d="{glyph}"/></defs>
    <g transform="translate({-cells * 3.5 / 2} -26) scale(3.5)">
    <use href="#obelisk-text" transform="translate(0 10.1) skewX(-38) scale(1 -.31)" fill="#644068" opacity=".38"/>
    <use href="#obelisk-text" x=".46" y=".86" stroke="#361746" stroke-width=".47" fill="#321444"/>
    <use href="#obelisk-text" x=".42" y=".74" stroke="#6c3385" stroke-width=".32" fill="#6c3385"/>
    <use href="#obelisk-text" x=".27" y=".44" stroke="#a955c1" stroke-width=".18" fill="#a955c1"/>
    <use href="#obelisk-text" y="-.17" fill="#fff9ff"/>
    <use href="#obelisk-text" fill="url(#amethyst)"/>
    </g>"""
    for i, (x, y) in enumerate(
        [(-84, -32), (62, -35), (128, -29), (-34, 21), (99, 40)]
    ):
        art += f'<use href="#star" class="dust" fill="#efb0ff" transform="translate({x} {y}) scale(.65)" style="--phase:-{i * 0.77:.2f}s"/>'
    return art


# Reserve room above the organization labels for the floating title island.
END_TITLE_SPACE = 42


def end_sky(width, height, center_y):
    rng = random.Random(705)
    cx = width // 2
    sky = rect(0, 0, width, height + END_TITLE_SPACE, "url(#void)")
    sky += f'<ellipse cx="{cx}" cy="{center_y + END_TITLE_SPACE - 19}" rx="{cx * 1.3}" ry="235" fill="url(#dusk)"/>'
    # Break soft pools of backlight into narrow pixel clouds.
    for _ in range(width // 7):
        x = rng.randrange(width)
        y = round(rng.gauss(center_y - 36, 56))
        if y < 42:
            continue
        cloud = path(
            "M-26 0H-16V-3H-7V-6H8V-3H22V0H31V3H10V5H-9V3H-26Z",
            rng.choice(["#d38ef0", "#522780", "#bc60e1"]),
        )
        sky += f'<g transform="translate({x} {y + END_TITLE_SPACE}) scale({rng.uniform(0.6, 2.8):.1f} 1)" opacity=".075">{cloud}</g>'
    for i in range(width * height // 1160):
        x, y = rng.randrange(width), rng.randrange(height)
        color = rng.choice(["#966ab9", "#cd83f5", "#bf90ff", "#ffe5ff", "#98c3ff"])
        if i % 17 == 0:
            sky += f'<use href="#star" fill="{color}" transform="translate({x} {y}) scale({rng.choice([0.52, 0.72, 1])})" class="dust" style="--phase:-{rng.random() * 7:.2f}s"/>'
        else:
            r = rng.choice([1, 1.4, 2])
            sky += rect(x, y, r, r, color, f'opacity="{rng.uniform(0.32, 0.85):.2f}"')
    # Distant, smaller land masses at the edges of the void.
    for side in [-1, 1]:
        top = 96 if side == -1 and width > 500 else 80
        for i, y in enumerate([top, center_y - 78, center_y + 115, height - 34]):
            x = round(cx + side * cx * rng.uniform(0.84, 1.03))
            size = rng.uniform(0.68, 1.22) if width > 500 else 0.6
            outcrop = '<use href="#far-island" fill="#683d86"/>'
            if i in (0, 3):
                outcrop += path(
                    "M-19 -4v-14h-5v-9h4v6h5v8h5v-3h4v7h-9v5zM7 -5v-16h4v8h5v-15h4v19h-9v4z",
                    "#724783",
                )
            sky += f'<g transform="translate({x} {y + END_TITLE_SPACE}) scale({size:.2f})" opacity=".46">{outcrop}</g>'
    return sky


def pr_mark(merged):
    # Pixel outlines for open and merged pull requests.
    if merged:
        lines = "M3 4V13M3 4Q4 11 12 11"
        dots = [(3, 3), (3, 13), (13, 11)]
    else:
        lines = "M3 4V13M13 12V5H8L10 3M8 5L10 7"
        dots = [(3, 3), (3, 13), (13, 13)]
    art = path(lines, "none", 'stroke="currentColor" stroke-width="1.7"')
    return art + "".join(
        f'<circle cx="{x}" cy="{y}" r="1.95" fill="#211335" stroke="currentColor" stroke-width="1.6"/>'
        for x, y in dots
    )


def organization_label(org, stats, available):
    name = END_NAMES.get(org, org)
    font = min(
        19,
        max(16, int(available / skill_advance(name, 1) / len(name))),
    )
    lines = wrap(name, width=max(1, int(available / skill_advance(name, font))))
    labels = [f"{stats.get('OPEN', 0)} open", f"{stats.get('MERGED', 0)} merged"]
    count_size = min(14.5, (available - 54) / (0.62 * sum(map(len, labels))))
    stacked = count_size < 12
    if stacked:
        count_size = 13
    widths = [20 + skill_advance(t, count_size) * len(t) for t in labels]
    x = -(sum(widths) + 14) / 2
    y = 0
    art = ""
    for i, text in enumerate(labels):
        if stacked:
            x = -widths[i] / 2
        color = ("#6bf0bb", "#e3adff")[i]
        icon = f'<g color="{color}">{pr_mark(i)}</g>'
        baseline = y - (1 - i) * 18 if stacked else y
        art += group(icon, f"translate({x:.1f} {baseline - 12}) scale(.9)")
        art += skill_text(
            round(x + 20, 1), baseline, text, count_size, color, "start", 600
        )
        x += widths[i] + 14
    baseline = y - 24 - (18 if stacked else 0)
    for i, line in enumerate(reversed(lines)):
        art += skill_text(0, baseline - 21 * i, line, font, "#fff7e8", "middle", 700)
    extra = 21 * (len(lines) - 1) + (18 if stacked else 0)
    shade = f'<ellipse cy="{y - 17 - extra / 2}" rx="{available * 0.72}" ry="{52 + extra / 2}" fill="url(#shadow)"/>'
    return shade + art, extra


# Rear left/right, sides, then foreground. Turning the ring a few degrees
# avoids stacking the three pairs on horizontal lines.
RING_ANGLES = (-120, -60, -180, 0, 120, 60)


@dataclass
class EndIsland:
    x: float
    across: float
    depth: float
    scale: float
    caption: str = ""
    extra: int = 0
    y: float = 0


def end_positions(slots, counts, width):
    mobile, tablet = width == 396, width == 600
    cx = width // 2
    # Leave roughly 7% of the scene width between the hub and each side
    # island, as on desktop. Keep the outer islands uniform across rows.
    rx, ry, hub_size, island_scale = {
        396: (144, 156, 0.39, 0.575),
        600: (201, 196, 0.57, 0.70),
        860: (310, 262, 1, 0.825),
    }[width]
    columns = 2 if mobile else 3 if tablet else 4
    first_row = len(RING_ANGLES)
    overflow = math.ceil(max(0, len(slots) - first_row) / columns)

    islands = []
    for i in range(first_row + columns * overflow):
        if i < first_row:
            angle = math.radians(RING_ANGLES[i] + (4 if mobile else 6))
            across, depth = math.cos(angle), math.sin(angle)
            x = cx + rx * across
            available = 178 if mobile else 193 if tablet else 224
        else:
            across = 2 * ((i - first_row) % columns + 0.5) / columns - 1
            x = cx + cx * across
            depth = 1 - across**2
            available = min(222, width / columns - 19)

        island = EndIsland(x, across, depth, island_scale)
        org = slots[i] if i < len(slots) else None
        if org in counts:
            island.caption, island.extra = organization_label(
                org, counts[org], available
            )
        islands.append(island)

    # Reserve room for wrapped labels and stacked counts even at their largest.
    if mobile and any(p.caption for p in islands[2:4]):
        ry = 248
    ry += round(1.25 * max(p.extra for p in islands[2:first_row]))
    cy = round(150 - ry * islands[0].depth) + max(p.extra for p in islands[:2])
    for island in islands[:first_row]:
        island.y = cy + ry * island.depth

    bottom = max(p.y + 78 * p.scale for p in islands[:first_row])
    for first in range(first_row, len(islands), columns):
        row = islands[first : first + columns]
        base = bottom + 90 + max(p.extra for p in row)
        for island in row:
            island.y = base + 25 * island.depth
            bottom = max(bottom, island.y + 78 * island.scale)

    for i, island in enumerate(islands):
        if not island.caption:
            continue
        dx, dy = 0, -round(44 * island.scale) - 4
        if mobile and i < first_row:
            dx = (0.25 if i % 2 == 0 else 0.75) * width - island.x
            if i in (2, 3):
                dy = cy - 104 - island.y
        elif tablet and i in (2, 3):
            dx = 3 * island.across
        if mobile or tablet:
            # Scale the name, PR icons and counts about their shared anchor.
            # The attribute also works in viewers without CSS length division.
            scale = 0.74 if mobile else 0.85
            # Wide labels are offset to keep the two columns clear. At half
            # size this pivot brings each one back over its island's center.
            island.caption = (
                f'<g class="org-label" transform="scale({scale})" '
                f'transform-origin="{-2 * dx:.1f} 0">{island.caption}</g>'
            )
        island.caption = group(island.caption, f"translate({dx:.1f} {dy:.1f})")
    return islands, cy, rx, ry, hub_size, round(bottom + 15)


def end_orbit(cx, cy, rx, ry):
    # Distant sparks fade into the sky. Brighter clusters travel along
    # the near arc, tracing the same ellipse as the terrain.
    art = """<defs><linearGradient id="orbit-light" x1="0" y1="0" x2="0" y2="1">
    <stop stop-color="#ad73e6" stop-opacity=".48"/><stop offset=".52" stop-color="#cd8cfc" stop-opacity=".82"/><stop offset="1" stop-color="#f7caff"/>
    </linearGradient></defs>"""
    for i, (dash, weight, opacity) in enumerate(
        [("1.6 8.4", 2.2, 0.78), ("1 6 2 4 3 164", 3.3, 1)]
    ):
        art += f'<ellipse cx="{cx}" cy="{cy}" rx="{rx + i * 5}" ry="{ry + i * 5}" stroke="url(#orbit-light)" fill="none" stroke-width="{weight}" stroke-dasharray="{dash}" class="orbit" opacity="{opacity}" style="animation-duration:{38 - i * 13}s"/>'
    return art


def drifting_island(content, slot, day):
    """Give each island an independent path, shared across today's layouts."""
    name = f"island-drift-{slot}"
    rng = random.Random(f"{day}-{name}")
    # Alternate uneven peaks and troughs within the original 3px clearance.
    # End at the first peak so the easing also joins smoothly across the loop.
    pace = rng.uniform(3.2, 4.6)
    points = []
    duration = 0
    for direction in (1, -1) * 8:
        points.append((duration, direction * rng.uniform(1.4, 3)))
        duration += pace * rng.uniform(0.65, 1.35)
    points.append((duration, points[0][1]))
    phase = rng.uniform(0, duration)
    frames = "".join(
        f"{100 * t / duration:.2f}%{{transform:translateY({y:.2f}px)}}"
        for t, y in points
    )
    return (
        f"<style>@keyframes {name}{{{frames}}}</style>"
        f'<g class="drifting" style="animation:{name} {duration:.2f}s ease-in-out '
        f'-{phase:.2f}s infinite">{content}</g>'
    )


def end_world(slots, counts, mobile=False, *, tablet=False):
    width = 396 if mobile else 600 if tablet else 860
    cx = width // 2
    positions, cy, rx, ry, hub_size, height = end_positions(slots, counts, width)
    # Build a separate block projection for each bearing. Reuse this
    # small collection of meshes for any extra rows.
    variants = min(len(positions), len(END_ISLAND_SHAPES))
    meshes = island_layers(tuple((p.across, p.depth) for p in positions[:variants]))
    art = (
        end_defs()
        + responsive_label_style(width, "org-label")
        + f"<defs>{meshes}</defs>"
        + end_sky(width, height, cy)
    )
    today = date.today()
    hub = group(main_island(dragon.daily_route(today)), f"scale({hub_size})")
    hub = drifting_island(hub, "hub", today)
    layers = [
        (
            -0.5,
            f'<g transform="translate({cx} {cy})" style="--phase:-1s">{hub}</g>',
        )
    ]
    sway_scale = 0.5 if mobile else 0.6 if tablet else 1
    for i, p in enumerate(positions):
        variant = (i + 3 * (i // variants)) % variants
        terrain = f'<use href="#island-{variant}" transform="scale({p.scale:.3f})"/>'
        shade = f'<ellipse rx="{123 * p.scale:.1f}" ry="{69 * p.scale:.1f}" cy="{12 * p.scale:.1f}" fill="url(#shadow)"/>'
        island = shade + (
            p.caption + terrain if p.caption else group(terrain, motion="vacant")
        )
        # A shared camera sway moves near and distant islands in opposite
        # directions. Their vertical bobbing remains independent.
        sway = round((2 + 6 * p.depth) * sway_scale, 1)
        floating = group(drifting_island(island, i, today), motion="parallax")
        layers.append(
            (
                p.depth,
                (
                    f'<g transform="translate({p.x:.1f} {p.y:.1f})" '
                    f'style="--phase:-{i * 1.71:.2f}s;'
                    f'--start:{-sway}px;--end:{sway}px">{floating}</g>'
                ),
            )
        )
    ring = end_orbit(cx, cy, rx, ry)
    ring += "".join(artwork for _, artwork in sorted(layers, key=lambda item: item[0]))
    art += group(ring, f"translate(0 {END_TITLE_SPACE})")
    title = end_monument()
    title = (
        compact_title(title, width) if mobile or tablet else group(title, "scale(1)")
    )
    art += group(drifting_island(title, "title", today), f"translate({cx} 52)")
    return svg(
        width, height + END_TITLE_SPACE, organization_description(slots, counts), art
    )


def organization_description(slots, counts):
    names = ", ".join(
        f"{org} ({counts[org].get('OPEN', 0)} open, {counts[org].get('MERGED', 0)} merged)"
        for org in slots
        if org in counts
    )
    return "Open source: " + names if names else "Open source"


def organization_slots(previous, counts):
    # Qualify after counting every PR, so an organization's first merge
    # reveals both its open and merged totals without moving other islands.
    eligible = {org for org, stats in counts.items() if stats.get("MERGED", 0) > 0}
    slots = [org if org in eligible else None for org in previous]
    for org in sorted(eligible, key=lambda org: (-counts[org]["MERGED"], org.lower())):
        if org not in slots:
            if None in slots:
                slots[slots.index(None)] = org
            else:
                slots.append(org)
    return slots


def layer_picture(name, description, render, files):
    # GitHub moves the profile sidebar beside the README at 768px.
    layouts = [
        ("-mobile", 1, "(max-width: 556px), (min-width: 768px) and (max-width: 875px)"),
        ("-tablet", 2, "(max-width: 1150px)"),
        ("", 3, ""),
    ]
    sources = []
    for suffix, columns, media in layouts:
        filename = f"{name}{suffix}.svg"
        files[filename] = render(columns)
        if media:
            sources.append(f'<source media="{media}" srcset="assets/world/{filename}">')
    return (
        f'<picture id="{name}">'
        + "".join(sources)
        + f'<img width="100%" src="assets/world/{name}.svg" alt="{escape(description)}"></picture>'
    )


def skills_picture(sections, files):
    return layer_picture(
        "nether", skills_description(sections), lambda n: nether(sections, n), files
    )


def end_picture(slots, counts, files):
    return layer_picture(
        "end",
        organization_description(slots, counts),
        lambda n: end_world(slots, counts, mobile=n == 1, tablet=n == 2),
        files,
    )


def main():
    sections = read_skills()
    profile = query(PROFILE)
    pins = [p for p in profile["pinnedItems"]["nodes"] if not p["isPrivate"]]
    counts = contributions()
    ASSETS.mkdir(parents=True, exist_ok=True)
    slot_file = ASSETS / "slots.json"
    previous = json.loads(slot_file.read_text()) if slot_file.exists() else []
    slots = organization_slots(previous, counts)
    files = {"slots.json": json.dumps(slots, indent=2) + "\n"}
    cal = profile["contributionsCollection"]["contributionCalendar"]
    files["day-gap.svg"] = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 13 13"/>\n'
    )
    content = []
    links = []
    # Adjacent links keep the landscape continuous. A preformatted block
    # would add GitHub's code background, padding and horizontal scrollbar.
    for i, (pin, art) in enumerate(zip(pins, overworld(pins))):
        filename = f"biome-{i + 1}.svg"
        files[filename] = art
        alt = (
            ("Pinned Projects. " if i == 0 else "") + pin["name"] + " — " + BIOMES[i][0]
        )
        links.append(
            f'<a href="{escape(pin["url"])}"><img align="absbottom" width="{100 / len(pins):.6f}%" src="assets/world/{filename}" alt="{escape(alt)}"></a>'
        )
    if links:
        content.append("<div>" + "".join(links) + "</div>")
    files["mine.svg"] = cave(cal)
    files["mine-mobile.svg"] = cave(cal, True)
    content.extend(
        [
            "",
            cave_calendar.render(
                files["mine.svg"], files["mine-mobile.svg"], ASSETS / "calendar", LOGIN
            ),
        ]
    )
    if sections:
        content.extend(["", skills_picture(sections, files)])
    content.extend(["", end_picture(slots, counts, files)])
    if any(slots):
        org_links = " · ".join(
            f'<a href="https://github.com/{escape(org)}">{escape(org)}</a>'
            for org in slots
            if org
        )
        content += [
            "",
            "<details><summary>Organization links</summary>",
            "",
            "<p>" + org_links + "</p>",
            "",
            "</details>",
        ]
    for filename, value in files.items():
        (ASSETS / filename).write_text(value)
    readme = "\n".join(content) + "\n"
    Path("README.md").write_text(readme)
    Path("index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>ChandraguptSharma07 · Profile preview</title><style>body{background:#0d1117;color:#e6edf3;font:16px/1.5 system-ui;margin:24px auto;padding:0 16px;max-width:850px}img{max-width:100%;height:auto}main>picture{display:block;margin:12px 0}main>picture>img{display:block;width:100%}sub,sup{font-size:75%;line-height:0}a{color:#4493f8}</style><main>"
        + readme
        + "</main></html>\n"
    )


if __name__ == "__main__":
    main()
