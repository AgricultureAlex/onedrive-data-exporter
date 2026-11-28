"""Shared helpers for the OneDrive download scripts. Standard library only."""
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

GRAPH = "https://graph.microsoft.com/v1.0"
RETRY_STATUS = (429, 500, 502, 503, 504)
NETWORK_ERRORS = (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError)
RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.IGNORECASE)


def get_token():
    token = os.environ.get("GRAPH_TOKEN", "").strip()
    if not token:
        sys.exit("Set the GRAPH_TOKEN environment variable first (see README.md).")
    return token


def safe(name, limit=120):
    """Turn a OneDrive name into one that is valid on Windows, macOS and Linux."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip(" .") or "unnamed"
    if RESERVED.match(name):
        name = "_" + name
    stem, ext = os.path.splitext(name)
    if len(ext) > 20:
        stem, ext = name, ""
    # Shorten the stem only, so the extension survives. The byte limit is for macOS/Linux.
    while len(stem + ext) > limit or len((stem + ext).encode("utf-8")) > 220:
        stem = stem[:-1]
    return stem + ext


def request(url, token=None, body=None, retries=5):
    """Open a URL, retrying throttling and temporary errors. Pass a token only for Graph URLs."""
    for attempt in range(retries):
        req = urllib.request.Request(url)
        if token:
            req.add_header("Authorization", "Bearer " + token)
        if body is not None:
            req.data = json.dumps(body).encode("utf-8")
            req.add_header("Content-Type", "application/json")
        last = attempt == retries - 1
        try:
            return urllib.request.urlopen(req, timeout=120)
        except urllib.error.HTTPError as e:
            if e.code == 401 and token:
                sys.exit("\nToken expired or invalid (they last about an hour). Get a new one and "
                         "re-run the same command. Finished files will be skipped.")
            if e.code not in RETRY_STATUS or last:
                raise
            try:
                wait = int(e.headers.get("Retry-After"))
            except (TypeError, ValueError):
                wait = 5
            time.sleep(wait + attempt)
        except NETWORK_ERRORS:
            if last:
                raise
            time.sleep(2 ** attempt)


class Downloader:
    def __init__(self, token, out):
        self.token = token
        self.out = out
        self.failed = []
        self.claimed = {}  # lower-cased local path -> item that owns it during this run

    def get_json(self, url, body=None):
        with request(url, self.token, body) as resp:
            return json.load(resp)

    def pages(self, url):
        while url:
            data = self.get_json(url)
            yield from data.get("value", [])
            url = data.get("@odata.nextLink")

    def path_for(self, folder, name, item_id):
        """Local path for an item. Different items with the same name get different paths."""
        name = safe(name)
        path = os.path.join(folder, name)
        if self.claimed.setdefault(path.lower(), item_id) != item_id:
            stem, ext = os.path.splitext(name)
            tag = hashlib.sha1(item_id.encode("utf-8")).hexdigest()[:8]
            path = os.path.join(folder, f"{stem} ({tag}){ext}")
            self.claimed[path.lower()] = item_id
        return path

    def fail(self, label, reason):
        print("FAILED ", label, "-", reason)
        self.failed.append(f"{label}\t{reason}")

    def download_file(self, drive_id, item_id, name, folder, meta=None):
        dest = self.path_for(folder, name, item_id)
        label = os.path.relpath(dest, self.out)
        try:
            for attempt in range(3):
                try:
                    # Fetched on every attempt because download URLs expire.
                    if meta is None:
                        meta = self.get_json(f"{GRAPH}/drives/{drive_id}/items/{item_id}")
                    self._save(meta, dest, label)
                    return
                except NETWORK_ERRORS:
                    if attempt == 2:
                        raise
                    meta = None
                    time.sleep(5)
        except Exception as e:
            self.fail(label, e)

    def _save(self, meta, dest, label):
        size = meta.get("size")
        if os.path.isfile(dest) and os.path.getsize(dest) == size:
            print("skip   ", label)
            return
        url = meta.get("@microsoft.graph.downloadUrl")
        if not url:
            if "package" in meta:
                raise RuntimeError("OneNote notebook or similar package; export it from the web")
            raise RuntimeError("no download URL (download may be blocked by the owner or admin)")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        received = 0
        # The download URL is pre-authenticated, so the token is deliberately not sent.
        with request(url) as resp, open(dest + ".part", "wb") as f:
            expected = resp.headers.get("Content-Length")
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                received += len(chunk)
        if expected is not None and received != int(expected):
            raise ConnectionError(f"incomplete download ({received} of {expected} bytes)")
        os.replace(dest + ".part", dest)
        print("ok     ", label)

    def walk_folder(self, drive_id, item_id, folder):
        """Download everything inside a folder into the local folder given."""
        try:
            os.makedirs(folder, exist_ok=True)
            url = f"{GRAPH}/drives/{drive_id}/items/{item_id}/children?$top=200"
            for child in self.pages(url):
                self.download_item(drive_id, child, folder)
        except Exception as e:
            self.fail(os.path.relpath(folder, self.out) + os.sep, e)

    def download_item(self, drive_id, item, folder):
        name = item.get("name")
        if "remoteItem" in item:
            # A shortcut ("Add to My files") to someone else's content.
            print("shortcut", name, "- not downloaded (it belongs to Shared with me)")
        elif "folder" in item:
            self.walk_folder(drive_id, item["id"], self.path_for(folder, name, item["id"]))
        else:
            self.download_file(drive_id, item["id"], name, folder)

    def finish(self):
        """Write failed.txt, or remove a stale one from an earlier run."""
        report = os.path.join(self.out, "failed.txt")
        if self.failed:
            os.makedirs(self.out, exist_ok=True)
            with open(report, "w", encoding="utf-8") as f:
                f.write("\n".join(self.failed) + "\n")
        elif os.path.exists(report):
            os.remove(report)
        print(f"\nDone. {len(self.failed)} item(s) failed"
              + (f" - see {report}" if self.failed else "."))
