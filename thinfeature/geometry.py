"""Полоса в локальной плоскости эскиза. Все длины в мм."""
from dataclasses import dataclass
from math import atan2, cos, sin, pi, isfinite

from FreeCAD import Vector as V
import Part

from .i18n import tr

from . import splines as sp

Z = V(0, 0, 1)
EPS = 1e-7


@dataclass
class Segment:
    a: V
    b: V
    center: object = None
    sign: int = 0

    def tangent(self, p):
        return (Z.cross(p-self.center)*self.sign if self.sign else self.b-self.a).normalize()

    def shifted(self, d, margin_scale=1.0):
        if self.sign and (self.a-self.center).Length - self.sign*d <= EPS:
            raise ValueError(tr("Внутренний радиус исчезает. Уменьшите толщину.",
                                "The inner radius collapses. Reduce the thickness."))
        return Segment(*(p+Z.cross(self.tangent(p))*d for p in (self.a, self.b)),
                       self.center, self.sign)

    def curve(self):
        if self.sign:
            return Part.Circle(self.center, Z, (self.a-self.center).Length)
        return Part.Line(self.a, self.b)

    def edge(self):
        if not self.sign:
            return Part.makeLine(self.a, self.b)
        u, v = self.a-self.center, self.b-self.center
        angle = atan2(u.cross(v).z*self.sign, u.dot(v)) % (2*pi)

        mid = self.center + u*cos(angle/2) + Z.cross(u)*(self.sign*sin(angle/2))
        return Part.Arc(self.a, mid, self.b).toShape()

    def sample(self, count=16):
        count = max(2, int(count))
        if not self.sign:
            return [self.a + (self.b-self.a)*(i/float(count)) for i in range(count+1)]
        u, v = self.a-self.center, self.b-self.center
        angle = atan2(u.cross(v).z*self.sign, u.dot(v)) % (2*pi)
        points = []
        for i in range(count+1):
            f = i/float(count)
            points.append(self.center + u*cos(f*angle) +
                          Z.cross(u)*(self.sign*sin(f*angle)))
        return points


@dataclass
class Profile:
    parts: list
    closed: bool
    anchor: str
    circle: object = None
    key: str = ""
    anchor_lost: bool = False


def _is_spline(part):
    return bool(getattr(part, "is_spline", False))


def _closed_spline_profile(curve):
    first, last = sp.curve_params(curve)
    a = sp.point(curve, first)
    b = sp.point(curve, last)
    if (a-b).Length > EPS:
        raise ValueError(tr("Незамкнутый сплайн не может быть отдельным контуром.",
                            "The spline does not form a closed profile."))
    circle = sp.circle_from_spline(curve)
    if circle is not None:
        return Profile([], True, "", circle)
    data = sp.SplineData(curve, False)
    smooth_seam = False
    try:
        smooth_seam = data.tangent(0.0).dot(data.tangent(1.0)) >= 1.0 - 1e-6
    except Exception:
        smooth_seam = False
    if smooth_seam:
        segment = sp.SplineSegment.from_source(curve, False, a=a, b=b, closed=True)
        if segment.edge_length() <= EPS:
            raise ValueError(tr("Вырожденное ребро.",
                                "Degenerate edge."))
        parts = [segment]
    else:
        mid_u = 0.5*(first+last)
        middle = sp.point(curve, mid_u)
        first_part = sp.SplineSegment.from_source(curve, False, a=a, b=middle,
                                                   u0=first, u1=mid_u, closed=False)
        second_part = sp.SplineSegment.from_source(curve, False, a=middle, b=b,
                                                    u0=mid_u, u1=last, closed=False)
        if first_part.edge_length() <= EPS or second_part.edge_length() <= EPS:
            raise ValueError(tr("Вырожденное ребро.",
                                "Degenerate edge."))
        parts = [first_part, second_part]
    wire(parts, True)
    return Profile(parts, True, "")


