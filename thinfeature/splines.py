"""B-сплайны: ориентация, адаптивное смещение и плоские проверки."""
from math import atan2, comb, pi, sqrt

from FreeCAD import Vector as V
import Part

from .i18n import tr

Z = V(0, 0, 1)
EPS = 1e-7
BOUNDARY_TOL = 1e-3
FIT_TOL = 2e-4
TRIM_TOL = 1e-5
TANGENT_DOT = 1.0 - 2e-8


class NeedExtension(Exception):
    """Внутренний сигнал: пересечение вне построенного продления сплайна."""


def _flag(obj, name):
    value = getattr(obj, name, None)
    if value is None:
        return False
    try:
        return bool(value() if callable(value) else value)
    except Exception:
        return False


def _prop(obj, name, default=None):
    value = getattr(obj, name, default)
    try:
        return value() if callable(value) else value
    except Exception:
        return default


def curve_params(curve):
    first = _prop(curve, "FirstParameter", None)
    last = _prop(curve, "LastParameter", None)
    if first is None or last is None:
        knots = _prop(curve, "getKnots", None)
        if not knots:
            raise ValueError(tr("Не удалось определить параметры B-сплайна.",
                                "Could not determine the B-spline parameters."))
        first, last = knots[0], knots[-1]
    first, last = float(first), float(last)
    if not (first < last) or last - first <= EPS:
        raise ValueError(tr("Вырожденное ребро.",
                            "Degenerate edge."))
    return first, last


def point(curve, u):
    p = curve.value(float(u))
    return V(p.x, p.y, p.z)


def derivative1(curve, u, first, last):
    span = last - first
    h = max(span * 1e-5, 1e-12)
    if u + 2.0 * h <= last:
        p0 = point(curve, u)
        p1 = point(curve, u + h)
        p2 = point(curve, u + 2.0 * h)
        return (p0 * -3.0 + p1 * 4.0 - p2) * (0.5 / h)
    if u - 2.0 * h >= first:
        p0 = point(curve, u)
        p1 = point(curve, u - h)
        p2 = point(curve, u - 2.0 * h)
        return (p0 * 3.0 - p1 * 4.0 + p2) * (0.5 / h)
    h = min(h, span * 0.25)
    if h <= 0:
        raise ValueError(tr("Сплайн вырожден.",
                            "Degenerate spline."))
    lo = max(first, u - h)
    hi = min(last, u + h)
    if hi <= lo:
        raise ValueError(tr("Сплайн вырожден.",
                            "Degenerate spline."))
    return (point(curve, hi) - point(curve, lo)) * (1.0 / (hi - lo))


def to_shape(curve):
    if hasattr(curve, "toShape"):
        return curve.toShape()
    return Part.Edge(curve)


def is_periodic(curve):
    return _flag(curve, "isPeriodic")


def curve_endpoints(curve):
    first, last = curve_params(curve)
    return point(curve, first), point(curve, last)


def is_closed_curve(curve):
    if _flag(curve, "isPeriodic") or _flag(curve, "isClosed"):
        return True
    a, b = curve_endpoints(curve)
    return (a - b).Length <= EPS


def _circumcenter(a, b, c):
    ax, ay = a.x, a.y
    bx, by = b.x, b.y
    cx, cy = c.x, c.y
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) <= 1e-12:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return ux, uy


