import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from ktemata_reader.update import Updater


REPOSITORY = "example/ktemata-reader"
WHEEL_NAME = "ktemata_reader-0.2.0-py3-none-any.whl"
WHEEL_URL = f"https://github.com/{REPOSITORY}/releases/download/v0.2.0/{WHEEL_NAME}"


class FakeResponse:
    def __init__(self, body):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        self.body = body
        self.position = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, size=-1):
        if size is None or size < 0:
            size = len(self.body) - self.position
        start = self.position
        self.position = min(len(self.body), self.position + size)
        return self.body[start : self.position]


def release(tag="v0.2.0", assets=None):
    if assets is None:
        assets = [
            {
                "name": "source.tar.gz",
                "browser_download_url": "https://example.invalid/source.tar.gz",
            },
            {"name": WHEEL_NAME, "browser_download_url": WHEEL_URL},
        ]
    return {"tag_name": tag, "assets": assets}


@patch("ktemata_reader.update.subprocess.run")
@patch("ktemata_reader.update.request.urlopen")
class UpdaterTests(unittest.TestCase):
    def test_installs_newer_release_wheel(self, urlopen, run):
        urlopen.side_effect = [FakeResponse(release()), FakeResponse(b"wheel bytes")]
        run.return_value = subprocess.CompletedProcess([], 0, "", "")

        result = Updater("0.1.0", REPOSITORY).check_and_install()

        self.assertEqual(result, "0.2.0")
        self.assertEqual(urlopen.call_count, 2)
        release_request = urlopen.call_args_list[0].args[0]
        download_request = urlopen.call_args_list[1].args[0]
        self.assertEqual(
            release_request.full_url,
            f"https://api.github.com/repos/{REPOSITORY}/releases/latest",
        )
        self.assertEqual(release_request.get_header("User-agent"), "ktemata-reader-updater")
        self.assertEqual(download_request.full_url, WHEEL_URL)

        command = run.call_args.args[0]
        self.assertEqual(command[:5], [sys.executable, "-m", "pip", "install", "--upgrade"])
        self.assertEqual(len(command), 6)
        self.assertTrue(command[5].endswith(WHEEL_NAME))
        self.assertEqual(
            run.call_args.kwargs,
            {"check": True, "capture_output": True, "text": True},
        )
        self.assertFalse(Path(command[5]).exists(), "temporary wheel was not cleaned up")

    def test_returns_none_for_current_or_older_semantic_versions(self, urlopen, run):
        cases = [
            ("0.1.0", "v0.1.0"),
            ("0.2.0", "v0.1.9"),
            ("1.0.0", "v1.0.0-rc.1"),
            ("1.0.0+local", "v1.0.0+release"),
        ]
        for current, latest in cases:
            with self.subTest(current=current, latest=latest):
                urlopen.reset_mock()
                run.reset_mock()
                urlopen.side_effect = [FakeResponse(release(tag=latest, assets=[]))]
                self.assertIsNone(Updater(current, REPOSITORY).check_and_install())
                run.assert_not_called()

    def test_installs_stable_release_after_prerelease(self, urlopen, run):
        payload = release(
            tag="v1.0.0",
            assets=[
                {
                    "name": "ktemata_reader-1.0.0-py3-none-any.whl",
                    "browser_download_url": WHEEL_URL,
                }
            ],
        )
        urlopen.side_effect = [FakeResponse(payload), FakeResponse(b"wheel")]
        run.return_value = subprocess.CompletedProcess([], 0, "", "")

        self.assertEqual(Updater("1.0.0-rc.1", REPOSITORY).check_and_install(), "1.0.0")
        run.assert_called_once()

    def test_network_failure_has_useful_error(self, urlopen, run):
        urlopen.side_effect = URLError("offline")

        with self.assertRaisesRegex(RuntimeError, "latest GitHub release.*offline"):
            Updater("0.1.0", REPOSITORY).check_and_install()
        run.assert_not_called()

    def test_newer_release_without_wheel_fails_before_pip(self, urlopen, run):
        urlopen.return_value = FakeResponse(release(assets=[]))

        with self.assertRaisesRegex(RuntimeError, "0.2.0.*no downloadable wheel"):
            Updater("0.1.0", REPOSITORY).check_and_install()
        run.assert_not_called()

    def test_download_failure_does_not_run_pip(self, urlopen, run):
        urlopen.side_effect = [FakeResponse(release()), URLError("connection reset")]

        with self.assertRaisesRegex(RuntimeError, "download.*connection reset"):
            Updater("0.1.0", REPOSITORY).check_and_install()
        run.assert_not_called()

    def test_pip_failure_is_reported(self, urlopen, run):
        urlopen.side_effect = [FakeResponse(release()), FakeResponse(b"wheel")]
        run.side_effect = subprocess.CalledProcessError(
            1, ["pip"], stderr="permission denied"
        )

        with self.assertRaisesRegex(RuntimeError, "pip.*permission denied"):
            Updater("0.1.0", REPOSITORY).check_and_install()

    def test_invalid_release_version_is_reported(self, urlopen, run):
        urlopen.return_value = FakeResponse(release(tag="version-two", assets=[]))

        with self.assertRaisesRegex(RuntimeError, "Invalid latest release version"):
            Updater("0.1.0", REPOSITORY).check_and_install()
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
