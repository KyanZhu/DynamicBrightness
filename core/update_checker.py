import json
import os
import re
import urllib.request
from dataclasses import dataclass


LATEST_RELEASE_URL = "https://api.github.com/repos/KyanZhu/DynamicBrightness/releases/latest"


@dataclass
class UpdateInfo:
    is_newer: bool
    version: str
    title: str
    notes: str
    page_url: str
    download_url: str
    asset_name: str


def normalize_version(version):
    return str(version).strip().lstrip("vV")


def version_parts(version):
    parts = re.findall(r"\d+", normalize_version(version))
    return tuple(int(part) for part in parts[:3])


def is_newer_version(remote_version, current_version):
    remote = version_parts(remote_version)
    current = version_parts(current_version)
    length = max(len(remote), len(current), 3)
    remote += (0,) * (length - len(remote))
    current += (0,) * (length - len(current))
    return remote > current


def find_windows_exe_asset(release):
    for asset in release.get("assets", []):
        name = asset.get("name", "")
        if name.lower().endswith(".exe"):
            return asset
    return None


def parse_release(release, current_version):
    raw_version = release.get("tag_name") or release.get("name") or ""
    version = normalize_version(raw_version)
    asset = find_windows_exe_asset(release) or {}
    return UpdateInfo(
        is_newer=is_newer_version(version, current_version),
        version=version,
        title=release.get("name") or f"Dynamic Brightness {version}",
        notes=release.get("body") or "",
        page_url=release.get("html_url") or "https://github.com/KyanZhu/DynamicBrightness/releases",
        download_url=asset.get("browser_download_url", ""),
        asset_name=asset.get("name", "DynamicBrightness.exe"),
    )


def fetch_latest_release(api_url=LATEST_RELEASE_URL, timeout=8):
    request = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "DynamicBrightness-Updater",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check_for_update(current_version, api_url=LATEST_RELEASE_URL, timeout=8):
    release = fetch_latest_release(api_url=api_url, timeout=timeout)
    return parse_release(release, current_version)


def get_downloads_dir(home_dir=None):
    home = home_dir or os.path.expanduser("~")
    downloads = os.path.join(home, "Downloads")
    return downloads if os.path.isdir(downloads) else home


def download_update(update_info, destination_dir=None, timeout=30):
    if not update_info.download_url:
        raise ValueError("No downloadable Windows executable was found for this release.")

    target_dir = destination_dir or get_downloads_dir()
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, update_info.asset_name or "DynamicBrightness.exe")
    urllib.request.urlretrieve(update_info.download_url, target_path)
    return target_path
