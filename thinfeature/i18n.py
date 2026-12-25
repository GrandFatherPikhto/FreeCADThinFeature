"""Язык интерфейса FreeCAD. В консольном режиме сохраняем русский язык."""
import FreeCAD as App


def tr(ru, en):
    if not App.GuiUp:
        return ru
    import FreeCADGui as Gui
    return ru if Gui.getLocale() == "Russian" else en


def feature_name():
    return tr("Буртик", "Flange")
