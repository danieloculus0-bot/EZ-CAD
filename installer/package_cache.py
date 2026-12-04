"""Content-addressed package cache for the EZ-CAD bootstrap.

Only release-manifest assets from this repository are accepted. A partial
download is never returned as a usable package. One updater process owns
the cache at a time; installation and activation are separate concerns.
"""
import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

ORIGIN = "https://github.com/danieloculus0-bot/EZ-CAD/releases/download/"
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")


ASSET_HOSTS = {"github.com", "release-assets.githubusercontent.com",
               "objects.githubusercontent.com"}


def _asset_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in ASSET_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443)):
        raise ValueError("Unapproved package redirect")


class AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _asset_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_asset(request, *, timeout):
    _asset_url(request.full_url)
    response = build_opener(AssetRedirect()).open(request, timeout=timeout)
    try:
        _asset_url(response.geturl())
    except BaseException:
        response.close()
        raise
    return response


def validate_manifest(manifest):
    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        raise ValueError("Unsupported manifest")
    for key in ("version", "tag"):
        if not isinstance(manifest.get(key), str) or not TOKEN.fullmatch(manifest[key]):
            raise ValueError("Invalid release identifier")
    packages = manifest.get("packages")
    if not isinstance(packages, list) or not packages:
        raise ValueError("Missing packages")
    groups, names = set(), set()
    for p in packages:
        if not isinstance(p, dict):
            raise ValueError("Invalid package record")
        for key in ("group", "name"):
            if not isinstance(p.get(key), str) or not TOKEN.fullmatch(p[key]):
                raise ValueError("Invalid package identifier")
        if p["group"].casefold() in groups or p["name"].casefold() in names:
            raise ValueError("Duplicate package")
        groups.add(p["group"].casefold())
        names.add(p["name"].casefold())
        if type(p.get("size")) is not int or p["size"] <= 0:
            raise ValueError("Invalid package size")
        if not isinstance(p.get("sha256"), str) or not SHA.fullmatch(p["sha256"]):
            raise ValueError("Invalid digest")
        if p.get("url") != ORIGIN + manifest["tag"] + "/" + p["name"]:
            raise ValueError("Invalid package URL")
    return packages


def verified(path, package):
    if not path.is_file() or path.stat().st_size != package["size"]:
        return False
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest() == package["sha256"]


def acquire(manifest, cache, *, offline=False, opener=open_asset):
    """Return group-to-verified-file map. Preserve partial bytes on interruption.

    A server ignoring Range causes a clean restart, not an appended full file.
    Offline mode never calls the network and requires every digest in cache.
    """
    packages = validate_manifest(manifest)
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    result = {}
    for p in packages:
        final = cache / p["sha256"]
        partial = cache / (p["sha256"] + ".part")
        if verified(final, p):
            result[p["group"]] = final
            continue
        if offline:
            raise FileNotFoundError("Verified offline package missing: " + p["group"])
        if final.exists():
            final.unlink()
        if partial.exists() and partial.stat().st_size >= p["size"]:
            if verified(partial, p):
                partial.replace(final)
                result[p["group"]] = final
                continue
            partial.unlink()
        offset = partial.stat().st_size if partial.exists() else 0
        headers = {"Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        with opener(Request(p["url"], headers=headers), timeout=60) as response:
            status = response.status
            if status == 206 and offset:
                expected = f"bytes {offset}-{p['size'] - 1}/{p['size']}"
                if response.headers.get("Content-Range") != expected:
                    raise ValueError("Invalid resumed content range")
            elif status == 200:
                offset = 0
            else:
                raise ValueError("Unexpected download response")
            with partial.open("ab" if offset else "wb") as stream:
                count = offset
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > p["size"]:
                        raise ValueError("Package exceeds manifest size")
                    stream.write(chunk)
        if partial.stat().st_size != p["size"]:
            raise IOError("Incomplete download; partial retained")
        if not verified(partial, p):
            partial.unlink()
            raise ValueError("Package digest mismatch")
        partial.replace(final)
        result[p["group"]] = final
    return result
