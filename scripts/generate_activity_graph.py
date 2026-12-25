#!/usr/bin/env python3
"""Generate a custom anime-themed GitHub contribution pulse SVG graph.

Uses only the Python standard library and GitHub's native GraphQL API so the
profile README never depends on flaky third-party Vercel card services.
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
            "User-Agent": "invincibility707-profile-pulse",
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

    # Fritsch-Carlson style tangent clamping so curves never dip below 0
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

    # Chart geometry
    width, height = 900, 286
    left, right = 62, 864
    top, bottom = 84, 232
    plot_w = right - left
    plot_h = bottom - top

    # Nice integer Y ceiling (multiple of 4)
    y_max = max(4, int(math.ceil(max(peak_val, 1) / 4.0) * 4))
    y_ticks = [0, y_max // 4, y_max // 2, (y_max * 3) // 4, y_max]

    count = len(window)
    points: list[tuple[float, float]] = []
    for i, day in enumerate(window):
        x = left + (plot_w * i / max(1, count - 1))
        y = bottom - (day["contributionCount"] / y_max) * plot_h
        points.append((x, y))

    line_d, area_d = build_smooth_path(points, bottom)

    # Grid lines & Y-axis labels
    grid_svg = []
    for val in y_ticks:
        gy = bottom - (val / y_max) * plot_h
        stroke_op = "0.14" if val == 0 else "0.08"
        dash = "" if val == 0 else ' stroke-dasharray="4 4"'
        grid_svg.append(
            f'  <line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" '
            f'stroke="#94A3B8" stroke-opacity="{stroke_op}" stroke-width="1"{dash}/>'
        )
        grid_svg.append(
            f'  <text x="{left - 12}" y="{gy + 4:.1f}" text-anchor="end" '
            f'class="mono" font-size="11" fill="#7D88A3">{val}</text>'
        )

    # X-axis date labels (every 5 days + last day)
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
            f'class="mono" font-size="10.5" fill="#8C97B3">{mmdd}</text>'
        )

    # Data nodes & callouts for notable active days
    nodes_svg = []
    peak_labeled = False
    for i, day in enumerate(window):
        c = day["contributionCount"]
        x, y = points[i]
        if c <= 0:
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="2.1" fill="#2A3248" stroke="#475569" stroke-width="0.8"/>'
            )
            continue

        is_peak = c == peak_val and peak_val > 0 and not peak_labeled
        if is_peak:
            peak_labeled = True
            nodes_svg.append(
                f'  <circle class="node-pulse" cx="{x:.1f}" cy="{y:.1f}" r="9" fill="#F6C86E" fill-opacity="0.24"/>'
            )
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="4.8" fill="#F6C86E" stroke="#0F131F" stroke-width="1.8"/>'
            )
            nodes_svg.append(
                f'  <text x="{x:.1f}" y="{y - 12:.1f}" text-anchor="middle" '
                f'class="mono" font-size="11" font-weight="700" fill="#F6C86E">{c}</text>'
            )
        else:
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="6.2" fill="#4FD1C5" fill-opacity="0.18"/>'
            )
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3.8" fill="#4FD1C5" stroke="#0F131F" stroke-width="1.5"/>'
            )
            if c >= max(4, peak_val * 0.5):
                nodes_svg.append(
                    f'  <text x="{x:.1f}" y="{y - 10:.1f}" text-anchor="middle" '
                    f'class="mono" font-size="10.5" font-weight="600" fill="#A6F4EC">{c}</text>'
                )

    range_label = f"{window[0]['date']} ~ {window[-1]['date']}" if window else ""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{username} Contribution Pulse Graph">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0E111B"/>
      <stop offset="52%" stop-color="#141929"/>
      <stop offset="100%" stop-color="#1A1628"/>
    </linearGradient>
    <linearGradient id="borderGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#E8435E" stop-opacity="0.82"/>
      <stop offset="50%" stop-color="#F6C86E" stop-opacity="0.6"/>
      <stop offset="100%" stop-color="#4FD1C5" stop-opacity="0.85"/>
    </linearGradient>
    <linearGradient id="lineGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#E8435E"/>
      <stop offset="52%" stop-color="#F6C86E"/>
      <stop offset="100%" stop-color="#4FD1C5"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#E8435E" stop-opacity="0.34"/>
      <stop offset="55%" stop-color="#4FD1C5" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="#0F131F" stop-opacity="0"/>
    </linearGradient>
    <style>
      .sans {{ font-family: 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif; }}
      .mono {{ font-family: 'Cascadia Code', 'JetBrains Mono', Consolas, monospace; }}
      @keyframes pulseRing {{
        0%, 100% {{ opacity: 0.25; transform: scale(1); }}
        50% {{ opacity: 0.65; transform: scale(1.22); }}
      }}
      .node-pulse {{ transform-box: fill-box; transform-origin: center; animation: pulseRing 2.6s ease-in-out infinite; }}
    </style>
  </defs>

  <!-- Card Shell -->
  <rect x="4" y="4" width="892" height="278" rx="16" fill="url(#bgGrad)" stroke="url(#borderGrad)" stroke-width="1.4"/>

  <!-- Header Strip -->
  <rect x="20" y="18" width="860" height="36" rx="9" fill="#0B0F1A" stroke="#FFFFFF" stroke-opacity="0.06"/>
  <text x="34" y="40.5" class="mono" font-size="12.5" font-weight="700" fill="#F6C86E" letter-spacing="0.8">✦ YOKAS&apos;S CONTRIBUTION PULSE // 近 30 日贡献脉冲</text>

  <!-- Live Stats Pills -->
  <g transform="translate(524, 24)">
    <rect x="0" y="0" width="84" height="24" rx="7" fill="#1C1422" stroke="#E8435E" stroke-opacity="0.45"/>
    <text x="42" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#FF9AA8">YEAR: {total_year}</text>

    <rect x="92" y="0" width="82" height="24" rx="7" fill="#13222A" stroke="#4FD1C5" stroke-opacity="0.45"/>
    <text x="133" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#81E6D9">30D: {total_window}</text>

    <rect x="182" y="0" width="80" height="24" rx="7" fill="#231E19" stroke="#F6C86E" stroke-opacity="0.45"/>
    <text x="222" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#FCE09B">PEAK: {peak_val}</text>

    <rect x="270" y="0" width="76" height="24" rx="7" fill="#182032" stroke="#93C5FD" stroke-opacity="0.4"/>
    <text x="308" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="#BFDBFE">连击: {streak}d</text>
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
  <text x="864" y="273" text-anchor="end" class="mono" font-size="9.5" fill="#636E87">LIVE GRAPHQL DATA · {range_label}</text>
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
