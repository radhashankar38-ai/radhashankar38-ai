import math
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path


USERNAME = "radhashankar38-ai"


def fetch_contributions(username: str):
    """Fetch daily GitHub contribution levels (0..4) from GitHub's public calendar endpoint."""
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    html_txt = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")

    cells = re.findall(r'<td[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"[^>]*>', html_txt)
    if not cells:
        cells = [(d, l) for l, d in re.findall(r'<td[^>]*data-level="(\d)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*>', html_txt)]

    tot_m = re.search(r'(\d[\d,]*)\s+contributions?\s+in\s+the\s+last\s+year', html_txt)
    total_str = tot_m.group(1) if tot_m else "0"

    by_month = {m: [] for m in range(1, 13)}
    # Group by (year, month) first so we keep the latest occurrence of each month 1..12
    ym_map = {}
    for d_str, lvl_str in cells:
        y, m, _ = map(int, d_str.split("-"))
        ym_map.setdefault((y, m), []).append((d_str, int(lvl_str)))

    # Pick latest year-month for each calendar month 1..12
    for m in range(1, 13):
        candidates = sorted(k for k in ym_map if k[1] == m)
        if candidates:
            latest = candidates[-1]
            by_month[m] = [lvl for _, lvl in sorted(ym_map[latest])]

    return by_month, total_str


def polar(cx: float, cy: float, r: float, deg: float):
    rad = math.radians(deg)
    return cx + r * math.cos(rad), cy + r * math.sin(rad)


def wedge_path(cx: float, cy: float, r_in: float, r_out: float, a0: float, a1: float) -> str:
    x1, y1 = polar(cx, cy, r_in, a0)
    x2, y2 = polar(cx, cy, r_out, a0)
    x3, y3 = polar(cx, cy, r_out, a1)
    x4, y4 = polar(cx, cy, r_in, a1)
    return (
        f"M {x1:.2f} {y1:.2f} "
        f"L {x2:.2f} {y2:.2f} "
        f"A {r_out:.2f} {r_out:.2f} 0 0 1 {x3:.2f} {y3:.2f} "
        f"L {x4:.2f} {y4:.2f} "
        f"A {r_in:.2f} {r_in:.2f} 0 0 0 {x1:.2f} {y1:.2f} Z"
    )


def point_in_wedge(px: float, py: float, cx: float, cy: float, r_in: float, r_out: float, a0: float, a1: float) -> bool:
    dx, dy = px - cx, py - cy
    r = math.hypot(dx, dy)
    if r < r_in or r > r_out:
        return False
    ang = math.degrees(math.atan2(dy, dx))
    mid = (a0 + a1) / 2.0
    diff = (ang - mid + 180.0) % 360.0 - 180.0
    return abs(diff) <= (a1 - a0) / 2.0


def find_best_block_center(cx: float, cy: float, r_in: float, r_out: float, a0: float, a1: float, bw: float, bh: float):
    """Find the radial distance along the sector bisector that maximizes clearance for an upright (bw x bh) box."""
    mid = (a0 + a1) / 2.0
    best_r = (r_in + r_out) / 2.0
    best_margin = -1e9
    for r_try in range(int(r_in + 20), int(r_out - 20)):
        bx, by = polar(cx, cy, r_try, mid)
        # Check all 4 corners + edge midpoints against slightly inset wedge
        ok = True
        min_edge_dist = 1e9
        for sx in (-0.5, 0.0, 0.5):
            for sy in (-0.5, 0.0, 0.5):
                px = bx + sx * bw
                py = by + sy * bh
                dx, dy = px - cx, py - cy
                rr = math.hypot(dx, dy)
                ang = math.degrees(math.atan2(dy, dx))
                diff = (ang - mid + 180.0) % 360.0 - 180.0
                d_rad_in = rr - r_in
                d_rad_out = r_out - rr
                d_ang = ((a1 - a0) / 2.0 - abs(diff)) * math.pi / 180.0 * rr
                m = min(d_rad_in, d_rad_out, d_ang)
                if m < min_edge_dist:
                    min_edge_dist = m
                if m <= 0:
                    ok = False
        if ok and min_edge_dist > best_margin:
            best_margin = min_edge_dist
            best_r = r_try
    bx, by = polar(cx, cy, best_r, mid)
    return bx, by, best_margin


