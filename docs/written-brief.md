# Start from a written brief

In **Drawing source**, expand **Start from a written brief**. Enter an
explicit single rectangular shell, preview the parsed dimensions, and choose
**Build from reviewed brief** to create the first editable revision. The
preview does not save a project. Changing the text clears the preview.

Example:

```text
Rectangular shell 7.8 m by 5.2 m;
walls 200 mm thick and 3.1 m high;
slab 180 mm thick;
door D01 on south wall, center 2.2 m, width 900 mm, height 2100 mm, sill 0 mm;
window W01 on east wall, center 2.85 m, width 1.4 m, height 1.1 m, sill 850 mm
```

Separate instructions with semicolons or new lines. Use one shell, one wall
clause, one slab clause, and at most one clause per opening. Give an explicit
unit for every dimension: mm, cm, m, in, or ft. The footprint is the outside
X by Y size. North and south opening centerlines run east from the west edge;
east and west centerlines run north from the south edge. State the sill even
when it is zero. With no opening clauses, no openings are added.

This is a local parser for precise written briefs. It is not a freeform
architectural model or a live AI planner. It rejects missing or contradictory
dimensions, unsupported descriptions, and openings that do not fit, without
committing. The app stores the resulting model, parser method, and a source
hash, not the original written text.

API: `POST /api/brief/preview` with JSON `{"brief":"..."}` validates without
saving; `POST /api/projects/from-brief` revalidates and creates the project.
Use the second endpoint only after review.

## A bounded courtyard brief

You can also write a specific four-room, single-storey courtyard brief in short
sentences. For example: “Design a single-storey courtyard house with four rooms
and a covered walk. The plot is 15.6 m by 11.8 m. The road is along the west edge.”

If you mention the road but leave out the entrance side, Archi asks a single
question before showing a model. The reported road side is not verified access;
the chosen doorway is a separate design decision. Dimensions and room names not
given remain clearly labeled concept assumptions. The existing **Build from
reviewed brief** step still requires your explicit approval.

## Check a less specific brief first

**Check brief details** is a separate read-only action for a short courtyard
brief. It surfaces supported literal details and marks approximate dimensions. Expand **See wording from the brief**
if you want to check which words each detail came from.
For example, “Plot about 80 by 80 ft; all spaces around a central courtyard;
about 8–10 people” records a plot, not a house footprint, and asks one useful
follow-up. Label optional context explicitly, such as `Site location: Lake Grove`
or `Architectural style: Modern tropical`.

The check does not guess rooms, storeys, road frontage, setbacks, structure or
ventilation. It does not create a model or advance the project. Use the existing
reviewed preview and explicit Build flow once the supported dimensions and
required design decisions are clear.
