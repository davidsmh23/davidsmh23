#!/usr/bin/env python3
"""Genera las tarjetas SVG del perfil (estadísticas, lenguajes y actividad).

Sin dependencias: solo la biblioteca estándar. Se ejecuta a diario desde
.github/workflows/stats.yml y escribe en assets/ una versión clara y otra oscura
de cada tarjeta, que el README elige con <picture> según el tema de GitHub.

Variables de entorno:
  GH_TOKEN     token de GitHub (GITHUB_TOKEN basta; con un PAT de solo lectura
               los lenguajes incluyen también los repos privados).
  GH_USER      usuario de GitHub (por defecto davidsmh23).
  DOCKER_USER  usuario de Docker Hub (por defecto davidsmh233).
"""
import datetime as dt
import json
import os
import urllib.request
from html import escape

USER = os.environ.get("GH_USER", "davidsmh23")
DOCKER_USER = os.environ.get("DOCKER_USER", "davidsmh233")
TOKEN = os.environ.get("GH_TOKEN", "")
OUT = os.path.join(os.path.dirname(__file__), "..", "assets")
# Repos que no son código propio (copias de configuración) y no cuentan.
EXCLUDE_PREFIXES = ("homelab-",)

THEMES = {
    "dark": dict(bg="#0d1117", border="#30363d", title="#58a6ff", text="#c9d1d9",
                 muted="#8b949e", accent="#2f81f7", track="#21262d"),
    "light": dict(bg="#ffffff", border="#d0d7de", title="#0969da", text="#1f2328",
                  muted="#656d76", accent="#0969da", track="#eaeef2"),
}
FONT = "font-family='Segoe UI, Ubuntu, Helvetica, Arial, sans-serif'"
FALLBACK_COLORS = ["#f1e05a", "#3572A5", "#b07219", "#e34c26", "#563d7c",
                   "#A97BFF", "#4F5D95", "#89e051", "#3178c6", "#00ADD8"]


