#!/usr/bin/env python3
"""Generate the Jieyuan-themed (Sui's Garden of Grotesqueries) GitHub contribution pulse SVG.

Uses only the Python standard library and GitHub's native GraphQL API so the
profile README never depends on third-party Vercel card services.
"""

from __future__ import annotations

import json
import math
import os
import sys
import urllib.request
from pathlib import Path

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


def fetch_calendar(username: str, token: str) -> dict:
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": username}}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "invincibility707-jieyuan-pulse",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if "errors" in body:
        raise RuntimeError(f"GitHub GraphQL error: {body['errors']}")
    return body["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def compute_current_streak(days: list[dict]) -> int:
    if not days:
        return 0
    idx = len(days) - 1
    if days[idx]["contributionCount"] == 0 and idx > 0:
        idx -= 1
    streak = 0
    while idx >= 0 and days[idx]["contributionCount"] > 0:
        streak += 1
        idx -= 1
    return streak


def build_smooth_path(points: list[tuple[float, float]], base_y: float) -> tuple[str, str]:
    """Create a smooth monotonic-clamped cubic Bezier line & closed area path."""
    if not points:
        return "", ""
    if len(points) == 1:
        x, y = points[0]
        return f"M {x:.1f},{y:.1f}", f"M {x:.1f},{base_y:.1f} L {x:.1f},{y:.1f} L {x:.1f},{base_y:.1f} Z"

    n = len(points)
    min_y = min(p[1] for p in points)
    max_y = base_y

    tangents = [0.0] * n
    slopes = []
    for i in range(n - 1):
        dx = points[i + 1][0] - points[i][0]
        dy = points[i + 1][1] - points[i][1]
        slopes.append(dy / dx if dx else 0.0)

    tangents[0] = slopes[0]
    tangents[-1] = slopes[-1]
    for i in range(1, n - 1):
        if slopes[i - 1] * slopes[i] <= 0:
            tangents[i] = 0.0
        else:
            tangents[i] = (slopes[i - 1] + slopes[i]) * 0.5

    segs = [f"M {points[0][0]:.1f},{points[0][1]:.1f}"]
    for i in range(n - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        dx = (x1 - x0) / 3.0
        cy0 = max(min_y - 4.0, min(max_y, y0 + tangents[i] * dx))
        cy1 = max(min_y - 4.0, min(max_y, y1 - tangents[i + 1] * dx))
        segs.append(f"C {x0 + dx:.1f},{cy0:.1f} {x1 - dx:.1f},{cy1:.1f} {x1:.1f},{y1:.1f}")

    line_d = " ".join(segs)
    area_d = f"{line_d} L {points[-1][0]:.1f},{base_y:.1f} L {points[0][0]:.1f},{base_y:.1f} Z"
    return line_d, area_d


def render_svg(calendar: dict, username: str) -> str:
    all_days = [d for w in calendar["weeks"] for d in w["contributionDays"]]
    window = all_days[-31:] if len(all_days) >= 31 else all_days
    total_year = int(calendar["totalContributions"])
    total_window = sum(d["contributionCount"] for d in window)
    peak_val = max((d["contributionCount"] for d in window), default=0)
    streak = compute_current_streak(all_days)

    width, height = 900, 286
    left, right = 62, 864
    top, bottom = 86, 232
    plot_w = right - left
    plot_h = bottom - top

    y_max = max(4, int(math.ceil(max(peak_val, 1) / 4.0) * 4))
    y_ticks = [0, y_max // 4, y_max // 2, (y_max * 3) // 4, y_max]

    count = len(window)
    points: list[tuple[float, float]] = []
    for i, day in enumerate(window):
        x = left + (plot_w * i / max(1, count - 1))
        y = bottom - (day["contributionCount"] / y_max) * plot_h
        points.append((x, y))

    line_d, area_d = build_smooth_path(points, bottom)

    grid_svg = []
    for val in y_ticks:
        gy = bottom - (val / y_max) * plot_h
        stroke_op = "0.18" if val == 0 else "0.09"
        dash = "" if val == 0 else ' stroke-dasharray="4 4"'
        grid_svg.append(
            f'  <line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" '
            f'stroke="#DEC27A" stroke-opacity="{stroke_op}" stroke-width="1"{dash}/>'
        )
        grid_svg.append(
            f'  <text x="{left - 12}" y="{gy + 4:.1f}" text-anchor="end" '
            f'class="mono" font-size="11" fill="#9E9789">{val}</text>'
        )

    x_labels = []
    tick_indices = list(range(0, count, 5))
    if count - 1 not in tick_indices:
        if count - 1 - tick_indices[-1] < 3:
            tick_indices[-1] = count - 1
        else:
            tick_indices.append(count - 1)
    for idx in tick_indices:
        x, _ = points[idx]
        mmdd = window[idx]["date"][5:]
        x_labels.append(
            f'  <text x="{x:.1f}" y="{bottom + 24}" text-anchor="middle" '
            f'class="mono" font-size="10.5" fill="#A69F90">{mmdd}</text>'
        )

    nodes_svg = []
    peak_labeled = False
    for i, day in enumerate(window):
        c = day["contributionCount"]
        x, y = points[i]
        if c <= 0:
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="2.1" fill="#232B2D" stroke="#4D5B5C" stroke-width="0.8"/>'
            )
            continue

        is_peak = c == peak_val and peak_val > 0 and not peak_labeled
        if is_peak:
            peak_labeled = True
            nodes_svg.append(
                f'  <g transform="translate({x:.1f}, {y:.1f})"><circle class="node-pulse" cx="0" cy="0" r="9.5" fill="#DEC27A" fill-opacity="0.28"/></g>'
            )
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="4.8" fill="#DEC27A" stroke="#0E1315" stroke-width="1.8"/>'
            )
            nodes_svg.append(
                f'  <text x="{x:.1f}" y="{y - 12:.1f}" text-anchor="middle" '
                f'class="mono" font-size="11" font-weight="700" fill="#F3DC9B">{c}</text>'
            )
        else:
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="6.2" fill="#35C2AA" fill-opacity="0.20"/>'
            )
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3.8" fill="#35C2AA" stroke="#0E1315" stroke-width="1.5"/>'
            )
            if c >= max(4, peak_val * 0.5):
                nodes_svg.append(
                    f'  <text x="{x:.1f}" y="{y - 10:.1f}" text-anchor="middle" '
                    f'class="mono" font-size="10.5" font-weight="600" fill="#9EEBE0">{c}</text>'
                )

    range_label = f"{window[0]['date']} ~ {window[-1]['date']}" if window else ""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{username} Jieyuan Contribution Pulse">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0D1214"/>
      <stop offset="52%" stop-color="#131A1D"/>
      <stop offset="100%" stop-color="#19161A"/>
    </linearGradient>
    <linearGradient id="borderGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#35C2AA" stop-opacity="0.85"/>
      <stop offset="50%" stop-color="#DEC27A" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="#EA6A7A" stop-opacity="0.85"/>
    </linearGradient>
    <linearGradient id="lineGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#EA6A7A"/>
      <stop offset="50%" stop-color="#DEC27A"/>
      <stop offset="100%" stop-color="#35C2AA"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#35C2AA" stop-opacity="0.30"/>
      <stop offset="55%" stop-color="#DEC27A" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="#0D1214" stop-opacity="0"/>
    </linearGradient>
    <style>
      .sans {{ font-family: 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif; }}
      .mono {{ font-family: 'Cascadia Code', 'JetBrains Mono', Consolas, monospace; }}
      @keyframes pulseRing {{
        0%, 100% {{ opacity: 0.25; transform: scale(1); }}
        50% {{ opacity: 0.68; transform: scale(1.22); }}
      }}
      .node-pulse {{ transform-box: fill-box; transform-origin: center; animation: pulseRing 2.6s ease-in-out infinite; }}
    </style>
  </defs>

  <!-- Ink Scroll Card Shell -->
  <rect x="4" y="4" width="892" height="278" rx="16" fill="url(#bgGrad)" stroke="url(#borderGrad)" stroke-width="1.4"/>

  <!-- Header Strip -->
  <rect x="20" y="18" width="860" height="36" rx="9" fill="#0A0E10" stroke="#DEC27A" stroke-opacity="0.16"/>
  <rect x="30" y="25" width="22" height="22" rx="4" fill="#C93842"/>
  <text x="41" y="40" text-anchor="middle" class="sans" font-size="11.5" font-weight="700" fill="#FDF6EC">游</text>
  <text x="62" y="40.5" class="sans" font-size="13" font-weight="700" fill="#F3DC9B" letter-spacing="0.8">界园游园轨迹 · 近 30 日贡献脉冲 <tspan class="mono" font-size="11" font-weight="400" fill="#8EA7A5">// PULSE</tspan></text>

  <!-- Live Stats Pills -->
  <g transform="translate(524, 24)">
    <rect x="0" y="0" width="84" height="24" rx="7" fill="#1F1519" stroke="#EA6A7A" stroke-opacity="0.5"/>
    <text x="42" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#F8A8B3">本年: {total_year}</text>

    <rect x="92" y="0" width="82" height="24" rx="7" fill="#122222" stroke="#35C2AA" stroke-opacity="0.5"/>
    <text x="133" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#8FE8DA">30日: {total_window}</text>

    <rect x="182" y="0" width="80" height="24" rx="7" fill="#211D15" stroke="#DEC27A" stroke-opacity="0.5"/>
    <text x="222" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#F3DC9B">峰值: {peak_val}</text>

    <rect x="270" y="0" width="76" height="24" rx="7" fill="#221417" stroke="#C93842" stroke-opacity="0.55"/>
    <text x="308" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#F5B4B8">连击: {streak}d</text>
  </g>

  <!-- Grid & Y Axis -->
{chr(10).join(grid_svg)}

  <!-- Filled Area & Smooth Pulse Curve -->
  <path d="{area_d}" fill="url(#areaGrad)"/>
  <path d="{line_d}" fill="none" stroke="url(#lineGrad)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>

  <!-- Data Points -->
{chr(10).join(nodes_svg)}

  <!-- X Axis Labels -->
{chr(10).join(x_labels)}

  <!-- Subtle Footer Metadata -->
  <text x="864" y="273" text-anchor="end" class="mono" font-size="9.5" fill="#777268">JIEYUAN LIVE GRAPHQL · {range_label}</text>
</svg>
"""


def main() -> int:
    username = os.environ.get("GITHUB_REPOSITORY_OWNER") or os.environ.get("GITHUB_USER") or "invincibility707"
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist/github-activity-graph.svg")
    sample_json = os.environ.get("ACTIVITY_JSON_PATH")

    if sample_json:
        raw = json.loads(Path(sample_json).read_text(encoding="utf-8"))
        calendar = raw["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            raise SystemExit("Missing GITHUB_TOKEN environment variable")
        calendar = fetch_calendar(username, token)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_svg(calendar, username), encoding="utf-8")
    print(f"Generated {out_path} ({out_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
