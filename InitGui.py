import FreeCAD
if FreeCAD.GuiUp:
    from thinfeature.command import register
    register()
