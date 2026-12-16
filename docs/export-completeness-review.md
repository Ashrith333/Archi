# Review the evidence in a downloaded Rhino export

This local, read-only tool reports native material evidence; it does not approve a
model for use or assess regulatory compliance. Use it on your own trusted Archi
exports. It isn't an upload endpoint or a sandbox for untrusted Rhino files.

1. Open the saved revision in Archi and download **Rhino 3DM** from Export.
2. Record the file's SHA-256 and the revision it was downloaded from. Use the
   recorded SHA-256 for later reviews, rather than replacing it with a newly
   calculated digest when a file changes.
3. From the Archi checkout with dependencies installed (Linux/macOS), run:

   ```sh
   python tools/completeness_review.py model.3dm --sha256 RECORDED_SHA256 --revision 5
   ```

The tool reopens those exact bytes and checks whether objects on each populated
export layer select a named native material from that layer. Display colors
don't count. “Verified for export” pertains only to the included objects; a
selected-layer download cannot show what's in omitted layers. Neither the
revision marker nor the digest proves an export originated from a particular
project without a trusted record of the download.

Stair rails, balcony guards and access, and lift landing doors show **unresolved**
in this profile because the export has no supported geometric assessment of
those features. This does not mean an element is absent or that a design passes.
The report does not certify guard geometry, clear routes, lift service, building
code, or finish specifications. Its result cannot authorize export or change
a saved revision.
