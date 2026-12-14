# Experimental measured U patio

Use the existing measured-v2 launcher, same private archive and loopback
address. Next to the Measured L archive link, choose **Measured U patio**:

```sh
python archi/measured_l_v2_app.py --data "$HOME/Archi-Measured-V2"
```

Open the exact URL printed by the launcher with `/measured-l-v2/workspace`
appended. No new app, migration, uploads or settings. Never expose this
private localhost service publicly. See the measured-L v2 launch docs for
the archive permissions and platform limitations.

Type the two measured eight-corner contours in boundary order, in whole
millimetres, with closure explicitly confirmed. Enter wall thickness, wall
height and slab thickness in millimetres. Or choose **Fill synthetic U
sample**. Only an outer footprint with a single rectangular notch open to
the exterior is supported; the two measured contours must be an exact
uniform offset.
Review changes nothing on disk; Cancel revokes your ticket;
**Create and seal U revision 1** creates a new separate locked project.
Bookmark its project URL. Existing L projects and their downloads are not
altered. A pending review expires on restart or after 15 minutes.

The exact plan shades the U slab and wall band. The outdoor notch is
outside both, not an enclosed courtyard or a patio slab. STEP contains
two exact closed solids and DXF has two independent editable 8-vertex
closed model-space contours at 1:1 mm, translated to local XY by the
outer-boundary minimum X and Y. Model +Y does not indicate compass north.
No edits, stairs, openings, room inference, IFC, history, sheets or
structural/survey claims. Editing the DXF will not change the locked
source project.
