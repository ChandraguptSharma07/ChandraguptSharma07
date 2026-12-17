"""Use headless Chrome at build time to measure and paint SVG geometry."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def evaluate(html):
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "scene.html"
        page.write_text(html, encoding="utf-8")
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
                page.as_uri(),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            text=True,
            timeout=60,
        )
        return json.loads(result.stdout.split("<body>", 1)[1].split("</body>", 1)[0])


def paint(layers, *, definitions="", bounds=None, quality=1):
    """Prepaint dense, static geometry at 2x. Keep animation in the parent SVG."""
    if not layers:
        return []
    # Measure one layer at a time so repeated local IDs never collide. The
    # generated images are self-contained and require no script in the README.
    payload = json.dumps([layers, definitions, bounds, quality]).replace("<", "\\u003c")
    result = evaluate(
        '<body><svg xmlns="http://www.w3.org/2000/svg"></svg><script>'
        f"const [layers, definitions, bounds, quality] = {payload};"
        """
const svg = document.querySelector('svg');
const images = layers.map(layer => {
    svg.innerHTML = '<defs>' + definitions + '</defs><g>' + layer + '</g>';
    const box = svg.lastElementChild.getBBox();
    // Leave room for strokes, clipping the linked slices at their shared edges.
    let x = Math.floor(box.x) - 2, y = Math.floor(box.y) - 2;
    let right = Math.ceil(box.x + box.width) + 2;
    let bottom = Math.ceil(box.y + box.height) + 2;
    if (bounds) {
        const [left, top, width, height] = bounds;
        x = Math.max(left, x);
        y = Math.max(top, y);
        right = Math.min(left + width, right);
        bottom = Math.min(top + height, bottom);
    }
    const w = Math.max(1, right - x), h = Math.max(1, bottom - y);
    svg.setAttribute('viewBox', [x,y,w,h].join(' '));
    svg.setAttribute('width', 2*w);
    svg.setAttribute('height', 2*h);
    const image = new Image();
    image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg.outerHTML);
    document.body.append(image);
    return {x,y,w,h,image};
});
window.onload = () => {
    document.body.textContent = JSON.stringify(images.map(({x,y,w,h,image}) => {
        if (!image.naturalWidth) return null;
        const canvas = document.createElement('canvas');
        canvas.width = 2*w;
        canvas.height = 2*h;
        canvas.getContext('2d').drawImage(image,0,0);
        return [x,y,w,h,canvas.toDataURL('image/webp', quality)];
    }));
};
</script>"""
    )
    if any(layer is None for layer in result):
        raise ValueError("Chrome could not decode an SVG terrain layer")
    return [
        f'<image x="{x}" y="{y}" width="{w}" height="{h}" href="{data}"/>'
        for x, y, w, h, data in result
    ]


class Stack:
    """Keep animated details between their original foreground and background."""

    def __init__(self):
        self.stills = []
        self.motion = []
        self.parts = []

    def append(self, markup):
        self.parts.append(markup)

    def animate(self, markup):
        self.stills.append("".join(self.parts))
        self.parts.clear()
        self.motion.append(markup)

    def render(self, *, definitions="", bounds=None, quality=1):
        stills = self.stills + ["".join(self.parts)]
        images = paint(stills, definitions=definitions, bounds=bounds, quality=quality)
        return images[0] + "".join(
            motion + layer for motion, layer in zip(self.motion, images[1:])
        )
