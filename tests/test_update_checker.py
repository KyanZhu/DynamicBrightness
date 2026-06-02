import os
import tempfile
import unittest

from core.update_checker import (
    find_windows_exe_asset,
    get_downloads_dir,
    is_newer_version,
    parse_release,
)


class UpdateCheckerTests(unittest.TestCase):
    def test_detects_newer_semantic_versions(self):
        self.assertTrue(is_newer_version("1.0.3", "1.0.2"))
        self.assertTrue(is_newer_version("v1.2.0", "1.1.9"))
        self.assertFalse(is_newer_version("1.0.2", "1.0.2"))
        self.assertFalse(is_newer_version("1.0.1", "1.0.2"))

    def test_finds_windows_exe_asset(self):
        release = {
            "assets": [
                {"name": "Source.zip", "browser_download_url": "https://example.com/source.zip"},
                {"name": "DynamicBrightness.exe", "browser_download_url": "https://example.com/app.exe"},
            ]
        }

        asset = find_windows_exe_asset(release)

        self.assertEqual(asset["name"], "DynamicBrightness.exe")
        self.assertEqual(asset["browser_download_url"], "https://example.com/app.exe")

    def test_parse_release_returns_update_metadata(self):
        release = {
            "tag_name": "v1.0.3",
            "html_url": "https://github.com/KyanZhu/DynamicBrightness/releases/tag/v1.0.3",
            "name": "Dynamic Brightness 1.0.3",
            "body": "- Update checker",
            "assets": [
                {"name": "DynamicBrightness.exe", "browser_download_url": "https://example.com/app.exe"}
            ],
        }

        info = parse_release(release, "1.0.2")

        self.assertTrue(info.is_newer)
        self.assertEqual(info.version, "1.0.3")
        self.assertEqual(info.download_url, "https://example.com/app.exe")

    def test_downloads_dir_falls_back_when_home_downloads_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            downloads = get_downloads_dir(home_dir=temp_dir)

            self.assertEqual(downloads, temp_dir)
            self.assertTrue(os.path.isdir(downloads))


if __name__ == "__main__":
    unittest.main()
