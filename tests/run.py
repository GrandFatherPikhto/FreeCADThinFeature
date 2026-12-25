import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import FreeCAD as App
import Part
import Sketcher
from thinfeature.geometry import profile, build

V = App.Vector
Z = V(0, 0, 1)
HEIGHT = 5
THICKNESS = 2
BOUNDARY_TOL = 1e-3
EXACT_TOL = 1e-5


def lines(*points):
    return [Part.LineSegment(V(*a), V(*b)) for a, b in zip(points, points[1:])]


def rect(w=40):
    return lines((0, 0), (w, 0), (w, 20), (0, 20), (0, 0))


def flag(obj, name):
    value = getattr(obj, name, None)
    if value is None:
        return False
    return bool(value() if callable(value) else value)


def bspline(poles, degree=3, knots=None, mults=None, weights=None, periodic=False):
    points = [p if isinstance(p, App.Vector) else V(*p) for p in poles]
    if knots is None:
        knots = [0.0, 1.0]
    if mults is None:
        mults = [degree + 1, degree + 1]
    if weights is None:
        weights = [1.0] * len(points)
    variants = (
        (points, list(mults), list(knots), bool(periodic), int(degree), list(weights), True),
        (points, list(mults), list(knots), bool(periodic), int(degree), list(weights)),
        (points, list(mults), list(knots), bool(periodic), int(degree)),
    )
    for args in variants:
        curve = Part.BSplineCurve()
        try:
            curve.buildFromPolesMultsKnots(*args)
            return curve
        except Exception:
            continue
    raise AssertionError("Не удалось построить тестовый B-сплайн.")


def cubic(poles):
    return bspline(poles, 3, [0, 1], [4, 4], [1, 1, 1, 1])


def rational_circle(radius=10, reverse=False):
    w = math.sqrt(2) / 2
    points = [(radius, 0), (radius, radius), (0, radius), (-radius, radius),
              (-radius, 0), (-radius, -radius), (0, -radius), (radius, -radius),
              (radius, 0)]
    weights = [1, w, 1, w, 1, w, 1, w, 1]
    if reverse:
        points = points[::-1]
        weights = weights[::-1]
    return bspline(points, 2, [0, 1, 2, 3, 4], [3, 2, 2, 2, 3], weights)


def rational_ellipse(a=20, b=3):
    w = math.sqrt(2) / 2
    points = [(a, 0), (a, b), (0, b), (-a, b), (-a, 0), (-a, -b), (0, -b), (a, -b), (a, 0)]
    weights = [1, w, 1, w, 1, w, 1, w, 1]
    return bspline(points, 2, [0, 1, 2, 3, 4], [3, 2, 2, 2, 3], weights)


def periodic_ellipse(a=20, b=12, count=10):
    points = [V(a * math.cos(2 * math.pi * i / count),
                 b * math.sin(2 * math.pi * i / count)) for i in range(count)]
    curve = Part.BSplineCurve()
    try:
        curve.interpolate(points, True, 1e-7)
    except TypeError:
        curve.interpolate(points, True)
    if not flag(curve, "isPeriodic"):
        raise AssertionError("Ожидался периодический B-сплайн.")
    return curve


def bezier_point(poles, u):
    mt = 1.0 - u
    return (poles[0] * mt ** 3 + poles[1] * (3 * mt * mt * u) +
            poles[2] * (3 * mt * u * u) + poles[3] * u ** 3)


def bezier_tangent(poles, u):
    mt = 1.0 - u
    direction = ((poles[1] - poles[0]) * (3 * mt * mt) +
                 (poles[2] - poles[1]) * (6 * mt * u) +
                 (poles[3] - poles[2]) * (3 * u * u))
    return direction.normalize()


def bezier_spec(poles):
    poles = [p if isinstance(p, App.Vector) else V(*p) for p in poles]
    return lambda u: bezier_point(poles, u), lambda u: bezier_tangent(poles, u)


def line_spec(a, b):
    a, b = V(*a), V(*b)
    direction = (b - a).normalize()
    return (lambda u: a + (b - a) * u), (lambda u: direction)


def arc_spec(center, radius, a0, a1):
    center = V(*center)
    sign = 1.0 if a1 >= a0 else -1.0

    def point(u):
        angle = a0 + (a1 - a0) * u
        return center + V(radius * math.cos(angle), radius * math.sin(angle), 0)

    def tangent(u):
        angle = a0 + (a1 - a0) * u
        return V(-math.sin(angle) * sign, math.cos(angle) * sign, 0)

    return point, tangent


def curve_spec(curve):
    first = getattr(curve, "FirstParameter", 0.0)
    last = getattr(curve, "LastParameter", 1.0)
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    first, last = float(first), float(last)

    def point(u):
        p = curve.value(first + (last - first) * u)
        return V(p.x, p.y, p.z)

    def tangent(u):
        h = 1e-5
        u0 = max(first, first + (last - first) * u - h)
        u1 = min(last, first + (last - first) * u + h)
        p0 = curve.value(u0)
        p1 = curve.value(u1)
        return (V(p1.x, p1.y, p1.z) - V(p0.x, p0.y, p0.z)).normalize()

    return point, tangent


def bezier_length(poles, count=8192):
    poles = [p if isinstance(p, App.Vector) else V(*p) for p in poles]
    total = 0.0
    previous = bezier_point(poles, 0.0)
    for i in range(1, count + 1):
        current = bezier_point(poles, i / float(count))
        total += (current - previous).Length
        previous = current
    return total


def curve_length(curve, count=8192):
    first = getattr(curve, "FirstParameter", 0.0)
    last = getattr(curve, "LastParameter", 1.0)
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    first, last = float(first), float(last)
    total = 0.0
    previous = curve.value(first)
    for i in range(1, count + 1):
        current = curve.value(first + (last - first) * i / float(count))
        total += (current - previous).Length
        previous = current
    return total


def boundary_offsets(side, thickness):
    if side == 'Left':
        return (0.0, thickness)
    if side == 'Right':
        return (-thickness, 0.0)
    if side == 'Symmetric':
        return (-thickness / 2.0, thickness / 2.0)
    raise AssertionError("Неизвестный режим: {}".format(side))


def closed_boundary_offsets(side, thickness, orientation):
    if side == 'Inside':
        return (0.0, thickness * orientation)
    if side == 'Outside':
        return (-thickness * orientation, 0.0)
    if side == 'Symmetric':
        return (-thickness / 2.0, thickness / 2.0)
    raise AssertionError("Неизвестный режим: {}".format(side))


def volume_tolerance(length, expected=None, boundary_tol=BOUNDARY_TOL):
    value = max(0.0001, 2.0 * float(length) * HEIGHT * boundary_tol)
    if expected is not None:
        value = max(value, abs(expected) * 1e-6)
    return value


