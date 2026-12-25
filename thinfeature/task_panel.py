import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets as W
from pivy import coin

from .i18n import feature_name, tr
from .feature import (apply, compute_multi, create_multi, decode_anchors,
                      encode_anchors, read_profiles, sketch_components)
from . import geometry as geo


def surface(shape, color, transparency):
    group = coin.SoSeparator()
    material = coin.SoMaterial()
    material.diffuseColor.setValue(*color)
    material.transparency.setValue(transparency)
    style = coin.SoPickStyle()
    style.style.setValue(coin.SoPickStyle.UNPICKABLE)
    coords = coin.SoCoordinate3()
    vertices, triangles = shape.tessellate(0.01)
    coords.point.setValues(0, len(vertices), [tuple(v) for v in vertices])
    faces = coin.SoIndexedFaceSet()
    indices = [n for triangle in triangles for n in (*triangle, -1)]
    faces.coordIndex.setValues(0, len(indices), indices)
    # У замкнутой оболочки показываем только лицевые стороны треугольников.
    hints = coin.SoShapeHints()
    hints.vertexOrdering.setValue(coin.SoShapeHints.COUNTERCLOCKWISE)
    hints.shapeType.setValue(coin.SoShapeHints.SOLID)
    for node in (style, material, hints, coords, faces):
        group.addChild(node)
    return group


def _arrow_nodes(sketch, part):
    s = part
    t = s.tangent(s.a)
    n = App.Vector(-t.y, t.x, 0)
    length = min(5, (s.b - s.a).Length / 2)
    tip = s.a + t * length
    points = [s.a, tip, tip - t * length * .3 + n * length * .2,
              tip, tip - t * length * .3 - n * length * .2]
    arrow = coin.SoCoordinate3()
    arrow.point.setValues(0, 5, [tuple(sketch.Placement.multVec(q)) for q in points])
    color = coin.SoBaseColor()
    color.rgb.setValue(1, .45, 0)
    draw = coin.SoDrawStyle()
    draw.lineWidth.setValue(4)
    return [coin.SoMaterial(), color, draw, arrow, coin.SoLineSet()]


def preview(shape, profiles, sketch, hidden_base=None):
    group = coin.SoSeparator()
    if hidden_base is not None:
        group.addChild(surface(hidden_base, (0.58, 0.62, 0.68), 0.30))
    group.addChild(surface(shape, (0.1, 0.8, 1), 0.45))
    for p in profiles:
        if not p.closed:
            for node in _arrow_nodes(sketch, p.parts[0]):
                group.addChild(node)
    return group


def length(field):
    q = App.Units.Quantity(field.text().strip().replace(',', '.'))
    if q.Unit == App.Units.Quantity('1').Unit:
        return q.Value
    if q.Unit != App.Units.Quantity('1 mm').Unit:
        raise ValueError(tr("Введите длину, например 2 mm.", "Enter a length, for example 2 mm."))
    return q.Value


