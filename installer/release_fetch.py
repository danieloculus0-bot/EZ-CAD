"""Retrieve a version-pinned release manifest from the EZ-CAD GitHub origin."""
import json
from urllib.parse import urlsplit
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler

from installer.package_cache import ORIGIN, TOKEN, validate_manifest

MAX_BYTES = 256 * 1024
HOSTS = {"github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com"}


def _approved(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443)):
        raise ValueError("Unapproved release redirect")


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _approved(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_manifest(tag, *, opener=None):
    if not isinstance(tag, str) or not TOKEN.fullmatch(tag):
        raise ValueError("Invalid release tag")
    url = ORIGIN + tag + "/EZ-CAD-manifest.json"
    if opener is None:
        opener = build_opener(ReleaseRedirect()).open
    with opener(Request(url, headers={"Accept-Encoding": "identity"}), timeout=30) as response:
        _approved(response.geturl())
        if response.status != 200:
            raise ValueError("Manifest download failed")
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Manifest exceeds size limit")
    manifest = json.loads(raw)
    validate_manifest(manifest)
    if manifest["tag"] != tag:
        raise ValueError("Manifest release tag mismatch")
    return manifest

RELEASES_API = "https://api.github.com/repos/danieloculus0-bot/EZ-CAD/releases?per_page=20"
REQUIRED_ASSETS = {"EZ-CAD-manifest.json", "EZ-CAD-application.zip",
                   "EZ-CAD-runtime.zip", "EZ-CAD-Bootstrap.exe"}


def discover_release(*, opener=None):
    """Find the newest listed published release containing all bootstrap assets.

    Discovery is informational; installation still requires explicit selection.
    """
    if opener is None:
        opener = build_opener(ReleaseRedirect()).open
    request = Request(RELEASES_API, headers={"Accept": "application/vnd.github+json",
                                             "User-Agent": "EZ-CAD-Bootstrap"})
    with opener(request, timeout=30) as response:
        if response.geturl() != RELEASES_API or response.status != 200:
            raise ValueError("Unexpected release listing response")
        raw = response.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Release listing exceeds size limit")
    releases = json.loads(raw)
    if not isinstance(releases, list):
        raise ValueError("Invalid release listing")
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") is not False:
            continue
        tag = release.get("tag_name")
        if not isinstance(tag, str) or not TOKEN.fullmatch(tag):
            continue
        assets = release.get("assets")
        if not isinstance(assets, list):
            continue
        names = {a.get("name") for a in assets if isinstance(a, dict)
                 and isinstance(a.get("name"), str) and a.get("state") == "uploaded"}
        if REQUIRED_ASSETS <= names:
            return tag
    raise RuntimeError("No published bootstrap release found. Use the full offline installer or a local manifest.")
