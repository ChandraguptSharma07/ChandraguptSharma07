"""Build the Ender Dragon's flight once for all three README layouts."""

import itertools
import json
import math
import random
from bisect import bisect_right
from pathlib import Path

if __package__:
    from . import svg_layers
else:
    import svg_layers

# Eight full crystal bobs. Both ends of every healing beam line up on wrap.
LAP = 24.8
COLS, ROWS = 24, 20
FRAMES = COLS * ROWS
WIDTH, HEIGHT = 160, 144


def daily_route(day):
    """Shuffle the six possible gap combinations without repeating yesterday's."""

    def order(cycle):
        variants = list(range(6))
        random.Random(cycle).shuffle(variants)
        return variants

    cycle, offset = divmod(day.toordinal(), 6)
    variants = order(cycle)
    if variants[0] == order(cycle - 1)[-1]:
        variants[0], variants[1] = variants[1], variants[0]
    return variants[offset]


def route(seed):
    """A periodic spline in blocks, with X across the screen and Z toward us."""
    # Reuse each route's poses so the repo doesn't grow by a new sheet per day.
    rng = random.Random(seed)
    east, west = ((22, -2), (-2, -25), (22, -25))[seed % 3]
    front = (-21, 2)[seed % 2]
    knots = [
        (26, 48, 32),
        (5, 71, 68),
        (-20, 58, 57),
        (-23, 33, 23),
        (-25, 12, 15),
        (-7, 0, 20),
        (east - 4, -15, 29),
        (east, -35, 26),
        (east, -55, 28),
        ((east + west) / 2, -76, 26),
        (west, -54, 20),
        (west, -34, 18),
        (west + 6, -14, 21),
        (7, 2, 16),
        (23, 17, 19),
        (27, 33, 24),
        (20, 56, 45),
        (-5, 62, 61),
        (-29, 48, 59),
        (-36, 20, 46),
        (-28, -5, 32),
        (-18, -22, 26),
        (-2, -39, 21),
        (14, -61, 16),
        (29, -48, 30),
        (24, -32, 26),
        (9, -17, 20),
        (front - 4, 0, 16),
        (front, 17, 24),
        (12, 22, 35),
        (28, 30, 36),
    ]
    knots = [
        (x + rng.uniform(-1.3, 1.3), z + rng.uniform(-1.6, 1.6), h + rng.uniform(-2, 2))
        for x, z, h in knots
    ]

    def point(t):
        u = t * len(knots)
        i = math.floor(u)
        f = u - i
        weights = (
            (1 - f) ** 3,
            4 - 6 * f**2 + 3 * f**3,
            4 - 6 * (1 - f) ** 2 + 3 * (1 - f) ** 3,
            f**3,
        )
        section = [knots[j % len(knots)] for j in range(i - 1, i + 3)]
        return tuple(
            sum(x * w for x, w in zip(axis, weights)) / 6 for axis in zip(*section)
        )

    # Redistribute samples along the curve to keep the diving passes fluid.
    path = [point(i / FRAMES) for i in range(FRAMES + 1)]
    lengths = [0.0]
    for a, b in itertools.pairwise(path):
        lengths.append(lengths[-1] + math.dist(a, b) ** 0.65)
    samples = []
    for i in range(FRAMES):
        length = i * lengths[-1] / FRAMES
        j = bisect_right(lengths, length) - 1
        f = (length - lengths[j]) / (lengths[j + 1] - lengths[j])
        samples.append(point((j + f) / FRAMES))
    return samples


def nearest(point, crystals, yaw):
    """Minecraft checks a 32-block box on world axes, then Euclidean distance."""
    x, z, h = point
    nearby = []
    for i, (cx, cz, ch) in enumerate(crystals):
        dx, dz, dh = cx - x, cz - z, ch - h
        wx = dx * math.cos(yaw) + dz * math.sin(yaw)
        wz = dz * math.cos(yaw) - dx * math.sin(yaw)
        if max(abs(wx), abs(wz), abs(dh)) <= 32:
            nearby.append((math.hypot(dx, dz, dh), i))
    return min(nearby)[1] if nearby else None