def exact_tolerance(expected):
    return max(0.0001, abs(expected) * 1e-6)


def _distance_to_solid_edges(solid, point_value):
    z_cap = solid.BoundBox.ZMax
    edges = []
    for edge in solid.Edges:
        box = edge.BoundBox
        if abs(box.ZMin - z_cap) <= 1e-5 and abs(box.ZMax - z_cap) <= 1e-5:
            edges.append(edge)
    if not edges:
        edges = list(solid.Edges)
    vertex = Part.Vertex(point_value)
    best = float("inf")
    for edge in edges:
        try:
            result = vertex.distToShape(edge)
            dist = float(result[0]) if isinstance(result, (tuple, list)) else float(result)
        except Exception:
            continue
        if dist < best:
            best = dist
    return best


def _curve_orientation(curve):
    points = []
    first = getattr(curve, "FirstParameter", 0.0)
    last = getattr(curve, "LastParameter", 1.0)
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    for i in range(64):
        p = curve.value(first + (last - first) * i / 64.0)
        points.append(V(p.x, p.y, p.z))
    area = 0.0
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        area += p.x * q.y - q.x * p.y
    return 1 if area > 0 else -1


def _edit_sketch_pole(sketch, index, pole_number, point):
    values = list(sketch.Geometry)
    geometry = values[index]
    if not hasattr(geometry, "setPole"):
        raise AssertionError("Геометрия эскиза не поддерживает изменение полюса.")
    geometry.setPole(int(pole_number), V(*point))
    values[index] = geometry
    old_ids = [sketch.getGeometryId(i) for i in range(len(sketch.Geometry))]
    sketch.Geometry = values
    new_ids = [sketch.getGeometryId(i) for i in range(len(sketch.Geometry))]
    if new_ids != old_ids:
        setter = getattr(sketch, "setGeometryIds", None)
        if callable(setter):
            try:
                setter([(i, geo_id) for i, geo_id in enumerate(old_ids)])
            except Exception:
                pass


class Geometry(unittest.TestCase):
    def check(self, curves, side, volume, bounds=None):
        solid = build(profile(list(enumerate(curves))), side, 2, 5, False)
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids), 1)
        self.assertAlmostEqual(solid.Volume, volume, delta=max(.0001, volume * 1e-6))
        b = solid.BoundBox
        if bounds:
            for x, y in zip((b.XMin, b.YMin, b.XMax, b.YMax), bounds):
                self.assertAlmostEqual(x, y, places=5)
        return solid

    def test_line(self):
        for side, y in [('Left', 0), ('Right', -2), ('Symmetric', -1)]:
            self.check(lines((40, 0), (0, 0)), side, 400, (0, y, 40, y+2))

    def test_rectangle(self):
        self.check(rect(), 'Inside', 1120, (0, 0, 40, 20))
        self.check(lines((0,0),(0,20),(40,20),(40,0),(0,0)), 'Inside', 1120)
        self.check(rect(), 'Outside', 1280, (-2,-2,42,22))
        self.check(rect(), 'Symmetric', 1200, (-1,-1,41,21))

    def test_arc(self):
        arc = Part.ArcOfCircle(Part.Circle(V(), Z, 10), 0, math.pi/2)
        self.check([arc], 'Symmetric', 50*math.pi)

    def test_corner(self):
        chain = lines((0,0),(30,0),(30,20))
        for c in (chain, chain[::-1]):
            s = self.check(c, 'Left', 480)
            self.assertTrue(any((v.Point-V(28,2)).Length < 1e-6 for v in s.Vertexes))

    def test_open_return(self):
        chain = lines((0,0),(40,0),(40,-20),(25,-20))
        solid = self.check(chain, "Left", 790)
        self.assertEqual(len(solid.Faces), 10)
        self.assertTrue(all(isinstance(f.Surface, Part.Plane) for f in solid.Faces))

    def test_tangent(self):
        arc = Part.ArcOfCircle(Part.Circle(V(10,10), Z, 10), -math.pi/2, 0)
        self.check(lines((0,0),(10,0))+[arc], 'Symmetric', 100+50*math.pi)

    def test_circle(self):
        self.check([Part.Circle(V(), Z, 10)], 'Inside', 180*math.pi, (-10,-10,10,10))


