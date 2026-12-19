import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER", "yashbohat")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
DIST = Path(os.environ.get("ACTIVITY_OUT_DIR", "dist"))
DIST.mkdir(parents=True, exist_ok=True)

THEMES = {
    "dark": {
        "bg": "#0B1524",
        "surface2": "#101E33",
        "border": "#1E293B",
        "grid": "rgba(148,163,184,0.09)",
        "text": "#F8FAFC",
        "muted": "#94A3B8",
        "accent": "#22D3EE",
        "accent2": "#34D399",
        "pillBg": "#083344",
    },
    "light": {
        "bg": "#FFFFFF",
        "surface2": "#F8FAFC",
        "border": "#CBD5E1",
        "grid": "rgba(15,23,42,0.08)",
        "text": "#0F172A",
        "muted": "#475569",
        "accent": "#0891B2",
        "accent2": "#059669",
        "pillBg": "#ECFEFF",
    },
}

SANS = "system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"


def fetch_contributions(username: str, token: str):
    # 1. Public contributions JSON API (matches GitHub profile contributions exactly)
    try:
        req = urllib.request.Request(
            f"https://github-contributions-api.jogruber.de/v4/{username}?y=last",
            headers={"User-Agent": "yashbohat-profile-telemetry"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        contribs = data.get("contributions", [])
        if contribs:
            days = [{"date": d["date"], "count": int(d["count"])} for d in contribs[-30:]]
            year_total = int(data.get("total", {}).get("lastYear", sum(int(d["count"]) for d in contribs)))
            return days, year_total
    except Exception as e:
        print("Public contributions API fallback triggered:", e)

    # 2. GitHub GraphQL fallback if token has access
    if token:
        try:
            query = """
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
            payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
            req = urllib.request.Request(
                "https://api.github.com/graphql",
                data=payload,
                headers={
                    "Authorization": f"bearer {token}",
                    "Content-Type": "application/json",
                    "User-Agent": "yashbohat-profile-telemetry",
                },
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
            days = [
                {"date": day["date"], "count": int(day["contributionCount"])}
                for week in cal["weeks"]
                for day in week["contributionDays"]
            ]
            return days[-30:], int(cal["totalContributions"])
        except Exception as e:
            print("GraphQL fallback triggered:", e)

    # 3. Safe fallback so workflow never crashes
    return [{"date": f"D-{i}", "count": 0} for i in range(30)], 0


def build_smooth_path(points):
    if len(points) < 2:
        return ""
    d = [f"M {points[0][0]:.1f},{points[0][1]:.1f}"]
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        cx = (x0 + x1) / 2.0
        d.append(f"C {cx:.1f},{y0:.1f} {cx:.1f},{y1:.1f} {x1:.1f},{y1:.1f}")
    return " ".join(d)


def render_svg(mode: str, t: dict, days: list, year_total: int) -> str:
    w, h = 1100, 270
    pad_l, pad_r, pad_t, pad_b = 58, 34, 78, 44
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    counts = [d["count"] for d in days]
    max_c = max(max(counts), 4)
    total_30 = sum(counts)
    best_day = max(counts) if counts else 0

    points = []
    n = max(len(days) - 1, 1)
    for idx, d in enumerate(days):
        x = pad_l + (idx / n) * plot_w
        y = pad_t + plot_h - (d["count"] / max_c) * plot_h
        points.append((x, y))

    line_d = build_smooth_path(points)
    area_d = f"{line_d} L {points[-1][0]:.1f},{pad_t + plot_h:.1f} L {points[0][0]:.1f},{pad_t + plot_h:.1f} Z"

    # Horizontal gridlines
    grid_lines = []
    for step in range(5):
        val = round(max_c * (step / 4))
        gy = pad_t + plot_h - (step / 4) * plot_h
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="{t["grid"]}" stroke-width="1"/>'
            f'<text x="{pad_l - 12}" y="{gy + 4:.1f}" text-anchor="end" font-family="{MONO}" font-size="10.5" fill="{t["muted"]}">{val}</text>'
        )

    # X-axis labels (every 5 days + last)
    x_labels = []
    for idx, d in enumerate(days):
        if idx % 5 == 0 or idx == len(days) - 1:
            lbl = d["date"][5:] if len(d["date"]) >= 10 else d["date"]
            x = points[idx][0]
            x_labels.append(
                f'<text x="{x:.1f}" y="{h - 16}" text-anchor="middle" font-family="{MONO}" font-size="10.5" fill="{t["muted"]}">{lbl}</text>'
            )

    # Highlight points where count > 0
    dots = []
    for idx, (x, y) in enumerate(points):
        if days[idx]["count"] > 0:
            dots.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.8" fill="{t["bg"]}" stroke="{t["accent2"]}" stroke-width="2"/>'
            )

    updated = datetime.now(timezone.utc).strftime("%d %b %Y")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Contribution Activity Pulse ({mode} theme)">
  <defs>
    <linearGradient id="area-{mode}" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['accent']}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{t['accent']}" stop-opacity="0.01"/>
    </linearGradient>
    <linearGradient id="stroke-{mode}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent']}"/>
      <stop offset="100%" stop-color="{t['accent2']}"/>
    </linearGradient>
  </defs>

  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1.2"/>
  <rect x="1" y="1" width="{w - 2}" height="52" rx="14" fill="{t['surface2']}"/>
  <rect x="1" y="39" width="{w - 2}" height="14" fill="{t['surface2']}"/>
  <line x1="1" y1="53" x2="{w - 1}" y2="53" stroke="{t['border']}" stroke-width="1"/>

  <circle cx="24" cy="27" r="4.5" fill="{t['accent2']}"/>
  <text x="38" y="31" font-family="{SANS}" font-size="14" font-weight="700" fill="{t['text']}">Contribution Activity Pulse (Last 30 Days)</text>

  <rect x="664" y="14" width="128" height="26" rx="8" fill="{t['pillBg']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="728" y="31" text-anchor="middle" font-family="{MONO}" font-size="11" font-weight="700" fill="{t['accent']}">30D: {total_30} commits</text>

  <rect x="802" y="14" width="118" height="26" rx="8" fill="{t['pillBg']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="861" y="31" text-anchor="middle" font-family="{MONO}" font-size="11" font-weight="700" fill="{t['accent2']}">Peak: {best_day}/day</text>

  <rect x="930" y="14" width="146" height="26" rx="8" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="1003" y="31" text-anchor="middle" font-family="{MONO}" font-size="11" fill="{t['muted']}">1Y: {year_total} · {updated}</text>

  {"".join(grid_lines)}
  <path d="{area_d}" fill="url(#area-{mode})"/>
  <path d="{line_d}" fill="none" stroke="url(#stroke-{mode})" stroke-width="3" stroke-linecap="round"/>
  {"".join(dots)}
  {"".join(x_labels)}
</svg>'''


def main():
    days, year_total = fetch_contributions(OWNER, TOKEN)
    for mode, theme in THEMES.items():
        (DIST / f"activity-{mode}.svg").write_text(
            render_svg(mode, theme, days, year_total), encoding="utf-8"
        )
    print(f"Generated activity-dark.svg and activity-light.svg for {OWNER}")


if __name__ == "__main__":
    main()
