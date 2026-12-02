# Construction, projection, and component patterns

## Sketch reference geometry
Start a 2D sketch and choose an origin plane. Construction Line creates a non-profile two-point reference. Project Geometry lists the origin, earlier supported sketch curves, and native B-rep edges. Select a reference in Properties or click a projected candidate. Projected curves are visual reference paths; anchors can constrain a centered profile's center or a polygon vertex. Earlier sketch entity references follow dimensional changes while the profile kind and entity count remain unchanged. Solid-edge references use exact geometric fingerprints and reject changed or ambiguous matches. No arbitrary persistent topological naming is claimed.

Project Profile links a complete earlier closed sketch on a parallel named plane (rectangle, circle, polygon, ellipse, slot), including supported holes and fitted curves, at the new sketch offset. The source profile drives its dimensions and downstream extrusions/cuts. Detach Profile makes it independently editable. Construction geometry and individual projected reference paths are not automatically included in solid profiles. Full mixed-entity sketch solving, general tangent/concentric constraints, projected face loops, and assembly-context geometry projection remain open.

## Assembly patterns
Pattern Component creates associative rectangular (one/two directions) or circular occurrences of an earlier component. Count includes the seed; pattern axes and circular centers use assembly world coordinates. Source geometry and pose changes propagate to occurrences. Maximum 200 total occurrences; interference scan budget includes copies. No independent joint or nested-pattern solving for individual generated occurrences.

## Shortcuts
Based on Autodesk's documented default command aliases:
https://help.autodesk.com/cloudhelp/2026/ENU/Inventor-Help/files/GUID-DEEB0723-DFC7-4B28-95F4-099CC1E1EBF8.htm
https://www.autodesk.com/shortcuts/inventor

S: start sketch; C: circle in a sketch, selected component joint editor in assembly; L: polyline profile in sketch; D: dimension existing profile; E: extrude; R: revolve; F: fillet; H: hole; F2/F3/F4: existing pan/zoom/rotate; F5: previous discrete standard view; F6: isometric; F8/F9: show/hide polygon constraint labels/list; Ctrl+Y: redo; P: place component in assembly; PC: pattern component; Ctrl+Shift+R: rectangular pattern; minus: horizontal relation; I: vertical relation. P in a sketch is an EZ-CAD convenience alias for Project Geometry, not a claim about Inventor defaults. Shortcuts ignore editable text controls and modal rendering. Assembly C opens the existing joint editor, not a general assembly mate solver.