def profile(items, anchor=""):
    if not items:
        raise ValueError(tr("В эскизе нет рабочих линий.",
                            "The sketch has no defining edges."))
    if any(isinstance(g, Part.Circle) for _, g in items):
        if len(items) != 1:
            raise ValueError(tr("Оставьте один контур.",
                                "Keep only one profile."))
        return Profile([], True, "", items[0][1])
    for _, g in items:
        if not isinstance(g, (Part.LineSegment, Part.ArcOfCircle, Part.BSplineCurve)):
            raise ValueError(tr("Допустимы только отрезки, дуги, окружности и B-сплайны.",
                                "Use only line segments, circular arcs, circles and B-splines."))
    for _, g in items:
        if isinstance(g, Part.BSplineCurve) and sp.is_closed_curve(g):
            if len(items) != 1:
                raise ValueError(tr("В эскизе несколько отдельных контуров. Оставьте один.",
                                    "The sketch contains separate profiles. Keep only one."))
            return _closed_spline_profile(g)
    nodes, links, ends = [], [], {}
    for key, g in items:
        if isinstance(g, Part.BSplineCurve):
            start, end = sp.curve_endpoints(g)
        else:
            start, end = g.StartPoint, g.EndPoint
        for i, p in enumerate((start, end)):
            hits = [j for j, q in enumerate(nodes) if (p-q).Length <= EPS]
            if len(hits) > 1:
                raise ValueError(tr("Неоднозначный стык.",
                                    "Ambiguous joint."))
            if not hits:
                nodes.append(p)
                links.append([])
            j = hits[0] if hits else len(nodes)-1
            links[j].append((key, i, g))
            ends[key, i] = j
        if ends[key, 0] == ends[key, 1]:
            raise ValueError(tr("Вырожденное ребро.",
                                "Degenerate edge."))
    if any(len(row) > 2 for row in links):
        raise ValueError(tr("Ветвление контура.",
                            "The profile branches."))
    tips = [j for j, row in enumerate(links) if len(row) == 1]
    if len(tips) not in (0, 2):
        if len(tips) == 4:
            raise ValueError(tr("В эскизе два отдельных контура. Оставьте один.",
                                "The sketch contains two separate profiles. Keep only one."))
        raise ValueError(tr("Оставьте один связный контур без разрывов.",
                            "Use one continuous profile without gaps."))
    names = {f"{links[j][0][0]}:{links[j][0][1]}": j for j in tips}
    if tips and anchor and anchor not in names:
        raise ValueError(tr("Начало потеряно. Задайте направление заново на панели.",
                            "The starting edge has changed. Reset the start point in the task panel."))
    j = names[anchor] if tips and anchor else min(tips or [0], key=lambda k: (nodes[k].x, nodes[k].y))
    used, parts = set(), []
    for _ in items:
        option = next((x for x in links[j] if x[0] not in used), None)
        if not option:
            raise ValueError(tr("В эскизе несколько отдельных контуров.",
                                "The sketch contains separate profiles."))
        key, i, g = option
        if not parts:
            anchor = f"{key}:{i}" if tips else ""
        used.add(key)
        k = ends[key, 1-i]
        if isinstance(g, Part.BSplineCurve):
            s = sp.SplineSegment.from_source(g, reverse=(i == 1),
                                             a=nodes[j], b=nodes[k])
        elif isinstance(g, Part.ArcOfCircle):
            s = Segment(nodes[j], nodes[k], center=g.Location,
                        sign=(1 if g.Axis.z > 0 else -1)*(1-2*i))
        else:
            s = Segment(nodes[j], nodes[k])
        parts.append(s)
        j = k
    wire(parts, not tips)
    return Profile(parts, not tips, anchor)


@dataclass
class Component:
    items: list
    key: str


def _geometry_endpoints(g):
    if isinstance(g, Part.BSplineCurve):
        return sp.curve_endpoints(g)
    return g.StartPoint, g.EndPoint


def _comp_key(keys):
    return "|".join(sorted(str(k) for k in keys))


