# Manufacturing workspaces

Owner authorized MIT licensing of original EZ-FAIR and EZ-CAM code. Source pinned and imported without functional changes:

- EZ-FAIR commit 51208687be42b91c9ffed75fc5ae8f108b330e8f: fai_template_writer.py (b423ad44fc2482daae2479c64e0f279478cb13c2), default_fai_template.py (3ff6158b6fe68f636d3fe45719682492810683d0).
- EZ-CAM commit e7fa46bfc0028a76fc5a4fb36cc64bcb785e66b8: core.py (ea9d4dfbc9a4ad6b7758917d7f2b0cb74890b53f), stock_sim.py (f0e36f604507bcf4549d36714842be67a2ca56d2), post.py (58fa65eec505810e6410c953e344c815136fb86d).

Original MIT notice is the same as EZ-CAD LICENSE at the cited commits. Dependencies retain their own licenses. Bundled Python includes openpyxl. PyMuPDF is AGPL/commercial; do not redistribute it as MIT. The existing full FAIR extraction/balloon engine may be installed separately by the operator and explicitly connected via EZCAD_FAIR_PYTHON. This also avoids assuming Tk is available in the embeddable Python runtime. OCR needs its own Tesseract installation. No network requests are made during workspace operation.

EZ FAIR: manual inspection characteristics, controlled default/private template, continuation sheets, review and tolerance confirmation, blank actuals. With configured full FAIR engine, import PDF, independently optional OCR, review extracted rows, export ballooned PDF and workbook ZIP. Source PDF and master remain unchanged. Native drawing-driven characteristics and interactive balloon placement depend on future drawing workspace. No automatic compliance certification.

EZ CAM: direct CAD document rebuild with one valid native solid and upper horizontal face; stock bounds check, adjustable facing setup, toolpath preview and final sampled stock coverage, scrub path, revision-linked JSON. Stock preview is not machine/fixture collision verification, and no controller-ready program is produced. Other operations (pocket, contour, drill, laser, press brake) remain future integration work.

Both modules ship in the same installer source tree. No separate dependency download for bundled report/facing functionality. Windows and browser acceptance still required.
