#!/usr/bin/env python3
"""Generate a circular, month-by-month GitHub contribution Arc Reactor SVG.

Requires Python 3.10+ and a GitHub token with read:user scope.
No third-party packages are required.
"""

from __future__ import annotations

import calendar
import html
import json
import os
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

GRAPHQL_URL = "https://api.github.com/graphql"
OUTPUT = Path("assets/arc-reactor.svg")

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
  }
}
"""

MONTHS = list(calendar.month_abbr)


def month_start_offset(year: int, month: int, offset: int) -> tuple[int, int]:
    """Return (year, month) offset calendar months from the supplied month."""
    index = year * 12 + (month - 1) + offset
    return index // 12, index % 12 + 1


def fetch_contributions(username: str, token: str) -> tuple[dict[str, dict[str, Any]], int, date, date]:
    today = datetime.now(timezone.utc).date()
    start_year, start_month = month_start_offset(today.year, today.month, -11)
    start_date = date(start_year, start_month, 1)
    now = datetime.now(timezone.utc)

    variables = {
        "login": username,
        "from": datetime.combine(start_date, time.min, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
        "to": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    payload = json.dumps({"query": QUERY, "variables": variables}).encode("utf-8")
    request = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "User-Agent": "arc-reactor-profile-readme",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL returned HTTP {exc.code}: {body[:700]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach GitHub GraphQL: {exc.reason}") from exc

    if result.get("errors"):
        messages = "; ".join(item.get("message", "Unknown GraphQL error") for item in result["errors"])
        raise RuntimeError(f"GitHub GraphQL error: {messages}")

    user = (result.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user '{username}' was not found or is not accessible.")

    calendar_data = user["contributionsCollection"]["contributionCalendar"]
    days: dict[str, dict[str, Any]] = {}
    for week in calendar_data.get("weeks", []):
        for item in week.get("contributionDays", []):
            days[item["date"]] = item

    # Ensure every day in the requested 12-calendar-month period exists.
    cursor = start_date
    while cursor <= today:
        key = cursor.isoformat()
        days.setdefault(key, {
            "date": key,
            "contributionCount": 0,
            "contributionLevel": "NONE",
        })
        cursor = date.fromordinal(cursor.toordinal() + 1)

    # The calendar total is the authoritative sum for the exact queried range.
    total = sum(int(item.get("contributionCount", 0)) for key, item in days.items()
                if start_date.isoformat() <= key <= today.isoformat())
    return days, total, start_date, today


def contribution_color(day: dict[str, Any]) -> tuple[str, str]:
    count = int(day.get("contributionCount", 0))
    level = day.get("contributionLevel", "NONE")
    palette = {
        "NONE": ("#07131a", "#16303a"),
        "FIRST_QUARTILE": ("#07543f", "#0b8060"),
        "SECOND_QUARTILE": ("#078c58", "#10bd70"),
        "THIRD_QUARTILE": ("#17c978", "#43f59b"),
        "FOURTH_QUARTILE": ("#63ffad", "#a2ffd1"),
    }
    if count <= 0:
        return palette["NONE"]
    return palette.get(level, palette["FIRST_QUARTILE"])


def polar(cx: float, cy: float, radius: float, angle_deg: float) -> tuple[float, float]:
    import math
    angle = math.radians(angle_deg)
    return cx + radius * math.cos(angle), cy + radius * math.sin(angle)


def annular_sector(cx: float, cy: float, inner: float, outer: float,
                   start_deg: float, end_deg: float) -> str:
    x1, y1 = polar(cx, cy, outer, start_deg)
    x2, y2 = polar(cx, cy, outer, end_deg)
    x3, y3 = polar(cx, cy, inner, end_deg)
    x4, y4 = polar(cx, cy, inner, start_deg)
    return (
        f"M {x1:.2f} {y1:.2f} A {outer} {outer} 0 0 1 {x2:.2f} {y2:.2f} "
        f"L {x3:.2f} {y3:.2f} A {inner} {inner} 0 0 0 {x4:.2f} {y4:.2f} Z"
    )


def render_svg(username: str, days: dict[str, dict[str, Any]], total: int,
               start_date: date, end_date: date) -> str:
    import math

    width, height = 1400, 1500
    cx = cy = 700
    parts: list[str] = []
    active_days = sum(1 for item in days.values() if int(item.get("contributionCount", 0)) > 0)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    safe_user = html.escape(username)

    parts.append(f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"
 viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{safe_user}'s live GitHub Arc Reactor contribution tracker</title>
<desc id="desc">A circular twelve-month contribution tracker. Each radial month sector contains one square per calendar day. Brighter green squares indicate more GitHub contributions.</desc>
<defs>
  <radialGradient id="background"><stop offset="0" stop-color="#071b27"/><stop offset=".58" stop-color="#030a10"/><stop offset="1" stop-color="#010306"/></radialGradient>
  <radialGradient id="core"><stop offset="0" stop-color="#ffffff"/><stop offset=".35" stop-color="#b9f7ff"/><stop offset=".72" stop-color="#36d9ff"/><stop offset="1" stop-color="#0878ad"/></radialGradient>
  <linearGradient id="metal" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#35566a"/><stop offset=".24" stop-color="#101f2b"/><stop offset=".52" stop-color="#426579"/><stop offset=".76" stop-color="#0b1721"/><stop offset="1" stop-color="#243e50"/></linearGradient>
  <linearGradient id="blue" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8af4ff"/><stop offset=".45" stop-color="#10bdf8"/><stop offset="1" stop-color="#0874b5"/></linearGradient>
  <filter id="glow" x="-80%" y="-80%" width="260%" height="260%"><feGaussianBlur stdDeviation="7" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  <filter id="softGlow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>
<rect width="1400" height="1500" fill="url(#background)"/>
<circle cx="700" cy="700" r="595" fill="none" stroke="#09283a" stroke-width="1" opacity=".55"/>
<circle cx="700" cy="700" r="575" fill="none" stroke="#0b5272" stroke-width="2" opacity=".45"/>
<path d="M 130 112 H 1270" stroke="#0a719c" stroke-width="2" opacity=".65"/>
<text x="700" y="55" fill="#80eaff" font-family="monospace" font-size="22" letter-spacing="7" text-anchor="middle">ARC REACTOR // DEVELOPER ACTIVITY</text>
<text x="700" y="88" fill="#527d91" font-family="monospace" font-size="13" letter-spacing="3" text-anchor="middle">LIVE CONTRIBUTION MATRIX • {safe_user.upper()}</text>
''')

    # Twelve equal radial month sectors, oldest month at 12 o'clock.
    for index in range(12):
        year, month = month_start_offset(start_date.year, start_date.month, index)
        month_date = date(year, month, 1)
        center_angle = -90 + index * 30
        start_angle = center_angle - 13.6
        end_angle = center_angle + 13.6
        path = annular_sector(cx, cy, 270, 505, start_angle, end_angle)
        parts.append(
            f'<path d="{path}" fill="#06131d" stroke="#1b6688" stroke-width="2" opacity=".96"/>'
        )
        inner_path = annular_sector(cx, cy, 280, 494, start_angle + .55, end_angle - .55)
        parts.append(f'<path d="{inner_path}" fill="none" stroke="#1b3544" stroke-width="1" opacity=".9"/>')

        # 6 weekly columns x 7 weekday rows: one tile for every date and a
        # subdued empty placeholder for days outside the month.
        first_weekday, days_in_month = calendar.monthrange(year, month)  # Monday=0
        month_days: dict[tuple[int, int], dict[str, Any]] = {}
        for day_num in range(1, days_in_month + 1):
            day_date = date(year, month, day_num)
            week_col = (first_weekday + day_num - 1) // 7
            weekday_row = day_date.weekday()
            if day_date <= end_date:
                month_days[(week_col, weekday_row)] = days.get(day_date.isoformat(), {
                    "date": day_date.isoformat(), "contributionCount": 0, "contributionLevel": "NONE"
                })

        for week_col in range(6):
            for weekday_row in range(7):
                cell = month_days.get((week_col, weekday_row))
                if cell is None:
                    # Blank calendar position, intentionally dimmer than a no-activity day.
                    angle = center_angle + (week_col - 2.5) * 4.35
                    radius = 324 + weekday_row * 22.5
                    x, y = polar(cx, cy, radius, angle)
                    parts.append(
                        f'<rect x="{x-7:.2f}" y="{y-7:.2f}" width="14" height="14" rx="3" '
                        'fill="#061018" stroke="#112633" stroke-width="1" opacity=".48"/>'
                    )
                    continue
                angle = center_angle + (week_col - 2.5) * 4.35
                radius = 324 + weekday_row * 22.5
                x, y = polar(cx, cy, radius, angle)
                fill, stroke = contribution_color(cell)
                count = int(cell.get("contributionCount", 0))
                day_label = cell.get("date", "")
                label = f'{day_label}: {count} contribution' + ('' if count == 1 else 's')
                glow = ' filter="url(#softGlow)"' if count >= 4 else ''
                parts.append(
                    f'<g{glow}><title>{html.escape(label)}</title>'
                    f'<rect x="{x-7.5:.2f}" y="{y-7.5:.2f}" width="15" height="15" rx="3.2" '
                    f'fill="{fill}" stroke="{stroke}" stroke-width="1"/></g>'
                )

        # Month label sits just outside its own sector.
        label_x, label_y = polar(cx, cy, 548, center_angle)
        year_label_y = label_y + (15 if math.sin(math.radians(center_angle)) < .3 else 17)
        parts.append(
            f'<text x="{label_x:.2f}" y="{label_y:.2f}" fill="#9cecff" '
            'font-family="monospace" font-size="20" font-weight="bold" '
            f'text-anchor="middle" dominant-baseline="middle">{MONTHS[month].upper()}</text>'
        )
        parts.append(
            f'<text x="{label_x:.2f}" y="{year_label_y:.2f}" fill="#47768c" '
            'font-family="monospace" font-size="10" letter-spacing="1" '
            f'text-anchor="middle">{year}</text>'
        )

    # Reactor core, metallic rings and eight luminous radial fins.
    parts.append('''
<circle cx="700" cy="700" r="266" fill="#02070b" stroke="#0a3146" stroke-width="12"/>
<circle cx="700" cy="700" r="254" fill="url(#metal)" stroke="#2186b2" stroke-width="3"/>
<circle cx="700" cy="700" r="232" fill="#06121b" stroke="#36cfff" stroke-width="5" filter="url(#softGlow)"/>
''')
    for angle in range(0, 360, 45):
        parts.append(
            f'<g transform="rotate({angle} 700 700)">'
            '<rect x="680" y="455" width="40" height="70" rx="9" fill="url(#metal)" stroke="#39d9ff" stroke-width="3" filter="url(#softGlow)"/>'
            '<rect x="691" y="463" width="18" height="47" rx="6" fill="url(#blue)" opacity=".95"/>'
            '</g>'
        )
    parts.append('''
<circle cx="700" cy="700" r="196" fill="#061723" stroke="#0f87b7" stroke-width="8"/>
<circle cx="700" cy="700" r="177" fill="url(#core)" stroke="#a8f5ff" stroke-width="4" filter="url(#glow)"/>
<circle cx="700" cy="700" r="157" fill="#07131c" stroke="#39d8ff" stroke-width="3"/>
<circle cx="700" cy="700" r="146" fill="url(#core)" opacity=".96"/>
<circle cx="700" cy="700" r="126" fill="#e8fdff" opacity=".94"/>
<text x="700" y="638" fill="#0a5578" font-family="monospace" font-size="15" letter-spacing="4" text-anchor="middle">GITHUB</text>
<text x="700" y="704" fill="#06263a" font-family="monospace" font-size="58" font-weight="bold" text-anchor="middle">'''+str(total)+'''</text>
<text x="700" y="735" fill="#075273" font-family="monospace" font-size="15" letter-spacing="3" text-anchor="middle">CONTRIBUTIONS</text>
<path d="M 620 763 H 780" stroke="#0a6387" stroke-width="2" opacity=".8"/>
<text x="700" y="788" fill="#0a5578" font-family="monospace" font-size="12" letter-spacing="2" text-anchor="middle">LAST 12 MONTHS</text>
''')

    # Footer telemetry panel and contribution intensity key.
    parts.append(f'''
<path d="M 170 1320 H 1230 L 1260 1353 L 1230 1386 H 170 L 140 1353 Z" fill="#06131d" stroke="#14749a" stroke-width="2"/>
<text x="310" y="1360" fill="#80eaff" font-family="monospace" font-size="18" letter-spacing="1" text-anchor="middle">ACTIVE DAYS  {active_days}</text>
<text x="665" y="1360" fill="#80eaff" font-family="monospace" font-size="18" letter-spacing="1" text-anchor="middle">TOTAL  {total}</text>
<text x="930" y="1360" fill="#80eaff" font-family="monospace" font-size="15" text-anchor="middle">LESS</text>
<rect x="970" y="1344" width="15" height="15" rx="3" fill="#07131a" stroke="#16303a"/>
<rect x="991" y="1344" width="15" height="15" rx="3" fill="#07543f"/>
<rect x="1012" y="1344" width="15" height="15" rx="3" fill="#078c58"/>
<rect x="1033" y="1344" width="15" height="15" rx="3" fill="#43f59b"/>
<text x="1070" y="1360" fill="#80eaff" font-family="monospace" font-size="15" text-anchor="start">MORE</text>
<text x="700" y="1450" fill="#47768c" font-family="monospace" font-size="12" letter-spacing="2" text-anchor="middle">SYNCED {stamp} • SOURCE: GITHUB CONTRIBUTION CALENDAR</text>
</svg>''')
    return "\n".join(parts)


def main() -> int:
    username = os.environ.get("GITHUB_USERNAME") or os.environ.get("GITHUB_REPOSITORY_OWNER")
    token = os.environ.get("CONTRIBUTIONS_TOKEN")
    if not username:
        print("ERROR: Set GITHUB_USERNAME or run inside GitHub Actions.", file=sys.stderr)
        return 2
    if not token:
        print("ERROR: Set the CONTRIBUTIONS_TOKEN environment variable.", file=sys.stderr)
        return 2

    try:
        days, total, start_date, end_date = fetch_contributions(username, token)
        svg = render_svg(username, days, total, start_date, end_date)
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(svg, encoding="utf-8")
        print(f"Generated {OUTPUT} for @{username}: {total} contributions from {start_date} to {end_date}.")
        return 0
    except Exception as exc:  # show a useful GitHub Actions log on failure
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
