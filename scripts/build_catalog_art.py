"""Draws the demo catalogue's product images into public/static/catalog/.

    python -m scripts.build_catalog_art

The images are committed, so this only needs running again after
changing a product's `art` or `palette` in app/services/seed_data.py.
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from app.services.catalog import slugify            # noqa: E402
from app.services.seed_data import PALETTES, PRODUCTS  # noqa: E402
from scripts.product_art import write_product_images   # noqa: E402


SIZE = 1000   # px square; the largest a product picture is shown at, doubled for sharp screens


def main():
    """Draws each picture as SVG (scripts/product_art.py), then renders
    it to WebP with a headless browser. WebP is what the shop serves:
    it decodes off the main thread, where a detailed SVG is redrawn on
    it at every size. Needs the dev requirements (Playwright)."""
    import io
    import tempfile

    from PIL import Image
    from playwright.sync_api import sync_playwright

    out_dir = os.path.join(ROOT, "public", "static", "catalog")
    os.makedirs(out_dir, exist_ok=True)
    with tempfile.TemporaryDirectory() as svg_dir, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": SIZE, "height": SIZE})
        for product in PRODUCTS:
            names = write_product_images(slugify(product["name"]), product["art"], PALETTES[product["palette"]], svg_dir)
            for name in names:
                with open(os.path.join(svg_dir, name), encoding="utf-8") as fh:
                    svg = fh.read()
                page.set_content(f'<body style="margin:0">{svg}</body>')
                page.locator("svg").first.evaluate("(el, s) => { el.setAttribute('width', s); el.setAttribute('height', s); }", SIZE)
                png = page.screenshot(clip={"x": 0, "y": 0, "width": SIZE, "height": SIZE})
                target = os.path.join(out_dir, name.replace(".svg", ".webp"))
                Image.open(io.BytesIO(png)).convert("RGB").save(target, "WEBP", quality=84, method=6)
            print(f"{product['name']}: {len(names)} pictures")
        browser.close()


if __name__ == "__main__":
    os.environ.setdefault("SECRET_KEY", "not-used-by-this-script-000000000000")
    os.environ.setdefault("JWT_SECRET_KEY", "not-used-by-this-script-111111111111")
    main()