def _shape_of(g):
    if isinstance(g, Part.BSplineCurve):
        return sp.to_shape(g)
    return g.toShape()


def _check_component_intersections(components):
    for i in range(len(components)):
        for j in range(i + 1, len(components)):
            for ka, ga in components[i].items:
                ea = _shape_of(ga)
                for kb, gb in components[j].items:
                    eb = _shape_of(gb)
                    section = None
                    try:
                        section = ea.section(eb)
                    except Exception:
                        section = None
                    if section is not None and section.Vertexes:
                        raise ValueError(tr(
                            "Контуры {} и {} пересекаются (геометрия {} и {}).",
                            "Profiles {} and {} intersect (geometry {} and {})."
                        ).format(i + 1, j + 1, ka, kb))
                    try:
                        common = ea.common(eb)
                        if not common.isNull() and common.Length > EPS:
                            raise ValueError(tr(
                                "Контуры {} и {} накладываются (геометрия {} и {}).",
                                "Profiles {} and {} overlap (geometry {} and {})."
                            ).format(i + 1, j + 1, ka, kb))
                    except ValueError:
                        raise
                    except Exception:
                        pass


def split_components(items):
    if not items:
        raise ValueError(tr("В эскизе нет рабочих линий.",
                            "The sketch has no defining edges."))
    standalone, graph_items = [], []
    for key, g in items:
        if isinstance(g, Part.Circle):
            standalone.append(Component([(key, g)], _comp_key([key])))
        elif isinstance(g, Part.BSplineCurve) and sp.is_closed_curve(g):
            standalone.append(Component([(key, g)], _comp_key([key])))
        else:
            graph_items.append((key, g))
    nodes, links, ends = [], [], {}
    for key, g in graph_items:
        start, end = _geometry_endpoints(g)
        for i, point_value in enumerate((start, end)):
            hits = [j for j, q in enumerate(nodes) if (point_value - q).Length <= EPS]
            if len(hits) > 1:
                raise ValueError(tr("Неоднозначный стык.", "Ambiguous joint."))
            if not hits:
                nodes.append(point_value)
                links.append([])
            j = hits[0] if hits else len(nodes) - 1
            links[j].append((key, i, g))
            ends[key, i] = j
    adjacency = {key: set() for key, _ in graph_items}
    for row in links:
        keys_at_node = [x[0] for x in row]
        for a in keys_at_node:
            for b in keys_at_node:
                if a != b:
                    adjacency[a].add(b)
    visited, components = set(), list(standalone)
    for key in adjacency:
        if key in visited:
            continue
        stack, comp_keys = [key], []
        visited.add(key)
        while stack:
            k = stack.pop()
            comp_keys.append(k)
            for nb in adjacency[k]:
                if nb not in visited:
                    visited.add(nb)
                    stack.append(nb)
        comp_keys = sorted(set(comp_keys), key=str)
        components.append(Component(
            [(k, g) for k, g in graph_items if k in comp_keys],
            _comp_key(comp_keys)))
    components.sort(key=lambda c: c.key)
    _check_component_intersections(components)
    return components


def _tip_names(items):
    nodes, links = [], []
    for key, g in items:
        start, end = _geometry_endpoints(g)
        for i, point_value in enumerate((start, end)):
            hits = [j for j, q in enumerate(nodes) if (point_value - q).Length <= EPS]
            if not hits:
                nodes.append(point_value)
                links.append([])
            j = hits[0] if hits else len(nodes) - 1
            links[j].append((key, i, g))
    tips = [j for j, row in enumerate(links) if len(row) == 1]
    return {f"{links[j][0][0]}:{links[j][0][1]}": j for j in tips}


def _decorate(p, key, anchor_lost):
    p.key = key
    p.anchor_lost = bool(anchor_lost)
    return p


def build_profile(component, anchor=""):
    p = profile(component.items)
    if p.closed:
        return _decorate(p, component.key, False)
    if anchor and anchor in _tip_names(component.items):
        p = profile(component.items, anchor)
        return _decorate(p, component.key, False)
    return _decorate(p, component.key, bool(anchor))


