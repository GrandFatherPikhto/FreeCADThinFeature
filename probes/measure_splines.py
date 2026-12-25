"""Измерение толщины по нормалям на середине высоты стенки."""
import FreeCAD
import math
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from run import V, Part, cubic, periodic_ellipse, rational_ellipse, profile, build


def measure(name, curve, side, thickness):
    times = []
    for _ in range(3):
        start = perf_counter()
        solid = build(profile([(0, curve)]), side, thickness, 5, False)
        times.append(1000 * (perf_counter() - start))
    assert solid.isValid() and len(solid.Solids) == 1
    errors = []
    for i in range(101):
        u = curve.FirstParameter + (curve.LastParameter - curve.FirstParameter) * (i + 0.5) / 101
        p = curve.value(u) + V(0, 0, 2.5)
        normal = V(0, 0, 1).cross(curve.tangent(u)[0]).normalize()
        delta = normal * (1.1 * thickness)
        cut = Part.makeLine(p - delta, p + delta).section(solid)
        hits = sorted(normal.dot(v.Point - p) for v in cut.Vertexes)
        if len(hits) != 2:
            raise ValueError((name, i, hits))
        errors.append(abs(hits[1] - hits[0] - thickness))
    print(name, side, thickness, 'mm, max error', round(max(errors), 7),
          'mm, median', round(median(times), 1), 'ms', flush=True)
    return max(errors)


if __name__ == '__main__':
    s = cubic([(0, 0), (12, 8), (28, -8), (40, 0)])
    errors = [measure('S', s, side, 2) for side in ('Left', 'Right', 'Symmetric')]
    errors.append(measure('ellipse', periodic_ellipse(), 'Inside', 2))
    errors.append(measure('tight', rational_ellipse(20, 3), 'Inside', 0.2))
    waves = Part.BSplineCurve()
    waves.interpolate([V(i * 2, 2 * math.sin(math.pi * i / 8)) for i in range(97)])
    errors.append(measure('waves', waves, 'Symmetric', 1))
    if max(errors) > 0.001:
        raise ValueError("Отклонение толщины превышает 0,001 мм.")

