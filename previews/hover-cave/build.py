"""Build the isolated tile-hover prototype from a refreshed profile's existing SVGs."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ASSETS = ROOT / "assets/world"
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)


def measure_scene(scene, width, height):
    # The browser accounts for nested SVG viewports, transforms and text metrics.
    with tempfile.TemporaryDirectory() as tmp:
        measurement = Path(tmp) / "scene.html"
        measurement.write_text(
            "<style>*{margin:0}body>svg{width:"
            + str(width)
            + "px;height:"
            + str(height)
            + "px}</style>"
            + ET.tostring(scene, encoding="unicode")
            + """<script>
const root=document.querySelector('svg'), origin=root.getBoundingClientRect();
document.body.textContent=JSON.stringify([...root.children].map(el=>{
  const r=el.getBoundingClientRect();
  return [r.left-origin.left,r.top-origin.top,r.right-origin.left,r.bottom-origin.top];
}));
</script>"""
        )
        binary = (
            os.environ.get("CHROME_BIN")
            or shutil.which("chromium")
            or shutil.which("google-chrome")
        )
        if not binary:
            binary = str(
                next(
                    Path.home().glob(
                        ".cache/ms-playwright/chromium-*/chrome-linux64/chrome"
                    )
                )
            )
        result = subprocess.run(
            [
                binary,
                "--headless",
                "--disable-gpu",
                "--force-prefers-reduced-motion",
                "--user-data-dir=" + tmp + "/browser",
                "--dump-dom",
                measurement.as_uri(),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            text=True,
        )
        return json.loads(result.stdout.split("<body>", 1)[1].split("</body>", 1)[0])


def css_rules(css):
    depth = start = 0
    for i, c in enumerate(css):
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                yield css[start : i + 1].strip()
                start = i + 1


def cropped_scene(scene, bounds, name, x, y, w, h, left, step):
    doc = ET.Element(f"{{{NS}}}svg", viewBox=f"{x:.4f} {y:.4f} {w:.4f} {h:.4f}")
    graphics = []
    definitions = {}
    rules = []
    for node, (x0, y0, x1, y1) in zip(scene, bounds):
        tag = node.tag.split("}")[-1]
        if tag == "defs":
            definitions.update((e.get("id"), e) for e in node if e.get("id"))
            continue
        if tag == "style":
            rules.extend(css_rules(node.text or ""))
            continue
        if tag == "title":
            continue
        # Bounds for actors include the whole path swept during their motion.
        if node.find('.//*[@class="travel"]') is not None:
            x0, y0, x1, y1 = left - 56, 170, left + 3 * step + 19, 207
        elif node.find('.//*[@class="bat-flight"]') is not None:
            x0, y0, x1, y1 = x0 - 30, y0 - 18, x1 + 30, y1 + 18
        elif node.find('.//*[@class="axolotl-swim"]') is not None:
            x0, x1 = x0 - 23, x1 + 23
        elif node.find('.//*[@class="blossom-spore"]') is not None:
            y1 += 35
        if x1 >= x - 1 and x0 <= x + w + 1 and y1 >= y - 1 and y0 <= y + h + 1:
            graphics.append(node)

    defs = ET.SubElement(doc, f"{{{NS}}}defs")
    pending = list(graphics)
    used = set()
    classes = set()
    while pending:
        el = pending.pop()
        for child in el.iter():
            classes.update(child.get("class", "").split())
            for k, v in child.attrib.items():
                ids = (
                    [v[1:]]
                    if k == "href" and v.startswith("#")
                    else re.findall(r"url\(#([^)]*)\)", v)
                )
                for ref in ids:
                    if ref in definitions and ref not in used:
                        used.add(ref)
                        definition = definitions[ref]
                        defs.append(definition)
                        pending.append(definition)
    styles = [
        r for r in rules if r.startswith(".") and r[1:].split("{", 1)[0] in classes
    ]
    animations = set(re.findall(r"animation:\s*([\w-]+)", "".join(styles)))
    styles.extend(
        r
        for r in rules
        if r.startswith("@keyframes ") and r.split("{", 1)[0].split()[-1] in animations
    )
    styles.extend(r for r in rules if r.startswith("@media"))
    ET.SubElement(doc, f"{{{NS}}}style").text = "".join(styles)
    doc.extend(graphics)
    (HERE / "slices").mkdir(exist_ok=True)
    ET.ElementTree(doc).write(HERE / "slices" / (name + ".svg"), encoding="utf-8")


def layout(compact):
    filename = "mine-mobile.svg" if compact else "mine.svg"
    scene = ET.parse(ASSETS / filename).getroot()
    for child in list(scene):
        if child.get("class") == "day-hits":
            scene.remove(child)
    _, _, width, height = map(float, scene.get("viewBox").split())
    cells = defaultdict(dict)
    for g in scene.findall(".//*[@data-date]"):
        x, y, sx, sy = map(float, re.findall(r"-?\d+(?:\.\d+)?", g.get("transform")))
        cells[y][x] = (g, sx, sy)
    xs = sorted({x for row in cells.values() for x in row})
    left = xs[0]
    step = min(14, (width - left - 21) / len(xs))
    prefix = "mobile" if compact else "desktop"
    hide = "(min-width:601px)" if compact else "(max-width:600px)"

    def piece(asset, w, tooltip="", href=""):
        # The inactive layout takes up no space. No CSS or scripts in the README.
        picture = (
            f'<picture><source media="{hide}" srcset="../../assets/world/day-gap.svg" width="0" height="0">'
            f'<img align="absbottom" width="{100 * w / width:.6f}%" src="{asset}" alt="{tooltip}"></picture>'
        )
        return f'<a href="{href}" title="{tooltip}">{picture}</a>' if href else picture

    bounds = measure_scene(scene, width, height)

    def scenery(name, x, y, w, h, tooltip="", href=""):
        filename = f"{prefix}-{name}"
        cropped_scene(scene, bounds, filename, x, y, w, h, left, step)
        return piece(f"slices/{filename}.svg", w, tooltip, href)

    # Dates outside the mining rig reuse a small texture with its mortar gap.
    textures = {}
    tile_defs = {e.get("id"): e for e in scene.find(f"{{{NS}}}defs")}

    def texture(tile, sx, sy):
        if tile not in textures:
            tile_id = tile[1:]
            source = tile_defs[tile_id]
            doc = ET.Element(f"{{{NS}}}svg", viewBox=f"0 0 {step:.4f} 13.7")
            definitions = ET.SubElement(doc, f"{{{NS}}}defs")
            definitions.append(tile_defs["ore-face"])
            for use in source.iter(f"{{{NS}}}use"):
                definitions.append(tile_defs[use.get("href")[1:]])
            definitions.append(source)
            ET.SubElement(
                doc, f"{{{NS}}}rect", width=str(step), height="13.7", fill="#17232c"
            )
            ET.SubElement(doc, f"{{{NS}}}use", href=tile, transform=f"scale({sx} {sy})")
            filename = f"slices/{prefix}-{tile_id}.svg"
            ET.ElementTree(doc).write(HERE / filename, encoding="utf-8")
            textures[tile] = filename
        return textures[tile]

    bands = []
    bottom = 0
    for row_index, (y, row) in enumerate(sorted(cells.items())):
        if y - bottom > 0.01:
            bands.append(scenery(f"band-{row_index}", 0, bottom, width, y - bottom))
        row_images = [scenery(f"left-{row_index}", 0, y, left, 13.7)]
        for col, x in enumerate(xs):
            right = xs[col + 1] if col + 1 < len(xs) else left + len(xs) * step
            w = right - x
            if x not in row:
                row_images.append(scenery(f"edge-{row_index}-{col}", x, y, w, 13.7))
                continue
            g, sx, sy = row[x]
            d = date.fromisoformat(g.get("data-date"))
            count = int(g.get("data-count"))
            caption = f"{count:,} contribution{'s' if count != 1 else ''} on {d:%B} {d.day}, {d.year}"
            href = f"https://github.com/ChandraguptSharma07?tab=overview&amp;from={d}&amp;to={d}#contribution-activity"
            if 3 <= row_index <= 6 and col < 5:
                row_images.append(scenery(f"day-{d}", x, y, w, 13.7, caption, href))
            else:
                tile = g.find(f"{{{NS}}}use").get("href")
                row_images.append(piece(texture(tile, sx, sy), w, caption, href))
        end = left + len(xs) * step
        row_images.append(scenery(f"right-{row_index}", end, y, width - end, 13.7))
        bands.append("".join(row_images))
        bottom = y + 13.7
    bands.append(scenery("floor", 0, bottom, width, height - bottom))
    return "".join("<div>" + band + "</div>" for band in bands)


def main():
    mosaic = (
        "<div><sub><sup><div>"
        + layout(False)
        + layout(True)
        + "</div></sup></sub></div>"
    )
    readme = (
        (ROOT / "README.md")
        .read_text()
        .replace('="assets/world/', '="../../assets/world/')
    )
    start = readme.index("<div><sub><sup><div>")
    closing = "</div></sup></sub></div>"
    end = readme.index(closing, start) + len(closing)
    readme = readme[:start] + mosaic + readme[end:]
    (HERE / "README.md").write_text(readme)
    # Same native markup locally. Match GitHub Markdown's sub line-height and inline images.
    page = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Daily block hover · Profile preview</title><style>body{background:#0d1117;color:#e6edf3;font:16px/1.5 system-ui;margin:24px auto;padding:0 16px;max-width:850px}"
        "sub,sup{font-size:75%;line-height:0}img{max-width:100%;height:auto}pre{overflow:auto;white-space:pre}pre img{vertical-align:bottom}"
        "a{color:#4493f8}</style><main>" + readme + "</main></html>"
    )
    (HERE / "index.html").write_text(page)


if __name__ == "__main__":
    main()
