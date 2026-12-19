"""Параметрическая операция Part Design."""
import FreeCAD as App
import Part

from .i18n import feature_name, tr
from .geometry import EPS, profile, build

MODES = ['Inside', 'Outside', 'Left', 'Right', 'Symmetric']


def _add_projections(sketch, items):
    # В 26.3 getConstruction для отрицательных индексов не различает
    # рабочие и вспомогательные проекции. Shape содержит рабочие рёбра.
    shape = sketch.Shape.copy()
    shape.Placement = App.Placement()
    remaining = list(shape.Edges)

    def take(g):
        edge = g.toShape()
        for i, candidate in enumerate(remaining):
            if (abs(candidate.Length - edge.Length) <= EPS and
                    abs(candidate.common(edge).Length - edge.Length) <= EPS):
                remaining.pop(i)
                return True
        return False

    for _, g in items:
        if not isinstance(g, Part.Point) and not take(g):
            raise ValueError(tr("Не удалось сопоставить рабочие рёбра эскиза.", "Could not match the sketch edges."))
    if not remaining:
        return
    # Первые две внешние геометрии — оси. Tag проекции меняется
    # при пересчёте, поэтому привязку храним по объекту и имени ребра.
    refs = [(obj.Name, sub) for obj, names in sketch.ExternalGeometry for sub in names]
    curves = sketch.ExternalGeo[2:]
    if len(refs) != len(curves):
        raise ValueError(tr("Для проекции выбирайте отдельные рёбра исходного объекта.", "Select individual source edges for projection."))
    for (name, sub), g in zip(refs, curves):
        if not isinstance(g, Part.Point) and take(g):
            items.append((f"ext/{name}/{sub}", g))
    if remaining:
        raise ValueError(tr("Не удалось определить рабочие рёбра внешней проекции.", "Could not identify the defining edges of the external projection."))


def read(sketch, anchor=""):
    if sketch is None:
        raise ValueError(tr("Выберите эскиз.", "Select a sketch."))
    items = [(sketch.getGeometryId(i), g) for i, g in enumerate(sketch.Geometry)
             if not sketch.getConstruction(i)]
    if sketch.ExternalGeometry:
        _add_projections(sketch, items)
        if not items:
            raise ValueError(tr("В эскизе только вспомогательные проекции. Сделайте их рабочими.", "Only construction projections found. Make them defining geometry."))
    return profile(items, anchor)


def compute(body, sketch, base, anchor, side, thickness, height, reverse):
    if not sketch or sketch not in body.Group:
        raise ValueError(tr("Эскиз должен принадлежать этому телу.", "The sketch must belong to this Body."))
    p = read(sketch, anchor)
    wall = build(p, side, thickness, height, reverse)
    wall.Placement = sketch.Placement.multiply(wall.Placement)
    if not base:
        return wall, wall, p
    old = base.Shape
    if old.isNull() or not old.isValid() or not old.Solids:
        raise ValueError(tr("Проверьте предыдущую операцию.", "Check the previous feature."))
    combined = old.fuse(wall).removeSplitter()
    if len(combined.Solids) != 1 or not combined.isValid():
        raise ValueError(tr("Буртик не соединяется с телом. Проверьте плоскость и направление.", "The flange does not join the Body. Check the sketch plane and direction."))
    if combined.Volume <= old.Volume + 1e-9:
        raise ValueError(tr("Буртик не добавляет материал.", "The flange adds no material."))
    return combined.Solids[0], wall.cut(old), p


class ThinFeature:
    def execute(self, obj):
        try:
            result, _, p = compute(obj.getParentGeoFeatureGroup(), obj.Profile, obj.BaseFeature,
                                   obj.StartAnchor, obj.Side, obj.Thickness.Value,
                                   obj.Height.Value, obj.Reversed)
            if obj.StartAnchor != p.anchor:
                obj.StartAnchor = p.anchor
            obj.Placement = result.Placement
            obj.Shape = result
        except Exception:
            obj.Shape = Part.Shape()
            raise


def assign(obj, anchor, side, thickness, height, reverse):
    obj.StartAnchor = anchor
    obj.Side = side
    obj.Thickness = thickness
    obj.Height = height
    obj.Reversed = reverse


def create(body, sketch, anchor, side, thickness=2, height=5, reverse=False):
    obj = body.newObject("PartDesign::FeaturePython", "ThinFeature")
    obj.Label = feature_name()
    for kind, name, help_text in [
        ("Link", "Profile", tr("Исходный эскиз", "Source sketch")),
        ("Length", "Thickness", tr("Полная толщина стенки", "Total wall thickness")),
        ("Length", "Height", tr("Высота буртика", "Flange height")),
        ("Enumeration", "Side", tr("Сторона смещения", "Offset side")),
        ("Bool", "Reversed", tr("Обратить направление выдавливания", "Reverse extrusion direction")),
        ("String", "StartAnchor", tr("Начальный конец цепочки", "Start of the open profile")),
    ]:
        obj.addProperty("App::Property"+kind, name, feature_name(), help_text)
    obj.setEditorMode("StartAnchor", 2)
    obj.Profile = sketch
    obj.Side = MODES
    assign(obj, anchor, side, thickness, height, reverse)
    obj.Proxy = ThinFeature()
    if App.GuiUp:
        from .command import ViewProvider
        obj.ViewObject.Proxy = ViewProvider()
    return obj

