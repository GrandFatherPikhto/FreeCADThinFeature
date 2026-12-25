"""Воспроизведение проблем привязок после задания 03; запуск внутри FreeCAD Flatpak."""
import FreeCAD as App
import Part
import Sketcher
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from thinfeature.feature import create_multi, read_profiles, decode_anchors


def document():
    doc = App.newDocument()
    body = doc.addObject('PartDesign::Body', 'Body')
    base = body.newObject('PartDesign::AdditiveBox', 'Base')
    base.Length, base.Width, base.Height = 100, 80, 3
    sketch = body.newObject('Sketcher::SketchObject', 'Sketch')
    sketch.Placement.Base = App.Vector(0, 0, 3)
    return doc, body, sketch


def line(x0, x1, y):
    return Part.LineSegment(App.Vector(x0, y, 0), App.Vector(x1, y, 0))


results = []
doc, body, sketch = document()
try:
    sketch.addGeometry(line(10, 20, 10))
    doc.recompute()
    obj = create_multi(body, sketch, read_profiles(sketch), 'Inside', 'Left', 1, 5)
    doc.recompute()
    sketch.addGeometry(line(40, 60, 40))
    doc.recompute()
    added_id = str(sketch.getGeometryId(1))
    before = obj.StartAnchors
    before_anchor = next(p.anchor for p in read_profiles(sketch, before) if p.key == added_id)
    sketch.addConstraint(Sketcher.Constraint('DistanceX', 1, 1, 70.0))
    doc.recompute()
    after_anchor = next(p.anchor for p in read_profiles(sketch, obj.StartAnchors) if p.key == added_id)
    results.append({
        'case': 'new_chain_anchor',
        'feature_valid': obj.isValid(),
        'profile_count': len(read_profiles(sketch, obj.StartAnchors)),
        'saved_anchor_count': len(decode_anchors(obj.StartAnchors)),
        'before_anchor': before_anchor,
        'after_anchor': after_anchor,
        'expected_anchor_unchanged': before_anchor == after_anchor,
        'material_above_line': obj.Shape.isInside(App.Vector(65, 40.5, 5), 1e-7, False),
        'material_below_line': obj.Shape.isInside(App.Vector(65, 39.5, 5), 1e-7, False),
    })
finally:
    App.closeDocument(doc.Name)

doc, body, sketch = document()
try:
    sketch.addGeometry(line(40, 60, 40))
    doc.recompute()
    obj = create_multi(body, sketch, read_profiles(sketch), 'Inside', 'Left', 1, 5)
    doc.recompute()
    sketch.addConstraint(Sketcher.Constraint('DistanceX', 0, 1, 70.0))
    doc.recompute()
    expected = obj.Shape.copy()
    anchor_before = read_profiles(sketch, obj.StartAnchors)[0].anchor
    obj.StartAnchors = '{"version": 999, "anchors": []}'
    doc.recompute()
    anchor_after = read_profiles(sketch, obj.StartAnchors)[0].anchor
    results.append({
        'case': 'unsupported_anchor_version',
        'feature_valid': obj.isValid(),
        'before_anchor': anchor_before,
        'after_anchor': anchor_after,
        'material_changed': expected.cut(obj.Shape).Volume > 1e-7,
        'expected_rejected': not obj.isValid(),
    })
finally:
    App.closeDocument(doc.Name)

fixture = Path(__file__).resolve().parents[1] / 'tests/fixtures/legacy_line.FCStd'
doc = App.openDocument(str(fixture))
try:
    doc.recompute()
    obj = doc.ThinFeature
    results.append({
        'case': 'legacy_symmetric_groups',
        'feature_valid': obj.isValid(),
        'side': str(obj.Side),
        'closed_side': str(obj.ClosedSide),
        'open_side': str(obj.OpenSide),
        'expected_both_symmetric': obj.ClosedSide == obj.OpenSide == 'Symmetric',
    })
finally:
    App.closeDocument(doc.Name)

output = Path(__file__).resolve().parents[1] / '.check/multi-review-core.json'
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(output.read_text(encoding='utf-8'))
