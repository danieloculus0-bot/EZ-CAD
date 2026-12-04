# Experimental analysis and machining workbenches

The EZ FEA ribbon exports a native STEP snapshot of one solid. It does not
replace the document, automatically save it, upload it, infer supports or run
a solve within CAD. Open the file in the existing EZ-FEA desktop application
and select HOLD, LOAD and material there. Native Gmsh/CalculiX solving is
provided by that separately installed application, not by a simulated CAD UI.

Optional one-click launch: install the separate EZ-FEA application and its
runtime using https://github.com/danieloculus0-bot/EZ-FEA (reviewed source
revision 68237c6830afa53540040b1596d3ce4ca2b8f1ac). Set the following local
environment variables before starting EZ-CAD:

- EZCAD_FEA_ROOT: absolute directory containing the EZ-FEA app.py.
- EZCAD_FEA_PYTHON: absolute Python executable of the EZ-FEA environment.

The explicit launch command creates a temporary STEP and starts the separate
application with that file. The normal child exit cleans up the temporary
snapshot; a forced termination can leave it in the OS temporary directory.
The launch receipt does not certify GUI initialization or a valid solve.
The optional external app and GPL-licensed solver dependencies are not
bundled into the MIT CAD package by this change.

EZ CAM remains the existing pinned, bundled facing planner with review
toolpath playback and JSON/TXT outputs. It is labeled experimental.
Neither module's competitive maturity is a core beta gate. The integration
itself must not break normal CAD behavior. No general contact, weld, bolt,
stress-contour, or CNC machine verification claim is made.