class Panel:
    def __init__(self, body, sketch, obj=None):
        self.body, self.sketch, self.obj = body, sketch, obj
        self.base = obj.BaseFeature if obj else body.Tip
        # Узел Body участвует в расчёте границ вида и уже применяет Placement.
        self.scene = body.ViewObject.RootNode
        self.view = Gui.activeDocument().activeView()
        self.clip = None
        self.node = None
        self.params = None
        self.anchor_store = obj.StartAnchors if obj else ""
        self.unsupported = False
        try:
            decode_anchors(self.anchor_store)
        except ValueError:
            self.unsupported = True
        self.forced = {}
        self.components = sketch_components(sketch)
        self.profiles = self._read_profiles()
        self.form = W.QWidget()
        self.form.setWindowTitle(feature_name())
        layout = W.QFormLayout(self.form)
        layout.addRow(tr("Эскиз", "Sketch"), W.QLabel(sketch.Label))
        closed_count = sum(1 for p in self.profiles if p.closed)
        open_count = len(self.profiles) - closed_count
        layout.addRow(tr("Контуры", "Profiles"),
                      W.QLabel(tr("Всего {}, открытых {}, замкнутых {}",
                                  "Total {}, open {}, closed {}").format(
                          len(self.profiles), open_count, closed_count)))
        self.closed_side = None
        self.open_side = None
        if closed_count:
            self.closed_side = W.QComboBox()
            for title, code in [('Внутрь', 'Inside'), ('Наружу', 'Outside'),
                                ('Симметрично', 'Symmetric')]:
                self.closed_side.addItem(tr(title, code), code)
            initial = getattr(obj, 'ClosedSide', 'Inside') if obj else 'Inside'
            self.closed_side.setCurrentIndex(self.closed_side.findData(initial))
            layout.addRow(tr("Смещение замкнутых", "Closed offset"), self.closed_side)
        if open_count:
            self.open_side = W.QComboBox()
            for title, code in [('Слева', 'Left'), ('Справа', 'Right'),
                                ('Симметрично', 'Symmetric')]:
                self.open_side.addItem(tr(title, code), code)
            initial = getattr(obj, 'OpenSide', 'Symmetric') if obj else 'Symmetric'
            self.open_side.setCurrentIndex(self.open_side.findData(initial))
            layout.addRow(tr("Смещение открытых", "Open offset"), self.open_side)
        # Для одноконтурного сценария сохраняем прежний атрибут panel.side.
        self.side = self.closed_side if self.closed_side else self.open_side
        self.thickness = W.QLineEdit(f"{obj.Thickness.Value} mm" if obj else '2 mm')
        self.height = W.QLineEdit(f"{obj.Height.Value} mm" if obj else '5 mm')
        layout.addRow(tr("Толщина", "Thickness"), self.thickness)
        layout.addRow(tr("Высота", "Height"), self.height)
        self.reverse = W.QCheckBox(tr("Обратить направление выдавливания", "Reverse extrusion direction"))
        self.reverse.setChecked(bool(obj and obj.Reversed))
        layout.addRow(self.reverse)
        self.contour_list = None
        if len(self.profiles) > 1:
            self.contour_list = W.QListWidget()
            for i, p in enumerate(self.profiles):
                self.contour_list.addItem(self._label(i, p))
            self.contour_list.setCurrentRow(0)
            layout.addRow(tr("Контуры", "Profiles"), self.contour_list)
        if open_count:
            reset = W.QPushButton(tr("Задать начало заново для выбранной цепочки",
                                     "Reset start point for the selected chain"))
            reset.clicked.connect(self.reset)
            layout.addRow(reset)
        self.message = W.QLabel()
        self.message.setWordWrap(True)
        layout.addRow(self.message)
        for combo in (self.closed_side, self.open_side):
            if combo is not None:
                combo.currentIndexChanged.connect(self.update)
        self.reverse.toggled.connect(self.update)
        for field in (self.thickness, self.height):
            field.textChanged.connect(self.update)

    def _label(self, i, p):
        kind = tr("замкнутый", "closed") if p.closed else tr("открытый", "open")
        if not p.closed and p.anchor_lost:
            kind += tr(" — начало потеряно", " — start lost")
        return tr("Контур {}", "Profile {}").format(i + 1) + " — " + kind

    def _read_profiles(self):
        return read_profiles(self.sketch, self.anchor_store, self.forced)

    def _refresh_list(self):
        if self.contour_list is None:
            return
        current = self.contour_list.currentRow()
        self.contour_list.clear()
        for i, p in enumerate(self.profiles):
            self.contour_list.addItem(self._label(i, p))
        if current >= 0:
            self.contour_list.setCurrentRow(min(current, len(self.profiles) - 1))

    def reset(self):
        if self.contour_list is not None:
            row = self.contour_list.currentRow()
            if row < 0:
                return
            index = row
        else:
            index = 0
        if index >= len(self.profiles):
            return
        p = self.profiles[index]
        if p.closed:
            return
        comp = next((c for c in self.components if c.key == p.key), None)
        if comp is None:
            return
        self.forced[p.key] = geo.build_profile(comp, "").anchor
        self.update()

    def clear(self):
        if self.clip is not None:
            camera, original, applied = self.clip
            if (camera.nearDistance.getValue(), camera.farDistance.getValue()) == applied:
                camera.nearDistance.setValue(original[0])
                camera.farDistance.setValue(original[1])
            self.clip = None
        if self.node is not None:
            self.scene.removeChild(self.node)
            self.node = None

    def include_depth(self, wall):
        # После подгонки по плоскому эскизу часть стенки может оказаться
        # перед ближней плоскостью. Масштаб и направление вида сохраняем.
        camera = self.view.getCameraNode()
        if not isinstance(camera, coin.SoOrthographicCamera):
            return
        box = wall.BoundBox
        placement = self.body.getGlobalPlacement()
        eye = App.Vector(*camera.position.getValue().getValue())
        axis = self.view.getCameraOrientation().multVec(App.Vector(0, 0, -1))
        depths = [(placement.multVec(box.getPoint(i)) - eye).dot(axis) for i in range(8)]
        margin = max(0.01, box.DiagonalLength * 0.01)
        original = camera.nearDistance.getValue(), camera.farDistance.getValue()
        camera.nearDistance.setValue(min(original[0], min(depths) - margin))
        camera.farDistance.setValue(max(original[1], max(depths) + margin))
        self.clip = camera, original, (camera.nearDistance.getValue(), camera.farDistance.getValue())

    def update(self, *args):
        self.clear()
        self.params = None
        try:
            self.profiles = self._read_profiles()
            self._refresh_list()
            closed_side = self.closed_side.currentData() if self.closed_side else 'Inside'
            open_side = self.open_side.currentData() if self.open_side else 'Symmetric'
            thickness = length(self.thickness)
            height = length(self.height)
            reverse = self.reverse.isChecked()
            result, preview_shape, profiles = compute_multi(
                self.body, self.sketch, self.base,
                self.anchor_store,
                closed_side, open_side, thickness, height, reverse,
                self.forced)
            self.profiles = profiles
            hidden = self.base.Shape if self.base and not self.base.Visibility else None
            node = preview(preview_shape, profiles, self.sketch, hidden)
            self.include_depth(result)
            self.scene.addChild(node)
            self.node = node
            self.params = (closed_side, open_side, thickness, height, reverse)
            message = tr("Голубым показан добавляемый материал.", "Blue shows the material to add.")
            if hidden is not None:
                message += tr(
                    " Серым показано скрытое основание «{}». В местах пересечения материал уже есть.",
                    " Gray shows the hidden base “{}”. Overlapping areas already contain material."
                ).format(self.base.Label)
            self.message.setText(message)
        except Exception as exc:
            self.message.setText(str(exc) if isinstance(exc, ValueError) else
                                 tr("Проверьте длины, контур и стыки смещения. ", "Check the dimensions, profile and offset corners. ") + str(exc))
        parent = self.form.parentWidget()
        while parent:
            box = parent.findChild(W.QDialogButtonBox)
            if box and box.button(W.QDialogButtonBox.Ok):
                box.button(W.QDialogButtonBox.Ok).setEnabled(self.params is not None)
                break
            parent = parent.parentWidget()

    def accept(self):
        self.update()
        if not self.params:
            return False
        doc = self.body.Document
        doc.openTransaction(feature_name())
        try:
            closed_side, open_side, thickness, height, reverse = self.params
            obj = self.obj
            if obj:
                apply(obj, self.profiles, closed_side, open_side,
                      thickness, height, reverse)
            else:
                obj = create_multi(self.body, self.sketch, self.profiles,
                                   closed_side, open_side, thickness, height, reverse)
                self.sketch.Visibility = False
                if self.base:
                    self.base.Visibility = False
                obj.Visibility = True
            doc.recompute()
            if not obj.isValid():
                raise ValueError(tr("Не удалось пересчитать буртик.", "Could not recompute the flange."))
            doc.commitTransaction()
        except Exception as exc:
            doc.abortTransaction()
            self.message.setText(str(exc))
            return False
        self.reject()
        if self.obj is None:
            # Скрытый профиль не должен стать опорой следующего эскиза.
            Gui.Selection.clearSelection()
        return True

    def reject(self):
        self.clear()
        Gui.Control.closeDialog()
        return True

    def isAllowedAlterDocument(self):
        return False

    def isAllowedAlterSelection(self):
        return False
