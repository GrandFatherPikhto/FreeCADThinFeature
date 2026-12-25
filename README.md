# FreeCADThinFeature

**English** · [Русский](README_ru.md)

**Flange** adds a parametric thin wall to a FreeCAD Part Design Body from a sketch. Draw one or more closed profiles for locating lips around a lid, or open paths for ribs with flat ends. Edit the sketch later and the walls follow it while keeping their thickness.

The workflow is inspired by the [Thin Feature option in SOLIDWORKS Extrude](https://help.solidworks.com/2026/english/SolidWorks/sldworks/r_extrude_propertymanager.htm?format=P). Sketch one or more paths, then set the wall thickness and extrusion height separately. Closed and open paths have independent offset groups; each group can be placed on one side of the path or centered on it.

The command appears in Part Design as **Flange** in English and **Буртик** in Russian. Other interface languages use English. Existing feature labels are preserved.

## Install on Linux (Flatpak)

Install the extension through FreeCAD's Addon Manager. The repository's `package.xml` contains its metadata. The PowerShell scripts are for Windows.

To develop against the working copy, run from the repository root:

```bash
./Launch.sh
```

This starts the working copy using `flatpak run org.freecad.FreeCAD` and a separate profile in `.check/flatpak`. It preserves your installed extension and user profile. Access to the project folder is granted for this invocation. To find FreeCAD's user module folder, run in its Python console:

```python
import os, FreeCAD as App
print(os.path.join(App.getUserAppDataDir(), "Mod"))
```

## Install on Windows

Tested on Windows 11 with FreeCAD 26.3.0 (build 20261203, bdfd04f95) and the bundled Python 3.13.18.

1. Clone this repository or extract the ZIP into a permanent folder.
2. Open PowerShell in the folder containing `InitGui.py`. Run the following commands to preview the installation and then create the link.

   ```powershell
   .\Install.ps1 -WhatIf
   .\Install.ps1
   ```

3. Save your work, restart FreeCAD and switch to Part Design. Look for the ![Flange icon](Resources/icons/ThinFeature.svg) **Flange** button.

The installer creates a directory junction from `%APPDATA%\FreeCAD\v26-3\Mod\FreeCADThinFeature` to this folder. Keep the folder in place. The installer checks an existing link and leaves unrelated folders untouched. For a different profile, run the following in the FreeCAD Python console and supply the printed folder to `Install.ps1 -ModPath`.

```python
import os, FreeCAD as App
print(os.path.join(App.getUserAppDataDir(), "Mod"))
```

For a one-time trial, use `.\Launch.ps1` before installation. Load the add-on whenever you reopen an FCStd file that uses Flange.

## Make a lip on a lid

1. Create a 60 × 40 × 3 mm base in a Part Design Body.
2. Sketch a centered 40 × 20 mm rectangle on its top face. Close the sketch editor.
3. Select the sketch in the tree or pick one of its edges. The command uses the entire sketch.
4. Click **Flange**. Choose **Inside**, set **Thickness** to 2 mm and **Height** to 5 mm. Check the preview and click **OK**.
5. The part volume is now 8,320 mm³. Change the sketch width to 50 mm and recompute to get 8,520 mm³.

Double-click the feature to reopen its task panel or edit its properties in the Data tab.

## Choose the wall position

| Profile group | Offset | Wall placement |
| --- | --- | --- |
| Closed | Inside / Outside | The sketch defines the outer / inner boundary |
| Open | Left / Right | The wall lies on the selected side of the orange direction arrow |
| Either group | Symmetric | Half the total thickness on each side |

**Reverse extrusion direction** flips the height direction independently of the offset. Closed and open paths have independent offset fields: `ClosedSide` and `OpenSide`. The panel shows only the fields for the groups present in the sketch, plus the number of open and closed contours.

For each open path the initial start point has the smaller local X, then Y. Left follows the local +Z axis crossed with the path tangent. The feature remembers every start in the versioned `StartAnchors` JSON property, keyed by stable sketch geometry ids. If you replace a starting edge, select that chain in the contour list and use **Reset start point**; other chains keep their direction.

## How the preview and Body work

Blue shows new material. Gray shows a hidden base feature. Overlapping regions already belong to the Body, so the blue preview can appear in several pieces. Hiding an earlier feature leaves its geometry in later operations.

The Body's native `AllowCompound` property controls the number of solids. When enabled, separate supports can be created in an empty Body or added to an existing part. When disabled, every feature must produce one connected solid: join the supports or place them on a common base. The add-on preserves all parts of a compound result and does not change this setting automatically. Every later feature must add volume; a wall fully embedded in the base is rejected in either mode.

The add-on uses `PartDesign::FeaturePython`, `BaseFeature` and the persistent proxy `thinfeature.feature.ThinFeature`. The editable properties are `Profile`, `Thickness`, `Height`, `ClosedSide`, `OpenSide` and `Reversed`. The legacy `Side` and `StartAnchor` properties are kept for compatibility; `StartAnchors` stores the per-chain directions.

## Supported geometry and limits

- One or more connected open or closed profiles made of line segments, circular arcs and B-splines, or single circles. Each profile is a separate wall. Endpoint tolerance is 0.0000001 mm.
- Defining edges from **External projection** (`G, X`) can be combined with native sketch geometry. Project individual edges. Construction geometry is ignored.
- Spline offsets are approximate. Tight bends, complex concave joints and offsets that collapse or cross may require a smaller thickness or a simpler profile.
- Gaps, branches, self-intersections and intersections between different source curves are rejected. Nested closed profiles stay independent walls. Variable thickness, grooves, per-profile parameters and two-sided extrusion are outside the current scope.

### Why a spline may work on only one side

On the inside of a bend, the offset must stay below the local radius of curvature. At that radius the offset curve can form a cusp. Beyond it the curve can loop back on itself. **Left** and **Right** follow the orange arrow, so either side can be the inside of a bend.

In the `Test02` example, the radius near sketch coordinates X = −19.23 mm, Y = −30.28 mm is about 0.922 mm. With the arrow pointing in the tested direction, the bend turns right.

| Mode | What happens at 2 mm total thickness | Tested working thickness |
| --- | --- | --- |
| Left | The wall extends away from the center of this bend | 2 mm |
| Right | The 2 mm inward offset exceeds the radius | 0.8 mm |
| Symmetric | Half the thickness extends inward, and 1 mm still exceeds the radius | 1.5 mm |

If the preview disappears, check the task panel for the bend location, estimated radius and offset. Reduce the thickness or make the bend gentler. The command keeps the thickness you enter. The values above apply to this example only. Other bends or nearby sections can also limit the thickness.

## Diagnostics and tests

If the button is missing, check Report view. With a sketch selected, run the following in the FreeCAD Python console. The count should be 1.

```python
import FreeCADGui as Gui
print(Gui.listCommands().count("ThinFeature_Create"))
Gui.runCommand("ThinFeature_Create")
```

On Linux with FreeCAD installed as a Flatpak, run from the repository root:

```bash
./tests/Test.sh
./tests/Test.sh --gui
```

The first command runs the core suite using Python inside the Flatpak with modules from `/app/freecad/lib`. The second also starts two separate FreeCAD processes with an isolated profile for GUI and FCStd restore checks. These commands test the working copy. Logs, documents and screenshots go to `.check`. GUI checks require a graphical session.

On Windows, run tests from the repository root in PowerShell.

```powershell
.\tests\Test.ps1
.\tests\Test.ps1 -Gui
.\tests\Test.ps1 -Gui -Installed
```

The first command runs the core suite. The second also starts two FreeCAD processes to test the UI, preview, undo, redo, editing and FCStd restore. The third checks the installed module without adding the repository to the module search path. Pass `-Bin` for a different FreeCAD bin folder. Test documents and logs go to `.check`.

## License

FreeCADThinFeature is licensed under the [GNU Lesser General Public License](LICENSE), version 2.1 or later (`LGPL-2.1-or-later`).
