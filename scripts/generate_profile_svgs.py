#!/usr/bin/env python3
"""Generate dual-theme (Light Rice-Paper & Dark Ink-Night) Jieyuan GitHub profile SVGs.

Outputs into <out_dir>:
  - github-telemetry-light.svg
  - github-telemetry-dark.svg
  - github-activity-graph-light.svg
  - github-activity-graph-dark.svg

Uses only the Python 3 standard library + GitHub's native GraphQL API so the
profile stays 100% real, auto-updated daily, and independent of third-party APIs.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import sys
import urllib.request
from pathlib import Path

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    followers {
      totalCount
    }
    contributionsCollection {
      totalCommitContributions
      totalRepositoryContributions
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
    repositories(
      first: 100
      ownerAffiliations: OWNER
      privacy: PUBLIC
      orderBy: { field: PUSHED_AT, direction: DESC }
    ) {
      totalCount
      nodes {
        name
        isFork
        pushedAt
        stargazerCount
        forkCount
        languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""

THEMES = {
    "dark": {
        "bg1": "#0D1214",
        "bg2": "#131A1D",
        "bg3": "#1A161A",
        "strip_bg": "#0A0E10",
        "tile_bg": "#11171A",
        "tile_stroke": "#DEC27A",
        "tile_stroke_op": "0.18",
        "border1": "#35C2AA",
        "border2": "#DEC27A",
        "border3": "#EA6A7A",
        "border_op": "0.82",
        "text_primary": "#F2EDE2",
        "text_secondary": "#C5BEB0",
        "text_muted": "#8A8D8E",
        "gold": "#F3DC9B",
        "jade": "#35C2AA",
        "jade_soft": "#8FE8DA",
        "peach": "#EA6A7A",
        "peach_soft": "#F8A8B3",
        "cinnabar": "#C93842",
        "seal_text": "#FDF6EC",
        "ring_track": "#1E2629",
        "grid_stroke": "#DEC27A",
        "grid_op0": "0.18",
        "grid_op": "0.09",
        "zero_fill": "#232B2D",
        "zero_stroke": "#4D5B5C",
        "node_stroke": "#0D1214",
        "area_op1": "0.28",
        "area_op2": "0.10",
        "pill1_bg": "#211519",
        "pill2_bg": "#112222",
        "pill3_bg": "#211D15",
        "pill4_bg": "#231518",
        "pill4_txt": "#F5B4B8",
    },
    "light": {
        "bg1": "#FBF8F1",
        "bg2": "#F6F1E6",
        "bg3": "#F2ECE0",
        "strip_bg": "#EFE9DA",
        "tile_bg": "#FFFFFF",
        "tile_stroke": "#C6A45B",
        "tile_stroke_op": "0.32",
        "border1": "#1E9B87",
        "border2": "#C49E52",
        "border3": "#D45264",
        "border_op": "0.58",
        "text_primary": "#1C2427",
        "text_secondary": "#4E585C",
        "text_muted": "#7A8182",
        "gold": "#9C7423",
        "jade": "#148774",
        "jade_soft": "#148774",
        "peach": "#C94358",
        "peach_soft": "#B9374C",
        "cinnabar": "#C0313A",
        "seal_text": "#FFFDF8",
        "ring_track": "#E5DEC9",
        "grid_stroke": "#8F7C54",
        "grid_op0": "0.24",
        "grid_op": "0.12",
        "zero_fill": "#E7E1D3",
        "zero_stroke": "#C4BCAE",
        "node_stroke": "#FBF8F1",
        "area_op1": "0.22",
        "area_op2": "0.08",
        "pill1_bg": "#FCEEEF",
        "pill2_bg": "#E9F7F4",
        "pill3_bg": "#FBF4E3",
        "pill4_bg": "#FBECEE",
        "pill4_txt": "#B52D36",
    },
}

LANG_PALETTE_DARK = ["#35C2AA", "#EA6A7A", "#DEC27A", "#7E90E8", "#D98A5F"]
LANG_PALETTE_LIGHT = ["#168F7B", "#C94358", "#B88A2E", "#5A6CD1", "#C46E3D"]


def fetch_user_data(username: str, token: str) -> dict:
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": username}}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "invincibility707-jieyuan-telemetry",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if "errors" in body:
        raise RuntimeError(f"GitHub GraphQL error: {body['errors']}")
    return body["data"]["user"]


def format_bytes(size: int) -> str:
    if size >= 1_000_000:
        return f"{size / 1_000_000:.2f} MB"
    if size >= 1_000:
        return f"{size / 1_000:.1f} KB"
    return f"{size} B"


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


def render_telemetry_svg(user: dict, username: str, mode: str) -> str:
    t = THEMES[mode]
    palette = LANG_PALETTE_DARK if mode == "dark" else LANG_PALETTE_LIGHT

    repos = user["repositories"]["nodes"]
    total_public = int(user["repositories"]["totalCount"])
    orig_repos = [r for r in repos if not r["isFork"]]
    orig_count = len(orig_repos)

    # Aggregate real language byte counts across non-fork original repositories
    lang_bytes: dict[str, int] = {}
    for r in orig_repos:
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            lang_bytes[name] = lang_bytes.get(name, 0) + int(edge["size"])

    sorted_langs = sorted(lang_bytes.items(), key=lambda x: -x[1])
    total_bytes = sum(v for _, v in sorted_langs) or 1
    top_langs = sorted_langs[:5]

    # Contribution metrics
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    total_contrib = int(cal["totalContributions"])
    total_commits = int(cc["totalCommitContributions"])
    all_days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    window_30 = all_days[-31:] if len(all_days) >= 31 else all_days
    contrib_30d = sum(d["contributionCount"] for d in window_30)
    active_days_year = sum(1 for d in all_days if d["contributionCount"] > 0)

    # Latest pushed non-profile original repo (fallback to first original repo)
    code_repos = [r for r in orig_repos if r["name"].lower() != username.lower()]
    latest_repo = (code_repos or orig_repos)[0] if (code_repos or orig_repos) else None
    latest_name = latest_repo["name"] if latest_repo else "-"
    if len(latest_name) > 18:
        latest_name = latest_name[:17] + "…"
    latest_date = latest_repo["pushedAt"][:10] if latest_repo and latest_repo.get("pushedAt") else "-"

    created_str = user["createdAt"][:10]
    created_dt = dt.date.fromisoformat(created_str)
    latest_cal_date = dt.date.fromisoformat(all_days[-1]["date"]) if all_days else dt.date.today()
    days_since_join = max(1, (latest_cal_date - created_dt).days)

    # Donut ring chart geometry (centered at cx=108, cy=172, r=58)
    cx, cy, radius = 108.0, 174.0, 56.0
    circumference = 2.0 * math.pi * radius
    ring_segs = []
    offset = 0.0
    gap = 2.6 if len(top_langs) > 1 else 0.0
    for idx, (lname, lbytes) in enumerate(top_langs):
        frac = lbytes / total_bytes
        seg_len = max(2.0, circumference * frac - gap)
        color = palette[idx % len(palette)]
        ring_segs.append(
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.1f}" fill="none" '
            f'stroke="{color}" stroke-width="14" stroke-linecap="butt" '
            f'stroke-dasharray="{seg_len:.2f} {circumference:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx:.1f} {cy:.1f})"/>'
        )
        offset += circumference * frac

    # Language legend rows (right of donut, x=192..424)
    legend_rows = []
    for idx, (lname, lbytes) in enumerate(top_langs):
        pct = lbytes / total_bytes * 100.0
        y = 114 + idx * 29
        color = palette[idx % len(palette)]
        bar_w = max(8.0, min(140.0, 140.0 * (lbytes / total_bytes)))
        legend_rows.append(
            f'  <g transform="translate(192, {y})">\n'
            f'    <rect x="0" y="2" width="8" height="8" rx="2" fill="{color}"/>\n'
            f'    <text x="15" y="10" class="sans" font-size="12" font-weight="600" fill="{t["text_primary"]}">{lname}</text>\n'
            f'    <text x="172" y="10" text-anchor="end" class="mono" font-size="11" fill="{t["text_secondary"]}">{pct:.1f}%</text>\n'
            f'    <text x="234" y="10" text-anchor="end" class="mono" font-size="10.2" fill="{t["text_muted"]}">{format_bytes(lbytes)}</text>\n'
            f'    <rect x="15" y="16" width="219" height="4" rx="2" fill="{t["ring_track"]}"/>\n'
            f'    <rect x="15" y="16" width="{bar_w * 1.56:.1f}" height="4" rx="2" fill="{color}"/>\n'
            f'  </g>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 286" width="900" height="286" role="img" aria-label="{username} Live GitHub Telemetry">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg1']}"/>
      <stop offset="52%" stop-color="{t['bg2']}"/>
      <stop offset="100%" stop-color="{t['bg3']}"/>
    </linearGradient>
    <linearGradient id="borderGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['border1']}" stop-opacity="{t['border_op']}"/>
      <stop offset="50%" stop-color="{t['border2']}" stop-opacity="{t['border_op']}"/>
      <stop offset="100%" stop-color="{t['border3']}" stop-opacity="{t['border_op']}"/>
    </linearGradient>
    <style>
      .sans {{ font-family: 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif; }}
      .mono {{ font-family: 'Cascadia Code', 'JetBrains Mono', Consolas, monospace; }}
    </style>
  </defs>

  <!-- Card Shell -->
  <rect x="4" y="4" width="892" height="278" rx="16" fill="url(#bgGrad)" stroke="url(#borderGrad)" stroke-width="1.35"/>

  <!-- Header Strip -->
  <rect x="20" y="18" width="860" height="36" rx="9" fill="{t['strip_bg']}" stroke="{t['tile_stroke']}" stroke-opacity="{t['tile_stroke_op']}"/>
  <rect x="30" y="25" width="22" height="22" rx="4" fill="{t['cinnabar']}"/>
  <text x="41" y="40" text-anchor="middle" class="sans" font-size="11.5" font-weight="700" fill="{t['seal_text']}">录</text>
  <text x="62" y="40.5" class="sans" font-size="13" font-weight="700" fill="{t['text_primary']}" letter-spacing="0.6">开源实绩与语言分布 <tspan class="mono" font-size="11" font-weight="400" fill="{t['text_muted']}">// LIVE GITHUB TELEMETRY</tspan></text>
  <text x="866" y="40.5" text-anchor="end" class="mono" font-size="11" fill="{t['jade']}">AUTO-SYNCED VIA GRAPHQL · {latest_cal_date.isoformat()}</text>

  <!-- Vertical Separator -->
  <line x1="452" y1="68" x2="452" y2="262" stroke="{t['tile_stroke']}" stroke-opacity="0.25" stroke-width="1" stroke-dasharray="4 4"/>

  <!-- LEFT COLUMN: Real Language Byte Distribution -->
  <text x="32" y="82" class="mono" font-size="10.8" font-weight="700" fill="{t['peach']}" letter-spacing="1.1">LANGUAGE DISTRIBUTION // 原创仓库代码占比</text>

  <!-- Donut Track & Slices -->
  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.1f}" fill="none" stroke="{t['ring_track']}" stroke-width="14"/>
{chr(10).join(ring_segs)}
  <text x="{cx:.1f}" y="{cy - 4:.1f}" text-anchor="middle" class="mono" font-size="17" font-weight="700" fill="{t['text_primary']}">{format_bytes(total_bytes)}</text>
  <text x="{cx:.1f}" y="{cy + 14:.1f}" text-anchor="middle" class="sans" font-size="10.5" fill="{t['text_muted']}">原创源码总量</text>

  <!-- Language Legend -->
{chr(10).join(legend_rows)}

  <!-- RIGHT COLUMN: 2x2 Real Telemetry Metric Tiles -->
  <text x="476" y="82" class="mono" font-size="10.8" font-weight="700" fill="{t['jade']}" letter-spacing="1.1">REPOSITORY TELEMETRY // 真实开源指标</text>

  <!-- Tile 1: Annual Contributions -->
  <g transform="translate(476, 98)">
    <rect x="0" y="0" width="190" height="72" rx="11" fill="{t['tile_bg']}" stroke="{t['tile_stroke']}" stroke-opacity="{t['tile_stroke_op']}"/>
    <text x="14" y="23" class="sans" font-size="11.5" fill="{t['text_muted']}">近一年总贡献</text>
    <text x="14" y="54" class="mono" font-size="24" font-weight="700" fill="{t['text_primary']}">{total_contrib}</text>
    <text x="176" y="52" text-anchor="end" class="mono" font-size="10.5" fill="{t['jade']}">30d +{contrib_30d}</text>
  </g>

  <!-- Tile 2: Original vs Public Repos -->
  <g transform="translate(678, 98)">
    <rect x="0" y="0" width="190" height="72" rx="11" fill="{t['tile_bg']}" stroke="{t['tile_stroke']}" stroke-opacity="{t['tile_stroke_op']}"/>
    <text x="14" y="23" class="sans" font-size="11.5" fill="{t['text_muted']}">原创公开仓库</text>
    <text x="14" y="54" class="mono" font-size="24" font-weight="700" fill="{t['text_primary']}">{orig_count}</text>
    <text x="176" y="52" text-anchor="end" class="mono" font-size="10.5" fill="{t['gold']}">总计 {total_public} 仓</text>
  </g>

  <!-- Tile 3: Annual Commits & Active Days -->
  <g transform="translate(476, 180)">
    <rect x="0" y="0" width="190" height="72" rx="11" fill="{t['tile_bg']}" stroke="{t['tile_stroke']}" stroke-opacity="{t['tile_stroke_op']}"/>
    <text x="14" y="23" class="sans" font-size="11.5" fill="{t['text_muted']}">近一年代码提交</text>
    <text x="14" y="54" class="mono" font-size="24" font-weight="700" fill="{t['text_primary']}">{total_commits}</text>
    <text x="176" y="52" text-anchor="end" class="mono" font-size="10.5" fill="{t['peach']}">活跃 {active_days_year} 天</text>
  </g>

  <!-- Tile 4: Latest Active Code Repo -->
  <g transform="translate(678, 180)">
    <rect x="0" y="0" width="190" height="72" rx="11" fill="{t['tile_bg']}" stroke="{t['tile_stroke']}" stroke-opacity="{t['tile_stroke_op']}"/>
    <text x="14" y="23" class="sans" font-size="11.5" fill="{t['text_muted']}">最近代码更新</text>
    <text x="14" y="45" class="mono" font-size="13.5" font-weight="700" fill="{t['jade']}">{latest_name}</text>
    <text x="14" y="62" class="mono" font-size="10.5" fill="{t['text_muted']}">PUSHED · {latest_date}</text>
  </g>

  <!-- Footer Metadata -->
  <text x="868" y="272" text-anchor="end" class="mono" font-size="9.8" fill="{t['text_muted']}">JOINED {created_str} · {days_since_join} DAYS ON GITHUB · {len(sorted_langs)} LANGUAGES</text>
</svg>
"""


