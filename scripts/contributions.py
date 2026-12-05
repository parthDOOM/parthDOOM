"""Draw one contribution graph for the last year from several GitHub accounts.

Reads each account's contribution calendar through the GraphQL API, adds the
daily counts together and writes an SVG in the style of GitHub's own graph,
with light and dark colours chosen by the viewer's colour scheme.

After a few seconds the graph becomes a game of Conway's Life: every day with
a contribution is a live cell, the grid wraps at its edges, and it runs until
the pattern dies, repeats or reaches MAX_GENS, then the real graph returns and
the loop starts again. Viewers who ask for reduced motion see only the graph.

Usage: GITHUB_TOKEN=... python scripts/contributions.py OUT.svg LOGIN [LOGIN ...]
"""

import json
import os
import sys
import urllib.request
from datetime import date

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

CELL = 10
STEP = 13
LEFT = 32
TOP = 40
LIGHT = ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"]
DARK = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

HOLD = 5.0       # seconds of the real graph before Life starts
SEED = 1.0       # seconds the seed (generation 0) is shown
GEN = 0.14       # seconds per generation after that
END = 1.5        # seconds the last generation is shown
MAX_GENS = 120


def life(board, alive, width):
    """Generations of Life on a grid of `width` weeks by 7 days that wraps at
    its edges. Cells outside `board` (days not yet reached) never live. Stops
    at the first empty or repeated state, which is drawn once more as the end."""
    gens = [frozenset(alive)]
    seen = {gens[0]}
    while len(gens) <= MAX_GENS and gens[-1]:
        counts = {}
        for x, y in gens[-1]:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx or dy:
                        p = ((x + dx) % width, (y + dy) % 7)
                        counts[p] = counts.get(p, 0) + 1
        nxt = frozenset(p for p, k in counts.items()
                        if p in board and (k == 3 or (k == 2 and p in gens[-1])))
        gens.append(nxt)
        if nxt in seen:
            break
        seen.add(nxt)
    return gens


def cells_path(cells):
    return "".join(f"M{LEFT + x * STEP} {TOP + y * STEP}h{CELL}v{CELL}h-{CELL}z"
                   for x, y in sorted(cells))


def visible_between(start, stop, total):
    """A discrete SMIL animation that shows an element from start to stop
    seconds within a loop of total seconds, and hides it otherwise."""
    a, b = start / total, stop / total
    if b >= 1:
        values, times = "hidden;visible", f"0;{a:.4f}"
    else:
        values, times = "hidden;visible;hidden", f"0;{a:.4f};{b:.4f}"
    return (f'<animate attributeName="visibility" values="{values}" keyTimes="{times}" '
            f'calcMode="discrete" dur="{total:.2f}s" repeatCount="indefinite"/>')


def calendar(login, token):
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        data = json.load(resp)
    if "errors" in data:
        sys.exit(f"{login}: {data['errors']}")
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [[(d["date"], d["contributionCount"]) for d in w["contributionDays"]] for w in weeks]


def levels(counts):
    """Four thresholds from the quartiles of the non-zero days, as GitHub does."""
    nonzero = sorted(c for c in counts if c > 0)
    if not nonzero:
        return [1, 1, 1, 1]
    return [nonzero[min(len(nonzero) - 1, (len(nonzero) * q) // 4)] for q in range(4)]


def level(count, cuts):
    if count == 0:
        return 0
    return max(i + 1 for i, cut in enumerate(cuts) if count >= cut)


def svg(weeks, totals, logins):
    counts = [c for w in weeks for _, c in w]
    cuts = levels(counts)
    total = sum(totals.values())
    width = LEFT + STEP * len(weeks) + 4
    height = TOP + STEP * 7 + 26
    parts = " and ".join(f"{totals[l]:,} on {l}" for l in logins)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{total:,} contributions in the last year">',
        "<style>",
        "text{font:11px -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;fill:#57606a}",
        ".h{font-size:14px;fill:#1f2328}",
    ]
    out += [f".l{i}{{fill:{c}}}" for i, c in enumerate(LIGHT)]
    out.append("@media (prefers-color-scheme:dark){text{fill:#8b949e}.h{fill:#e6edf3}")
    out += [f".l{i}{{fill:{c}}}" for i, c in enumerate(DARK)]
    out += ["}", "@media (prefers-reduced-motion:reduce){.f{display:none}}", "</style>"]
    out.append(
        f'<text class="h" x="{LEFT}" y="16">{total:,} contributions in the last year '
        f"({parts})</text>"
    )
    starts = []
    for x, week in enumerate(weeks):
        month = date.fromisoformat(week[-1][0]).month
        if not starts or starts[-1][1] != month:
            starts.append((x, month))
    # A label needs three columns of room, so a month that only shows a sliver
    # at either end of the year goes unlabelled, as on GitHub.
    ends = [x for x, _ in starts[1:]] + [len(weeks)]
    for (x, month), end in zip(starts, ends):
        if end - x >= 3:
            out.append(f'<text x="{LEFT + x * STEP}" y="{TOP - 6}">{MONTHS[month - 1]}</text>')
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        out.append(f'<text x="0" y="{TOP + row * STEP + 9}">{name}</text>')
    for x, week in enumerate(weeks):
        for d, c in week:
            y = date.fromisoformat(d).isoweekday() % 7
            out.append(
                f'<rect class="l{level(c, cuts)}" x="{LEFT + x * STEP}" y="{TOP + y * STEP}" '
                f'width="{CELL}" height="{CELL}" rx="2"><title>{c} on {d}</title></rect>'
            )
    ly = TOP + 7 * STEP + 8
    lx = width - 4 - 5 * STEP - 30
    out.append(f'<text x="{lx - 30}" y="{ly + 9}">Less</text>')
    for i in range(5):
        out.append(f'<rect class="l{i}" x="{lx + i * STEP}" y="{ly}" width="{CELL}" height="{CELL}" rx="2"/>')
    out.append(f'<text x="{lx + 5 * STEP + 2}" y="{ly + 9}">More</text>')

    board, alive = set(), set()
    for x, week in enumerate(weeks):
        for d, c in week:
            p = (x, date.fromisoformat(d).isoweekday() % 7)
            board.add(p)
            if c:
                alive.add(p)
    gens = life(board, alive, len(weeks))
    starts = [HOLD] + [HOLD + SEED + GEN * k for k in range(len(gens) - 1)]
    total = starts[-1] + END
    # The empty board covers the real graph while Life runs; each generation
    # is one path of live cells with its caption, shown in its own slot.
    out.append(f'<path class="l0 f" visibility="hidden" d="{cells_path(board)}">'
               f"{visible_between(HOLD, total, total)}</path>")
    for k, cells in enumerate(gens):
        stop = starts[k + 1] if k + 1 < len(gens) else total
        out.append(f'<g class="f" visibility="hidden">{visible_between(starts[k], stop, total)}'
                   f'<path class="l4" d="{cells_path(cells)}"/>'
                   f'<text x="{LEFT}" y="{ly + 9}">Conway\'s Life, seeded with these days: '
                   f"generation {k}</text></g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    out_path, logins = sys.argv[1], sys.argv[2:]
    token = os.environ["GITHUB_TOKEN"]
    merged = {}
    totals = {}
    shape = None
    for login in logins:
        weeks = calendar(login, token)
        shape = shape or weeks
        totals[login] = sum(c for w in weeks for _, c in w)
        for w in weeks:
            for d, c in w:
                merged[d] = merged.get(d, 0) + c
    weeks = [[(d, merged[d]) for d, _ in w] for w in shape]
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(svg(weeks, totals, logins))


if __name__ == "__main__":
    main()
