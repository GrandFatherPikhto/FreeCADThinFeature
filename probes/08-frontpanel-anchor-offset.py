"""Отличить потерю направления от разрыва эскиза при смещении внешней опоры."""
import FreeCAD as App
import Sketcher
import json
import shutil
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from thinfeature.feature import read_profiles

source = Path(sys.argv[1])
folder = root / '.check/frontpanel-anchor-offset'
folder.mkdir(parents=True, exist_ok=True)
target = folder / source.name
if source.resolve() != target.resolve():
    shutil.copy2(source, target)
doc = App.openDocument(str(target))
report = {'source': str(source), 'version': App.Version()}


def snapshot(obj):
    sketch = obj.Profile
    return {
        'sketch': sketch.Name,
        'label': sketch.Label,
        'stored_anchors': obj.StartAnchors,
        'geometry': [{'id': sketch.getGeometryId(i),
                      'start': list(g.StartPoint), 'end': list(g.EndPoint)}
                     for i, g in enumerate(sketch.Geometry) if not sketch.getConstruction(i)],
        'profiles': [{'key': p.key, 'anchor': p.anchor, 'lost': p.anchor_lost}
                     for p in read_profiles(sketch, obj.StartAnchors)],
        'valid': obj.isValid(),
    }


try:
    obj = doc.ThinFeature002
    sketch = obj.Profile
    report['before'] = snapshot(obj)
    gap = (sketch.Geometry[0].StartPoint - sketch.Geometry[1].StartPoint).Length
    report['gap_mm'] = gap
    # Только во временном документе связываем два конца Г-образной цепочки.
    index = sketch.addConstraint(Sketcher.Constraint('Coincident', 0, 1, 1, 1))
    doc.recompute()
    report['coincident_constraint'] = index
    report['after_coincident'] = snapshot(obj)
    report['result_solids'] = len(obj.Shape.Solids)
    report['result_volume'] = obj.Shape.Volume
finally:
    App.closeDocument(doc.Name)
    output = folder / 'report.json'
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(output.read_text(encoding='utf-8'))