def circle_from_spline(curve):
    """Возвращает Part.Circle, если замкнутый сплайн точно задаёт окружность."""
    if not is_closed_curve(curve):
        return None
    first, last = curve_params(curve)
    count = 32
    pts = [point(curve, first + (last - first) * i / float(count))
           for i in range(count)]
    center = None
    for i, j, k in ((0, count // 3, 2 * count // 3),
                    (1, count // 3 + 1, 2 * count // 3 + 1),
                    (0, count // 4, count // 2)):
        center = _circumcenter(pts[i], pts[j], pts[k])
        if center is not None:
            break
    if center is None:
        return None
    cx, cy = center
    radius = sqrt((pts[0].x - cx) ** 2 + (pts[0].y - cy) ** 2)
    if radius <= EPS:
        return None
    if any(abs(p.z) > EPS for p in pts):
        return None
    tol = max(EPS, radius * 1e-9)
    for p in pts:
        r = sqrt((p.x - cx) ** 2 + (p.y - cy) ** 2)
        if abs(r - radius) > tol:
            return None
    # Обычный полиномиальный сплайн не может точно описать окружность.
    if not _flag(curve, "isRational"):
        return None
    center_point = V(cx, cy, 0)
    direction = 0
    sweep = 0.0
    for arc in curve.toBezier():
        poles = [p - center_point for p in arc.getPoles()]
        weights = arc.getWeights()
        if min(weights) <= 0 or any(abs(p.z) > EPS for p in poles):
            return None
        # Упорядоченные радиус-векторы в пределах полукруга исключают
        # обратный ход внутри участка с положительными весами.
        for i, a in enumerate(poles):
            for b in poles[i + 1:]:
                cross = a.cross(b).z
                if not cross or cross * direction < 0:
                    return None
                direction = 1 if cross > 0 else -1
        sweep += atan2(abs(poles[0].cross(poles[-1]).z), poles[0].dot(poles[-1]))
        # Коэффициенты Бернштейна для |P|² - R² W², где кривая равна P/W.
        # Ограничиваем каждый коэффициент относительно соответствующего
        # коэффициента W², чтобы контролировать весь участок между узлами.
        n = len(poles) - 1
        factors = [comb(n, i) * w for i, w in enumerate(weights)]
        for k in range(2 * n + 1):
            residual = scale = 0.0
            for i in range(max(0, k - n), min(n, k) + 1):
                j = k - i
                weight = factors[i] * factors[j]
                residual += weight * (poles[i].dot(poles[j]) - radius * radius)
                scale += weight
            if abs(residual) > scale * radius * tol:
                return None
    if abs(sweep - 2 * pi) > EPS / radius:
        return None
    return Part.Circle(center_point, Z, radius)


class SplineData:
    """Ориентированный доступ к B-сплайну; t меняется от 0 до 1 по обходу."""

    def __init__(self, curve, reverse=False, u0=None, u1=None):
        self.curve = curve
        self.first, self.last = curve_params(curve)
        full = (u0 is None or u1 is None)
        if full:
            self.u0 = self.last if reverse else self.first
            self.u1 = self.first if reverse else self.last
        else:
            self.u0 = float(u0)
            self.u1 = float(u1)
        self.reverse = bool(reverse) or (self.u1 < self.u0)
        self.span = abs(self.u1 - self.u0)
        if self.span <= EPS:
            raise ValueError(tr("Вырожденное ребро.",
                                "Degenerate edge."))
        self.full = full
        self.periodic = bool(full and is_periodic(curve))
        self.closed = bool(full and is_closed_curve(curve))

    def u(self, t):
        return self.u0 + (self.u1 - self.u0) * float(t)

    def point(self, t):
        return point(self.curve, self.u(t))

    def derivative(self, t):
        u = self.u(t)
        return derivative1(self.curve, u, self.first, self.last) * (self.u1 - self.u0)

    def speed(self, t):
        return self.derivative(t).Length

    def tangent(self, t):
        d = self.derivative(t)
        n = d.Length
        if n <= EPS:
            raise ValueError(tr("Сплайн вырожден.",
                                "Degenerate spline."))
        return d * (1.0 / n)


def build_bspline(poles, mults, knots, degree, periodic=False, weights=None):
    poles = [V(p.x, p.y, p.z) for p in poles]
    if weights is None:
        weights = [1.0] * len(poles)
    errors = []
    variants = (
        (poles, list(mults), list(knots), bool(periodic), int(degree), list(weights), True),
        (poles, list(mults), list(knots), bool(periodic), int(degree), list(weights)),
        (poles, list(mults), list(knots), bool(periodic), int(degree)),
    )
    for args in variants:
        curve = Part.BSplineCurve()
        try:
            curve.buildFromPolesMultsKnots(*args)
            return curve
        except Exception as exc:
            errors.append(exc)
    raise ValueError(tr("Не удалось построить B-сплайн. {}",
                        "Could not create the B-spline. {}").format(errors[-1] if errors else ""))


def _find_span(knots, n_poles, degree, u):
    n = n_poles - 1
    if u >= knots[n + 1]:
        return n
    if u <= knots[degree]:
        return degree
    low = degree
    high = n + 1
    mid = (low + high) // 2
    while u < knots[mid] or u >= knots[mid + 1]:
        if u < knots[mid]:
            high = mid
        else:
            low = mid
        mid = (low + high) // 2
    return mid


def _basis_row(knots, n_poles, degree, u):
    span = _find_span(knots, n_poles, degree, u)
    n = [0.0] * (degree + 1)
    left = [0.0] * (degree + 1)
    right = [0.0] * (degree + 1)
    n[0] = 1.0
    for j in range(1, degree + 1):
        left[j] = u - knots[span + 1 - j]
        right[j] = knots[span + j] - u
        saved = 0.0
        for r in range(j):
            denom = right[r + 1] + left[j - r]
            temp = n[r] / denom if abs(denom) > 1e-15 else 0.0
            n[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        n[j] = saved
    row = [0.0] * n_poles
    for j in range(degree + 1):
        idx = span - degree + j
        if 0 <= idx < n_poles:
            row[idx] = n[j]
    return row


def _solve(matrix, rhs):
    size = len(matrix)
    if size == 0:
        raise ValueError(tr("Недостаточно данных для построения смещения сплайна.",
                            "Insufficient data to construct the spline offset."))
    for col in range(size):
        pivot = max(range(col, size), key=lambda r: abs(matrix[r][col]))
        if abs(matrix[pivot][col]) < 1e-14:
            raise ValueError(tr("Не удалось построить гладкое смещение сплайна.",
                                "Could not create a smooth spline offset."))
        if pivot != col:
            matrix[col], matrix[pivot] = matrix[pivot], matrix[col]
            rhs[col], rhs[pivot] = rhs[pivot], rhs[col]
        pv = matrix[col][col]
        for row in range(col + 1, size):
            if matrix[row][col] == 0.0:
                continue
            factor = matrix[row][col] / pv
            matrix[row][col] = 0.0
            for c in range(col + 1, size):
                matrix[row][c] -= factor * matrix[col][c]
            rhs[row] = rhs[row] - rhs[col] * factor
    result = [V(0, 0, 0)] * size
    for row in range(size - 1, -1, -1):
        value = rhs[row]
        for col in range(row + 1, size):
            if matrix[row][col]:
                value = value - result[col] * matrix[row][col]
        denom = matrix[row][row]
        if abs(denom) < 1e-14:
            raise ValueError(tr("Не удалось построить гладкое смещение сплайна.",
                                "Could not create a smooth spline offset."))
        result[row] = value * (1.0 / denom)
    return result


def _interpolate_open(samples, targets, d0, d1):
    if len(samples) < 3:
        raise ValueError(tr("Недостаточно точек для смещения сплайна.",
                            "Too few points to offset the spline."))
    m = len(samples) - 1
    n_poles = m + 3
    unique_knots = [0.0] + list(samples[1:-1]) + [1.0]
    mults = [4] + [1] * (m - 1) + [4]
    knots = []
    for value, mult in zip(unique_knots, mults):
        knots.extend([value] * mult)
    poles = [V(0, 0, 0)] * n_poles
    poles[0] = targets[0]
    poles[1] = targets[0] + d0 * (samples[1] / 3.0)
    poles[n_poles - 1] = targets[-1]
    poles[n_poles - 2] = targets[-1] - d1 * ((1.0 - samples[-2]) / 3.0)
    free = list(range(2, n_poles - 2))
    if not free:
        raise ValueError(tr("Недостаточно данных для смещения сплайна.",
                            "Insufficient data to offset the spline."))
    fixed = (0, 1, n_poles - 2, n_poles - 1)
    matrix, rhs = [], []
    for k in range(1, m):
        row = _basis_row(knots, n_poles, 3, samples[k])
        value = targets[k]
        for idx in fixed:
            coeff = row[idx]
            if coeff:
                value = value - poles[idx] * coeff
        matrix.append([row[idx] for idx in free])
        rhs.append(value)
    solution = _solve(matrix, rhs)
    for idx, value in zip(free, solution):
        poles[idx] = value
    return build_bspline(poles, mults, unique_knots, 3, periodic=False)


def _initial_samples(required, initial):
    initial = max(4, int(initial))
    keys = [0.0, 1.0]
    for value in required:
        value = float(value)
        if 1e-5 < value < 1.0 - 1e-5:
            keys.append(value)
    keys = sorted(set(keys))
    samples = []
    for i in range(len(keys) - 1):
        a, b = keys[i], keys[i + 1]
        parts = max(1, int(round((b - a) * float(initial))))
        for j in range(parts + 1):
            x = a + (b - a) * j / float(parts)
            if not samples or abs(x - samples[-1]) > 1e-12:
                samples.append(x)
    samples[0], samples[-1] = 0.0, 1.0
    return samples


def _fit_open_curve(target_p, d0, d1, tol, initial=9, max_points=360,
                    required=(), tangents=()):
    samples = _initial_samples(required, initial)
    tangent_checks = [(float(x), t) for x, t in tangents if 1e-5 < float(x) < 1.0 - 1e-5]
    for _ in range(16):
        targets = [target_p(x) for x in samples]
        curve = _interpolate_open(samples, targets, d0, d1)
        first, last = curve_params(curve)
        additions = []
        for i in range(len(samples) - 1):
            a, b = samples[i], samples[i + 1]
            for frac in (0.25, 0.5, 0.75):
                x = a + (b - a) * frac
                q = target_p(x)
                r = point(curve, first + (last - first) * x)
                if (q - r).Length > tol:
                    additions.append(x)
        for x, expected_tangent in tangent_checks:
            param = first + (last - first) * x
            derivative = derivative1(curve, param, first, last)
            length = derivative.Length
            if length <= EPS:
                additions.extend([max(0.0, x - 1e-4), min(1.0, x + 1e-4)])
                continue
            cosine = (derivative * (1.0 / length)).dot(expected_tangent)
            if cosine < TANGENT_DOT:
                index = min(range(len(samples)), key=lambda k: abs(samples[k] - x))
                left = samples[index] - samples[index - 1] if index > 0 else samples[index]
                right = (samples[index + 1] - samples[index]
                         if index + 1 < len(samples) else 1.0 - samples[index])
                gap = min(left, right)
                if gap <= 0:
                    gap = max(left, right)
                delta = max(gap * 0.3, 1e-5)
                for candidate in (x - delta, x + delta):
                    if 0.0 < candidate < 1.0:
                        additions.append(candidate)
        additions = sorted(x for x in additions if 0.0 < x < 1.0)
        unique = []
        for x in additions:
            if all(abs(x - y) > 1e-9 for y in samples + unique):
                unique.append(x)
        if not unique:
            return curve
        if len(samples) + len(unique) > max_points:
            raise ValueError(tr("Не удалось аппроксимировать смещение сплайна с точностью 0,001 мм.",
                                "Could not approximate the spline offset within 0.001 mm."))
        samples = sorted(samples + unique)
    raise ValueError(tr("Не удалось аппроксимировать смещение сплайна с точностью 0,001 мм.",
                        "Could not approximate the spline offset within 0.001 mm."))


def _point_segment_distance(point_value, a, b):
    dx = b.x - a.x
    dy = b.y - a.y
    den = dx * dx + dy * dy
    if den <= 1e-24:
        return sqrt((point_value.x - a.x) ** 2 + (point_value.y - a.y) ** 2)
    t = ((point_value.x - a.x) * dx + (point_value.y - a.y) * dy) / den
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    qx = a.x + t * dx
    qy = a.y + t * dy
    return sqrt((point_value.x - qx) ** 2 + (point_value.y - qy) ** 2)


def _point_to_polyline(point_value, points):
    if not points:
        return float("inf")
    if len(points) == 1:
        return (point_value - points[0]).Length
    return min(_point_segment_distance(point_value, points[i], points[i + 1])
               for i in range(len(points) - 1))


def _dist_point_shape(point_value, shape):
    try:
        result = Part.Vertex(point_value).distToShape(shape)
        if isinstance(result, (tuple, list)):
            return float(result[0])
        return float(result)
    except Exception:
        return None


def _periodic_error(curve, target, samples, stop):
    shape = to_shape(curve)
    curve_poly = None
    max_error = 0.0
    count = max(96, int(samples))
    for i in range(count):
        q = target(i / float(count))
        dist = _dist_point_shape(q, shape)
        if dist is None:
            if curve_poly is None:
                first, last = curve_params(curve)
                curve_poly = [point(curve, first + (last - first) * j / 512.0)
                              for j in range(513)]
            dist = _point_to_polyline(q, curve_poly)
        if dist > max_error:
            max_error = dist
        if max_error > stop:
            return max_error
    return max_error


def _fit_periodic_offset(sd, d):
    def target(t):
        return sd.point(t) + Z.cross(sd.tangent(t)) * d

    count = 16
    for _ in range(6):
        pts = [target(i / float(count)) for i in range(count)]
        curve = Part.BSplineCurve()
        try:
            curve.interpolate(pts, True, 1e-7)
        except TypeError:
            try:
                curve.interpolate(pts, True)
            except Exception as exc:
                raise ValueError(tr("Не удалось построить периодическое смещение: {}",
                                    "Could not create the periodic offset. {}").format(exc))
        except Exception as exc:
            raise ValueError(tr("Не удалось построить периодическое смещение: {}",
                                "Could not create the periodic offset. {}").format(exc))
        if not is_closed_curve(curve):
            raise ValueError(tr("Периодическое смещение не замкнуто.",
                                "The periodic offset is open."))
        error = _periodic_error(curve, target, max(96, count * 3), FIT_TOL)
        if error <= FIT_TOL:
            return curve
        count *= 2
    raise ValueError(tr("Не удалось аппроксимировать смещение периодического сплайна.",
                        "Could not approximate the periodic spline offset."))


def _check_regularity(sd, d):
    if abs(d) <= EPS:
        return
    params = set(i / 64.0 for i in range(1, 64))
    knots = _prop(sd.curve, "getKnots", None)
    if knots:
        denom = sd.u1 - sd.u0
        if abs(denom) > EPS:
            for uk in knots:
                t = (float(uk) - sd.u0) / denom
                if 0.0 < t < 1.0:
                    params.add(t)
    h = 1e-4
    def offset_factor(t):
        # Отношение скоростей смещения и исходной кривой равно 1 - d*k.
        t1 = max(0.0, t - h)
        t2 = min(1.0, t + h)
        tangent = sd.tangent(t)
        speed = sd.speed(t)
        if speed <= EPS:
            raise ValueError(tr("Сплайн вырожден.",
                                "Degenerate spline."))
        q1 = sd.point(t1) + Z.cross(sd.tangent(t1)) * d
        q2 = sd.point(t2) + Z.cross(sd.tangent(t2)) * d
        return (q2 - q1).dot(tangent) / ((t2 - t1) * speed)

    factor, t = min((offset_factor(t), t) for t in params)
    if factor > 1e-6:
        return
    # Уточняем место изгиба для диагностики только после отказа.
    step = 1 / 64
    for _ in range(10):
        step *= 0.5
        for u in (t - step, t + step):
            if 0 <= u <= 1:
                factor, t = min((factor, t), (offset_factor(u), u))
    radius = abs(d) / (1 - factor)
    point_on_curve = sd.point(t)
    raise ValueError(tr(
        "Слишком тесный изгиб сплайна около X={:.2f}, Y={:.2f} мм в эскизе. "
        "Радиус ≈ {:.3f} мм, смещение {:.3f} мм. Уменьшите толщину или увеличьте радиус.",
        "Tight spline bend near X={:.2f}, Y={:.2f} mm in the sketch. "
        "Radius ≈ {:.3f} mm, offset {:.3f} mm. Reduce the thickness or increase the radius."
    ).format(point_on_curve.x, point_on_curve.y, radius, abs(d)))


def _target_factory(sd, d, margin):
    t0 = sd.tangent(0.0)
    t1 = sd.tangent(1.0)
    speed0 = sd.speed(0.0)
    speed1 = sd.speed(1.0)
    if speed0 <= EPS or speed1 <= EPS:
        raise ValueError(tr("Сплайн вырожден.",
                            "Degenerate spline."))
    p0 = sd.point(0.0)
    p1 = sd.point(1.0)
    e0 = margin / speed0 if margin > 0 else 0.0
    e1 = margin / speed1 if margin > 0 else 0.0
    tmin = -e0
    tmax = 1.0 + e1
    tspan = tmax - tmin
    if tspan <= EPS:
        raise ValueError(tr("Сплайн вырожден.",
                            "Degenerate spline."))

    def source_at(t):
        if t < 0.0:
            return p0 + t0 * (t * speed0), t0
        if t > 1.0:
            return p1 + t1 * ((t - 1.0) * speed1), t1
        return sd.point(t), sd.tangent(t)

    def target_t(t):
        p, tangent = source_at(t)
        return p + Z.cross(tangent) * d

    def target_p(x):
        return target_t(tmin + x * tspan)

    d0 = t0 * (speed0 * tspan)
    d1 = t1 * (speed1 * tspan)
    return target_t, target_p, tmin, tmax, tspan, d0, d1


def _seam_smooth(sd):
    try:
        if (sd.point(0.0) - sd.point(1.0)).Length > EPS:
            return False
        return sd.tangent(0.0).dot(sd.tangent(1.0)) >= 1.0 - 1e-6
    except Exception:
        return False


def make_offset(sd, d, margin_scale=1.0):
    _check_regularity(sd, d)
    if sd.closed and (sd.periodic or _seam_smooth(sd)):
        curve = _fit_periodic_offset(sd, d)
        first, last = curve_params(curve)
        return curve, first, last, True
    base = max(2.0 * abs(d), 1.0)
    margin = base * float(margin_scale)
    _, target_p, tmin, tmax, tspan, d0, d1 = _target_factory(sd, d, margin)
    p0n = (0.0 - tmin) / tspan
    p1n = (1.0 - tmin) / tspan
    curve = _fit_open_curve(
        target_p, d0, d1, FIT_TOL,
        required=(p0n, p1n),
        tangents=((p0n, sd.tangent(0.0)), (p1n, sd.tangent(1.0))))
    first, last = curve_params(curve)

    def mapped(x):
        return first + (last - first) * x

    p0 = mapped(p0n)
    p1 = mapped(p1n)
    return curve, p0, p1, False


def closest_parameter(curve, target_point, lo, hi):
    if hi <= lo:
        raise ValueError(tr("Контур исчезает. Уменьшите толщину.",
                            "The profile collapses. Reduce the thickness."))
    count = 64
    best_t, best_d = lo, None
    for i in range(count + 1):
        t = lo + (hi - lo) * i / float(count)
        dist = (point(curve, t) - target_point).Length
        if best_d is None or dist < best_d:
            best_d, best_t = dist, t
    step = (hi - lo) / float(count)
    a = max(lo, best_t - step)
    b = min(hi, best_t + step)
    if b <= a:
        return best_t, best_d
    gr = (sqrt(5.0) - 1.0) / 2.0
    c = b - gr * (b - a)
    d = a + gr * (b - a)
    fc = (point(curve, c) - target_point).Length
    fd = (point(curve, d) - target_point).Length
    for _ in range(60):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - gr * (b - a)
            fc = (point(curve, c) - target_point).Length
        else:
            a, c, fc = c, d, fd
            d = a + gr * (b - a)
            fd = (point(curve, d) - target_point).Length
    t = 0.5 * (a + b)
    dist = (point(curve, t) - target_point).Length
    if best_d is not None and best_d < dist:
        return best_t, best_d
    return t, dist


def subcurve_shape(curve, p0, p1):
    first, last = curve_params(curve)
    if p1 < p0:
        p0, p1 = p1, p0
    if p0 <= first + EPS and p1 >= last - EPS:
        return to_shape(curve)
    try:
        if hasattr(curve, "copy"):
            trimmed = curve.copy()
        else:
            trimmed = Part.BSplineCurve(curve)
        trimmed.segment(p0, p1)
        return to_shape(trimmed)
    except Exception:
        pass
    span = p1 - p0
    if span <= EPS:
        raise ValueError(tr("Контур исчезает. Уменьшите толщину.",
                            "The profile collapses. Reduce the thickness."))

    def target(x):
        return point(curve, p0 + span * x)

    d0 = derivative1(curve, p0, first, last) * span
    d1 = derivative1(curve, p1, first, last) * span
    fitted = _fit_open_curve(target, d0, d1, FIT_TOL * 0.5, initial=9, max_points=140)
    return to_shape(fitted)


def _adaptive_polyline(func, flat_tol=1e-3, max_points=800, max_depth=10):
    initial = 16
    params = [i / float(initial) for i in range(initial + 1)]
    values = [func(x) for x in params]
    out = [values[0]]
    count = [1]

    def rec(t0, q0, t1, q1, depth):
        if count[0] >= max_points:
            return
        tm = 0.5 * (t0 + t1)
        qm = func(tm)
        if depth >= max_depth or _point_segment_distance(qm, q0, q1) <= flat_tol:
            out.append(q1)
            count[0] += 1
            return
        rec(t0, q0, tm, qm, depth + 1)
        rec(tm, qm, t1, q1, depth + 1)

    for i in range(initial):
        rec(params[i], values[i], params[i + 1], values[i + 1], 0)
    return out


def _orientation(a, b, c):
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def _polyline_self_intersects(points, closed):
    segments = len(points) - 1
    if segments < 2:
        return False
    for i in range(segments):
        a, b = points[i], points[i + 1]
        minx1, maxx1 = sorted((a.x, b.x))
        miny1, maxy1 = sorted((a.y, b.y))
        for j in range(i + 1, segments):
            if j == i + 1:
                continue
            if closed and i == 0 and j == segments - 1:
                continue
            c, d = points[j], points[j + 1]
            minx2, maxx2 = sorted((c.x, d.x))
            miny2, maxy2 = sorted((c.y, d.y))
            if maxx1 < minx2 - EPS or maxx2 < minx1 - EPS:
                continue
            if maxy1 < miny2 - EPS or maxy2 < miny1 - EPS:
                continue
            o1 = _orientation(a, b, c)
            o2 = _orientation(a, b, d)
            o3 = _orientation(c, d, a)
            o4 = _orientation(c, d, b)
            if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and \
               ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
                return True
            if (_point_segment_distance(c, a, b) <= EPS or
                    _point_segment_distance(d, a, b) <= EPS or
                    _point_segment_distance(a, c, d) <= EPS or
                    _point_segment_distance(b, c, d) <= EPS):
                return True
    return False


def part_self_intersects(part, closed=False):
    if part.source is not None:
        func = part.data.point
        is_closed = bool(closed) or part.data.closed
    else:
        first, last = curve_params(part.geom)
        lo, hi = part.p0, part.p1
        func = lambda x: point(part.geom, lo + (hi - lo) * x)
        is_closed = bool(closed) or part.periodic_curve
    pts = _adaptive_polyline(func)
    if len(pts) < 2:
        return False
    if is_closed and (pts[0] - pts[-1]).Length <= EPS:
        pass
    return _polyline_self_intersects(pts, is_closed)


class SplineSegment:
    """Сегмент контура по B-сплайну: исходный или смещённый."""

    is_spline = True

    def __init__(self):
        self.source = None
        self.reverse = False
        self.data = None
        self.geom = None
        self.p0 = None
        self.p1 = None
        self.periodic_curve = False
        self.closed_source = False
        self.a = V(0, 0, 0)
        self.b = V(0, 0, 0)

    @classmethod
    def from_source(cls, curve, reverse=False, a=None, b=None, u0=None, u1=None,
                    closed=None):
        obj = cls()
        obj.source = curve
        obj.reverse = bool(reverse)
        obj.data = SplineData(curve, obj.reverse, u0, u1)
        obj.reverse = obj.data.reverse
        obj.geom = None
        obj.periodic_curve = False
        if closed is None:
            full = (u0 is None and u1 is None)
            closed = bool(obj.data.closed and full)
        obj.closed_source = bool(closed)
        obj.a = a if a is not None else obj.data.point(0.0)
        obj.b = b if b is not None else obj.data.point(1.0)
        return obj

    @classmethod
    def from_offset(cls, curve, p0, p1, periodic_curve=False, closed_source=False):
        obj = cls()
        obj.source = None
        obj.reverse = False
        obj.data = None
        obj.geom = curve
        obj.p0 = float(p0)
        obj.p1 = float(p1)
        obj.periodic_curve = bool(periodic_curve)
        obj.closed_source = bool(closed_source)
        obj.a = point(curve, obj.p0)
        obj.b = obj.a if obj.periodic_curve else point(curve, obj.p1)
        return obj

    def full_edge_shape(self):
        if self.source is not None:
            lo = min(self.data.u0, self.data.u1)
            hi = max(self.data.u0, self.data.u1)
            first, last = curve_params(self.source)
            if lo <= first + EPS and hi >= last - EPS:
                shape = to_shape(self.source)
            else:
                shape = subcurve_shape(self.source, lo, hi)
            if self.data.u1 < self.data.u0:
                shape.reverse()
            return shape
        return to_shape(self.geom)

    def edge(self):
        if self.source is not None:
            return self.full_edge_shape()
        if self.periodic_curve:
            return to_shape(self.geom)
        return subcurve_shape(self.geom, self.p0, self.p1)

    def _closest_source_t(self, target_point):
        sd = self.data
        count = 48
        best_t, best_d = 0.0, None
        for i in range(count + 1):
            t = i / float(count)
            dist = (sd.point(t) - target_point).Length
            if best_d is None or dist < best_d:
                best_d, best_t = dist, t
        step = 1.0 / float(count)
        a = max(0.0, best_t - step)
        b = min(1.0, best_t + step)
        gr = (sqrt(5.0) - 1.0) / 2.0
        c = b - gr * (b - a)
        d = a + gr * (b - a)
        fc = (sd.point(c) - target_point).Length
        fd = (sd.point(d) - target_point).Length
        for _ in range(50):
            if fc < fd:
                b, d, fd = d, c, fc
                c = b - gr * (b - a)
                fc = (sd.point(c) - target_point).Length
            else:
                a, c, fc = c, d, fd
                d = a + gr * (b - a)
                fd = (sd.point(d) - target_point).Length
        return 0.5 * (a + b)

    def tangent(self, p):
        if self.source is not None:
            if (p - self.a).Length <= EPS:
                return self.data.tangent(0.0)
            if (p - self.b).Length <= EPS:
                return self.data.tangent(1.0)
            return self.data.tangent(self._closest_source_t(p))
        if (p - self.a).Length <= EPS:
            u = self.p0
        elif (p - self.b).Length <= EPS:
            u = self.p1
        else:
            u, _ = closest_parameter(self.geom, p, self.p0, self.p1)
        first, last = curve_params(self.geom)
        d = derivative1(self.geom, u, first, last)
        length = d.Length
        if length <= EPS:
            raise ValueError(tr("Сплайн вырожден.",
                                "Degenerate spline."))
        return d * (1.0 / length)

    def shifted(self, d, margin_scale=1.0):
        if self.source is None:
            raise ValueError(tr("Внутренняя ошибка смещения сплайна.",
                                "Internal error offsetting the spline."))
        curve, p0, p1, periodic_curve = make_offset(self.data, float(d), margin_scale)
        return SplineSegment.from_offset(curve, p0, p1, periodic_curve=periodic_curve,
                                         closed_source=self.data.closed)

    def trim_start(self, target_point):
        if self.source is not None:
            raise ValueError(tr("Внутренняя ошибка обрезки сплайна.",
                                "Internal error trimming the spline."))
        first, _ = curve_params(self.geom)
        p, dist = closest_parameter(self.geom, target_point, first, self.p1)
        if dist > TRIM_TOL:
            raise NeedExtension()
        if p >= self.p1 - EPS:
            raise ValueError(tr("Контур исчезает. Уменьшите толщину.",
                                "The profile collapses. Reduce the thickness."))
        self.p0 = p
        self.a = point(self.geom, p)

    def trim_end(self, target_point):
        if self.source is not None:
            raise ValueError(tr("Внутренняя ошибка обрезки сплайна.",
                                "Internal error trimming the spline."))
        _, last = curve_params(self.geom)
        p, dist = closest_parameter(self.geom, target_point, self.p0, last)
        if dist > TRIM_TOL:
            raise NeedExtension()
        if p <= self.p0 + EPS:
            raise ValueError(tr("Контур исчезает. Уменьшите толщину.",
                                "The profile collapses. Reduce the thickness."))
        self.p1 = p
        self.b = point(self.geom, p)

    def snap_closed(self):
        if self.source is not None:
            return
        if self.periodic_curve:
            self.a = self.b = point(self.geom, self.p0)
            return
        if (self.a - self.b).Length <= EPS:
            common = (self.a + self.b) * 0.5
            self.a = common
            self.b = common

    def sample(self, count=16):
        count = max(2, int(count))
        if self.source is not None:
            return [self.data.point(i / float(count)) for i in range(count + 1)]
        return [point(self.geom, self.p0 + (self.p1 - self.p0) * i / float(count))
                for i in range(count + 1)]

    def edge_length(self):
        shape = self.edge()
        try:
            return float(shape.Length)
        except Exception:
            pts = self.sample(64)
            return sum((pts[i] - pts[i + 1]).Length for i in range(len(pts) - 1))


def split_spline_edges(part, pieces=8):
    """Разбивает гладкое B-сплайн-ребро на участки для устойчивого интегрирования."""
    if part.source is not None:
        curve = part.source
        u0, u1 = part.data.u0, part.data.u1
    else:
        curve = part.geom
        u0, u1 = part.p0, part.p1
    lo, hi = sorted((float(u0), float(u1)))
    if hi - lo <= EPS:
        return [part.edge()]
    count = max(2, int(pieces or 8))
    result = []
    try:
        for k in range(count):
            a = lo + (hi - lo) * k / float(count)
            b = lo + (hi - lo) * (k + 1) / float(count)
            if hasattr(curve, "copy"):
                trimmed = curve.copy()
            else:
                trimmed = Part.BSplineCurve(curve)
            trimmed.segment(a, b)
            result.append(to_shape(trimmed))
    except Exception:
        return [part.edge()]
    if u1 < u0:
        result.reverse()
        for edge in result:
            edge.reverse()
    return result


def is_spline(obj):
    return isinstance(obj, SplineSegment)


def smoothstep_polygon(points):
    """Площадь ориентированного многоугольника в плоскости XY."""
    if len(points) < 3:
        return 0.0
    area = 0.0
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        area += p.x * q.y - q.x * p.y
    return 0.5 * area


def point_in_polygon(point_value, polygon):
    if len(polygon) < 3:
        return False
    px, py = point_value.x, point_value.y
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i].x, polygon[i].y
        xj, yj = polygon[j].x, polygon[j].y
        if ((yi > py) != (yj > py)):
            cross = (xj - xi) * (py - yi) / (yj - yi) + xi
            if px < cross:
                inside = not inside
        j = i
    return inside
