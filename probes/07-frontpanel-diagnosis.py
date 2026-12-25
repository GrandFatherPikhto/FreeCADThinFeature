"""Диагностика пользовательского FCStd на копии; исходный файл не сохраняется."""
import FreeCAD as App
import Part
import json
import shutil
import sys
import traceback
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from thinfeature import feature, geometry

source = Path(sys.argv[1])
target_dir = root / '.check/frontpanel-diagnosis'
target_dir.mkdir(parents=True, exist_ok=True)
target = target_dir / source.name
if source.resolve() != target.resolve():
    shutil.copy2(source, target)
report = {'version': App.Version(), 'source': str(source), 'calls': []}
original_compute = feature.compute_multi


def monitored_compute(body, sketch, base, *args, **kwargs):
    call = {'body': body.Name if body else None,
            'sketch': sketch.Name if sketch else None,
            'base': base.Name if base else None}
    report['calls'].append(call)
    try:
        result = original_compute(body, sketch, base, *args, **kwargs)
        call['solids'] = len(result[0].Solids)
        call['volume'] = result[0].Volume
        return result
    except Exception as exc:
        call['error'] = str(exc)
        raise


feature.compute_multi = monitored_compute


def snapshot(doc):
    objects = []
    for obj in doc.Objects:
        if not (obj.isDerivedFrom('PartDesign::Body') or
                obj.isDerivedFrom('PartDesign::Feature') or
                obj.isDerivedFrom('Sketcher::SketchObject')):
            continue
        row = {'name': obj.Name, 'label': obj.Label, 'type': obj.TypeId,
               'state': list(obj.State)}
        for prop in ('BaseFeature', 'Tip', 'AllowCompound'):
            if hasattr(obj, prop):
                value = getattr(obj, prop)
                row[prop] = value.Name if hasattr(value, 'Name') else value
        if hasattr(obj, 'Shape'):
            shape = obj.Shape
            row['shape'] = {'null': shape.isNull()}
            if not shape.isNull():
                row['shape'].update(valid=shape.isValid(), solids=len(shape.Solids),
                                    volume=shape.Volume,
                                    bounds=str(shape.BoundBox))
        if obj.isDerivedFrom('Sketcher::SketchObject'):
            try:
                profiles = feature.read_profiles(obj)
                row['profiles'] = [{'key': p.key, 'closed': p.closed} for p in profiles]
            except Exception as exc:
                row['profile_error'] = str(exc)
        objects.append(row)
    return objects


doc = None
try:
    doc = App.openDocument(str(target))
    report['before'] = snapshot(doc)
    for obj in doc.Objects:
        if obj.TypeId == 'PartDesign::FeaturePython':
            obj.touch()
    doc.recompute()
    report['after'] = snapshot(doc)
    if '--save-recomputed' in sys.argv[2:]:
        invalid = [obj.Name for obj in doc.Objects
                   if obj.isDerivedFrom('PartDesign::Feature') and not obj.isValid()]
        if invalid:
            report['repair_error'] = {'invalid_features': invalid}
        else:
            repaired = target_dir / (target.stem + '-recomputed.FCStd')
            doc.saveAs(str(repaired))
            report['recomputed_copy'] = str(repaired)
    # Построить отдельные стенки и проверить соединение с текущей вершиной.
    rows = []
    for obj in doc.Objects:
        if not obj.isDerivedFrom('Sketcher::SketchObject'):
            continue
        try:
            profiles = feature.read_profiles(obj)
            walls = geometry.build_walls(profiles, 'Inside', 'Symmetric', 2, 5, False)
            for wall in walls:
                wall.Placement = obj.Placement.multiply(wall.Placement)
            union = geometry.unite(walls)
            row = {'sketch': obj.Name, 'wall_solids': len(union.Solids),
                   'wall_volume': union.Volume}
            for name in ('Pad', 'ThinFeature', 'ThinFeature001'):
                base = doc.getObject(name)
                if base and not base.Shape.isNull():
                    combined = base.Shape.fuse(union).removeSplitter()
                    row[name] = {'solids': len(combined.Solids), 'valid': combined.isValid(),
                                 'volume': combined.Volume,
                                 'added': union.cut(base.Shape).Volume}
            rows.append(row)
        except Exception as exc:
            rows.append({'sketch': obj.Name, 'error': str(exc)})
    report['wall_probes'] = rows
except Exception:
    report['exception'] = traceback.format_exc()
finally:
    if doc is not None:
        App.closeDocument(doc.Name)
    output = target_dir / 'report.json'
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(output)
    print(json.dumps({'calls': report['calls'], 'wall_probes': report.get('wall_probes'),
                      'recomputed_copy': report.get('recomputed_copy'),
                      'repair_error': report.get('repair_error'),
                      'exception': report.get('exception')}, ensure_ascii=False, indent=2))