def poses(points, crystals):
    """Steer along the tangent, banking into bends and folding at tight gaps."""

    def direction(i):
        before, after = points[i - 5], points[(i + 5) % FRAMES]
        dx, dz, dh = (b - a for a, b in zip(before, after))
        return math.atan2(-dz, -dx), math.atan2(dh, math.hypot(dx, dz))

    headings = [direction(i) for i in range(FRAMES)]
    for i, (x, z, h) in enumerate(points):
        angle, slope = headings[i]
        turn = math.remainder(
            headings[(i + 6) % FRAMES][0] - headings[i - 6][0], math.tau
        )
        gap = min(math.hypot(x - u, z - v, max(0, h - y)) for u, v, y in crystals)
        fold = min(1, max(0, (19 - gap) / 11))
        t = math.tau * i / FRAMES
        beat = 16 * t + 0.38 * math.sin(5 * t) + 0.4
        yield angle, 0.47 * slope, math.tanh(turn), beat, fold * fold * (3 - 2 * fold)


def sprite_sheet(angles):
    # Render the articulated model at build time. No JavaScript runs on GitHub.
    model = Path(__file__).with_name("ender_dragon.js").read_text()
    result = svg_layers.evaluate(
        "<body><script>"
        + model
        + f"""
try {{
    const sheet = dragonSheet({COLS},{ROWS},{WIDTH},{HEIGHT},{json.dumps(angles)});
    document.body.textContent = JSON.stringify({{sheet}});
}} catch (error) {{
    document.body.textContent = JSON.stringify({{error: error.message}});
}}
</script>"""
    )
    if "error" in result:
        raise RuntimeError(result["error"])
    return result["sheet"]


def healing_beam():
    # The flecks move from the wide crystal end of the beam toward the chest.
    # Each dash pattern adds up to 16, so a 16px shift is a seamless cycle.
    art = """<linearGradient id="transfer" gradientUnits="userSpaceOnUse" x2="64">
<stop stop-color="#aba3c5" stop-opacity=".23"/>
<stop offset=".52" stop-color="#cbd2de" stop-opacity=".83"/>
<stop offset="1" stop-color="#fff"/>
</linearGradient><clipPath id="taper"><path d="M0 -1L64 -5V5L0 1Z"/></clipPath>
<g id="healing" clip-path="url(#taper)" stroke="url(#transfer)" stroke-width="1.7">
<path d="M0 -5L64 -5V5L0 5Z" fill="url(#transfer)" stroke="none" opacity=".14"/>"""
    rng = random.Random(48)
    for i in range(7):
        stops = [0, *sorted(rng.sample(range(1, 16), 7)), 16]
        pattern = " ".join(str(b - a) for a, b in itertools.pairwise(stops))
        art += f'<path d="M0 {(i - 3) * 1.48:.2f}h64" stroke-dasharray="{pattern}"/>'
    return art + "</g>"


def healing_strength(sources):
    # Only show a link that lasts for at least one half-second healing tick.
    # The flanking copies treat a connection across the loop as one interval.
    power = []
    for source, run in itertools.groupby(sources * 3):
        count = len(list(run))
        if source is None or count * LAP / FRAMES < 0.5:
            power.extend([0] * count)
        else:
            power.extend(min(i, count - i - 1, 3) / 3 for i in range(count))
    return power[FRAMES : 2 * FRAMES]


def beam_motion(screen, sources, tips):
    """Aim at one crystal. Cut between sources without sweeping across the sky."""
    frames = []
    strength = healing_strength(sources)
    angle = 0
    for i in range(FRAMES + 1):
        j = i % FRAMES
        source = sources[j]
        if source is None:
            frames.append("opacity:0")
            continue
        cx, cy = tips[source]
        # Match the 1.55s alternating bob and phase of this crystal in its cap.
        cy -= 0.68 * 3 * math.cos(math.pi * (j * LAP / FRAMES + source * 0.89) / 1.55)
        x, y = screen[j]
        dx, dy = cx - x, cy - y
        angle += math.remainder(math.atan2(dy, dx) - angle, math.tau)
        length = math.hypot(dx, dy)
        frames.append(
            f"opacity:{strength[j]:.2f};transform:translate({x:.2f}px,{y:.2f}px) rotate({angle:.5f}rad) scaleX({length / 64:.4f})"
        )
    return frames


