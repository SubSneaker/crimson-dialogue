"""Small geometry helpers for drawn areas, in the game's ground coordinates [x, z] (metres).

The page has the same functions in JavaScript (web/app.js, "geometry"); the tests keep both honest
on the Python side. Nothing here is needed by the game: the plugin does its own inside / outside test.
"""
import math

MAX_CORNERS = 400


def polygon_area(points):
    """Signed area (shoelace). Positive when the corners go one way round, negative the other."""
    a = 0.0
    n = len(points)
    for i in range(n):
        x1, z1 = points[i]
        x2, z2 = points[(i + 1) % n]
        a += x1 * z2 - x2 * z1
    return a / 2.0


def _seg_dist(p, a, b):
    """Distance from p to the segment a-b."""
    ax, az = a
    dx, dz = b[0] - ax, b[1] - az
    L = dx * dx + dz * dz
    if L == 0:
        return math.hypot(p[0] - ax, p[1] - az)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - az) * dz) / L))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (az + t * dz))


def _rdp_keep(points, tol):
    """Ramer-Douglas-Peucker on an open line: which corners to keep (first and last always)."""
    n = len(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        best, at = -1.0, -1
        for k in range(i + 1, j):
            d = _seg_dist(points[k], points[i], points[j])
            if d > best:
                best, at = d, k
        if at >= 0 and best > tol:
            keep[at] = True
            stack.append((i, at))
            stack.append((at, j))
    return keep


def tidy(points):
    """Drop repeated corners (also a last corner that repeats the first)."""
    out = []
    for p in points:
        p = [float(p[0]), float(p[1])]
        if not out or (p[0], p[1]) != (out[-1][0], out[-1][1]):
            out.append(p)
    while len(out) > 1 and (out[0][0], out[0][1]) == (out[-1][0], out[-1][1]):
        out.pop()
    return out


def simplify(points, max_corners=MAX_CORNERS):
    """Thin a closed outline to at most `max_corners` corners while keeping its form: the smallest
    Ramer-Douglas-Peucker tolerance (found by halving) that brings it under the limit. Outlines that
    are already small enough are only tidied."""
    pts = tidy(points)
    if len(pts) <= max_corners:
        return pts
    # split the ring at the corner farthest from the first one, so both halves are open lines
    far = max(range(len(pts)), key=lambda k: (pts[k][0] - pts[0][0]) ** 2 + (pts[k][1] - pts[0][1]) ** 2)
    ring = pts[far:] + pts[:far]
    far2 = max(range(len(ring)), key=lambda k: (ring[k][0] - ring[0][0]) ** 2 + (ring[k][1] - ring[0][1]) ** 2)
    a, b = ring[:far2 + 1], ring[far2:] + [ring[0]]
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    lo, hi = 0.0, max(max(xs) - min(xs), max(zs) - min(zs)) or 1.0

    def run(tol):
        ka, kb = _rdp_keep(a, tol), _rdp_keep(b, tol)
        return [p for p, k in zip(a, ka) if k] + [p for p, k in zip(b[1:-1], kb[1:-1]) if k]

    best = run(hi)
    for _ in range(40):
        mid = (lo + hi) / 2
        r = run(mid)
        if len(r) <= max_corners:
            best, hi = r, mid
        else:
            lo = mid
        if hi - lo < 1e-4:
            break
    return best


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _segments_cross(p1, p2, p3, p4):
    d1, d2 = _cross(p3, p4, p1), _cross(p3, p4, p2)
    d3, d4 = _cross(p1, p2, p3), _cross(p1, p2, p4)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4


def self_intersects(points):
    """True when the outline crosses itself somewhere (edges that only touch at a shared corner do not count)."""
    n = len(points)
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segments_cross(a, b, points[j], points[(j + 1) % n]):
                return True
    return False


def contains_point(points, x, z):
    """Even-odd test: is (x, z) inside the outline?"""
    inside = False
    n = len(points)
    j = n - 1
    for i in range(n):
        xi, zi = points[i]
        xj, zj = points[j]
        if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / (zj - zi) + xi:
            inside = not inside
        j = i
    return inside


def area_contains(area, x, z, y=None):
    """Is the ground point (x, z) (at height y, when given) inside a cleaned area?"""
    if y is not None and "minY" in area and not area["minY"] <= y <= area["maxY"]:
        return False
    if area["shape"] == "circle":
        cx, cz = area["center"]
        return (x - cx) ** 2 + (z - cz) ** 2 <= area["radius"] ** 2
    return contains_point(area["points"], x, z)


def bbox(area):
    """[minX, minZ, maxX, maxZ] of a cleaned area."""
    if area["shape"] == "circle":
        (cx, cz), r = area["center"], area["radius"]
        return [cx - r, cz - r, cx + r, cz + r]
    xs = [p[0] for p in area["points"]]
    zs = [p[1] for p in area["points"]]
    return [min(xs), min(zs), max(xs), max(zs)]


def circle_points(cx, cz, r, n=48):
    return [[cx + r * math.cos(2 * math.pi * k / n), cz + r * math.sin(2 * math.pi * k / n)] for k in range(n)]


# ------------------------------------------------------------------ "Where does it count?" (heights in metres)
# Ground places are at most 1,209 m high, sky island places start at about 1,790 m (re\inv\map\FINDINGS.md, C),
# so one height splits them. The page gets these numbers from /api/map (mapdata.load); clean_area allows
# heights from -100000 to 100000.
HEIGHT_GROUND_LOWEST = -1000
HEIGHT_SPLIT = 1400
HEIGHT_SKY_HIGHEST = 100000
WHERE_HEIGHTS = {"ground": (HEIGHT_GROUND_LOWEST, HEIGHT_SPLIT), "sky": (HEIGHT_SPLIT, HEIGHT_SKY_HIGHEST)}


def where_of(area):
    """'ground', 'sky', 'any' (no height range) or 'between' (any other range) for a stored area."""
    lo, hi = area.get("minY"), area.get("maxY")
    if lo is None or hi is None:
        return "any"
    for k, (a, b) in WHERE_HEIGHTS.items():
        if lo == a and hi == b:
            return k
    return "between"
