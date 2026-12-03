"""Stage the approved FAIR source without changing any extraction/export logic."""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


def blob(path):
    data = path.read_bytes()
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


root = Path(__file__).resolve().parents[1]
lock = json.loads((root / "ezcad" / "fair-source-lock.json").read_text(encoding="utf-8"))
source, target = (Path(a) for a in sys.argv[1:])
for name, expected in lock["files"].items():
    if blob(source / name) != expected:
        raise SystemExit(f"FAIR source hash mismatch: {name}")
modules = [name for name in lock["files"] if name.endswith(".py")]
for name in modules:
    shutil.copyfile(source / name, target / name)
# The existing Tk-only adaptation is required by the CAD embedded runtime.
# Verify the original full upstream blob BEFORE applying the adaptation.
subprocess.run([sys.executable, str(root / "installer" / "prepare-fair-engine.py"),
                str(target / "ez_fai_builder.py")], check=True)
installed = {name: blob(target / name) for name in modules}
for name, sha in installed.items():
    if name != "ez_fai_builder.py" and sha != lock["files"][name]:
        raise SystemExit(f"Unexpected staged FAIR modification: {name}")
receipt = {"schema": 1, "revision": lock["revision"], "source_files": lock["files"],
           "installed_files": installed, "adaptation": "legacy Tk desktop UI removal only"}
(target / "fair_engine_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(f"Verified {len(lock['files'])} upstream FAIR blobs at {lock['revision']}")