def keyframes(name, poses, stride=1):
    steps = "".join(
        f"{100 * i / FRAMES:.4f}%{{{poses[i]}}}" for i in range(0, FRAMES + 1, stride)
    )
    return f"@keyframes {name}{{{steps}}}"


def depth_layers(points, ground_scale):
    """Interleave the same moving sprite with the five rows of pillars."""
    # Split at the actual depth of a row, never at a screen-space Y position.
    # The two opposite spikes at each depth are at most four blocks apart.
    cuts = [-40, -25, 0, 25, 40]
    sides = [bisect_right(cuts, p[1]) for p in points]
    css, layers = "", []
    for index, z in enumerate((-50, -32, -12, 12, 32, 50)):
        changes = "".join(
            f"{100 * i / FRAMES:.4f}%{{opacity:{int(side == index)}}}"
            for i, side in enumerate(sides)
            if i == 0 or (side != sides[i - 1] and index in (side, sides[i - 1]))
        )
        css += f"@keyframes plane{index}{{{changes}}}"
        layers.append(
            (
                z * ground_scale,
                (
                    f'<use class="flight-plane" href="#flyby" opacity="{int(sides[0] == index)}" '
                    f'style="animation:plane{index} {LAP}s steps(1) infinite"/>'
                ),
            )
        )
    return css, layers


def flight(crystals, seed, block, yaw, pitch):
    points = route(seed)
    angles = list(poses(points, crystals))
    sheet = sprite_sheet(angles)
    ground_scale = block * math.sin(pitch)
    rise = block * math.cos(pitch)
    tips = [(x * block, z * ground_scale - h * rise) for x, z, h in crystals]
    screen, sources, motion, shadows = [], [], [], []
    for (x, z, h), (_, _, _, beat, fold) in zip(points, angles):
        u = x * block
        v = z * ground_scale - h * rise - 2 * math.sin(beat - 1.4) * (1 - fold)
        size = 0.97 + 0.0022 * z
        screen.append((u, v))
        sources.append(nearest((x, z, h), crystals, yaw))
        motion.append(f"transform:translate({u:.2f}px,{v:.2f}px) scale({size:.4f})")
        opacity = max(0, min(1, (52 - math.hypot(x, z)) / 11)) * (1 - h / 80)
        shadows.append(
            f"transform:translate({u:.2f}px,{z * ground_scale - 5:.2f}px) scaleX({1 - 0.42 * fold:.2f});opacity:{opacity:.2f}"
        )

    beam = beam_motion(screen, sources, tips)
    planes, layers = depth_layers(points, ground_scale)
    css = f"""<style>
.dragon-flight{{{motion[0]};animation:dragonFlight {LAP}s linear infinite}}
.flight-shadow{{{shadows[0]};animation:flightShadow {LAP}s linear infinite}}
.dragon-beam{{{beam[0]};animation:heal {LAP}s linear infinite}}
#healing{{animation:flow .5s linear infinite}}
.dragon-row{{animation:dragonRow {LAP}s steps({ROWS}) infinite}}
.dragon-col{{animation:dragonCol {LAP / ROWS:g}s steps({COLS}) infinite}}
@keyframes flow{{to{{stroke-dashoffset:16}}}}
@keyframes dragonRow{{to{{transform:translateY(-{ROWS * HEIGHT}px)}}}}
@keyframes dragonCol{{to{{transform:translateX(-{COLS * WIDTH}px)}}}}
{keyframes("dragonFlight", motion + [motion[0]], 2)}
{keyframes("flightShadow", shadows + [shadows[0]], 3)}
{keyframes("heal", beam)}
{planes}
</style>"""
    defs = f"""<defs>
<image id="flight-sheet" width="{COLS * WIDTH}" height="{ROWS * HEIGHT}" href="{sheet}"/>
{healing_beam()}
<g id="flyby">
<use class="dragon-beam" href="#healing"/>
<g class="dragon-flight">
<svg x="{-WIDTH // 2}" y="{-HEIGHT // 2}" width="{WIDTH}" height="{HEIGHT}" overflow="hidden">
<g class="dragon-row"><g class="dragon-col"><use href="#flight-sheet"/></g></g>
</svg>
</g>
</g></defs>"""
    return (
        defs
        + css
        + '<ellipse class="flight-shadow" rx="35" ry="10" fill="url(#shadow)"/>',
        layers,
    )
