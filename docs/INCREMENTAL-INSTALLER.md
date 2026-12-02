# Incremental Windows installer direction

The user approved MIT licensing for the three first-party application sources for this build. Keep upstream dependency notices and terms intact.

Use a small bootstrap EXE and immutable GitHub release manifests, not downloads of the mutable main branch. Retain the full offline installer as a fallback.

Package boundaries:
- CPython/Tcl and shared binary dependencies (largest, reused until changed).
- EZ-CAD application and local UI.
- EZ FAIR application modules and dependencies.
- EZ CAM application modules and dependencies.

A release manifest identifies every package by release asset URL, SHA-256, size and compatibility group. Reuse an already verified package if its digest matches. Download to a partial file, resume only when the remote validator and range response match, verify the complete digest, and extract into a staging directory with traversal checks. Verify imports and synthetic smoke cases before switching the active version. Preserve the old version for rollback. Keep projects and settings outside release directories. No background downloads without user selection; check releases on request or startup with a configurable option.

Do not treat a checksum from the same unsigned channel as publisher authentication. A future signing mechanism can authenticate manifests; until then rely on the configured HTTPS GitHub release origin and report unsigned status.

This document specifies the update contract; the current integration branch still builds the existing monolithic installer. Bootstrap, package publishing, resumable fetch and rollback are not implemented here.
