import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets as W
from pivy import coin

from .feature import assign, compute, create, read


def preview(shape, p, placement, sketch):
    group = coin.SoSeparator()
    material = coin.SoMaterial()
    material.diffuseColor.setValue(0.1, 0.8, 1)
    material.transparency.setValue(0.45)
    style = coin.SoPickStyle()
    style.style.setValue(coin.SoPickStyle.UNPICKABLE)
    coords = coin.SoCoordinate3()
    vertices, triangles = shape.tessellate(0.05)
    coords.point.setValues(0, len(vertices), [tuple(placement.multVec(v)) for v in vertices])
    faces = coin.SoIndexedFaceSet()
    indices = [n for triangle in triangles for n in (*triangle, -1)]
    faces.coordIndex.setValues(0, len(indices), indices)
    # У замкнутой оболочки показываем только лицевые стороны треугольников.
    hints = coin.SoShapeHints()
    hints.vertexOrdering.setValue(coin.SoShapeHints.COUNTERCLOCKWISE)
    hints.shapeType.setValue(coin.SoShapeHints.SOLID)
    for node in (style, material, hints, coords, faces):
        group.addChild(node)
    if not p.closed:
        s = p.parts[0]
        t = s.tangent(s.a)
        n = App.Vector(-t.y, t.x, 0)
        length = min(5, (s.b-s.a).Length/2)
        tip = s.a+t*length
        points = [s.a, tip, tip-t*length*.3+n*length*.2, tip, tip-t*length*.3-n*length*.2]
        arrow = coin.SoCoordinate3()
        arrow.point.setValues(0, 5, [tuple(sketch.getGlobalPlacement().multVec(q)) for q in points])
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
        raise ValueError("Введите длину, например 2 mm.")
    return q.Value


class Panel:
    def __init__(self, body, sketch, obj=None):
        self.body, self.sketch, self.obj = body, sketch, obj
        self.base = obj.BaseFeature if obj else body.Tip
        self.scene = Gui.activeDocument().activeView().getSceneGraph()
        self.node = None
        self.params = None
        self.anchor = obj.StartAnchor if obj else ""
        p = read(sketch)
        self.form = W.QWidget()
        self.form.setWindowTitle("Буртик")
        layout = W.QFormLayout(self.form)
        layout.addRow("Эскиз", W.QLabel(sketch.Label))
        self.side = W.QComboBox()
        modes = [('Внутрь','Inside'),('Наружу','Outside')] if p.closed else [
            ('Слева','Left'), ('Справа','Right')]
        for title, code in modes + [('Симметрично','Symmetric')]:
            self.side.addItem(title, code)
        self.side.setCurrentIndex(self.side.findData(obj.Side if obj else modes[0][1] if p.closed else 'Symmetric'))
        layout.addRow("Смещение", self.side)
        self.thickness = W.QLineEdit(f"{obj.Thickness.Value} mm" if obj else '2 mm')
        self.height = W.QLineEdit(f"{obj.Height.Value} mm" if obj else '5 mm')
        layout.addRow("Толщина", self.thickness)
        layout.addRow("Высота", self.height)
        self.reverse = W.QCheckBox("Обратить направление выдавливания")
        self.reverse.setChecked(bool(obj and obj.Reversed))
        layout.addRow(self.reverse)
        if not p.closed:
            reset = W.QPushButton("Задать начало заново")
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
        if self.node is not None:
            self.scene.removeChild(self.node)
            self.node = None

    def update(self, *args):
        self.clear()
        self.params = None
        try:
            params = (self.side.currentData(), length(self.thickness),
                      length(self.height), self.reverse.isChecked())
            _, wall, p = compute(self.body, self.sketch, self.base, self.anchor, *params)
            self.node = preview(wall, p, self.body.getGlobalPlacement(), self.sketch)
            self.scene.addChild(self.node)
            self.params = (p.anchor, *params)
            self.message.setText("Голубым показан добавляемый материал.")
        except Exception as exc:
            self.message.setText(str(exc) if isinstance(exc, ValueError) else
                                 "Проверьте длины, контур и стыки смещения. " + str(exc))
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
        doc.openTransaction("Буртик")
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
                raise ValueError("Не удалось пересчитать буртик.")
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



