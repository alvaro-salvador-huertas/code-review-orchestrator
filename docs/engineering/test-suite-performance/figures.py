"""Redraw the three SVGs using only Python and the frozen measurements."""
from itertools import accumulate
from xml.sax.saxutils import escape

from measurements import DATA, module_times, rows


BLUE = "#075a9c"
RUST = "#a23e09"
INK = "#1f2c38"
GRID = "#c9d2db"


def label(x, y, text, anchor="middle", color=INK):
    return (f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" '
            f'fill="{color}">{escape(str(text))}</text>')


def line(x, y, u, v, color=GRID):
    return (f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{u:.2f}" y2="{v:.2f}" '
            f'stroke="{color}" stroke-width="1.5"/>')


def marker(x, y, circle):
    if circle:
        return f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{BLUE}"/>'
    return f'<rect x="{x-4:.2f}" y="{y-4:.2f}" width="8" height="8" fill="{RUST}"/>'


def save(name, title, parts):
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="370" viewBox="0 0 640 370">',
        f'<title>{escape(title)}</title>',
        '<rect width="640" height="370" fill="white"/>',
        '<g font-family="Arial, Helvetica, sans-serif" font-size="19">',
        *parts, '</g>', '</svg>', ''
    ]
    path = DATA.parent / "figures" / f"{name}.svg"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes("\n".join(svg).encode("utf-8"))


def history():
    data = rows("ci")
    chart = [label(18, 30, "Job duration (s)", "start"),
             marker(307, 23, True), label(321, 30, "Pull request", "start"),
             marker(475, 23, False), label(489, 30, "Push to main", "start")]
    first, last = int(data[0]["run"]), int(data[-1]["run"])

    def x(run):
        return 68 + 540 * (run - first) / (last - first)

    def y(seconds):
        return 300 - (seconds - 300) * 0.74

    for sec in range(300, 601, 50):
        chart += [label(55, y(sec) + 6, sec, "end"),
                  line(63, y(sec), 614, y(sec), INK if sec == 600 else GRID)]
    chart.append(label(66, y(600) - 9, "Original limit", "start"))
    for run in [first, 125, 137, 149, 161, last]:
        chart.append(label(x(run), 326, run))
    for r in data:
        chart.append(marker(x(int(r["run"])), y(int(r["job_s"])), r["event"] == "pull_request"))
    chart.append(label(335, 357, "Workflow run number"))
    save("ci", "Ordinary GitHub Actions jobs by event", chart)


def pairs():
    data = [r for r in rows("pairs") if r["version"] == "V2"]
    chart = [label(18, 29, "Pair / order", "start"),
             marker(223, 22, True), label(238, 29, "A  Sequential", "start"),
             marker(409, 22, False), label(424, 29, "B  Two workers", "start")]
    for sec in range(0, 501, 100):
        chart += [line(105 + sec, 49, 105 + sec, 298), label(105 + sec, 323, sec)]
    for i, r in enumerate(data):
        y = 73 + i * 50
        a, b = 105 + float(r["a_wall"]), 105 + float(r["b_wall"])
        chart += [label(20, y+6, f"{r['pair']}    {r['order']}", "start"),
                  line(b, y, a, y, "#687785"), marker(a, y, True), marker(b, y, False),
                  label(b-13, y+6, r["b_wall"], "end", RUST),
                  label(a+13, y+6, r["a_wall"], "start", BLUE)]
    chart.append(label(356, 355, "Local command wall time (s)"))
    save("pairs", "V2 elapsed seconds within each local pair", chart)


def modules():
    profile = rows("profile")
    ranked = module_times(profile)
    cumulative = list(accumulate((t for _, t in ranked), initial=0))
    n, total = len(ranked), cumulative[-1]
    points = [(76 + i * 526 / n, 298 - 232 * t / total) for i, t in enumerate(cumulative)]
    chart = [label(16, 29, "Cumulative share of method time (%)", "start")]
    for value in range(0, 101, 25):
        y = 298 - 2.32 * value
        chart += [label(60, y + 6, value, "end"), line(75, y, 603, y)]
    for rank in [0, 7, 20, 30, 40, 50, n]:
        chart.append(label(points[rank][0], 324, rank))
    x, y = points[7]
    path = " ".join(f"{u:.2f},{v:.2f}" for u, v in points)
    chart += [line(x, y, x, 298, RUST),
              f'<polyline points="{path}" fill="none" stroke="{BLUE}" stroke-width="3"/>',
              marker(x, y, False),
              label(x+22, y+23, f"First seven modules: {100*cumulative[7]/total:.2f}%", "start", RUST),
              label(330, 356, "Modules included, slowest first")]
    save("modules", "Local profile across modules ordered by total method time", chart)


if __name__ == "__main__":
    history()
    pairs()
    modules()
