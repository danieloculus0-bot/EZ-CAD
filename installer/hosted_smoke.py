"""Measure actual HTTPS package traffic across two published development releases.

This does not publish releases, and must run against a disposable installation.
"""
import argparse
import json
from pathlib import Path
import tempfile

from installer.bootstrap import health_check
from installer.package_cache import acquire, open_asset
from installer.release_fetch import fetch_manifest
from installer.staged_install import activate, active_path


class Meter:
    def __init__(self):
        self.requests = []
        self.bytes = 0

    def __call__(self, request, *, timeout):
        self.requests.append(request.full_url)
        response = open_asset(request, timeout=timeout)
        meter = self
        class CountedResponse:
            status = response.status
            headers = response.headers
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                response.close()
            def read(self, n):
                data = response.read(n)
                meter.bytes += len(data)
                return data
        return CountedResponse()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous")
    parser.add_argument("current")
    args = parser.parse_args()
    if args.previous == args.current:
        raise ValueError("Two distinct releases required")
    before, after = map(fetch_manifest, (args.previous, args.current))
    old = {p["group"]: p for p in before["packages"]}
    new = {p["group"]: p for p in after["packages"]}
    if set(old) != {"cad", "runtime"} or set(new) != set(old):
        raise ValueError("Unexpected release package groups")
    if old["runtime"]["sha256"] != new["runtime"]["sha256"]:
        raise ValueError("Select two releases with unchanged runtime digest")
    if old["cad"]["sha256"] == new["cad"]["sha256"]:
        raise ValueError("Select two releases with changed CAD digest")
    with tempfile.TemporaryDirectory(prefix="ezcad-hosted-") as temp:
        root = Path(temp)
        cache = root / "cache"
        initial, incremental = Meter(), Meter()
        first = activate(before, acquire(before, cache, opener=initial),
                         root, health_check=health_check)
        second = activate(after, acquire(after, cache, opener=incremental),
                          root, health_check=health_check)
        assert first != second and active_path(root) == second
        assert incremental.requests == [new["cad"]["url"]], incremental.requests
        assert incremental.bytes == new["cad"]["size"], incremental.bytes
        assert initial.bytes == sum(p["size"] for p in old.values())
        print(json.dumps({"previous": args.previous, "current": args.current,
                          "initial_bytes": initial.bytes,
                          "incremental_bytes": incremental.bytes,
                          "runtime_bytes_not_downloaded": new["runtime"]["size"],
                          "incremental_requests": incremental.requests,
                          "both_versions_passed_health_check": True}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
