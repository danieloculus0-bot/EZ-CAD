"""Exercise real local inference through the installed Windows CAD HTTP API."""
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
from PIL import Image
from ezcad.__main__ import Handler, ThreadingHTTPServer


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install", type=Path, required=True)
    p.add_argument("--engine", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    assert Path(ezcad.__file__).resolve().is_relative_to(args.install.resolve())
    cfg = json.loads((args.engine / "engine.json").read_text(encoding="utf-8"))
    source = Path(cfg["root"]) / "examples" / "chair.png"
    original = source.read_bytes()
    with Image.open(io.BytesIO(original)) as im:
        rgba = im.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, "white")
        bg.alpha_composite(rgba)
        buffer = io.BytesIO()
        bg.convert("RGB").save(buffer, format="PNG")
    raw = buffer.getvalue()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    url = f"http://127.0.0.1:{server.server_port}"
    client = build_opener(ProxyHandler({}))

    def post(path, data, timeout=1900):
        req = Request(url + path, data=json.dumps(data).encode(),
                      headers={"Content-Type": "application/json"})
        with client.open(req, timeout=timeout) as response:
            assert response.status == 200
            return response.read()

    try:
        status = json.loads(post("/api/generation", {"operation": "status"}))
        assert status["photo_engine_configured"] is True
        result = json.loads(post("/api/generation", {
            "operation": "photo_mesh", "source": base64.b64encode(raw).decode(),
            "allow_estimate": True, "resolution": 128, "device": "cpu"}))
        assert result["source_sha256"] == sha(raw) and source.read_bytes() == original
        glb = base64.b64decode(result["glb"], validate=True)
        assert sha(glb) == result["artifact_sha256"]
        quality = result["quality"]
        assert quality["watertight"] and quality["volume_mm3"] > 0
        assert result["input_preparation"]["method"] == "automatic_local_background_removal"
        model = {"version": 1, "units": "in", "features": [{
            "id": "generated", "type": "mesh_body", "name": "Local neural result",
            "format": "glb", "source": result["glb"],
            "source_sha256": result["artifact_sha256"], "size_mm": 101.6}]}
        cad = json.loads(post("/api/rebuild", {"model": model}))
        assert math.isclose(max(cad["properties"]["bounds"]), 101.6, abs_tol=1e-5)
        assert cad["properties"]["volume"] > 0
        stl = post("/api/export", {"model": model, "format": "STL"})
        mesh = trimesh.load_mesh(io.BytesIO(stl), file_type="stl", process=True)
        assert mesh.is_volume and mesh.is_watertight
        assert math.isclose(max(mesh.extents), 101.6, abs_tol=.003)
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "reconstructed.glb").write_bytes(glb)
        (args.output / "reconstructed.stl").write_bytes(stl)
        summary = {"passed": True, "windows_local_inference_exercised": True,
                   "installed_runtime": True, "device": "cpu",
                   "checkpoint_sha256": cfg["checkpoint_sha256"],
                   "input_sha256": sha(raw), "output_sha256": sha(glb),
                   "background_removal_default": True,
                   "quality": quality, "export_sha256": sha(stl),
                   "export_watertight": bool(mesh.is_watertight),
                   "physical_extent_in": 4}
        (args.output / "receipt.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


if __name__ == "__main__":
    main()
