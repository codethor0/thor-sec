"""Exercise the public inventory and three repository documents on loopback."""

from functools import partial
from http.client import HTTPConnection
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import json
import re

from site_audit import HTML_FILES, ROOT, CITATION_COLLECTION


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def public_paths():
    files = set(HTML_FILES)
    for name in ("styles.css", "robots.txt", "sitemap.xml", "feed.xml", ".well-known/security.txt"):
        files.add(Path(name))
    for asset in (ROOT / "assets").rglob("*"):
        if asset.is_file():
            files.add(asset.relative_to(ROOT))
    data = json.loads((ROOT / "scripts/research.json").read_text(encoding="utf-8"))
    names = [item["id"] for item in data["entries"] if item["kind"] == "paper"]
    cases = json.loads((ROOT / "scripts/case_studies.json").read_text(encoding="utf-8"))
    files.update(Path("research") / f"{name}.html" for name in names)
    files.update(Path("case-studies") / f"{item['id']}.html" for item in cases["entries"])
    for name in [*names, CITATION_COLLECTION]:
        files.update(Path("citations") / f"{name}.{ext}" for ext in ("bib", "ris"))

    # Read the deployment inventory as data. Never run the deploy script in CI.
    script = (ROOT / "scripts/cloudflare-staging-deploy.sh").read_text(encoding="utf-8")
    lists = re.findall(r'^PAGES="([^"\n]+)"$', script, re.M)
    if len(lists) != 1:
        raise ValueError("Expected one deployment inventory")
    listed = lists[0].split()
    expected = {"/" if p == Path("index.html") else "/" + p.as_posix()
                for p in files if p != Path("404.html")}
    if set(listed) != expected or len(listed) != len(expected):
        raise ValueError("Deployment file list differs from public inventory")
    return files


def check_one(port, url, expected):
    client = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        client.request("GET", url)
        reply = client.getresponse()
        if reply.status != 200 or reply.read(len(expected) + 1) != expected:
            raise ValueError(f"HTTP {reply.status} or content mismatch for {url}")
    finally:
        client.close()


def main():
    files = public_paths()
    docs = {Path("LICENSE"), Path("SECURITY.md"), Path("README.md")}
    with TemporaryDirectory() as tmp:
        paths = sorted(files | docs)
        for path in paths:
            source = ROOT / path
            if (path.is_absolute() or ".." in path.parts or source.resolve() != source
                    or not re.fullmatch(r"[A-Za-z0-9_./-]+", path.as_posix())):
                raise ValueError(f"Unsafe fixture path: {path}")
            data = source.read_bytes()
            if not data:
                raise ValueError(f"Empty file: {path}")
            target = Path(tmp) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        handler = partial(QuietHandler, directory=tmp)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for path in paths:
                    url = "/" if path == Path("index.html") else "/" + path.as_posix()
                    check_one(server.server_port, url, (ROOT / path).read_bytes())
            finally:
                server.shutdown()
                thread.join()
    print(f"Local HTTP matches: {len(files)} public files and {len(docs)} repository documents")


if __name__ == "__main__":
    main()
