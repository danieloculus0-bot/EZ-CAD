# Approved FAIR engine in EZ-CAD

The integrated workbench is pinned to the owner-approved standalone Python source revision
`882e467d5324d443b0bae53cca327af40ade66b4`. The lock records every used upstream Python blob and the exact dependency versions. Packaging verifies those hashes before staging. The existing adapter strips only the unused legacy Tk desktop classes and entrypoint because the CAD workbench supplies its own UI. All extraction, tolerance, default-template and report functions remain upstream source.

The installed API refuses to expose a mismatched FAIR engine. The installer asserts availability before publishing. Review exports include the verified engine revision in their local JSON receipt. The CAD workbench defaults to parallel native/OCR extraction (if Tesseract is installed) and the neutral built-in Excel template.

CAD retains its existing embedded CPython 3.12 runtime for its CAD kernel. The standalone baseline uses Python 3.14.3, so source and dependency identity are verified separately from runtime equivalence. The Windows installer integration tests compare synthetic drawing output against the direct locked engine, including title-block provenance using a non-default tolerance, balloon rendering and workbook cell/formula values. This does not certify parity for any private production drawing or different OCR engine.

Future FAIR upgrades require a separately approved stable source lock change and successful packaging tests. No live tracking of upstream main. No private drawings, templates, reports, names or customer data belong in this repository.
