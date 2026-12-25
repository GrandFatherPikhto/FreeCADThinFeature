"""Исполняемые пробы API FreeCAD 26.3 для задачи 02-bsplines.

Запускать в консоли Python FreeCAD (или FreeCADCmd.exe), когда доступна
целевая сборка. Пробы печатают типы и координаты, чтобы подтвердить
предположения thinfeature/splines.py и tests/run.py.
"""
import math
import traceback

import FreeCAD as App
import Part

V = App.Vector
Z = V(0, 0, 1)


def probe(title, action):
    print("\n=== {} ===".format(title))
    try:
        action()
    except Exception:
        traceback.print_exc()


def probe_bspline():
    curve = Part.BSplineCurve()
    poles = [V(0, 0), V(10, 10), V(20, -10), V(30, 0)]
    curve.buildFromPolesMultsKnots(poles, [4, 4], [0, 1], False, 3,
                                   [1, 1, 1, 1], True)
    print("type:", type(curve))
    for name in ("FirstParameter", "LastParameter", "isClosed", "isPeriodic",
                 "isRational", "Degree", "getPoles", "getKnots",
                 "getMultiplicities", "getWeights", "copy", "segment",
                 "toShape", "value", "tangent"):
        member = getattr(curve, name, None)
        print(" {:<15} {:<8} callable={}".format(name, type(member).__name__,
                                                 callable(member)))
    first = getattr(curve, "FirstParameter")
    last = getattr(curve, "LastParameter")
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    print("params:", first, last, type(first), type(last))
    print("value(0.5):", curve.value(first + (last - first) * 0.5))
    print("toShape:", type(curve.toShape()), "closed:", curve.toShape().isClosed())
    try:
        trimmed = curve.copy()
        result = trimmed.segment(first + (last - first) * 0.2,
                                 first + (last - first) * 0.8)
        print("segment result:", result, "trimmed type:", type(trimmed))
        print("trimmed params:", getattr(trimmed, "FirstParameter", None),
              getattr(trimmed, "LastParameter", None))
        print("trimmed shape:", type(trimmed.toShape()), trimmed.toShape().Length)
    except Exception:
        traceback.print_exc()


def probe_interpolate_periodic():
    pts = [V(20 * math.cos(2 * math.pi * i / 10),
             12 * math.sin(2 * math.pi * i / 10)) for i in range(10)]
    curve = Part.BSplineCurve()
    try:
        curve.interpolate(pts, True, 1e-7)
    except TypeError:
        curve.interpolate(pts, True)
    print("type:", type(curve), "closed:", curve.isClosed(), "periodic:",
          curve.isPeriodic(), "rational:", curve.isRational())
    edge = curve.toShape()
    print("edge closed:", edge.isClosed(), "wire closed:",
          Part.Wire([edge]).isClosed())


def probe_rational_circle():
    w = math.sqrt(2) / 2
    pts = [V(10, 0), V(10, 10), V(0, 10), V(-10, 10), V(-10, 0),
           V(-10, -10), V(0, -10), V(10, -10), V(10, 0)]
    weights = [1, w, 1, w, 1, w, 1, w, 1]
    curve = Part.BSplineCurve()
    curve.buildFromPolesMultsKnots(pts, [3, 2, 2, 2, 3], [0, 1, 2, 3, 4],
                                   False, 2, weights, True)
    print("type:", type(curve), "closed:", curve.isClosed(), "periodic:",
          curve.isPeriodic(), "rational:", curve.isRational())
    first = curve.FirstParameter
    last = curve.LastParameter
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    for i in range(8):
        p = curve.value(first + (last - first) * i / 8.0)
        print(" p{} = ({:.12f}, {:.12f}) r={:.12f}".format(
            i, p.x, p.y, math.hypot(p.x, p.y)))
    print("edge closed:", curve.toShape().isClosed())


def probe_make_offset2d():
    for label, points in (
            ("open forward", [V(0, 0), V(20, 0), V(40, 0)]),
            ("open reverse", [V(40, 0), V(20, 0), V(0, 0)])):
        wire = Part.makePolygon(points)
        for value in (2.0, -2.0):
            try:
                shape = wire.makeOffset2D(value, join=2, openResult=True)
                print(label, "offset", value, "type", type(shape),
                      "bbox", shape.BoundBox, "edges", len(shape.Edges))
            except Exception:
                traceback.print_exc()
    rect = Part.Wire([
        Part.makeLine(V(0, 0), V(40, 0)),
        Part.makeLine(V(40, 0), V(40, 20)),
        Part.makeLine(V(40, 20), V(0, 20)),
        Part.makeLine(V(0, 20), V(0, 0)),
    ])
    reversed_rect = Part.Wire([
        Part.makeLine(V(0, 0), V(0, 20)),
        Part.makeLine(V(0, 20), V(40, 20)),
        Part.makeLine(V(40, 20), V(40, 0)),
        Part.makeLine(V(40, 0), V(0, 0)),
    ])
    for label, wire in (("closed CCW", rect), ("closed CW", reversed_rect)):
        for value in (2.0, -2.0):
            try:
                shape = wire.makeOffset2D(value, join=2)
                print(label, "offset", value, "type", type(shape),
                      "bbox", shape.BoundBox, "area", getattr(shape, "Area", None))
            except Exception:
                traceback.print_exc()


def probe_sketch_geometry_edit():
    doc = App.newDocument("ProbeSketch")
    try:
        sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
        curve = Part.BSplineCurve()
        curve.buildFromPolesMultsKnots(
            [V(0, 0), V(10, 0), V(20, 0), V(30, 0)],
            [4, 4], [0, 1], False, 3, [1, 1, 1, 1], True)
        sketch.addGeometry(curve)
        doc.recompute()
        print("sketch geometry:", len(sketch.Geometry), type(sketch.Geometry[0]),
              "ids:", [sketch.getGeometryId(i) for i in range(len(sketch.Geometry))])
        print("has setGeometry:", callable(getattr(sketch, "setGeometry", None)),
              "has setPole:", hasattr(sketch.Geometry[0], "setPole"),
              "has setGeometryIds:", callable(getattr(sketch, "setGeometryIds", None)))
        values = list(sketch.Geometry)
        geometry = values[0]
        old_ids = [sketch.getGeometryId(i) for i in range(len(sketch.Geometry))]
        geometry.setPole(2, V(10, 10))
        values[0] = geometry
        sketch.Geometry = values
        doc.recompute()
        new_ids = [sketch.getGeometryId(i) for i in range(len(sketch.Geometry))]
        print("ids before/after pole edit:", old_ids, new_ids)
        try:
            print("poles after:", sketch.Geometry[0].getPoles())
        except Exception:
            traceback.print_exc()
    finally:
        App.closeDocument(doc.Name)


def probe_face_maker():
    circle = Part.Wire([Part.makeCircle(10, V(0, 0), Z)])
    inner = Part.Wire([Part.makeCircle(8, V(0, 0), Z)])
    face = Part.makeFace([circle, inner], "Part::FaceMakerBullseye")
    print("face:", len(face.Faces), "wires:", len(face.Wires), "area:", face.Area,
          "valid:", face.isValid())


probe("BSplineCurve API", probe_bspline)
probe("Periodic interpolate", probe_interpolate_periodic)
probe("Rational circle", probe_rational_circle)
probe("makeOffset2D sign", probe_make_offset2d)
probe("Sketcher geometry edit", probe_sketch_geometry_edit)
probe("FaceMakerBullseye", probe_face_maker)
