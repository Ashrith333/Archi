# DXF preflight (local, read-only)

Install the optional dependency in a virtual environment: `python -m pip install -r requirements-dxf-preflight.txt`. Run `python tools/dxf_inventory.py path/to/site.dxf`; pass `-` to read from stdin. Exit 0 means inventory, not validation for import; exit 2 means refusal and no partial JSON. The project and input are not modified. The report contains layer names and dimension text; treat it as potentially sensitive.

This reports explicit header `$INSUNITS`, top-level model/layout/block entity counts, layers, insert references, dimension overrides and cached measurements. Shown units are metadata, not confirmation of scale. Text, cached measurements, and inventory never authorize BIM geometry. It does not transform inserts or follow xrefs, perform any DWG conversion, use bounding boxes as measurements, repair malformed DXF, or write project data. Accepts UTF-8 text DXF only, up to 2 MiB, 50k tags, 4096 characters per line and 10k enumerated entities. It is a local diagnostic, not a public upload endpoint.

Uses [ezdxf](https://github.com/mozman/ezdxf) (MIT); [Autocad-MCP](https://github.com/U-C4N/Autocad-MCP) was a product reference only; no code or AutoCAD integrations were incorporated.
