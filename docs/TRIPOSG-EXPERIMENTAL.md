# External TripoSG geometry engine (experimental)
The generator accepts engine=triposg in the existing photo_mesh operation, with steps=20–100, seed=0–4294967295, device=auto or cuda:0. TripoSR remains unchanged by default. No fallback plane, no automatic engine substitution, no texture generation or forced decimation.

Official source revision: fc5c40990181e2a756c4e0b1c2f4d6b5202faf8c.
Official weight revision: e397cc27a0b3e464258e31fdfdfc4b736018b25f (declared by local installation; not yet independently hashed).
Upstream requirements: https://github.com/VAST-AI-Research/TripoSG .
The top-level MIT license does not cover every dependency: inspect NOTICE and triposg/LICENSE (Tencent FlashVDM territory, use and redistribution conditions), and upstream notices. BRIA RMBG is not used or bundled. Do not distribute this runtime as an MIT-only package. External installation and applicable license review are required before use. No automatic installer or model download is supplied by EZ-CAD for this engine at this stage.

For an independently installed, license-reviewed local runtime, configure EZCAD_TRIPOSG_CONFIG to an absolute JSON file with root, python, weights (absolute paths), source_revision, weight_revision, license_reviewed (true only after review). Do not publish personal paths. Use the pinned clean upstream checkout and pinned local weights, CUDA-capable environment, and optional existing verified u2net.onnx alongside the weights directory. The worker uses local_files_only and offline settings, preserves original source bytes, validates bounded output and receipt, and deletes the temporary job folder even on failure. No model files committed.

Benchmark via identical synthetic flange/other source inputs and existing tools.feature_fidelity with the resulting GLBs. Real GPU execution, weights hash manifest, dependency lock, comparison and release licensing are outstanding; not advertised as production-ready. API-only experimental integration until real inference passes.
