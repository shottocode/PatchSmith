"""PatchSmith's page on GitHub (github.py): newer version, form to tell how a game went, download links.

Usage: python -I test/test_github.py <test_folder_that_does_not_exist>
- comparison of the versions (0.10 is newer than 0.9, damaged numbers never are);
- the latest version, asked to a fake GitHub on this PC: the right answer, answers that are not a version, errors, no
  connection; with PATCHSMITH_UPDATES=0 nothing is asked, and nothing about the user is in the request;
- the zip of the latest release for "Update": only the right name, from PatchSmith's page, with size and SHA-256;
- the address of the form: the fields it fills in are those of .github/ISSUE_TEMPLATE/4-result.yml;
- README, LEGGIMI and CHANGELOG are about the current version, with the right link to its zip.
"""
import http.server
import json
import os
import re
import sys
import threading
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from patchsmith import __version__, github  # noqa: E402

OUTCOMES = []
ANSWER = {"status": 200, "body": b"{}"}  # what the fake GitHub answers
REQUESTS = []  # (path, headers) received


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


class FakeGitHub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - name required by http.server
        REQUESTS.append((self.path, dict(self.headers)))
        self.send_response(ANSWER["status"])
        self.send_header("Content-Length", str(len(ANSWER["body"])))
        self.end_headers()
        self.wfile.write(ANSWER["body"])

    def log_message(self, *_a):
        pass


def test_versions():
    newer = [("0.3.0", "0.2.0"), ("v0.2.1", "0.2.0"), ("0.10", "0.9.5"), ("1.0", "0.99.99"), ("0.2.0.1", "0.2.0")]
    not_newer = [("0.2.0", "0.2.0"), ("v0.2", "0.2.0"), ("0.1.9", "0.2.0"), ("", "0.2.0"), (None, "0.2.0"),
                 (3, "0.2.0"), ("0.3.0-beta", "0.2.0"), ("latest", "0.2.0"), ("0.3.0", None)]
    check("versions: only a higher number is newer; damaged ones never are",
          all(github.is_newer(a, b) for a, b in newer) and not any(github.is_newer(a, b) for a, b in not_newer))
    check("versions: the current one is a valid number and is not newer than itself",
          github.numbers(__version__) and not github.is_newer(__version__))


def test_latest():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeGitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real, before = github.LATEST_API, os.environ.pop("PATCHSMITH_UPDATES", None)
    github.LATEST_API = "http://127.0.0.1:%d/latest" % server.server_port

    def ask(body, status=200):
        ANSWER.update(status=status, body=body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"))
        return github.latest_version(timeout=5)

    try:
        check("latest version: the number of the release, without the v", ask({"tag_name": "v9.8.7"}) == "9.8.7")
        wrong = [ask({"tag_name": "nightly"}), ask({"tag_name": None}), ask({}), ask([1, 2]), ask(b"<html>"),
                 ask(b"\xff\xfe"), ask({"message": "rate limit"}, 403), ask({"message": "Not Found"}, 404),
                 ask({"tag_name": "v9.8.7"}, 500)]
        check("latest version: no answer to trust, no version (%s)" % wrong, wrong == [None] * len(wrong))
        zip_, sha = "PatchSmith-9.8.7-windows.zip", "a" * 64
        good = {"name": zip_, "size": 1000, "digest": "sha256:" + sha,
                "browser_download_url": github.DOWNLOADS + "v9.8.7/" + zip_}
        ask({"tag_name": "v9.8.7", "assets": [dict(good, name="other.zip"), good]})
        check("latest release: address, size and SHA-256 of its zip", github.latest_release(timeout=5) == {
            "version": "9.8.7", "url": good["browser_download_url"], "size": 1000, "sha256": sha})
        refused = []
        for change in ({"name": "PatchSmith-9.8.6-windows.zip"}, {"digest": None}, {"digest": "md5:123"},
                       {"digest": "sha256:" + "A" * 64}, {"size": 0}, {"size": "1000"}, {"size": 10 ** 12},
                       {"browser_download_url": "https://example.com/" + zip_},
                       {"browser_download_url": "http://github.com/shottocode/PatchSmith/releases/download/" + zip_}):
            ask({"tag_name": "v9.8.7", "assets": [dict(good, **change), None]})
            release = github.latest_release(timeout=5)
            if release != {"version": "9.8.7", "url": None, "size": None, "sha256": None}:
                refused.append(change)
        check("latest release: another zip, another site or no fingerprint: nothing to download (%s)" % refused,
              not refused)
        headers = {k.lower(): v for k, v in REQUESTS[0][1].items()}
        check("the request says nothing about the user or the PC (%s)" % sorted(headers),
              headers.get("user-agent") == "PatchSmith" and REQUESTS[0][0] == "/latest"
              and set(headers) <= {"user-agent", "host", "accept-encoding", "connection"})
        asked = len(REQUESTS)
        os.environ["PATCHSMITH_UPDATES"] = "0"
        off = ask({"tag_name": "v9.8.7"})
        del os.environ["PATCHSMITH_UPDATES"]
        check("PATCHSMITH_UPDATES=0: nothing is asked", off is None and len(REQUESTS) == asked)
    finally:
        server.shutdown()
        server.server_close()
        if before is not None:
            os.environ["PATCHSMITH_UPDATES"] = before
    # (the server is closed: nobody answers at that address)
    os.environ.pop("PATCHSMITH_UPDATES", None)
    try:
        check("no connection: no version and no error", github.latest_version(timeout=5) is None)
    finally:
        github.LATEST_API = real
        if before is not None:
            os.environ["PATCHSMITH_UPDATES"] = before


def test_form():
    address = github.result_page("Pippo & Co. 100% #1", "unity", "English -> Italian")
    parts = urllib.parse.urlsplit(address)
    fields = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
    check("form: address of a new issue with the fields filled in, also with special characters in the name",
          address.startswith(github.REPOSITORY + "/issues/new?") and not parts.fragment and fields == {
              "template": "4-result.yml", "title": "Result: Pippo & Co. 100% #1", "game": "Pippo & Co. 100% #1",
              "engine": "unity", "languages": "English -> Italian", "version": __version__})
    check("form: without the game's data only the version is filled in",
          set(urllib.parse.parse_qs(urllib.parse.urlsplit(github.result_page()).query)) == {"template", "version"})
    path = os.path.join(ROOT, ".github", "ISSUE_TEMPLATE", github.RESULT_FORM)
    with open(path, encoding="utf-8") as f:
        ids = set(re.findall(r"^    id: (\w+)\s*$", f.read(), re.M))
    check("form: the fields filled in are in the form (%s)" % ", ".join(sorted(ids)),
          set(fields) - {"template", "title"} <= ids)


def test_documents():
    link = "%s/releases/download/v%s/PatchSmith-%s-windows.zip" % (github.REPOSITORY, __version__, __version__)
    for name in ("README.md", "LEGGIMI.md"):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            text = f.read()
        zips = set(re.findall(r"PatchSmith-(\d[\d.]*)-windows\.zip", text))
        check("%s: title and link to the zip of version %s (%s)" % (name, __version__, sorted(zips)),
              text.startswith("# PatchSmith (v%s)" % __version__) and link in text and zips == {__version__})
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
        versions = re.findall(r"^## (\d[\d.]*)", f.read(), re.M)
    check("CHANGELOG: the first version is the current one (%s)" % versions,
          versions and versions[0] == __version__ and versions == sorted(versions, key=github.numbers, reverse=True))


def main(base):
    os.makedirs(base, exist_ok=True)
    test_versions()
    test_latest()
    test_form()
    test_documents()
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d of %d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
