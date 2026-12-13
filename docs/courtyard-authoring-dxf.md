# Measured courtyard DXF intake

This is an intentional authoring profile for the supported centered, rectangular four-room courtyard. It is separate from general DXF intake, presentation DXF exports, and read-only Plan references. It creates a new editable concept project with the exterior locked. It does not convert arbitrary plans, georeference an origin, verify survey levels, or establish construction compliance.

Supply one ASCII DXF (R2000 or newer, up to 256 KiB), with declared drawing units and the following visible modelspace entities in WCS XY. Use closed four-vertex axis-aligned LWPOLYLINE rectangles without bulges, extrusion, thickness or line widths. Coordinates may be offset: the measured envelope southwest becomes local 0,0. Gross walls and void rectangles intentionally coexist; voids must agree with their host depths.

| Entities | Layer names and meaning |
|---|---|
| Envelope, courtyard and covered-walk outer boundaries | `ARCHI_ENVELOPE`, `ARCHI_COURT`, `ARCHI_WALK_OUTER` |
| Four clear room rectangles | `ARCHI_ROOM_NORTH`, `ARCHI_ROOM_EAST`, `ARCHI_ROOM_SOUTH`, `ARCHI_ROOM_WEST` |
| Twelve gross wall rectangles | `ARCHI_WALL_OUTSIDE_<side>`, `ARCHI_WALL_WALK_WALL_<side>`, and `ARCHI_WALL_ROOM_DIVIDER_<corner>` with `NORTHWEST`, `NORTHEAST`, `SOUTHWEST`, and `SOUTHEAST` |
| Five full-wall-depth portal rectangles | `ARCHI_PORTAL_<side>` for the four courtyard portals, plus `ARCHI_PORTAL_ENTRY` crossing its exterior host |
| Optional full-depth exterior windows | `ARCHI_WINDOW_W<1–4 digits>` with unique marks; maximum four total and two per wall |

In this table `<side>` is an uppercase cardinal direction. Supply individual plain TEXT entities on `ARCHI_NOTES`. Use source drawing units for all values:

- `ARCHI COURTYARD AUTHORING V1` and `FFL=0`;
- one value each for `WALL_HEIGHT`, `SLAB_THICKNESS`, `CANOPY_DEPTH`, `CANOPY_UNDERSIDE`, and `DOOR_HEIGHT`, as `KEY=value`;
- `ROOM NORTH=North Studio` (and the other three sides);
- `WINDOW W12 SILL=90 HEIGHT=110` for each corresponding measured window mark (illustrated in a centimetre drawing).

Archi measures the planar rectangles and checks them against the complete supported topology. Heights and window sill/head calculations come from declared notes, not inferred 3D survey data. Missing, extra, conflicting, or unsupported entities stop intake. Preview compares the normalized plan and measurements before the explicitly reviewed local file creates a project. The original DXF and its author fields are not stored. Native exports are generated from the reviewed model, not copies of the source CAD.

## Editing the centered open court

On a project created through this profile, a complete command such as
`Resize the open court to 4.6 m east-west by 270 cm north-south` proposes
new clear dimensions. The preview shows the affected solids and room areas.
The outside footprint, exterior walls, entry and window apertures do not
move. The inner walk-facing walls, canopy and room/court boundaries may
change; the original source dimensions and archive stay tied to intake.

The coarse exterior lock protects the open-walk boundaries and blocks this
operation. Unlock it explicitly only if those changes are wanted. You may
retain an Enclosure group lock on the unchanged outer solids. Other layer
locks still apply; a Walk lock, an existing separate room roof, or resulting
clearance conflicts may block the resize. Sign and save adds a new
revision; restore still respects current locks.

## Opening one passage between adjacent rooms

A supported existing room divider can receive one threshold-free unfilled
opening directly between two adjacent interior rooms. For example:
`Add a passage between the north and east rooms, station 11.23 m, width 91 cm, height 2185 mm`.
The station is the center of the cut along the divider in local coordinates.
Review the measured gap and both named rooms before saving. The opening
is distinct from a covered-walk portal and does not add a door leaf, swing,
hardware or claims about structural suitability, egress or accessibility.

The operation can preserve the coarse exterior lock: only the verified
interior divider changes, with all other native solids and existing
openings held fixed. A direct lock on the divider still prevents both the
cut and removing it via restore. The single link has its own stable
identifier and cannot be redirected to another host through restore.
The native IFC opening is attached to its own divider and remains
unfilled.

## Measured off-center variant: V2

Use the exact marker `ARCHI COURTYARD AUTHORING V2` only when the court
rectangle is genuinely offset inside the fixed outer envelope. All other
semantic rectangles and explicit height notes are still required, and
they must match the measured offset. The actual clear room areas and
portal stations in the original envelope-local coordinates are shown
during review. A centered plan remains V1; an offset plan incorrectly
marked V1 is not normalized to the center.

V2 keeps its measured court location locked to the source. Native
drawings use section lines through that actual court center, while
editable plan dimensions stay in millimetres. Current V2 scope omits
court resize and separate concept roof; where supported, existing
signed room edits are revalidated on their actual geometry. The source
southwest offset identifies a drawing datum, not georeferencing or
survey compliance.

### Compare two proposed widths

On an eligible saved centered authoring project, use one explicit request
such as `Compare court widths of 4.8 m and 3.9 m east-west, keeping the footprint`.
Archi checks those two exact requests against the same saved model. Both
keep the original footprint and north–south court depth; each shows the
exact derived room and court area differences or the reason that
requested width is unavailable. It does not suggest a substitute width,
select a winner, or make claims about ventilation, occupancy or compliance.

The comparison itself does not save. Selecting an available width opens
the usual native single-edit preview. Only the subsequent signed Save
creates one revision. Existing exterior and layer protection, roof
limitations, physical fit and archive rules apply as before.

You can start more simply with two exact saved room names:
`Add a passage between North Studio and Dining Workshop`.
Quote a name that includes “and” if that makes the pair ambiguous.
Archi checks named adjacency and shows the shared divider's measured
span, then asks for station, width, and height without filling them in.
Those measured limits are not a fit guarantee. Enter your dimensions to
request the ordinary exact native preview; only its approved Save edits
the model. Unknown or nonadjacent rooms and protected dividers are refused.