def http_json(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def gql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    res = http_json("https://api.github.com/graphql", body,
                    {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"})
    if res.get("errors"):
        raise RuntimeError(res["errors"])
    return res["data"]


def fetch_github():
    user = gql("""query($login:String!){ user(login:$login){
        createdAt followers{totalCount}
        contributionsCollection{ totalCommitContributions totalPullRequestContributions
          totalIssueContributions restrictedContributionsCount
          contributionCalendar{ totalContributions
            weeks{ contributionDays{ date contributionCount } } } } } }""",
               {"login": USER})["user"]

    repos, cursor = [], None
    while True:
        page = gql("""query($login:String!,$cursor:String){ user(login:$login){
            repositories(first:100, after:$cursor, ownerAffiliations:OWNER){
              pageInfo{hasNextPage endCursor}
              nodes{ name isFork isPrivate stargazerCount
                languages(first:15, orderBy:{field:SIZE, direction:DESC}){
                  edges{ size node{ name color } } } } } } }""",
                   {"login": USER, "cursor": cursor})["user"]["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return user, repos


def fetch_docker_pulls():
    total, count, url = 0, 0, f"https://hub.docker.com/v2/repositories/{DOCKER_USER}/?page_size=100"
    try:
        while url:
            page = http_json(url)
            total += sum(r.get("pull_count", 0) for r in page["results"])
            count += len(page["results"])
            url = page.get("next")
    except Exception as e:  # Docker Hub caído no debe romper el resto
        print("Docker Hub:", e)
        return None, None
    return total, count


def human(n):
    if n is None:
        return "—"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n / 1_000:.1f}k".replace(".0k", "k")
    return str(n)


def card(w, h, t, title, body):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' "
            f"viewBox='0 0 {w} {h}' {FONT}>"
            f"<rect x='0.5' y='0.5' width='{w - 1}' height='{h - 1}' rx='10' "
            f"fill='{t['bg']}' stroke='{t['border']}'/>"
            f"<text x='24' y='36' font-size='17' font-weight='600' fill='{t['title']}'>"
            f"{escape(title)}</text>{body}</svg>")


def stats_svg(t, items):
    w, h = 460, 200
    body = []
    for i, (label, value) in enumerate(items):
        col, row = i % 2, i // 2
        x, y = 24 + col * 215, 72 + row * 42
        body.append(f"<text x='{x}' y='{y}' font-size='12' fill='{t['muted']}'>{escape(label)}</text>"
                    f"<text x='{x}' y='{y + 20}' font-size='19' font-weight='700' "
                    f"fill='{t['text']}'>{escape(value)}</text>")
    return card(w, h, t, "Estadísticas", "".join(body))


def langs_svg(t, langs):
    w, h = 460, 200
    total = sum(s for _, s, _ in langs) or 1
    body, x = [f"<rect x='24' y='54' width='412' height='10' rx='5' fill='{t['track']}'/>"], 24.0
    body.append("<clipPath id='bar'><rect x='24' y='54' width='412' height='10' rx='5'/></clipPath><g clip-path='url(#bar)'>")
    for _, size, color in langs:
        seg = 412 * size / total
        body.append(f"<rect x='{x:.2f}' y='54' width='{seg:.2f}' height='10' fill='{color}'/>")
        x += seg
    body.append("</g>")
    for i, (name, size, color) in enumerate(langs):
        col, row = i % 2, i // 2
        lx, ly = 24 + col * 215, 92 + row * 26
        body.append(f"<circle cx='{lx + 5}' cy='{ly - 4}' r='5' fill='{color}'/>"
                    f"<text x='{lx + 16}' y='{ly}' font-size='13' fill='{t['text']}'>{escape(name)}"
                    f"<tspan fill='{t['muted']}'>  {100 * size / total:.1f}%</tspan></text>")
    return card(w, h, t, "Lenguajes más usados", "".join(body))


def activity_svg(t, weeks, total):
    w, h = 940, 190
    counts = [sum(d["contributionCount"] for d in wk["contributionDays"]) for wk in weeks][-52:]
    peak = max(counts) or 1
    left, bottom, chart_h = 24, 160, 100
    bw = (w - 2 * left) / len(counts)
    body = [f"<text x='{w - 24}' y='36' font-size='13' text-anchor='end' fill='{t['muted']}'>"
            f"{total} contribuciones en el último año · máx. {peak}/semana</text>",
            f"<line x1='{left}' y1='{bottom + .5}' x2='{w - left}' y2='{bottom + .5}' stroke='{t['border']}'/>"]
    months = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    last_month = None
    for i, c in enumerate(counts):
        bh = max(2, chart_h * c / peak) if c else 2
        x = left + i * bw
        fill, op = (t["accent"], 0.35 + 0.65 * c / peak) if c else (t["track"], 1)
        body.append(f"<rect x='{x + 1:.1f}' y='{bottom - bh:.1f}' width='{bw - 2:.1f}' "
                    f"height='{bh:.1f}' rx='2' fill='{fill}' fill-opacity='{op:.2f}'>"
                    f"<title>{c}</title></rect>")
        first_day = weeks[-52:][i]["contributionDays"][0]["date"]
        m = int(first_day[5:7])
        if m != last_month:
            if last_month is not None:
                body.append(f"<text x='{x:.1f}' y='{bottom + 20}' font-size='11' "
                            f"fill='{t['muted']}'>{months[m - 1]}</text>")
            last_month = m
    return card(w, h, t, "Actividad semanal", "".join(body))


def main():
    user, repos = fetch_github()
    own = [r for r in repos if not r["isFork"] and not r["name"].startswith(EXCLUDE_PREFIXES)]
    public = [r for r in own if not r["isPrivate"]]

    langs = {}
    for r in own:
        for e in r["languages"]["edges"]:
            n = e["node"]["name"]
            size, color = langs.get(n, (0, e["node"]["color"]))
            langs[n] = (size + e["size"], color or FALLBACK_COLORS[len(langs) % len(FALLBACK_COLORS)])
    top = sorted(((n, s, c) for n, (s, c) in langs.items()), key=lambda x: -x[1])[:8]

    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    years = (dt.date.today() - dt.date.fromisoformat(user["createdAt"][:10])).days // 365
    pulls, images = fetch_docker_pulls()
    items = [
        ("Contribuciones (12 meses)", human(cal["totalContributions"])),
        ("Commits (12 meses)", human(cc["totalCommitContributions"] + cc["restrictedContributionsCount"])),
        ("Repos públicos", str(len(public))),
        ("Descargas en Docker Hub", human(pulls)),
        ("Imágenes en Docker Hub", human(images)),
        ("Años en GitHub", str(max(1, years))),
    ]

    os.makedirs(OUT, exist_ok=True)
    for name, t in THEMES.items():
        for fname, svg in (("stats", stats_svg(t, items)),
                           ("langs", langs_svg(t, top)),
                           ("activity", activity_svg(t, cal["weeks"], cal["totalContributions"]))):
            with open(os.path.join(OUT, f"{fname}-{name}.svg"), "w", encoding="utf-8") as f:
                f.write(svg)
    print("OK:", items, [n for n, _, _ in top])


if __name__ == "__main__":
    main()
