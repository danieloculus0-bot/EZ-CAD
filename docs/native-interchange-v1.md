# EZ-CAD native interchange v1

## Implemented formats

- **.EZpt**: UTF-8 JSON, one part document. Contains native feature history, sketches, optional sheet metal features, imported closed B-rep solids, or a mesh body with original source/provenance. Hybrid part documents preserve native operations and source geometry separately.
- **.EZasm**: UTF-8 JSON, assembly document. Components embed their part documents, placement and available motion metadata. No external part file resolution is required.
- Existing .ezcad and .json version-1 documents remain readable.

Top-level keys: version (integer 1), format ("EZ-CAD/part" or "EZ-CAD/assembly"), units ("mm"), features (ordered array). Feature IDs are unique within a document. Existing geometry contracts and constraints remain in effect. Unknown feature types cannot be rebuilt. Native documents must not rely on external asset paths. Embedded source data is base64 with SHA-256 provenance; imported_solid.source contains validated STEP, original_source contains original source bytes. Mesh bodies retain format, physical size and placement. No original third-party feature tree is inferred from STEP or mesh.

Example:
~~~json
{"version":1,"format":"EZ-CAD/part","units":"mm","features":[{"id":"s","name":"Plate sketch","type":"sketch","kind":"rectangle","plane":"XY","offset":0,"x":0,"y":0,"w":40,"h":30},{"id":"e","name":"Plate","type":"extrude","sketch":"s","distance":10,"operation":"join"}]}
~~~

## External interchange

Import CAD accepts STEP/STP, IGES/IGS and BREP as closed solid geometry. STEP honors declared units; IGES is transferred into mm; BREP coordinates are treated as mm. Surface-only or invalid imports are rejected except a single valid closed IGES shell that can be sewn into a solid. STEP output is checked by re-importing and comparing dimensions, center, solid count and volume.

STL, OBJ, PLY, OFF and self-contained GLB can be imported as native mesh bodies with explicitly selected units. Mesh-mode placement centers XY and grounds Z. Original files are retained; material sidecar files are not supported. GLB uses Y-up and conventionally meters. Faceted solid import preserves physical coordinates after unit and axis conversion. The Convert Mesh to Solid command instead preserves the existing standalone mesh body's placement and scale.

Faceted B-rep conversion requires one closed positive-volume shell with no more than 2,000 triangles, sews faces and merges coplanar faces, and verifies the STEP round trip. It does not recover original analytic curved surfaces or feature history. Large organic meshes should remain mesh bodies until a separately verified surface-fitting/segmentation pipeline exists. The original input is embedded in the native document; source files are limited to 8 MB, with a combined 10 MB binary source limit for normalized imports.

## Reserved design direction, not implemented

- .EZdwg: associative engineering drawings.
- .EZx: portable interchange package, potentially with content-addressed assets and typed manifest.

Do not treat these reserved extensions as supported file types. Native v1 is deliberately inspectable JSON, not a compressed package. Future schema revisions should include explicit migration and compatibility tests.
