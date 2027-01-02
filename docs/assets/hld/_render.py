"""Render an HLD SVG -> PNG at 2x via Playwright chromium.

Usage: python _render.py [basename]   (default: agentfortress-hld)
"""

import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(__file__)
BASE = sys.argv[1] if len(sys.argv) > 1 else "agentfortress-hld"
SVG = os.path.join(HERE, f"{BASE}.svg")
PNG = os.path.join(HERE, f"{BASE}.png")


def main():
    svg = open(SVG, encoding="utf-8").read()
    html = f'<!doctype html><html><head><meta charset="utf-8"><style>*{{margin:0;padding:0}}</style></head><body>{svg}</body></html>'
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(device_scale_factor=2)
        pg.set_content(html)
        el = pg.query_selector("svg")
        el.screenshot(path=PNG)
        b.close()
    print("wrote", PNG)


if __name__ == "__main__":
    main()
