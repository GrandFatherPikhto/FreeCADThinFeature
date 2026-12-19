"""Параметрическая операция Part Design."""
import FreeCAD as App
import Part

from .geometry import profile, build

MODES = ['Inside', 'Outside', 'Left', 'Right', 'Symmetric']


def read(sketch, anchor=""):
    if sketch is None:
        raise ValueError("Выберите эскиз.")
    return profile([(sketch.getGeometryId(i), g) for i, g in enumerate(sketch.Geometry)
                    if not sketch.getConstruction(i)], anchor)


def compute(body, sketch, base, anchor, side, thickness, height, reverse):
    if not sketch or sketch not in body.Group:
        raise ValueError("Эскиз должен принадлежать этому телу.")
    p = read(sketch, anchor)
    wall = build(p, side, thickness, height, reverse)
    wall.Placement = sketch.Placement.multiply(wall.Placement)
    if not base:
        return wall, wall, p
    old = base.Shape
    if old.isNull() or not old.isValid() or not old.Solids:
        raise ValueError("Проверьте предыдущую операцию.")
    combined = old.fuse(wall).removeSplitter()
    if len(combined.Solids) != 1 or not combined.isValid():
        raise ValueError("Буртик не соединяется с телом. Проверьте плоскость и направление.")
    if combined.Volume <= old.Volume + 1e-9:
        raise ValueError("Буртик не добавляет материал.")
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
    obj.Label = "Буртик"
    for kind, name, help_text in [
        ("Link", "Profile", "Исходный эскиз"),
        ("Length", "Thickness", "Полная толщина стенки"),
        ("Length", "Height", "Высота буртика"),
        ("Enumeration", "Side", "Сторона смещения"),
        ("Bool", "Reversed", "Обратить направление выдавливания"),
        ("String", "StartAnchor", "Начальный конец цепочки"),
    ]:
        obj.addProperty("App::Property"+kind, name, "Буртик", help_text)
    obj.setEditorMode("StartAnchor", 2)
    obj.Profile = sketch
    obj.Side = MODES
    assign(obj, anchor, side, thickness, height, reverse)
    obj.Proxy = ThinFeature()
    if App.GuiUp:
        from .command import ViewProvider
        obj.ViewObject.Proxy = ViewProvider()
    return obj

