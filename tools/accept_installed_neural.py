"""Accept actual neural output in the packaged Windows CAD runtime."""
import argparse
import base64
import hashlib
import io
import json
import math
from pathlib import Path
import threading
from urllib.request import Request, build_opener, ProxyHandler

import ezcad
import trimesh
from ezcad.__main__ import Handler, ThreadingHTTPServer


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(Path(ezcad.__file__).resolve().is_relative_to(args.install.resolve()),
            "CAD import did not come from installed Windows runtime")
    receipt = json.loads((args.fixture / "receipt.json").read_text(encoding="utf-8"))
    source = (args.fixture / "reconstructed.glb").read_bytes()
    source_hash = digest(source)
    require(receipt.get("actual_neural_inference") is True, "Real inference receipt required")
    require(receipt.get("output_sha256") == source_hash, "Neural output digest mismatch")
    require(receipt.get("watertight") is True and receipt.get("positive_volume") is True,
            "Neural fixture is not a closed positive volume")
    require(receipt.get("fits_native_mesh_limits") is True, "Fixture exceeds native mesh limits")
    args.output.mkdir(parents=True, exist_ok=False)
    model = {"version": 1, "units": "in", "features": [
        {"id": "real-neural", "type": "mesh_body", "name": "Neural reconstruction",
         "format": "glb", "source": base64.b64encode(source).decode("ascii"),
         "source_sha256": source_hash, "size_mm": 101.6}]}
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    client = build_opener(ProxyHandler({}))
    origin = f"http://127.0.0.1:{server.server_port}"

    def post(path, payload):
        request = Request(origin + path, data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"})
        with client.open(request, timeout=180) as response:
            require(response.status == 200, f"HTTP failure: {path}")
            return response.read()

    def preview(document, size):
        p = json.loads(post("/api/rebuild", {"model": document}))
        require(p["hybrid"]["source_sha256"] == source_hash, "Source provenance changed")
        require(p["hybrid"]["mesh_watertight"] is True, "CAD import is not watertight")
        require(math.isclose(max(p["properties"]["bounds"]), size, abs_tol=1e-5),
                "Native CAD size incorrect")
        require(p["properties"]["volume"] > 0, "Native CAD volume invalid")
        return p

    try:
        with client.open(origin + "/", timeout=20) as response:
            require(b"EZ-CAD" in response.read(), "Installed application unavailable")
        p = preview(model, 101.6)
        # Explicit native document roundtrip, then edit physical scale.
        document = args.output / "neural.ezcad"
        document.write_text(json.dumps(model), encoding="utf-8")
        reopened = json.loads(document.read_text(encoding="utf-8"))
        require(reopened == model, "Native document roundtrip changed data")
        reopened["features"][0]["size_mm"] = 127.0
        edited = preview(reopened, 127.0)
        require(math.isclose(edited["properties"]["volume"] / p["properties"]["volume"],
                             (127.0 / 101.6) ** 3, rel_tol=1e-6), "Scale/volume mismatch")
        require(digest(base64.b64decode(reopened["features"][0]["source"])) == source_hash,
                "Scaling altered original neural bytes")
        raw_stl = post("/api/export", {"model": reopened, "format": "STL"})
        mesh = trimesh.load_mesh(io.BytesIO(raw_stl), file_type="stl", process=True)
        require(isinstance(mesh, trimesh.Trimesh) and mesh.is_volume and mesh.is_watertight,
                "Reopened exported STL is not a closed positive volume")
        require(math.isclose(max(mesh.extents), 127.0, abs_tol=.003), "Exported STL size incorrect")
        require(math.isclose(mesh.volume, edited["properties"]["volume"], rel_tol=1e-5),
                "Exported STL volume differs from native preview")
        (args.output / "neural.stl").write_bytes(raw_stl)
        summary = {"passed": True, "installed_runtime": True,
                   "actual_neural_inference_on_source_runner": True,
                   "windows_local_inference_exercised": False,
                   "source_glb_sha256": source_hash,
                   "source_image_sha256": receipt["source_sha256"],
                   "checkpoint_sha256": receipt["checkpoint_sha256"],
                   "initial_extent_in": 4, "edited_extent_in": 5,
                   "export_sha256": digest(raw_stl),
                   "export_triangles": len(mesh.faces),
                   "export_volume_mm3": float(mesh.volume),
                   "export_watertight": bool(mesh.is_watertight),
                   "native_document_roundtrip": True}
        (args.output / "acceptance.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


if __name__ == "__main__":
    main()
