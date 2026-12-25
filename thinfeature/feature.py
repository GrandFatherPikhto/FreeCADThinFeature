"""Параметрическая операция Part Design с несколькими контурами."""
import json

import FreeCAD as App
import Part

from .i18n import feature_name, tr
from . import geometry as geo
from .geometry import EPS, profile, build

MODES = ['Inside', 'Outside', 'Left', 'Right', 'Symmetric']
CLOSED_MODES = ['Inside', 'Outside', 'Symmetric']
OPEN_MODES = ['Left', 'Right', 'Symmetric']
ANCHOR_VERSION = 1
VOLUME_TOL = 1e-9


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


def _items(sketch):
    if sketch is None:
        raise ValueError(tr("Выберите эскиз.", "Select a sketch."))
    items = [(sketch.getGeometryId(i), g) for i, g in enumerate(sketch.Geometry)
             if not sketch.getConstruction(i)]
    if sketch.ExternalGeometry:
        _add_projections(sketch, items)
        if not items:
            raise ValueError(tr("В эскизе только вспомогательные проекции. Сделайте их рабочими.", "Only construction projections found. Make them defining geometry."))
    return items


def sketch_components(sketch):
    return geo.split_components(_items(sketch))


def read(sketch, anchor=""):
    items = _items(sketch)
    p = profile(items, anchor)
    p.key = "|".join(sorted(str(k) for k, _ in items))
    return p


def decode_anchors(raw):
    if raw is None or not str(raw).strip():
        return []
    text = str(raw)
    try:
        data = json.loads(text)
    except Exception as exc:
        raise ValueError(tr("Некорректный формат StartAnchors. Задайте направления заново на панели.",
                            "Invalid StartAnchors format. Reset the directions in the task panel.")) from exc
    if not isinstance(data, dict) or data.get("version") != ANCHOR_VERSION:
        raise ValueError(tr("Неподдерживаемая версия StartAnchors. Задайте направления заново на панели.",
                            "Unsupported StartAnchors version. Reset the directions in the task panel."))
    records = data.get("anchors")
    if not isinstance(records, list):
        raise ValueError(tr("Некорректная структура StartAnchors. Задайте направления заново на панели.",
                            "Invalid StartAnchors structure. Reset the directions in the task panel."))
    result = []
    for rec in records:
        if not isinstance(rec, dict):
            raise ValueError(tr("Некорректная структура StartAnchors. Задайте направления заново на панели.",
                                "Invalid StartAnchors structure. Reset the directions in the task panel."))
        ids, anchor = rec.get("ids"), rec.get("anchor")
        if not (isinstance(ids, list) and all(isinstance(x, (str, int)) for x in ids)
                and isinstance(anchor, str) and anchor):
            raise ValueError(tr("Некорректная структура StartAnchors. Задайте направления заново на панели.",
                                "Invalid StartAnchors structure. Reset the directions in the task panel."))
        result.append({"ids": [str(x) for x in ids], "anchor": anchor})
    return result