def profiles(items, anchors=None):
    anchors = anchors or {}
    return [build_profile(comp, anchors.get(comp.key, ""))
            for comp in split_components(items)]


def build_walls(profiles, closed_side, open_side, t, height, reversed):
    walls = []
    for i, p in enumerate(profiles):
        if p.anchor_lost:
            raise ValueError(tr(
                "Для контура {} потеряно начало. Задайте направление заново на панели.",
                "The start of profile {} is lost. Reset it in the task panel."
            ).format(i + 1))
        side = closed_side if p.closed else open_side
        walls.append(build(p, side, t, height, reversed))
    return walls


def unite(walls):
    if not walls:
        raise ValueError(tr("В эскизе нет рабочих линий.",
                            "The sketch has no defining edges."))
    union = walls[0]
    for wall in walls[1:]:
        union = union.fuse(wall)
    return union.removeSplitter()


def _part_edges(part):
    if _is_spline(part):
        return sp.split_spline_edges(part, 8)
    return [part.edge()]


def wire(parts, closed):
    check_edges = [s.edge() for s in parts]
    for s in parts:
        if _is_spline(s):
            single_closed = (closed and len(parts) == 1 and
                             (getattr(s, "closed_source", False) or
                              getattr(s, "periodic_curve", False)))
            if sp.part_self_intersects(s, single_closed):
                raise ValueError(tr("Самопересечение сплайна.",
                                    "The spline intersects itself."))
    for i, e in enumerate(check_edges):
        for j, other in enumerate(check_edges[:i]):
            allowed = []
            if j == i-1:
                allowed.append(parts[i].a)
            if closed and j == 0 and i == len(check_edges)-1:
                allowed.append(parts[i].b)
            overlap = 0.0
            try:
                common = e.common(other)
                if not common.isNull():
                    overlap = common.Length
            except Exception:
                overlap = 0.0
            points = []
            try:
                points = list(e.section(other).Vertexes)
            except Exception:
                points = []
            if overlap > EPS or any(
                    all((v.Point-p).Length > EPS for p in allowed)
                    for v in points):
                raise ValueError(tr("Самопересечение или наложение рёбер.",
                                    "Edges intersect or overlap."))
    edges = []
    for s in parts:
        edges.extend(_part_edges(s))
    w = Part.Wire(edges)
    if not w.isValid() or w.isClosed() != closed:
        raise ValueError(tr("Некорректный контур.",
                            "Invalid profile."))
    return w


def _profile_sign(p):
    if any(_is_spline(s) for s in p.parts):
        points = []
        for s in p.parts:
            count = 48 if (_is_spline(s) or s.sign) else 1
            sample = s.sample(count)
            if points and (sample[0]-points[-1]).Length <= EPS:
                points.extend(sample[1:])
            else:
                points.extend(sample)
        area = sp.smoothstep_polygon(points)
        if abs(area) <= EPS:
            raise ValueError(tr("Вырожденный контур.",
                                "Degenerate profile."))
        return 1 if area > 0 else -1
    return 1 if Part.Face(wire(p.parts, True)).normalAt(0, 0).z > 0 else -1


def _full_intersection_shape(segment, d):
    if _is_spline(segment):
        return segment.full_edge_shape()
    if not segment.sign:
        direction = segment.b-segment.a
        length = direction.Length
        if length <= EPS:
            raise ValueError(tr("Вырожденное ребро.",
                                "Degenerate edge."))
        direction = direction*(1.0/length)
        span = max(1000.0, 100.0*max(1.0, abs(float(d)), length))
        middle = (segment.a+segment.b)*0.5
        return Part.makeLine(middle-direction*span, middle+direction*span)
    radius = (segment.a-segment.center).Length
    if radius <= EPS:
        raise ValueError(tr("Внутренний радиус исчезает. Уменьшите толщину.",
                            "The inner radius collapses. Reduce the thickness."))
    return Part.makeCircle(radius, segment.center, Z)