def render_pulse_svg(user: dict, username: str, mode: str) -> str:
    t = THEMES[mode]
    cal = user["contributionsCollection"]["contributionCalendar"]
    all_days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    window = all_days[-31:] if len(all_days) >= 31 else all_days
    total_year = int(cal["totalContributions"])
    total_window = sum(d["contributionCount"] for d in window)
    peak_val = max((d["contributionCount"] for d in window), default=0)
    streak = compute_current_streak(all_days)

    width, height = 900, 276
    left, right = 62, 864
    top, bottom = 84, 224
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
        stroke_op = t["grid_op0"] if val == 0 else t["grid_op"]
        dash = "" if val == 0 else ' stroke-dasharray="4 4"'
        grid_svg.append(
            f'  <line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" '
            f'stroke="{t["grid_stroke"]}" stroke-opacity="{stroke_op}" stroke-width="1"{dash}/>'
        )
        grid_svg.append(
            f'  <text x="{left - 12}" y="{gy + 4:.1f}" text-anchor="end" '
            f'class="mono" font-size="11" fill="{t["text_muted"]}">{val}</text>'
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
            f'class="mono" font-size="10.5" fill="{t["text_muted"]}">{mmdd}</text>'
        )

    nodes_svg = []
    peak_labeled = False
    for i, day in enumerate(window):
        c = day["contributionCount"]
        x, y = points[i]
        if c <= 0:
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="2.1" fill="{t["zero_fill"]}" stroke="{t["zero_stroke"]}" stroke-width="0.8"/>'
            )
            continue

        is_peak = c == peak_val and peak_val > 0 and not peak_labeled
        if is_peak:
            peak_labeled = True
            nodes_svg.append(
                f'  <g transform="translate({x:.1f}, {y:.1f})"><circle class="node-pulse" cx="0" cy="0" r="9.5" fill="{t["gold"]}" fill-opacity="0.28"/></g>'
            )
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="4.8" fill="{t["gold"]}" stroke="{t["node_stroke"]}" stroke-width="1.8"/>'
            )
            nodes_svg.append(
                f'  <text x="{x:.1f}" y="{y - 12:.1f}" text-anchor="middle" '
                f'class="mono" font-size="11" font-weight="700" fill="{t["gold"]}">{c}</text>'
            )
        else:
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="6.2" fill="{t["jade"]}" fill-opacity="0.20"/>'
            )
            nodes_svg.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3.8" fill="{t["jade"]}" stroke="{t["node_stroke"]}" stroke-width="1.5"/>'
            )
            if c >= max(4, peak_val * 0.5):
                nodes_svg.append(
                    f'  <text x="{x:.1f}" y="{y - 10:.1f}" text-anchor="middle" '
                    f'class="mono" font-size="10.5" font-weight="600" fill="{t["jade_soft"]}">{c}</text>'
                )

    range_label = f"{window[0]['date']} ~ {window[-1]['date']}" if window else ""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{username} Jieyuan Contribution Pulse">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg1']}"/>
      <stop offset="52%" stop-color="{t['bg2']}"/>
      <stop offset="100%" stop-color="{t['bg3']}"/>
    </linearGradient>
    <linearGradient id="borderGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['border1']}" stop-opacity="{t['border_op']}"/>
      <stop offset="50%" stop-color="{t['border2']}" stop-opacity="{t['border_op']}"/>
      <stop offset="100%" stop-color="{t['border3']}" stop-opacity="{t['border_op']}"/>
    </linearGradient>
    <linearGradient id="lineGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['peach']}"/>
      <stop offset="50%" stop-color="{t['gold']}"/>
      <stop offset="100%" stop-color="{t['jade']}"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['jade']}" stop-opacity="{t['area_op1']}"/>
      <stop offset="55%" stop-color="{t['gold']}" stop-opacity="{t['area_op2']}"/>
      <stop offset="100%" stop-color="{t['bg1']}" stop-opacity="0"/>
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

  <rect x="4" y="4" width="892" height="268" rx="16" fill="url(#bgGrad)" stroke="url(#borderGrad)" stroke-width="1.35"/>

  <rect x="20" y="18" width="860" height="36" rx="9" fill="{t['strip_bg']}" stroke="{t['tile_stroke']}" stroke-opacity="{t['tile_stroke_op']}"/>
  <rect x="30" y="25" width="22" height="22" rx="4" fill="{t['cinnabar']}"/>
  <text x="41" y="40" text-anchor="middle" class="sans" font-size="11.5" font-weight="700" fill="{t['seal_text']}">游</text>
  <text x="62" y="40.5" class="sans" font-size="13" font-weight="700" fill="{t['text_primary']}" letter-spacing="0.6">界园游园轨迹 · 近 30 日贡献脉冲 <tspan class="mono" font-size="11" font-weight="400" fill="{t['text_muted']}">// PULSE</tspan></text>

  <g transform="translate(524, 24)">
    <rect x="0" y="0" width="84" height="24" rx="7" fill="{t['pill1_bg']}" stroke="{t['peach']}" stroke-opacity="0.45"/>
    <text x="42" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="{t['peach_soft']}">本年: {total_year}</text>

    <rect x="92" y="0" width="82" height="24" rx="7" fill="{t['pill2_bg']}" stroke="{t['jade']}" stroke-opacity="0.45"/>
    <text x="133" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="{t['jade_soft']}">30日: {total_window}</text>

    <rect x="182" y="0" width="80" height="24" rx="7" fill="{t['pill3_bg']}" stroke="{t['gold']}" stroke-opacity="0.45"/>
    <text x="222" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="{t['gold']}">峰值: {peak_val}</text>

    <rect x="270" y="0" width="76" height="24" rx="7" fill="{t['pill4_bg']}" stroke="{t['cinnabar']}" stroke-opacity="0.45"/>
    <text x="308" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="{t['pill4_txt']}">连击: {streak}d</text>
  </g>