def encode_anchors(records):
    payload = {
        "version": ANCHOR_VERSION,
        "anchors": [{"ids": [str(x) for x in rec["ids"]], "anchor": rec["anchor"]}
                    for rec in records],
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _records_from_profiles(profiles):
    records = []
    for p in profiles:
        if not p.closed and p.anchor and not p.anchor_lost:
            records.append({
                "ids": [k for k in p.key.split("|") if k],
                "anchor": p.anchor,
            })
    return records


def _component_ids(component):
    return {str(k) for k, _ in component.items}


def _match_anchors(records, components):
    comp_ids = {c.key: _component_ids(c) for c in components}
    assigned, lost = {}, set()
    for rec in records:
        rec_ids = set(rec["ids"])
        touched = [c.key for c in components if rec_ids & comp_ids[c.key]]
        if not touched:
            continue
        if len(touched) > 1:
            # Разделение одной цепочки на несколько компонентов.
            lost.update(touched)
            continue
        key = touched[0]
        anchor_geo = rec["anchor"].split(":")[0]
        if anchor_geo not in comp_ids[key]:
            # Начальное ребро заменено или переехало в другой компонент.
            lost.add(key)
            continue
        if key in assigned:
            # Слияние нескольких цепочек в один компонент.
            lost.add(key)
        else:
            assigned[key] = rec["anchor"]
    return assigned, lost


def read_profiles(sketch, anchor_store="", overrides=None):
    components = geo.split_components(_items(sketch))
    records = []
    unsupported = False
    if anchor_store is not None and str(anchor_store).strip():
        try:
            records = decode_anchors(anchor_store)
        except ValueError:
            unsupported = True
            records = []
    assigned, lost = _match_anchors(records, components)
    overrides = overrides or {}
    result = []
    for comp in components:
        if comp.key in overrides:
            p = geo.build_profile(comp, overrides[comp.key])
            p.anchor_lost = False
        else:
            p = geo.build_profile(comp, assigned.get(comp.key, ""))
            if comp.key in lost or (unsupported and not p.closed):
                p.anchor_lost = True
        result.append(p)
    return result


def _check_base(base):
    if base is None:
        return None
    old = base.Shape
    if old.isNull() or not old.isValid() or not old.Solids:
        raise ValueError(tr("Проверьте предыдущую операцию.", "Check the previous feature."))
    return old


def compute_multi(body, sketch, base, anchor_store, closed_side, open_side,
                  thickness, height, reverse, overrides=None):
    if not sketch or sketch not in body.Group:
        raise ValueError(tr("Эскиз должен принадлежать этому телу.", "The sketch must belong to this Body."))
    allow_compound = bool(getattr(body, "AllowCompound", False))
    profiles = read_profiles(sketch, anchor_store, overrides)
    walls = geo.build_walls(profiles, closed_side, open_side,
                            thickness, height, reverse)
    # Placement эскиза применяется к каждой стенке один раз.
    for wall in walls:
        wall.Placement = sketch.Placement.multiply(wall.Placement)
    old = _check_base(base)
    if old is None:
        union = geo.unite(walls)
        if not union.isValid() or not union.Solids or union.Volume <= VOLUME_TOL:
            raise ValueError(tr("Не удалось получить корректное твёрдое тело буртика.",
                                "Could not create a valid flange solid."))
        if not allow_compound and len(union.Solids) != 1:
            raise ValueError(tr("Разнесённые опоры в пустом Body образуют несколько тел. "
                                "Соедините их, создайте основание или включите AllowCompound у Body.",
                                "Separate walls in an empty Body form several solids. "
                                "Join them, add a base feature or enable AllowCompound on the Body."))
        return union, union, profiles
    # Каждая стенка проверяется относительно исходного основания до объединения.
    for i, wall in enumerate(walls):
        added = wall.cut(old)
        if added.isNull() or added.Volume <= VOLUME_TOL:
            raise ValueError(tr("Контур {} не добавляет материал относительно основания. "
                                "Проверьте положение и толщину.",
                                "Profile {} adds no material relative to the base. "
                                "Check its position and thickness.").format(i + 1))
    union = geo.unite(walls)
    combined = old.fuse(union).removeSplitter()
    if not combined.isValid() or not combined.Solids:
        raise ValueError(tr("Не удалось получить корректное твёрдое тело буртика.",
                            "Could not create a valid flange solid."))
    if not allow_compound and len(combined.Solids) != 1:
        raise ValueError(tr("Буртик не соединяется с телом. Проверьте плоскость и направление.",
                            "The flange does not join the Body. Check the sketch plane and direction."))
    if combined.Volume <= old.Volume + VOLUME_TOL:
        raise ValueError(tr("Буртик не добавляет материал.", "The flange adds no material."))
    result = combined.Solids[0] if len(combined.Solids) == 1 else combined
    return result, union.cut(old), profiles


def compute(body, sketch, base, anchor, side, thickness, height, reverse):
    p = read(sketch, anchor)
    closed_side = side if side in CLOSED_MODES else 'Inside'
    open_side = side if side in OPEN_MODES else 'Symmetric'
    anchors = encode_anchors([{"ids": [k for k in p.key.split("|") if k],
                               "anchor": p.anchor}] if not p.closed else [])
    return compute_multi(body, sketch, base, anchors, closed_side, open_side,
                         thickness, height, reverse)


class ThinFeature:
    def __init__(self):
        self._syncing = False

    def execute(self, obj):
        self._ensure_properties(obj)
        try:
            result, _, profiles = compute_multi(
                obj.getParentGeoFeatureGroup(), obj.Profile, obj.BaseFeature,
                obj.StartAnchors, obj.ClosedSide, obj.OpenSide,
                obj.Thickness.Value, obj.Height.Value, obj.Reversed)
            self._sync_legacy(obj, profiles)
            self._store_anchors(obj, profiles)
            obj.Placement = result.Placement
            obj.Shape = result
        except Exception:
            obj.Shape = Part.Shape()
            raise

    def _store_anchors(self, obj, profiles):
        new = encode_anchors(_records_from_profiles(profiles))
        if obj.StartAnchors != new:
            obj.StartAnchors = new

    def _sync_legacy(self, obj, profiles):
        if len(profiles) != 1:
            return
        p = profiles[0]
        if p.closed:
            if obj.StartAnchor != "":
                obj.StartAnchor = ""
            if obj.Side != obj.ClosedSide:
                obj.Side = obj.ClosedSide
        else:
            if obj.StartAnchor != p.anchor:
                obj.StartAnchor = p.anchor
            if obj.Side != obj.OpenSide:
                obj.Side = obj.OpenSide

    def onChanged(self, obj, prop):
        if getattr(self, "_syncing", False) or prop not in ("Side", "ClosedSide", "OpenSide"):
            return
        sketch = getattr(obj, "Profile", None)
        if sketch is None:
            return
        try:
            profiles = read_profiles(sketch, getattr(obj, "StartAnchors", ""))
        except Exception:
            return
        setattr(self, "_syncing", True)
        try:
            if prop == "Side":
                if len(profiles) == 1:
                    p = profiles[0]
                    if p.closed and obj.Side in CLOSED_MODES:
                        obj.ClosedSide = obj.Side
                    elif not p.closed and obj.Side in OPEN_MODES:
                        obj.OpenSide = obj.Side
            elif prop == "ClosedSide":
                if len(profiles) == 1 and profiles[0].closed:
                    obj.Side = obj.ClosedSide
            elif prop == "OpenSide":
                if len(profiles) == 1 and not profiles[0].closed:
                    obj.Side = obj.OpenSide
        finally:
            self._syncing = False

    def onDocumentRestored(self, obj):
        self._ensure_properties(obj)

    def _ensure_properties(self, obj):
        setattr(self, "_syncing", True)
        try:
            legacy = not hasattr(obj, "StartAnchors")
            if not hasattr(obj, "ClosedSide"):
                obj.addProperty("App::PropertyEnumeration", "ClosedSide", feature_name(),
                                tr("Смещение замкнутых контуров", "Offset for closed profiles"))
                obj.ClosedSide = CLOSED_MODES
                obj.ClosedSide = "Inside"
            if not hasattr(obj, "OpenSide"):
                obj.addProperty("App::PropertyEnumeration", "OpenSide", feature_name(),
                                tr("Смещение открытых контуров", "Offset for open profiles"))
                obj.OpenSide = OPEN_MODES
                obj.OpenSide = "Symmetric"
            if not hasattr(obj, "StartAnchors"):
                obj.addProperty("App::PropertyString", "StartAnchors", feature_name(),
                                tr("Начала открытых цепочек", "Start anchors of open profiles"))
                obj.StartAnchors = ""
            if legacy:
                self._migrate_legacy_properties(obj)
        finally:
            setattr(self, "_syncing", False)

    def _migrate_legacy_properties(self, obj):
        side = getattr(obj, "Side", "")
        try:
            profiles = read_profiles(obj.Profile, "")
        except Exception:
            obj.StartAnchors = encode_anchors([])
            return
        if len(profiles) == 1:
            p = profiles[0]
            if side == "Symmetric":
                obj.ClosedSide = "Symmetric"
                obj.OpenSide = "Symmetric"
            elif p.closed:
                obj.ClosedSide = side if side in CLOSED_MODES else "Inside"
            else:
                obj.OpenSide = side if side in OPEN_MODES else "Symmetric"
            if p.closed:
                obj.StartAnchors = encode_anchors([])
            else:
                anchor = getattr(obj, "StartAnchor", "")
                ids = [k for k in p.key.split("|") if k]
                obj.StartAnchors = encode_anchors(
                    [{"ids": ids, "anchor": anchor}] if anchor else [])
        else:
            obj.StartAnchors = encode_anchors([])


def assign(obj, anchor, side, thickness, height, reverse):
    obj.StartAnchor = anchor
    obj.Side = side
    obj.Thickness = thickness
    obj.Height = height
    obj.Reversed = reverse


def apply(obj, profiles, closed_side, open_side, thickness, height, reverse):
    obj.ClosedSide = closed_side
    obj.OpenSide = open_side
    obj.StartAnchors = encode_anchors(_records_from_profiles(profiles))
    obj.Thickness = thickness
    obj.Height = height
    obj.Reversed = reverse
    if len(profiles) == 1:
        p = profiles[0]
        obj.StartAnchor = p.anchor if not p.closed else ""
        obj.Side = obj.ClosedSide if p.closed else obj.OpenSide


def create_multi(body, sketch, profiles, closed_side, open_side,
                 thickness=2, height=5, reverse=False):
    obj = body.newObject("PartDesign::FeaturePython", "ThinFeature")
    obj.Label = feature_name()
    for kind, name, help_text in [
        ("Link", "Profile", tr("Исходный эскиз", "Source sketch")),
        ("Length", "Thickness", tr("Полная толщина стенки", "Total wall thickness")),
        ("Length", "Height", tr("Высота буртика", "Flange height")),
        ("Enumeration", "Side", tr("Сторона смещения (устаревшее)", "Offset side (legacy)")),
        ("Bool", "Reversed", tr("Обратить направление выдавливания", "Reverse extrusion direction")),
        ("String", "StartAnchor", tr("Начальный конец цепочки (устаревшее)", "Start of the open profile (legacy)")),
        ("Enumeration", "ClosedSide", tr("Смещение замкнутых контуров", "Offset for closed profiles")),
        ("Enumeration", "OpenSide", tr("Смещение открытых контуров", "Offset for open profiles")),
        ("String", "StartAnchors", tr("Начала открытых цепочек", "Start anchors of open profiles")),
    ]:
        obj.addProperty("App::Property" + kind, name, feature_name(), help_text)
    obj.setEditorMode("StartAnchor", 2)
    obj.setEditorMode("StartAnchors", 2)
    obj.Profile = sketch
    obj.Side = MODES
    obj.ClosedSide = CLOSED_MODES
    obj.OpenSide = OPEN_MODES
    obj.ClosedSide = closed_side
    obj.OpenSide = open_side
    if len(profiles) == 1:
        p = profiles[0]
        obj.Side = closed_side if p.closed else open_side
        obj.StartAnchor = p.anchor if not p.closed else ""
    else:
        obj.StartAnchor = ""
    obj.StartAnchors = encode_anchors(_records_from_profiles(profiles))
    obj.Thickness = thickness
    obj.Height = height
    obj.Reversed = reverse
    obj.Proxy = ThinFeature()
    if App.GuiUp:
        from .command import ViewProvider
        obj.ViewObject.Proxy = ViewProvider()
    return obj


def create(body, sketch, anchor, side, thickness=2, height=5, reverse=False):
    p = read(sketch, anchor)
    closed_side = side if side in CLOSED_MODES else 'Inside'
    open_side = side if side in OPEN_MODES else 'Symmetric'
    return create_multi(body, sketch, [p], closed_side, open_side,
                        thickness, height, reverse)