def _section_points(shape_a, shape_b):
    try:
        common = shape_a.common(shape_b)
        if not common.isNull() and common.Length > EPS:
            raise ValueError(tr("Наложение границ смещения.",
                                "The offset boundaries overlap."))
    except ValueError:
        raise
    except Exception:
        pass
    try:
        section = shape_a.section(shape_b)
    except Exception:
        return []
    points = []
    for vertex in section.Vertexes:
        q = V(vertex.Point.x, vertex.Point.y, vertex.Point.z)
        if all((q-p).Length > EPS for p in points):
            points.append(q)
    return points


def _analytic_junction(a, b, pivot):
    hits = sorted((V(q.X, q.Y, q.Z) for q in a.curve().intersect(b.curve())),
                  key=lambda q: (q-pivot).Length)
    if not hits or (len(hits) > 1 and abs((hits[0]-pivot).Length -
                                         (hits[1]-pivot).Length) <= EPS):
        raise ValueError(tr("Неоднозначный стык смещения.",
                            "Ambiguous offset joint."))
    return hits[0]


def _spline_junction(a, b, pivot, d):
    shape_a = _full_intersection_shape(a, d)
    shape_b = _full_intersection_shape(b, d)
    hits = _section_points(shape_a, shape_b)
    if not hits:
        return None
    hits = sorted(hits, key=lambda q: (q-pivot).Length)
    if len(hits) > 1 and abs((hits[0]-pivot).Length -
                             (hits[1]-pivot).Length) <= EPS:
        raise ValueError(tr("Неоднозначный стык смещения.",
                            "Ambiguous offset joint."))
    return hits[0]


def _assign_end(segment, point_value):
    if _is_spline(segment):
        segment.trim_end(point_value)
    else:
        segment.b = point_value


def _assign_start(segment, point_value):
    if _is_spline(segment):
        segment.trim_start(point_value)
    else:
        segment.a = point_value


def _resolve_joints(p, parts, d):
    if p.closed and len(parts) == 1 and _is_spline(parts[0]):
        parts[0].snap_closed()
        return
    start = 0 if p.closed else 1
    for i in range(start, len(parts)):
        prev, cur = parts[i-1], parts[i]
        pivot = p.parts[i].a
        if (prev.b-cur.a).Length <= EPS:
            if _is_spline(prev) and not _is_spline(cur):
                cur.a = prev.b
            elif _is_spline(cur) and not _is_spline(prev):
                prev.b = cur.a
            continue
        if _is_spline(prev) or _is_spline(cur):
            hit = _spline_junction(prev, cur, pivot, d)
            if hit is None:
                raise sp.NeedExtension()
        else:
            hit = _analytic_junction(prev, cur, pivot)
        _assign_end(prev, hit)
        _assign_start(cur, hit)
        if _is_spline(prev) and not _is_spline(cur):
            cur.a = prev.b
        elif _is_spline(cur) and not _is_spline(prev):
            prev.b = cur.a


def _validate_offset_parts(p, parts):
    for s, original in zip(parts, p.parts):
        if _is_spline(s):
            if s.edge_length() <= EPS:
                raise ValueError(tr("Контур исчезает. Уменьшите толщину.",
                                    "The profile collapses. Reduce the thickness."))
        elif (s.a-s.b).Length <= EPS or (
                not s.sign and (s.b-s.a).dot(original.b-original.a) <= 0):
            raise ValueError(tr("Контур исчезает. Уменьшите толщину.",
                                "The profile collapses. Reduce the thickness."))


def offset(p, d):
    last_need = None
    for scale in (1.0, 4.0, 16.0):
        try:
            parts = [s.shifted(d, scale) for s in p.parts]
            _resolve_joints(p, parts, d)
            _validate_offset_parts(p, parts)
            w = wire(parts, p.closed)
            return w, parts
        except sp.NeedExtension as exc:
            last_need = exc
            continue
    if last_need is not None:
        raise ValueError(tr("Не удалось найти локальное пересечение границ смещения.",
                            "Could not find a nearby intersection of the offset boundaries."))
    raise ValueError(tr("Неоднозначный стык смещения.",
                        "Ambiguous offset joint."))