def build_arc_reactor_svg(by_month: dict, total_str: str) -> str:
    W = 820
    H = 820
    CX, CY = 410.0, 410.0

    # Arc Reactor Blue LED palette tuned for crisp contrast inside dark Stark sectors
    LEVEL_FILLS = {
        0: "#1E2936",   # unlit dark coil cell
        1: "#1769BA",   # low (bright cobalt blue)
        2: "#2896F3",   # medium-low (electric Stark blue)
        3: "#48C7FF",   # medium-high (bright Arc cyan-blue)
        4: "#8EF0FF",   # high (blazing Arc ice-blue)
    }

    # 1. Outer Ring & Sector Background Geometry
    sectors_svg = []
    # Grid dimensions: 6 cols x 5 rows = 30 cells + label above
    COLS, ROWS = 6, 5
    CELL = 11.2
    GAP = 2.6
    GRID_W = COLS * CELL + (COLS - 1) * GAP      # 80.2
    GRID_H = ROWS * CELL + (ROWS - 1) * GAP      # 66.4
    LABEL_H = 21.0
    BLOCK_W = GRID_W
    BLOCK_H = GRID_H + LABEL_H                   # 87.4

    R_SEC_IN = 190.0
    R_SEC_OUT = 352.0

    for m in range(1, 13):
        mid_deg = -90.0 + (m - 1) * 30.0
        a0 = mid_deg - 13.4
        a1 = mid_deg + 13.4
        outer_path = wedge_path(CX, CY, R_SEC_IN, R_SEC_OUT, a0, a1)
        inner_path = wedge_path(CX, CY, R_SEC_IN + 3.0, R_SEC_OUT - 3.0, a0 + 0.45, a1 - 0.45)

        bx, by, margin = find_best_block_center(CX, CY, R_SEC_IN + 6, R_SEC_OUT - 6, a0 + 0.6, a1 - 0.6, BLOCK_W, BLOCK_H)
        # Position label at top of block, grid right below it
        grid_x0 = bx - GRID_W / 2.0
        label_y = by - BLOCK_H / 2.0 + 13.0
        grid_y0 = label_y + 7.5

        lvls = by_month.get(m, [])
        # Pad or map up to 30 cells (if 31 days, fold day 31 max into cell 29 so no day is lost)
        cells_30 = [0] * 30
        for idx, lv in enumerate(lvls):
            if idx < 30:
                cells_30[idx] = lv
            else:
                cells_30[29] = max(cells_30[29], lv)

        # Render 5 rows x 6 cols (filling column-major or row-major; row-major looks like clean calendar rows)
        grid_rects = []
        for idx, lv in enumerate(cells_30):
            rr = idx // COLS
            cc = idx % COLS
            rx = grid_x0 + cc * (CELL + GAP)
            ry = grid_y0 + rr * (CELL + GAP)
            fill = LEVEL_FILLS.get(lv, LEVEL_FILLS[0])
            stroke = "#2D3B4D" if lv == 0 else "#A5F3FC"
            sw = "0.7" if lv == 0 else "0.6"
            glow = ' filter="url(#blueGlow)"' if lv >= 2 else ""
            grid_rects.append(
                f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{CELL}" height="{CELL}" rx="2.2" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{glow}/>'
            )

        sectors_svg.append(f'''
  <g id="sector-{m:02d}">
    <path d="{outer_path}" fill="#090E15" stroke="#5CD6FF" stroke-width="1.6" stroke-opacity="0.85"/>
    <path d="{inner_path}" fill="url(#sectorGrad)" stroke="#1E3B52" stroke-width="1"/>
    <text x="{bx:.1f}" y="{label_y:.1f}" text-anchor="middle" fill="#F1F5F9" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="16" font-weight="700" letter-spacing="0.8">{m:02d}</text>
    {"".join(grid_rects)}
  </g>''')

    # 2. Outer Rim Sector Divider Ticks (12 lines across outer cyan ring)
    outer_ticks = []
    for i in range(12):
        ang = -75.0 + i * 30.0
        x1, y1 = polar(CX, CY, 355.0, ang)
        x2, y2 = polar(CX, CY, 376.0, ang)
        outer_ticks.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#08101A" stroke-width="3.2"/>')

    # 3. Inner 10-Blade Metallic Palladium/Cyan Arc Reactor Turbine Ring (R = 114..174)
    coils_svg = []
    for i in range(10):
        mid = -90.0 + i * 36.0
        ca0 = mid - 13.5
        ca1 = mid + 13.5
        c_path = wedge_path(CX, CY, 115.0, 173.0, ca0, ca1)
        c_in = wedge_path(CX, CY, 120.0, 168.0, ca0 + 1.8, ca1 - 1.8)
        coils_svg.append(
            f'<path d="{c_path}" fill="url(#coilMetal)" stroke="#0D1926" stroke-width="2.2"/>'
            f'<path d="{c_in}" fill="url(#coilInner)" stroke="#9CE8FF" stroke-width="0.9" stroke-opacity="0.8"/>'
        )

    # 4. Inner Dashed Reticle Ticks (36 crisp cyan dashes at R=98..106)
    inner_ticks = []
    for i in range(36):
        ang = i * 10.0
        x1, y1 = polar(CX, CY, 96.0, ang)
        x2, y2 = polar(CX, CY, 105.0, ang)
        inner_ticks.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#00E5FF" stroke-width="3.2" stroke-linecap="round"/>')

    # Official GitHub Octocat Mark centered at (CX, CY) scaled nicely (~80x80 inside R=50)
    # Standard GitHub 16x16 Octocat path: M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z
    octo_scale = 5.0
    octo_tx = CX - 8 * octo_scale
    octo_ty = CY - 8 * octo_scale

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Arc Reactor GitHub Contribution Ring for {USERNAME} ({total_str} contributions)">
  <defs>
    <radialGradient id="bgAura" cx="50%" cy="50%" r="52%">
      <stop offset="0%" stop-color="#00D4FF" stop-opacity="0.28"/>
      <stop offset="48%" stop-color="#082438" stop-opacity="0.65"/>
      <stop offset="85%" stop-color="#05080F" stop-opacity="1"/>
      <stop offset="100%" stop-color="#03050A" stop-opacity="1"/>
    </radialGradient>

    <radialGradient id="sectorGrad" cx="50%" cy="50%" r="65%">
      <stop offset="0%" stop-color="#0D1924"/>
      <stop offset="100%" stop-color="#060A10"/>
    </radialGradient>

    <linearGradient id="outerRingGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#7AF2FF"/>
      <stop offset="50%" stop-color="#00C4FF"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>

    <linearGradient id="coilMetal" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#CBEFFF"/>
      <stop offset="45%" stop-color="#47B5E6"/>
      <stop offset="100%" stop-color="#173852"/>
    </linearGradient>

    <linearGradient id="coilInner" x1="0%" y1="100%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#0E2538"/>
      <stop offset="50%" stop-color="#3FB8E8"/>
      <stop offset="100%" stop-color="#E6F9FF"/>
    </linearGradient>

    <radialGradient id="coreGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="55%" stop-color="#9BEFFF"/>
      <stop offset="82%" stop-color="#00D4FF"/>
      <stop offset="100%" stop-color="#0077B6" stop-opacity="0"/>
    </radialGradient>

    <filter id="cyanBloom" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="5.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>

    <filter id="softGlow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="3.0" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>

    <filter id="blueGlow" x="-35%" y="-35%" width="170%" height="170%">
      <feGaussianBlur stdDeviation="1.6" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <!-- Deep Space Background -->
  <rect width="{W}" height="{H}" rx="20" fill="#05080F"/>
  <circle cx="{CX}" cy="{CY}" r="395" fill="url(#bgAura)"/>

  <!-- Outer Glowing Arc Reactor Plasma Ring -->
  <circle cx="{CX}" cy="{CY}" r="368" fill="none" stroke="#00D4FF" stroke-width="18" stroke-opacity="0.22" filter="url(#cyanBloom)"/>
  <circle cx="{CX}" cy="{CY}" r="366" fill="none" stroke="url(#outerRingGrad)" stroke-width="11" filter="url(#softGlow)"/>
  <circle cx="{CX}" cy="{CY}" r="366" fill="none" stroke="#C8F7FF" stroke-width="2.2" stroke-opacity="0.9"/>
  <circle cx="{CX}" cy="{CY}" r="356" fill="none" stroke="#0B1824" stroke-width="3"/>
  {"".join(outer_ticks)}

  <!-- Inner Housing Base Ring -->
  <circle cx="{CX}" cy="{CY}" r="189" fill="#070D15" stroke="#58D5FF" stroke-width="2.2" filter="url(#softGlow)"/>
  <circle cx="{CX}" cy="{CY}" r="181" fill="#09121C" stroke="#1E3A52" stroke-width="2"/>

  <!-- 12 Monthly Contribution Coil Sectors (01..12) -->
  {"".join(sectors_svg)}

  <!-- 10-Segment Metallic Palladium Arc Reactor Turbine -->
  <g>
    <circle cx="{CX}" cy="{CY}" r="176" fill="none" stroke="#7AE8FF" stroke-width="1.6" stroke-opacity="0.8"/>
    {"".join(coils_svg)}
    <circle cx="{CX}" cy="{CY}" r="113" fill="#060D16" stroke="#7AE8FF" stroke-width="1.8"/>
  </g>

  <!-- Slowly Rotating Inner Tick Reticle -->
  <g filter="url(#softGlow)">
    {"".join(inner_ticks)}
    <animateTransform attributeName="transform" type="rotate" from="0 {CX} {CY}" to="360 {CX} {CY}" dur="45s" repeatCount="indefinite"/>
  </g>

  <!-- Center Glowing Core & GitHub Octocat -->
  <circle cx="{CX}" cy="{CY}" r="90" fill="url(#coreGlow)">
    <animate attributeName="r" values="88;93;88" dur="3.5s" repeatCount="indefinite"/>
  </circle>
  <circle cx="{CX}" cy="{CY}" r="74" fill="#060D16" stroke="#5CE1FF" stroke-width="3" filter="url(#softGlow)"/>
  <circle cx="{CX}" cy="{CY}" r="66" fill="#00D4FF" fill-opacity="0.16"/>
  <circle cx="{CX}" cy="{CY}" r="53" fill="#04080F" stroke="#BDF2FF" stroke-width="1.8"/>

  <!-- White GitHub Octocat Silhouette -->
  <g transform="translate({octo_tx:.1f},{octo_ty:.1f}) scale({octo_scale})">
    <path fill="#FFFFFF" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/>
  </g>

  <!-- Orbiting Arc Reactor Energy Node at Outer Rim (starts at 12 o'clock) -->
  <g>
    <circle cx="{CX}" cy="{CY - 366:.1f}" r="11" fill="#00E5FF" fill-opacity="0.55" filter="url(#cyanBloom)"/>
    <circle cx="{CX}" cy="{CY - 366:.1f}" r="5.5" fill="#FFFFFF"/>
    <animateTransform attributeName="transform" type="rotate" from="0 {CX} {CY}" to="360 {CX} {CY}" dur="18s" repeatCount="indefinite"/>
  </g>
</svg>
'''
    return svg


def main():
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("arc-reactor.svg")
    by_month, total_str = fetch_contributions(USERNAME)
    svg = build_arc_reactor_svg(by_month, total_str)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"Generated {out_path} ({len(svg)} bytes, total={total_str})")


if __name__ == "__main__":
    main()