{chr(10).join(grid_svg)}

  <path d="{area_d}" fill="url(#areaGrad)"/>
  <path d="{line_d}" fill="none" stroke="url(#lineGrad)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>

{chr(10).join(nodes_svg)}

{chr(10).join(x_labels)}

  <text x="864" y="263" text-anchor="end" class="mono" font-size="9.5" fill="{t['text_muted']}">JIEYUAN LIVE GRAPHQL · {range_label}</text>
</svg>
"""


def main() -> int:
    username = os.environ.get("GITHUB_REPOSITORY_OWNER") or os.environ.get("GITHUB_USER") or "invincibility707"
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist")
    sample_json = os.environ.get("TELEMETRY_JSON_PATH")

    if sample_json:
        raw = json.loads(Path(sample_json).read_text(encoding="utf-8-sig"))
        user = raw["data"]["user"]
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            raise SystemExit("Missing GITHUB_TOKEN environment variable")
        user = fetch_user_data(username, token)

    out_dir.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        tel_path = out_dir / f"github-telemetry-{mode}.svg"
        tel_path.write_text(render_telemetry_svg(user, username, mode), encoding="utf-8")
        pulse_path = out_dir / f"github-activity-graph-{mode}.svg"
        pulse_path.write_text(render_pulse_svg(user, username, mode), encoding="utf-8")
        print(f"Generated {tel_path.name} ({tel_path.stat().st_size}B) & {pulse_path.name} ({pulse_path.stat().st_size}B)")

    # Keep backwards-compatible alias for any cached link
    (out_dir / "github-activity-graph.svg").write_text(
        render_pulse_svg(user, username, "dark"), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
