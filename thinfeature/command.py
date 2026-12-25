from pathlib import Path

import FreeCADGui as Gui
import FreeCAD as App
from PySide import QtCore, QtWidgets, QtGui
from .i18n import feature_name, tr
from .feature import read_profiles

NAME = "ThinFeature_Create"
ICON = str(Path(__file__).resolve().parents[1] / "Resources/icons/ThinFeature.svg")
_registered = False


def show(body, sketch, obj=None):
    from .task_panel import Panel
    if Gui.Control.activeDialog() or Gui.activeDocument().getInEdit():
        raise ValueError(tr("Сначала завершите редактирование.", "Finish editing first."))
    panel = Panel(body, sketch, obj)
    Gui.Control.showDialog(panel)
    panel.update()


class Command:
    def GetResources(self):
        return {"Pixmap": ICON, "MenuText": feature_name(),
                "ToolTip": tr("Выберите эскиз или его ребро. Буртик строится по всему эскизу.", "Select a sketch or one of its edges. Flange uses the entire sketch.")}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        selection = Gui.Selection.getSelectionEx()
        body = Gui.activeDocument().activeView().getActiveObject("pdbody")
        sketch = selection[0].Object if selection else None
        if (not sketch or not sketch.isDerivedFrom("Sketcher::SketchObject")
                or any(item.Object != sketch or any(
                    name and not name.startswith("Edge") for name in item.SubElementNames
                ) for item in selection)):
            App.Console.PrintError(tr("Выберите один эскиз или его ребро.", "Select one sketch or one of its edges.") + "\n")
            return
        owner = sketch.getParentGeoFeatureGroup()
        if not owner or not owner.isDerivedFrom("PartDesign::Body"):
            App.Console.PrintError(tr("Выбранный эскиз должен находиться внутри Body.", "The selected sketch must belong to a Body.") + "\n")
            return
        if body and body != owner:
            App.Console.PrintError(tr("Активно другое тело. Дважды щёлкните по «{}» в дереве.",
                                      "Another Body is active. Double-click {} in the tree.").format(owner.Label) + "\n")
            return
        try:
            read_profiles(sketch)
            show(owner, sketch)
        except ValueError as exc:
            App.Console.PrintError(str(exc)+"\n")


class ViewProvider:
    def attach(self, view):
        self.Object = view.Object

    def claimChildren(self):
        return [self.Object.Profile] if self.Object.Profile else []

    def dumps(self):
        return None

    def loads(self, state):
        return None

    def getIcon(self):
        return ICON

    def doubleClicked(self, view):
        obj = view.Object
        try:
            show(obj.getParentGeoFeatureGroup(), obj.Profile, obj)
        except ValueError as exc:
            App.Console.PrintError(str(exc)+"\n")
        return True


class FlangeToolbar(QtWidgets.QToolBar):
    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.LanguageChange:
            self.setWindowTitle(feature_name())
            for action in self.actions():
                action.setText(feature_name())


def toolbar(workbench=None):
    win = Gui.getMainWindow()
    bar = win.findChild(QtWidgets.QToolBar, "ThinFeatureToolbar")
    # В 26.3 при старте обёртка для name() может быть ещё не готова.
    if workbench is None:
        workbench = type(Gui.activeWorkbench()).__name__
    active = workbench == "PartDesignWorkbench"
    if active and bar is None:
        bar = FlangeToolbar(feature_name(), win)
        bar.setObjectName("ThinFeatureToolbar")
        action = bar.addAction(QtGui.QIcon(ICON), feature_name())
        action.triggered.connect(lambda checked=False: Gui.runCommand(NAME))
        win.addToolBar(bar)
    if bar is not None:
        bar.setVisible(bool(active))


def register():
    global _registered
    if _registered:
        return
    Gui.addCommand(NAME, Command())
    Gui.getMainWindow().workbenchActivated.connect(toolbar)
    QtCore.QTimer.singleShot(0, toolbar)
    _registered = True