class SplineGeometry(unittest.TestCase):
    def build_solid(self, curves, side, thickness=THICKNESS, height=HEIGHT,
                    reverse=False, anchor=""):
        p = profile(list(enumerate(curves)), anchor)
        solid = build(p, side, thickness, height, reverse)
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids), 1)
        return solid, p

    def check_normals(self, solid, specs, d_values, samples, tol=BOUNDARY_TOL):
        z_cap = solid.BoundBox.ZMax
        for (point_func, tangent_func), us in zip(specs, samples):
            for u in us:
                p = point_func(u)
                normal = Z.cross(tangent_func(u))
                for d in d_values:
                    expected = p + normal * d
                    expected = V(expected.x, expected.y, z_cap)
                    dist = _distance_to_solid_edges(solid, expected)
                    self.assertLessEqual(
                        dist, tol,
                        "Отклонение границы {:.6f} мм при u={} d={}".format(dist, u, d))

    def test_s01_straight_bspline(self):
        poles = [V(0, 0), V(40.0 / 3.0, 0), V(80.0 / 3.0, 0), V(40, 0)]
        curve = cubic(poles)
        self.assertIsInstance(curve, Part.BSplineCurve)
        spec = bezier_spec(poles)
        for side, y0, y1 in [('Left', 0, 2), ('Right', -2, 0), ('Symmetric', -1, 1)]:
            solid, p = self.build_solid([curve], side)
            self.assertFalse(p.closed)
            self.assertEqual(p.anchor, "0:0")
            self.assertAlmostEqual(solid.Volume, 400, delta=exact_tolerance(400))
            box = solid.BoundBox
            self.assertAlmostEqual(box.XMin, 0, places=5)
            self.assertAlmostEqual(box.XMax, 40, places=5)
            self.assertAlmostEqual(box.YMin, y0, places=5)
            self.assertAlmostEqual(box.YMax, y1, places=5)
            self.check_normals(solid, [spec], boundary_offsets(side, THICKNESS),
                               [[0.0, 0.5, 1.0]], tol=EXACT_TOL)

    def test_s02_s_curve(self):
        poles = [V(0, 0), V(12, 8), V(28, -8), V(40, 0)]
        curve = cubic(poles)
        spec = bezier_spec(poles)
        length = bezier_length(poles)
        expected = length * THICKNESS * HEIGHT
        tolerance = volume_tolerance(length, expected)
        us = [0.0, 0.12, 0.25, 0.4, 0.5, 0.6, 0.75, 0.88, 1.0]
        for side in ('Left', 'Right', 'Symmetric'):
            solid, p = self.build_solid([curve], side)
            self.assertFalse(p.closed)
            self.assertEqual(p.anchor, "0:0")
            first = p.parts[0]
            self.assertLess((first.a - V(0, 0)).Length, 1e-6)
            self.assertLess((first.b - V(40, 0)).Length, 1e-6)
            self.assertGreater(first.tangent(first.a).dot(bezier_tangent(poles, 0.0)), 1 - 1e-6)
            self.assertAlmostEqual(solid.Volume, expected, delta=tolerance)
            self.check_normals(solid, [spec], boundary_offsets(side, THICKNESS), [us])
        solid_rev, _ = self.build_solid([curve], 'Symmetric', reverse=True)
        self.assertAlmostEqual(solid_rev.Volume, expected, delta=tolerance)
        self.assertAlmostEqual(solid_rev.BoundBox.ZMin, -HEIGHT, places=5)
        self.assertAlmostEqual(solid_rev.BoundBox.ZMax, 0, places=5)

    def test_s03_rational_circle(self):
        for reverse in (False, True):
            curve = rational_circle(10, reverse=reverse)
            self.assertIsInstance(curve, Part.BSplineCurve)
            self.assertNotIsInstance(curve, Part.Circle)
            self.assertTrue(flag(curve, "isRational"))
            cases = [
                ('Inside', 180 * math.pi, 10.0, 8.0),
                ('Outside', 220 * math.pi, 12.0, 10.0),
                ('Symmetric', 200 * math.pi, 11.0, 9.0),
            ]
            for side, expected, outer_radius, inner_radius in cases:
                solid, p = self.build_solid([curve], side)
                self.assertTrue(p.closed)
                self.assertAlmostEqual(solid.Volume, expected, delta=exact_tolerance(expected))
                box = solid.BoundBox
                self.assertAlmostEqual(box.XMin, -outer_radius, places=5)
                self.assertAlmostEqual(box.XMax, outer_radius, places=5)
                self.assertAlmostEqual(box.YMin, -outer_radius, places=5)
                self.assertAlmostEqual(box.YMax, outer_radius, places=5)
                z_cap = box.ZMax
                for angle in (0.0, 0.6, 1.7, 2.9, 4.1, 5.4):
                    for radius in (outer_radius, inner_radius):
                        point_value = V(radius * math.cos(angle), radius * math.sin(angle), z_cap)
                        self.assertLessEqual(_distance_to_solid_edges(solid, point_value),
                                             EXACT_TOL)

    def test_multiple_turns_are_not_a_circle(self):
        curve = Part.BSplineCurve()
        curve.interpolate([V(10 * math.cos(3 * math.pi * i / 16),
                             10 * math.sin(3 * math.pi * i / 16))
                           for i in range(32)], True)
        with self.assertRaisesRegex(ValueError, "Самопересечение"):
            profile([(0, curve)])

    def test_interpolated_points_do_not_prove_circularity(self):
        self.assertIsNone(profile([(0, periodic_ellipse(10, 10, 32))]).circle)


    def test_rational_double_turn(self):
        circle = rational_circle()
        poles = circle.getPoles()
        weights = circle.getWeights()
        twice = bspline(poles[:-1] + poles, 2, list(range(9)),
                        [3] + [2] * 7 + [3], weights[:-1] + weights)
        with self.assertRaisesRegex(ValueError, "Самопересечение"):
            profile([(0, twice)])

    def test_s04_periodic_spline(self):
        curve = periodic_ellipse()
        self.assertIsInstance(curve, Part.BSplineCurve)
        self.assertTrue(flag(curve, "isPeriodic"))
        length = curve_length(curve)
        spec = curve_spec(curve)
        orientation = _curve_orientation(curve)
        expected_by_side = {
            'Inside': HEIGHT * (THICKNESS * length - math.pi * THICKNESS * THICKNESS),
            'Outside': HEIGHT * (THICKNESS * length + math.pi * THICKNESS * THICKNESS),
            'Symmetric': HEIGHT * THICKNESS * length,
        }
        us = [0.0, 0.06, 0.15, 0.28, 0.42, 0.56, 0.7, 0.84, 0.94]
        for side, expected in expected_by_side.items():
            solid, p = self.build_solid([curve], side)
            self.assertTrue(p.closed)
            self.assertEqual(p.anchor, "")
            self.assertAlmostEqual(solid.Volume, expected,
                                   delta=volume_tolerance(length, expected))
            self.check_normals(solid, [spec],
                               closed_boundary_offsets(side, THICKNESS, orientation), [us])
            for face in solid.Faces:
                if isinstance(face.Surface, Part.Plane):
                    normal = face.normalAt(0, 0)
                    self.assertGreater(abs(normal.z), 0.9)

    def test_s05_mixed_chain(self):
        angular_poles = [V(10, 0), V(14, 5), V(20, 5), V(20, 10)]
        angular = [
            Part.LineSegment(V(0, 0), V(10, 0)),
            cubic(angular_poles),
            Part.ArcOfCircle(Part.Circle(V(10, 10), Z, 10), 0, math.pi / 2),
        ]
        specs = [line_spec((0, 0), (10, 0)), bezier_spec(angular_poles),
                 arc_spec((10, 10), 10, 0, math.pi / 2)]
        samples = [[0.3, 0.5, 0.7], [0.3, 0.5, 0.7], [0.3, 0.5, 0.7]]
        volumes = []
        for side in ('Left', 'Right', 'Symmetric'):
            solid, _ = self.build_solid(angular, side)
            volumes.append(solid.Volume)
            self.check_normals(solid, specs, boundary_offsets(side, THICKNESS), samples)
        base_volume = volumes[0]
        base_box = self.build_solid(angular, 'Left')[0].BoundBox
        tolerance = volume_tolerance(10.0 + bezier_length(angular_poles) + math.pi * 10 / 2.0)
        for permutation in ([2, 0, 1], [1, 2, 0]):
            items = [(i, angular[i]) for i in permutation]
            solid = build(profile(items), 'Left', THICKNESS, HEIGHT, False)
            self.assertTrue(solid.isValid())
            self.assertAlmostEqual(solid.Volume, base_volume, delta=tolerance)
        reversed_line = [Part.LineSegment(V(10, 0), V(0, 0)), angular[1], angular[2]]
        reversed_spline = [angular[0], cubic(list(reversed(angular_poles))), angular[2]]
        for curves in (reversed_line, reversed_spline):
            solid, _ = self.build_solid(curves, 'Left')
            self.assertAlmostEqual(solid.Volume, base_volume, delta=tolerance)
            self.assertAlmostEqual(solid.BoundBox.XMin, base_box.XMin, places=3)
            self.assertAlmostEqual(solid.BoundBox.YMax, base_box.YMax, places=3)

        tangent_poles = [V(10, 0), V(15, 0), V(20, 0), V(20, 10)]
        tangent = [
            Part.LineSegment(V(0, 0), V(10, 0)),
            cubic(tangent_poles),
            Part.ArcOfCircle(Part.Circle(V(10, 10), Z, 10), 0, math.pi / 2),
        ]
        tangent_specs = [line_spec((0, 0), (10, 0)), bezier_spec(tangent_poles),
                         arc_spec((10, 10), 10, 0, math.pi / 2)]
        tangent_samples = [[0.3, 0.5, 1.0], [0.0, 0.3, 0.5, 1.0], [0.0, 0.3, 0.5, 1.0]]
        for side in ('Left', 'Right', 'Symmetric'):
            solid, _ = self.build_solid(tangent, side)
            self.check_normals(solid, tangent_specs, boundary_offsets(side, THICKNESS),
                               tangent_samples)

    def test_tight_open_bend(self):
        curve = bspline([(-22.78742409, 21.38130951), (34.03638458, 10.46319294),
                         (22.37385559, -37.17948151), (-40.15715408, -21.38130379),
                         (1.61290169, -47.8494606), (-48.7395, -41.8518)],
                        knots=[0, 1, 2, 3], mults=[4, 1, 1, 4])
        p = profile([(7, curve)])
        for mode, distance in [('Right', '2.000'), ('Symmetric', '1.000')]:
            with self.assertRaises(ValueError) as error:
                build(p, mode, 2, 5, False)
            self.assertIn('0.922', str(error.exception))
            self.assertIn(distance, str(error.exception))
        for mode, width in [('Left', 2), ('Right', 0.8), ('Symmetric', 1.5)]:
            self.assertTrue(build(p, mode, width, 5, False).isValid())

    def test_s06_errors_and_recovery(self):
        bowtie = Part.BSplineCurve()
        bowtie_points = [V(0, 0), V(20, 10), V(0, 10), V(20, 0),
                         V(20, -5), V(0, -5)]
        try:
            bowtie.interpolate(bowtie_points, True, 1e-7)
        except TypeError:
            bowtie.interpolate(bowtie_points, True)
        with self.assertRaises(ValueError):
            profile([(0, bowtie)])

        ellipse = rational_ellipse(20, 3)
        with self.assertRaises(ValueError):
            build(profile([(0, ellipse)]), 'Inside', 2, HEIGHT, False)
        recovered = build(profile([(0, ellipse)]), 'Inside', 0.2, HEIGHT, False)
        self.assertTrue(recovered.isValid())
        self.assertEqual(len(recovered.Solids), 1)
        self.assertGreater(recovered.Volume, 0)

        first = cubic([V(0, 0), V(5, 0), V(10, 0), V(15, 0)])
        second = cubic([V(0, 20), V(5, 20), V(10, 20), V(15, 20)])
        with self.assertRaises(ValueError):
            profile([(0, first), (1, second)])

        branch_line = Part.LineSegment(V(0, 0), V(10, 0))
        branch_one = cubic([V(10, 0), V(13, 0), V(17, 0), V(20, 0)])
        branch_two = cubic([V(10, 0), V(10, 3), V(10, 7), V(10, 10)])
        with self.assertRaises(ValueError):
            profile([(0, branch_line), (1, branch_one), (2, branch_two)])
        fixed_branch = build(profile([(0, branch_line), (1, branch_one)]), 'Symmetric',
                             THICKNESS, HEIGHT, False)
        self.assertTrue(fixed_branch.isValid())

        curve = cubic([V(0, 0), V(10, 0), V(20, 0), V(30, 0)])
        p = profile([(0, curve)])
        old_anchor = p.anchor
        with self.assertRaises(ValueError):
            profile([(1, curve)], old_anchor)
        reset = build(profile([(1, curve)]), 'Left', THICKNESS, HEIGHT, False)
        self.assertTrue(reset.isValid())


