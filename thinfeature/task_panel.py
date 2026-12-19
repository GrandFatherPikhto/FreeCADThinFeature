import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets as W
from pivy import coin

from .i18n import feature_name, tr
from .feature import assign, compute, create, read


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


def preview(shape, p, sketch, hidden_base=None):
    group = coin.SoSeparator()
    if hidden_base is not None:
        group.addChild(surface(hidden_base, (0.58, 0.62, 0.68), 0.30))
    group.addChild(surface(shape, (0.1, 0.8, 1), 0.45))
    if not p.closed:
        s = p.parts[0]
        t = s.tangent(s.a)
        n = App.Vector(-t.y, t.x, 0)
        length = min(5, (s.b-s.a).Length/2)
        tip = s.a+t*length
        points = [s.a, tip, tip-t*length*.3+n*length*.2, tip, tip-t*length*.3-n*length*.2]
        arrow = coin.SoCoordinate3()
        arrow.point.setValues(0, 5, [tuple(sketch.Placement.multVec(q)) for q in points])
        color = coin.SoBaseColor()
        color.rgb.setValue(1, .45, 0)
        draw = coin.SoDrawStyle()
        draw.lineWidth.setValue(4)
        for node in (coin.SoMaterial(), color, draw, arrow, coin.SoLineSet()):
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
        self.anchor = obj.StartAnchor if obj else ""
        p = read(sketch)
        self.form = W.QWidget()
        self.form.setWindowTitle(feature_name())
        layout = W.QFormLayout(self.form)
        layout.addRow(tr("Эскиз", "Sketch"), W.QLabel(sketch.Label))
        self.side = W.QComboBox()
        modes = [('Внутрь','Inside'),('Наружу','Outside')] if p.closed else [
            ('Слева','Left'), ('Справа','Right')]
        for title, code in modes + [('Симметрично','Symmetric')]:
            self.side.addItem(tr(title, code), code)
        self.side.setCurrentIndex(self.side.findData(obj.Side if obj else modes[0][1] if p.closed else 'Symmetric'))
        layout.addRow(tr("Смещение", "Offset"), self.side)
        self.thickness = W.QLineEdit(f"{obj.Thickness.Value} mm" if obj else '2 mm')
        self.height = W.QLineEdit(f"{obj.Height.Value} mm" if obj else '5 mm')
        layout.addRow(tr("Толщина", "Thickness"), self.thickness)
        layout.addRow(tr("Высота", "Height"), self.height)
        self.reverse = W.QCheckBox(tr("Обратить направление выдавливания", "Reverse extrusion direction"))
        self.reverse.setChecked(bool(obj and obj.Reversed))
        layout.addRow(self.reverse)
        if not p.closed:
            reset = W.QPushButton(tr("Задать начало заново", "Reset start point"))
            reset.clicked.connect(self.reset)
            layout.addRow(reset)
        self.message = W.QLabel()
        self.message.setWordWrap(True)
        layout.addRow(self.message)
        self.side.currentIndexChanged.connect(self.update)
        self.reverse.toggled.connect(self.update)
        for field in (self.thickness, self.height):
            field.textChanged.connect(self.update)

    def reset(self):
        self.anchor = ""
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
            params = (self.side.currentData(), length(self.thickness),
                      length(self.height), self.reverse.isChecked())
            result, wall, p = compute(self.body, self.sketch, self.base, self.anchor, *params)
            hidden = self.base.Shape if self.base and not self.base.Visibility else None
            node = preview(wall, p, self.sketch, hidden)
            self.include_depth(result)
            self.scene.addChild(node)
            self.node = node
            self.params = (p.anchor, *params)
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
            obj = self.obj
            if obj:
                assign(obj, *self.params)
            else:
                obj = create(self.body, self.sketch, *self.params)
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