def _parts_polygon(parts):
    points = []
    for s in parts:
        count = 256 if (_is_spline(s) or s.sign) else 1
        sample = s.sample(count)
        if points and (sample[0]-points[-1]).Length <= EPS:
            points.extend(sample[1:])
        else:
            points.extend(sample)
    if len(points) > 1 and (points[0]-points[-1]).Length <= EPS:
        points.pop()
    return points


def _check_boundaries(outer, inner, outer_parts, inner_parts):
    try:
        common = outer.common(inner)
        if not common.isNull():
            if common.Length > EPS or common.Vertexes:
                raise ValueError(tr("Границы смещения пересекаются.",
                                    "The offset boundaries intersect."))
    except ValueError:
        raise
    except Exception:
        pass
    outer_poly = _parts_polygon(outer_parts)
    inner_poly = _parts_polygon(inner_parts)
    if len(outer_poly) < 3 or len(inner_poly) < 3:
        raise ValueError(tr("Внутренняя граница исчезла.",
                            "The inner boundary has collapsed."))
    for point_value in inner_poly:
        if not sp.point_in_polygon(point_value, outer_poly):
            raise ValueError(tr("Внутренний контур исчезает. Уменьшите толщину.",
                                "The inner profile collapses. Reduce the thickness."))


def build(p, side, t, height, reversed):
    if not all(isfinite(x) and x > 0 for x in (t, height)):
        raise ValueError(tr("Толщина и высота должны быть положительными.",
                            "Thickness and height must be positive."))
    modes = ('Inside', 'Outside') if p.closed else ('Left', 'Right')
    if side not in (*modes, 'Symmetric'):
        raise ValueError(tr("Выберите режим для этого типа контура.",
                            "Select an offset mode that matches the profile."))
    lo, hi = {modes[0]: (0, t), modes[1]: (-t, 0), 'Symmetric': (-t/2, t/2)}[side]
    if p.closed:
        if p.circle is not None:
            if p.circle.Radius-hi <= EPS:
                raise ValueError(tr(f"При толщине {t:g} мм внутренний контур исчезает.",
                                    f"The inner profile collapses at a thickness of {t:g} mm."))
            outer, inner = [Part.Wire([Part.makeCircle(p.circle.Radius-d, p.circle.Location)])
                            for d in (lo, hi)]
        else:
            sign = _profile_sign(p)
            outer, outer_parts = offset(p, lo*sign)
            inner, inner_parts = offset(p, hi*sign)
            _check_boundaries(outer, inner, outer_parts, inner_parts)
        face = Part.makeFace([outer, inner], "Part::FaceMakerBullseye")
        if len(face.Faces) != 1 or len(face.Wires) != 2 or Part.Face(outer).Area <= Part.Face(inner).Area:
            raise ValueError(tr("Внутренняя граница исчезла.",
                                "The inner boundary has collapsed."))
    else:
        _, x = offset(p, lo)
        _, y = offset(p, hi)
        back = []
        for s in y[::-1]:
            sub_edges = _part_edges(s)
            for edge in sub_edges[::-1]:
                edge.reverse()
                back.append(edge)
        edges = []
        for s in x:
            edges.extend(_part_edges(s))
        edges.append(Part.makeLine(x[-1].b, y[-1].b))
        edges.extend(back)
        edges.append(Part.makeLine(y[0].a, x[0].a))
        face = Part.Face(Part.Wire(edges))
    solid = face.extrude(Z*(-height if reversed else height))
    if not face.isValid() or not solid.isValid() or len(solid.Solids) != 1 or solid.Volume <= 0:
        raise ValueError(tr("Полоса пересекает себя. Проверьте толщину.",
                            "The wall intersects itself. Check the thickness."))
    return solid.Solids[0]