from thinfeature.feature import (create, read, read_profiles, compute_multi,
                                 create_multi, apply, encode_anchors,
                                 decode_anchors, _records_from_profiles, _match_anchors)
from thinfeature.geometry import (Component, profiles as geo_profiles,
                                  split_components, unite, build_walls)


class Body(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument()
        self.addCleanup(App.closeDocument, self.doc.Name)
        self.body = self.doc.addObject('PartDesign::Body', 'Body')
        self.body.AllowCompound = False

    def sketch(self, curves, z=0):
        s = self.body.newObject('Sketcher::SketchObject', 'Sketch')
        s.addGeometry(curves)
        s.Placement = App.Placement(V(0,0,z), App.Rotation())
        self.doc.recompute()
        return s

    def base(self):
        box = self.body.newObject('PartDesign::AdditiveBox', 'Box')
        box.Length, box.Width, box.Height = 60, 40, 3
        box.Placement = App.Placement(V(-10,-10,0), App.Rotation())
        self.doc.recompute()
        return box

    def volume(self, o, expected):
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertTrue(o.Shape.isValid())
        self.assertEqual(len(o.Shape.Solids), 1)
        self.assertAlmostEqual(o.Shape.Volume, expected, delta=expected*1e-6)

    def test_external_rectangle(self):
        source = self.sketch(rect())
        s = self.body.newObject('Sketcher::SketchObject', 'Projection')
        for i in (4, 1, 3, 2):
            s.addExternal(source.Name, f'Edge{i}', True)
        self.doc.recompute()
        self.assertEqual(s.GeometryCount, 0)
        self.assertTrue(read(s).closed)
        self.volume(create(self.body, s, '', 'Inside'), 1120)

    def test_external_mixed(self):
        source = self.sketch(lines((0, 0), (30, 0), (30, -10)))
        s = self.sketch(lines((30, 0), (30, 20)), z=3)
        s.addExternal(source.Name, 'Edge1', True)
        s.addExternal(source.Name, 'Edge2', False)
        self.doc.recompute()
        p = read(s)
        self.assertEqual(len(p.parts), 2)
        o = create(self.body, s, p.anchor, 'Left')
        self.volume(o, 480)
        self.assertAlmostEqual(o.Shape.BoundBox.ZMin, 3)
        source.addConstraint(Sketcher.Constraint('DistanceX', 0, 1, -10.0))
        self.volume(o, 580)
        self.assertEqual(o.StartAnchor, p.anchor)

    def test_external_construction(self):
        source = self.sketch(rect())
        s = self.body.newObject('Sketcher::SketchObject', 'Projection')
        s.addExternal(source.Name, 'Edge1', False)
        self.doc.recompute()
        with self.assertRaisesRegex(ValueError, 'вспомогательные'):
            read(s)

    def test_join(self):
        box = self.base()
        s = self.sketch(rect())
        s.AttachmentSupport = [(box, ('Face6',))]
        s.MapMode = 'FlatFace'
        self.doc.recompute()
        self.assertAlmostEqual(s.Placement.Base.z, 3)
        o = create(self.body, s, '', 'Inside')
        self.assertEqual(o.BaseFeature, box)
        self.volume(o, 8320)
        s.deleteAllGeometry()
        s.addGeometry(rect(50))
        self.volume(o, 8520)

    def test_anchor(self):
        s = self.sketch(lines((0,0),(40,0)))
        s.addGeometry(Part.LineSegment(V(0,1), V(2,1)), True)
        anchor = read(s).anchor
        o = create(self.body, s, anchor, 'Left')
        self.volume(o, 400)
        s.addConstraint(Sketcher.Constraint('DistanceX',0,-40.0))
        self.volume(o, 400)
        self.assertEqual(read(s,anchor).anchor, anchor)
        self.assertAlmostEqual(o.Shape.BoundBox.YMin,-2)
        s.deleteAllGeometry()
        s.addGeometry(lines((0,0),(40,0)))
        with self.assertRaises(ValueError):
            read(s,anchor)

    def test_placement(self):
        s = self.sketch(lines((0,0),(40,0)))
        s.Placement = App.Placement(V(12,0,0), App.Rotation(Z,V(1,0,0)))
        o = create(self.body, s, read(s).anchor, 'Left', reverse=True)
        self.volume(o, 400)
        self.assertAlmostEqual(o.Shape.BoundBox.XMin, 7)
        self.assertAlmostEqual(o.Shape.BoundBox.XMax, 12)
        self.body.Placement = App.Placement(V(20,0,0), App.Rotation())
        self.doc.recompute()
        self.assertAlmostEqual(self.body.Shape.BoundBox.XMin, 27)

    def test_repair(self):
        s = self.sketch([Part.Circle(V(),Z,5)])
        o = create(self.body, s, '', 'Inside', 5)
        self.doc.recompute()
        self.assertFalse(o.isValid())
        o.Thickness = 1
        self.volume(o, 45*math.pi)
        o.Height = 0
        self.doc.recompute()
        self.assertFalse(o.isValid())
        self.assertTrue(o.Shape.isNull())

    def test_invalid(self):
        for curves in (lines((0,0),(1,0))+lines((2,0),(3,0)),
                       lines((0,0),(1,0),(2,0))+lines((1,0),(1,1)),
                       lines((0,0),(5,5),(0,5),(5,0),(0,0))):
            with self.assertRaises(ValueError):
                profile(list(enumerate(curves)))
        box = self.base()
        s = self.sketch(rect(), 5)
        o = create(self.body, s, '', 'Inside')
        self.doc.recompute()
        self.assertFalse(o.isValid())
        self.assertAlmostEqual(box.Shape.Volume, 7200)

    def test_s07_sketch_pole_edit(self):
        curve = cubic([(0, 0), (10, 0), (20, 0), (30, 0)])
        s = self.sketch([curve])
        p = read(s)
        self.assertFalse(p.closed)
        anchor = p.anchor
        self.assertEqual(anchor, "{}:0".format(s.getGeometryId(0)))
        o = create(self.body, s, anchor, 'Left')
        self.volume(o, 300)
        old_volume = o.Shape.Volume
        old_box = o.Shape.BoundBox
        geo_id = s.getGeometryId(0)
        _edit_sketch_pole(s, 0, 2, (10, 10))
        self.doc.recompute()
        self.assertEqual(s.getGeometryId(0), geo_id)
        self.assertTrue(o.isValid())
        self.assertTrue(o.Shape.isValid())
        self.assertEqual(len(o.Shape.Solids), 1)
        self.assertEqual(o.Side, 'Left')
        self.assertEqual(o.StartAnchor, anchor)
        self.assertEqual(read(s, anchor).anchor, anchor)
        self.assertGreater(o.Shape.Volume, old_volume + 0.1)
        self.assertAlmostEqual(o.Shape.BoundBox.YMin, 0.0, delta=1e-4)
        self.assertGreater(o.Shape.BoundBox.YMax, old_box.YMax)


def rect_poly(x0, y0, w=10, h=8):
    return lines((x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h), (x0, y0))


def inside(shape, x, y, z):
    try:
        return bool(shape.isInside(V(x, y, z), 1e-4, True))
    except TypeError:
        return bool(shape.isInside(V(x, y, z), 1e-4))


class MultiProfile(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument()
        self.addCleanup(self._close, self.doc.Name)
        self.body = self.doc.addObject('PartDesign::Body', 'Body')
        self.body.AllowCompound = False

    def _close(self, name):
        try:
            if App.getDocument(name) is not None:
                App.closeDocument(name)
        except Exception:
            pass

    def sketch(self, curves, z=0):
        s = self.body.newObject('Sketcher::SketchObject', 'Sketch')
        s.addGeometry(curves)
        s.Placement = App.Placement(V(0, 0, z), App.Rotation())
        self.doc.recompute()
        return s

    def base100(self):
        box = self.body.newObject('PartDesign::AdditiveBox', 'Box')
        box.Length, box.Width, box.Height = 100, 80, 3
        box.Placement = App.Placement(V(0, 0, 0), App.Rotation())
        self.doc.recompute()
        return box

    def make(self, curves, closed_side, open_side, t=1, h=5, reverse=False):
        s = self.sketch(curves, z=3)
        profiles = read_profiles(s, "")
        o = create_multi(self.body, s, profiles, closed_side, open_side,
                         t, h, reverse)
        self.doc.recompute()
        return s, o

    def tol(self, expected):
        return max(0.0001, abs(expected) * 1e-6)

    def test_m01_four_rectangles(self):
        self.base100()
        curves = (rect_poly(10, 10) + rect_poly(70, 10) +
                  rect_poly(10, 50) + rect_poly(70, 50))
        s, o = self.make(curves, 'Inside', 'Symmetric')
        self.assertTrue(o.isValid(), o.State)
        self.assertEqual(len(o.Shape.Solids), 1)
        self.assertAlmostEqual(o.Shape.Volume, 24640, delta=self.tol(24640))

    def test_m02_four_circles(self):
        self.base100()
        curves = [Part.Circle(V(x, y, 0), Z, 3) for x, y in
                  ((15, 15), (75, 15), (15, 55), (75, 55))]
        s, o = self.make(curves, 'Inside', 'Symmetric')
        expected = 24000 + 100 * math.pi
        self.assertTrue(o.isValid(), o.State)
        self.assertEqual(len(o.Shape.Solids), 1)
        self.assertAlmostEqual(o.Shape.Volume, expected, delta=self.tol(expected))

    def test_m03_mixed_inside_left(self):
        self.base100()
        curves = rect_poly(10, 10) + [Part.LineSegment(V(40, 40, 0), V(60, 40, 0))]
        s = self.sketch(curves, z=3)
        _, preview, _ = compute_multi(self.body, s, self.body.Tip, "",
                                      'Inside', 'Left', 1, 5, False)
        self.assertAlmostEqual(preview.Volume, 260, delta=self.tol(260))
        self.assertTrue(inside(preview, 50, 40.5, 5))
        self.assertFalse(inside(preview, 50, 39.5, 5))

    def test_m04_group_switches(self):
        self.base100()
        curves = rect_poly(10, 10) + [Part.LineSegment(V(40, 40, 0), V(60, 40, 0))]
        s, o = self.make(curves, 'Inside', 'Left')
        self.assertAlmostEqual(o.Shape.Volume, 24260, delta=self.tol(24260))
        o.ClosedSide = 'Outside'
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertAlmostEqual(o.Shape.Volume, 24300, delta=self.tol(24300))
        o.OpenSide = 'Right'
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertAlmostEqual(o.Shape.Volume, 24300, delta=self.tol(24300))
        _, preview, _ = compute_multi(self.body, s, o.BaseFeature, o.StartAnchors,
                                      'Outside', 'Right', 1, 5, False)
        self.assertTrue(inside(preview, 50, 39.5, 5))
        self.assertFalse(inside(preview, 50, 40.5, 5))

    def test_m05_order_and_analytic(self):
        closed = lines((0, 0), (10, 0), (10, 8), (0, 8), (0, 0))
        line = Part.LineSegment(V(20, 0, 0), V(30, 0, 0))
        arc = Part.ArcOfCircle(Part.Circle(V(30, 10, 0), Z, 10), -math.pi / 2, 0)
        spline = cubic([(40, 10), (44, 14), (44, 16), (40, 20)])
        chain = [line, arc, spline]
        items = [(0, closed[0]), (1, closed[1]), (2, closed[2]), (3, closed[3]),
                 (4, chain[0]), (5, chain[1]), (6, chain[2])]
        wall = unite(build_walls(geo_profiles(items), 'Inside', 'Left', 2, 5, False))
        self.assertTrue(wall.isValid())
        self.assertEqual(len(wall.Solids), 2)
        permuted = [(4, chain[0]), (0, closed[0]), (5, chain[1]), (2, closed[2]),
                    (1, closed[1]), (6, chain[2]), (3, closed[3])]
        wall2 = unite(build_walls(geo_profiles(permuted), 'Inside', 'Left', 2, 5, False))
        self.assertAlmostEqual(wall.Volume, wall2.Volume, delta=self.tol(wall.Volume))
        self.assertTrue(any(isinstance(f.Surface, Part.Plane) for f in wall.Faces))

    def _component(self, *ids):
        items = [(i, Part.LineSegment(V(0, 0, 0), V(1, 0, 0))) for i in ids]
        return Component(items, "|".join(sorted(str(i) for i in ids)))

    def test_m06_anchor_matching(self):
        assigned, lost = _match_anchors([{"ids": ["0"], "anchor": "0:0"}],
                                        [self._component(0, 2)])
        self.assertEqual(assigned.get("0|2"), "0:0")
        self.assertFalse(lost)
        assigned, lost = _match_anchors([{"ids": ["0", "1"], "anchor": "0:0"}],
                                        [self._component(0), self._component(1)])
        self.assertTrue(lost)
        assigned, lost = _match_anchors([{"ids": ["0"], "anchor": "0:0"},
                                         {"ids": ["1"], "anchor": "1:0"}],
                                        [self._component(0, 1)])
        self.assertTrue(lost)
        assigned, lost = _match_anchors([{"ids": ["0", "1"], "anchor": "0:0"}],
                                        [self._component(1, 2)])
        self.assertTrue(lost)

    def test_m06_add_chain_keeps_anchors(self):
        s = self.sketch([Part.LineSegment(V(0, 0, 0), V(40, 0, 0))])
        p0 = read_profiles(s, "")
        self.assertEqual(len(p0), 1)
        store = encode_anchors(_records_from_profiles(p0))
        s.addGeometry([Part.LineSegment(V(0, 20, 0), V(40, 20, 0))])
        self.doc.recompute()
        p1 = read_profiles(s, store)
        self.assertEqual(len(p1), 2)
        by_key = {p.key: p for p in p1}
        self.assertEqual(by_key[p0[0].key].anchor, p0[0].anchor)
        self.assertEqual(len([p for p in p1 if p.anchor_lost]), 0)

    def test_m07_change_dimensions_and_params(self):
        self.base100()
        s, o = self.make(rect_poly(10, 10), 'Inside', 'Symmetric')
        self.assertAlmostEqual(o.Shape.Volume, 24000 + 160, delta=self.tol(24160))
        s.deleteAllGeometry()
        s.addGeometry(rect_poly(10, 10, w=20))
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertAlmostEqual(o.Shape.Volume, 24260, delta=self.tol(24260))
        o.Thickness = 2
        o.Height = 6
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertAlmostEqual(o.Shape.Volume, 24000 + 576, delta=self.tol(24576))

    def test_m08_placement_and_reversed(self):
        self.base100()
        curves = rect_poly(10, 10) + rect_poly(70, 10)
        s, o = self.make(curves, 'Inside', 'Symmetric')
        before = o.Shape.Volume
        self.body.Placement = App.Placement(V(100, 0, 0), App.Rotation())
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertAlmostEqual(o.Shape.Volume, before, delta=self.tol(before))
        self.assertAlmostEqual(self.body.Shape.BoundBox.XMin, 100, places=3)
        o.Reversed = True
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        expected_rev = 24000 + 128
        self.assertAlmostEqual(o.Shape.Volume, expected_rev, delta=self.tol(expected_rev))
        self.assertAlmostEqual(self.body.Shape.BoundBox.ZMin, -2, places=3)
        self.body.Placement = App.Placement(V(100, 0, 0), App.Rotation(Z, 90))
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertAlmostEqual(o.Shape.Volume, expected_rev, delta=self.tol(expected_rev))

    def test_m09_errors(self):
        self.base100()
        branch = lines((0, 0), (10, 0), (20, 0)) + lines((10, 0), (10, 10))
        s = self.sketch(branch, z=3)
        with self.assertRaises(ValueError):
            read_profiles(s)
        bowtie = lines((0, 0), (5, 5), (0, 5), (5, 0), (0, 0))
        s2 = self.sketch(bowtie, z=3)
        with self.assertRaises(ValueError):
            read_profiles(s2)
        cross = [Part.LineSegment(V(10, 10, 0), V(20, 20, 0)),
                 Part.LineSegment(V(10, 20, 0), V(20, 10, 0))]
        s3 = self.sketch(cross, z=3)
        with self.assertRaises(ValueError):
            read_profiles(s3)
        s4 = self.sketch([Part.Circle(V(50, 40, 0), Z, 3)], z=3)
        with self.assertRaises(ValueError):
            compute_multi(self.body, s4, self.body.Tip, "", 'Inside', 'Symmetric', 6, 5, False)
        s5 = self.sketch([Part.Circle(V(50, 40, 0), Z, 3)], z=3)
        with self.assertRaises(ValueError):
            compute_multi(self.body, s5, self.body.Tip, "", 'Inside', 'Symmetric', 1, 0, False)
        s6 = self.sketch(rect_poly(30, 30), z=1)
        with self.assertRaises(ValueError):
            compute_multi(self.body, s6, self.body.Tip, "", 'Inside', 'Symmetric', 1, 1, False)
        s7 = self.sketch(rect_poly(10, 10), z=10)
        with self.assertRaises(ValueError):
            compute_multi(self.body, s7, self.body.Tip, "", 'Inside', 'Symmetric', 1, 5, False)

    def test_m10_empty_body_and_overlap(self):
        s = self.sketch([Part.LineSegment(V(0, 0, 0), V(20, 0, 0)),
                         Part.LineSegment(V(0, 40, 0), V(20, 40, 0))])
        with self.assertRaises(ValueError):
            compute_multi(self.body, s, None, "", 'Inside', 'Symmetric', 2, 5, False)
        s2 = self.sketch([Part.LineSegment(V(0, 0, 0), V(20, 0, 0)),
                          Part.LineSegment(V(20, 0, 0), V(20, 20, 0))])
        result, _, _ = compute_multi(self.body, s2, None, "", 'Inside', 'Symmetric', 2, 5, False)
        self.assertEqual(len(result.Solids), 1)
        a = build(profile(list(enumerate(rect_poly(0, 0)))), 'Inside', 2, 5, False)
        b = build(profile(list(enumerate(rect_poly(8, 6)))), 'Inside', 2, 5, False)
        u1 = a.fuse(b).removeSplitter()
        u2 = b.fuse(a).removeSplitter()
        self.assertAlmostEqual(u1.Volume, u2.Volume, delta=self.tol(u1.Volume))
        self.base100()
        s3 = self.sketch(rect_poly(10, 10) + rect_poly(70, 10), z=3)
        profiles = read_profiles(s3, "")
        o = create_multi(self.body, s3, profiles, 'Inside', 'Symmetric', 1, 5, False)
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertEqual(len(o.Shape.Solids), 1)

    def test_r1_new_chain_anchor_saved(self):
        self.base100()
        s = self.sketch([Part.LineSegment(V(10, 10, 0), V(20, 10, 0))], z=3)
        o = create_multi(self.body, s, read_profiles(s, ""), 'Inside', 'Left', 1, 5)
        self.doc.recompute()
        s.addGeometry([Part.LineSegment(V(40, 40, 0), V(60, 40, 0))])
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        records = decode_anchors(o.StartAnchors)
        self.assertEqual(len(records), 2)
        added_id = str(s.getGeometryId(1))
        added = [r for r in records if r["ids"] == [added_id]]
        self.assertTrue(added, o.StartAnchors)
        before_anchor = added[0]["anchor"]
        s.addConstraint(Sketcher.Constraint('DistanceX', 1, 1, 70.0))
        self.doc.recompute()
        after_anchor = next(r["anchor"] for r in decode_anchors(o.StartAnchors)
                            if r["ids"] == [added_id])
        self.assertEqual(after_anchor, before_anchor)
        self.assertTrue(o.Shape.isInside(V(65, 39.5, 5), 1e-6, False))
        self.assertFalse(o.Shape.isInside(V(65, 40.5, 5), 1e-6, False))

    def test_r3_unsupported_anchors_rejected(self):
        self.assertEqual(decode_anchors(""), [])
        with self.assertRaises(ValueError):
            decode_anchors('{"version": 999, "anchors": []}')
        with self.assertRaises(ValueError):
            decode_anchors('not json')
        with self.assertRaises(ValueError):
            decode_anchors('{"version": 1, "anchors": "bad"}')
        self.base100()
        s = self.sketch([Part.LineSegment(V(40, 40, 0), V(60, 40, 0))], z=3)
        o = create_multi(self.body, s, read_profiles(s, ""), 'Inside', 'Left', 1, 5)
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        o.StartAnchors = '{"version": 999, "anchors": []}'
        self.doc.recompute()
        self.assertFalse(o.isValid())
        self.assertTrue(o.Shape.isNull())

    def test_r4_legacy_symmetric_groups(self):
        from pathlib import Path
        fixture = Path(__file__).resolve().parent / "fixtures" / "legacy_line.FCStd"
        doc = App.openDocument(str(fixture))
        self.addCleanup(self._close, doc.Name)
        obj = doc.ThinFeature
        doc.recompute()
        self.assertTrue(obj.isValid(), obj.State)
        self.assertEqual(obj.Side, "Symmetric")
        self.assertEqual(obj.ClosedSide, "Symmetric")
        self.assertEqual(obj.OpenSide, "Symmetric")

    def test_r4_modern_modes_independent_on_reopen(self):
        from pathlib import Path
        self.base100()
        curves = rect_poly(10, 10) + [Part.LineSegment(V(40, 40, 0), V(60, 40, 0))]
        s = self.sketch(curves, z=3)
        o = create_multi(self.body, s, read_profiles(s, ""), 'Outside', 'Right', 1, 5)
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertEqual(o.ClosedSide, 'Outside')
        self.assertEqual(o.OpenSide, 'Right')
        check_dir = Path('.check')
        check_dir.mkdir(exist_ok=True)
        tmp = check_dir / 'modern_mixed.FCStd'
        self.doc.saveAs(str(tmp))
        doc2 = App.openDocument(str(tmp))
        self.addCleanup(self._close, doc2.Name)
        obj2 = doc2.ThinFeature
        self.assertEqual(obj2.ClosedSide, 'Outside')
        self.assertEqual(obj2.OpenSide, 'Right')

    def test_m12_legacy_migration(self):
        from pathlib import Path
        fixtures = Path(__file__).resolve().parent / "fixtures"
        cases = [("legacy_line.FCStd", "Symmetric", "OpenSide", "Right"),
                 ("legacy_spline.FCStd", "Symmetric", "OpenSide", "Left"),
                 ("legacy_closed.FCStd", "Inside", "ClosedSide", "Outside")]
        for name, initial, group, new_side in cases:
            doc = App.openDocument(str(fixtures / name))
            self.addCleanup(self._close, doc.Name)
            obj = doc.ThinFeature
            for prop in ("ClosedSide", "OpenSide", "StartAnchors"):
                self.assertTrue(hasattr(obj, prop), (name, prop))
            doc.recompute()
            self.assertTrue(obj.isValid(), (name, obj.State))
            self.assertEqual(getattr(obj, group), initial, name)
            self.assertEqual(obj.Side, initial, name)
            if initial == "Symmetric":
                self.assertEqual(obj.ClosedSide, "Symmetric", name)
                self.assertEqual(obj.OpenSide, "Symmetric", name)
            obj.Side = new_side
            obj.Thickness = 1.5
            obj.Height = 6
            doc.recompute()
            self.assertTrue(obj.isValid(), (name, obj.State))
            self.assertEqual(getattr(obj, group), new_side, name)
            self.assertEqual(obj.Side, new_side, name)
            check_dir = Path(".check")
            check_dir.mkdir(exist_ok=True)
            tmp_path = check_dir / (Path(name).stem + ".migrated.FCStd")
            doc.saveAs(str(tmp_path))
            doc2 = App.openDocument(str(tmp_path))
            self.addCleanup(self._close, doc2.Name)
            obj2 = doc2.ThinFeature
            self.assertEqual(len([p for p in obj2.PropertiesList if p == "StartAnchors"]), 1)
            self.assertEqual(getattr(obj2, group), new_side, name)
            self.assertAlmostEqual(obj2.Thickness.Value, 1.5)
            self.assertAlmostEqual(obj2.Height.Value, 6)


class CompoundBody(unittest.TestCase):
    """Составные операции следуют штатной настройке Body.AllowCompound."""

    def setUp(self):
        self.doc = App.newDocument()
        self.addCleanup(self.close, self.doc.Name)
        self.body = self.doc.addObject('PartDesign::Body', 'Body')
        self.body.AllowCompound = True

    @staticmethod
    def close(name):
        if name in App.listDocuments():
            App.closeDocument(name)

    def sketch(self, curves):
        sketch = self.body.newObject('Sketcher::SketchObject', 'Sketch')
        sketch.addGeometry(curves)
        self.doc.recompute()
        return sketch

    def circles(self, *xs):
        return [Part.Circle(V(x, 10, 0), Z, 3) for x in xs]

    def make(self, sketch):
        obj = create_multi(self.body, sketch, read_profiles(sketch),
                           'Inside', 'Symmetric', 1, 5, False)
        self.doc.recompute()
        return obj

    def check(self, obj, count, volume):
        self.assertTrue(obj.isValid(), obj.State)
        self.assertTrue(obj.Shape.isValid())
        self.assertEqual(len(obj.Shape.Solids), count)
        self.assertAlmostEqual(obj.Shape.Volume, volume, delta=exact_tolerance(volume))

    def test_native_pad_uses_body_policy(self):
        sketch = self.sketch(self.circles(10, 40))
        pad = self.body.newObject('PartDesign::Pad', 'Pad')
        pad.Profile = (sketch, [''])
        pad.Length = 5
        self.doc.recompute()
        self.check(pad, 2, 90 * math.pi)
        self.body.AllowCompound = False
        self.doc.recompute()
        self.assertFalse(pad.isValid())
        self.body.AllowCompound = True
        self.doc.recompute()
        self.check(pad, 2, 90 * math.pi)

    def test_first_flange_and_policy_changes(self):
        obj = self.make(self.sketch(self.circles(10, 40)))
        self.check(obj, 2, 50 * math.pi)
        self.assertEqual(len(self.body.Shape.Solids), 2)
        self.body.AllowCompound = False
        self.doc.recompute()
        self.assertFalse(obj.isValid())
        self.assertTrue(obj.Shape.isNull())
        self.assertFalse(self.body.AllowCompound)
        self.body.AllowCompound = True
        self.doc.recompute()
        self.check(obj, 2, 50 * math.pi)

    def test_disconnected_additions_keep_previous_solids(self):
        base = self.body.newObject('PartDesign::AdditiveBox', 'Base')
        base.Length, base.Width, base.Height = 20, 20, 3
        self.doc.recompute()
        first = self.make(self.sketch(self.circles(40, 70)))
        self.assertEqual(first.BaseFeature, base)
        self.check(first, 3, 1200 + 50 * math.pi)
        second = self.make(self.sketch(self.circles(100)))
        self.assertEqual(second.BaseFeature, first)
        self.check(second, 4, 1200 + 75 * math.pi)
        self.assertEqual(len(self.body.Shape.Solids), 4)
        for x in (40, 70, 100):
            self.assertTrue(inside(second.Shape, x + 2.5, 10, 2))
        self.assertTrue(inside(second.Shape, 5, 5, 2))

    def test_disconnected_addition_rejected_when_disabled(self):
        self.body.AllowCompound = False
        base = self.body.newObject('PartDesign::AdditiveBox', 'Base')
        base.Length, base.Width, base.Height = 20, 20, 3
        self.doc.recompute()
        obj = self.make(self.sketch(self.circles(40)))
        self.assertFalse(obj.isValid())
        self.assertTrue(obj.Shape.isNull())
        self.assertAlmostEqual(base.Shape.Volume, 1200)

    def test_compound_restore_placement_and_reversed(self):
        import tempfile
        obj = self.make(self.sketch(self.circles(10, 40)))
        obj.Reversed = True
        self.body.Placement = App.Placement(V(100, 0, 50), App.Rotation(Z, 90))
        self.doc.recompute()
        self.check(obj, 2, 50 * math.pi)
        self.assertAlmostEqual(self.body.Shape.BoundBox.ZMin, 45)
        self.assertAlmostEqual(self.body.Shape.BoundBox.ZMax, 50)
        Path('.check').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir='.check') as directory:
            path = str(Path(directory).resolve() / 'compound.FCStd')
            self.doc.saveAs(path)
            self.close(self.doc.Name)
            restored = App.openDocument(path)
            try:
                self.assertTrue(restored.Body.AllowCompound)
                restored.ThinFeature.Height = 6
                restored.recompute()
                self.check(restored.ThinFeature, 2, 60 * math.pi)
                self.assertEqual(len(restored.Body.Shape.Solids), 2)
                self.assertAlmostEqual(restored.Body.Shape.BoundBox.ZMin, 44)
                self.assertAlmostEqual(restored.Body.Shape.BoundBox.ZMax, 50)
            finally:
                App.closeDocument(restored.Name)


if __name__ == '__main__':
    unittest.main(verbosity=2)
