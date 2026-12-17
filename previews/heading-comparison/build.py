"""Rebuild the local comparison page without modifying the profile.

The centered version uses the main README assets. The two earlier designs
are archived under art/original and art/left and never enter the README.
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def generate_page():
    # Keep all links and responsive <picture> elements from the original README.
    readme = (
        (ROOT / "README.md")
        .read_text()
        .replace('"assets/world/', '"../../assets/world/')
    )
    # Only this comparison needs a swappable header above individual days.
    prototype = (HERE.parent / "hover-cave" / "README.md").read_text()
    calendar = next(line for line in prototype.splitlines() if "<sub><sup>" in line)
    calendar = calendar.replace('"slices/', '"../hover-cave/slices/')
    for layout in ("desktop", "mobile"):
        name = f"{layout}-band-0.svg"
        calendar = calendar.replace(
            f"../hover-cave/slices/{name}", f"../../assets/world/calendar/{name}"
        )
    link = next(line for line in readme.splitlines() if '<picture id="mine">' in line)
    readme = readme.replace(link, calendar)
    page = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Heading comparison · ChandraguptSharma07</title>
<style>
  html{color-scheme:dark;background:#0d1117;color:#f0f6fc;font:14px/1.5 system-ui,sans-serif}
  body{margin:0;padding:20px 12px 130px}
  article{max-width:846px;padding:24px;margin:0 auto;border:1px solid #30363d;border-radius:6px}
  header{font:12px/1.5 ui-monospace,monospace;margin:0 0 16px}
  img{height:auto;max-width:100%}
  main>picture{display:block;margin:0 0 16px;line-height:0}
  main>picture>img{width:100%}
  sub,sup{font-size:75%;line-height:0}
  a{color:#58a6ff}
  @media(max-width:600px){body{padding:0 0 120px}article{border:0;padding:16px}}
</style>
<article><header>ChandraguptSharma07 / README.md</header><main>"""
    page += (
        readme
        + """</main></article>
<script src="compare.js"></script>
<script>compareHeadings(document.querySelector("main"))</script>
</html>"""
    )
    (HERE / "index.html").write_text(page)


if __name__ == "__main__":
    generate_page()
