#!/usr/bin/env python3
"""Erzeugt das Strata-Tuner-Icon ohne Bildmodell oder externe Python-Pakete.

Das SVG ist die Quelle. Für das PNG wird ``rsvg-convert`` oder ImageMagick benutzt,
sofern eines dieser Programme installiert ist.
"""
from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIZE = 1024
CX, CY, RADIUS = 512, 540, 300


def point(angle: float, radius: float = RADIUS) -> tuple[float, float]:
    radians = math.radians(angle)
    return CX + radius * math.cos(radians), CY + radius * math.sin(radians)


def arc(start: float, end: float, radius: float = RADIUS) -> str:
    x1, y1 = point(start, radius)
    x2, y2 = point(end, radius)
    large = 1 if (end - start) % 360 > 180 else 0
    return f"M {x1:.2f} {y1:.2f} A {radius} {radius} 0 {large} 1 {x2:.2f} {y2:.2f}"


def line(angle: float, inner: float, outer: float, width: int, opacity: float) -> str:
    x1, y1 = point(angle, inner)
    x2, y2 = point(angle, outer)
    return (
        f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
        f'stroke="#e8f3f8" stroke-width="{width}" stroke-linecap="round" opacity="{opacity}"/>'
    )


def build_svg() -> str:
    track = arc(150, 390)
    green = arc(153, 227)
    yellow = arc(233, 307)
    red = arc(313, 387)
    ticks = []
    for index in range(13):
        angle = 150 + index * 20
        major = index % 3 == 0
        ticks.append(line(angle, 218 if major else 226, 248, 12 if major else 7, 0.82))
    needle_angle = 286
    nx, ny = point(needle_angle, 218)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 {SIZE} {SIZE}">
  <defs>
    <linearGradient id="background" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#26333f"/>
      <stop offset="0.48" stop-color="#111a24"/>
      <stop offset="1" stop-color="#080e16"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="38%" r="65%">
      <stop offset="0" stop-color="#35516a" stop-opacity=".48"/>
      <stop offset="1" stop-color="#101923" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="hub" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#f5fbff"/>
      <stop offset="0.35" stop-color="#9fb4c4"/>
      <stop offset="1" stop-color="#405466"/>
    </linearGradient>
    <filter id="shadow" x="-30%" y="-30%" width="160%" height="160%">
      <feDropShadow dx="0" dy="18" stdDeviation="22" flood-color="#000711" flood-opacity=".65"/>
    </filter>
    <filter id="softGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="14" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>
  <rect x="28" y="28" width="968" height="968" rx="220" fill="url(#background)"/>
  <rect x="28" y="28" width="968" height="968" rx="220" fill="url(#glow)"/>
  <rect x="38" y="38" width="948" height="948" rx="210" fill="none" stroke="#8ba5b8" stroke-opacity=".22" stroke-width="4"/>
  <path d="{track}" fill="none" stroke="#050a10" stroke-opacity=".7" stroke-width="94" stroke-linecap="round" transform="translate(0 16)" filter="url(#shadow)"/>
  <path d="{track}" fill="none" stroke="#293845" stroke-width="86" stroke-linecap="round"/>
  <path d="{track}" fill="none" stroke="#101923" stroke-width="66" stroke-linecap="round"/>
  <g fill="none" stroke-width="64" stroke-linecap="round" filter="url(#softGlow)">
    <path d="{green}" stroke="#35e58b"/>
    <path d="{yellow}" stroke="#ffd447"/>
    <path d="{red}" stroke="#ff5b62"/>
  </g>
  <g>{''.join(ticks)}</g>
  <path d="M 512 540 L {nx:.2f} {ny:.2f}" stroke="#050a10" stroke-width="30" stroke-linecap="round"/>
  <path d="M 512 540 L {nx:.2f} {ny:.2f}" stroke="#f4f8fb" stroke-width="18" stroke-linecap="round"/>
  <circle cx="512" cy="540" r="60" fill="#07101a"/>
  <circle cx="512" cy="540" r="52" fill="url(#hub)" stroke="#d9e8f2" stroke-width="5"/>
  <circle cx="512" cy="540" r="19" fill="#263b4d"/>
  <path d="M 350 824 Q 512 884 674 824" fill="none" stroke="#8ba5b8" stroke-opacity=".22" stroke-width="8" stroke-linecap="round"/>
</svg>
'''


def main() -> None:
    svg = ROOT / "icon.svg"
    png = ROOT / "icon.png"
    # The browser tab asks for a small picture: a 1024 px PNG costs 320 KB there for
    # nothing. ui/favicon.png (64 px) is the fallback for a browser without SVG favicons;
    # the SVG the page links is this same source file, so the two cannot drift apart.
    favicon = ROOT / "ui" / "favicon.png"
    svg.write_text(build_svg(), encoding="utf-8")
    converter = shutil.which("rsvg-convert")
    if converter:
        subprocess.run([converter, "-w", str(SIZE), "-h", str(SIZE), "-o", str(png), str(svg)], check=True)
        subprocess.run([converter, "-w", "64", "-h", "64", "-o", str(favicon), str(svg)], check=True)
    else:
        converter = shutil.which("convert") or shutil.which("magick")
        if converter:
            subprocess.run([converter, str(svg), str(png)], check=True)
            subprocess.run([converter, "-resize", "64x64", str(svg), str(favicon)], check=True)
        else:
            print(f"SVG created: {svg} (no PNG converter found)")
            return
    print(f"Icon created: {svg}, {png} and {favicon}")


if __name__ == "__main__":
    main()
