"""Parallel, resumable downloads from SharePoint."""
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.parse

from sharepoint import NETWORK_ERRORS

CHUNK = 12_000_000  # large files are fetched in pieces of this size
ATTEMPTS = 8


class File:
    def __init__(self, host, site, path, size, dest):
        self.host, self.site, self.path, self.size, self.dest = host, site, path, size, dest
        self.url = (f"https://{host}{urllib.parse.quote(site)}/_layouts/15/download.aspx"
                    f"?SourceUrl={urllib.parse.quote(path, safe='')}")
        self.chunks = max(1, -(-size // CHUNK))
        self.partial = dest + ".partial"  # unfinished data
        self.state = dest + ".state"      # which pieces of it are complete
        self.done = set()
        self.failed = False


def local_path(out, *parts):
    """Join server-supplied names below `out`, refusing anything that would escape it."""
    root = os.path.abspath(out)
    path = os.path.abspath(os.path.join(root, *parts))
    if not path.startswith(root + os.sep):
        raise ValueError(f"unsafe file name: {'/'.join(parts)}")
    return path


def is_complete(file):
    return os.path.isfile(file.dest) and os.path.getsize(file.dest) == file.size


class Downloader:
    def __init__(self, session, workers):
        self.session = session
        self.workers = workers
        self.problems = []
        self.lock = threading.Lock()
        self.received = 0
        self.signed_out = False

    def _prepare(self, file):
        """Pick up the pieces saved by an earlier run, if they still match."""
        try:
            with open(file.state, encoding="utf-8") as f:
                saved = json.load(f)
            if (saved["size"], saved["chunk"]) == (file.size, CHUNK) and os.path.exists(file.partial):
                file.done = set(saved["done"])
        except (OSError, ValueError, KeyError):
            pass

    def _fetch(self, file, index):
        start = index * CHUNK
        length = min(CHUNK, file.size - start)
        split = file.chunks > 1
        headers = {"Range": f"bytes={start}-{start + length - 1}"} if split else {}
        with self.session.open(file.url, headers) as response:
            if split:
                expected_range = f"bytes {start}-{start + length - 1}/{file.size}"
                if response.status != 206 or response.headers.get("Content-Range") != expected_range:
                    raise OSError("unexpected reply to a partial request (did the file change?)")
                expected = length
            else:
                is_html = "text/html" in (response.headers.get("Content-Type") or "")
                if is_html and not file.path.lower().endswith((".htm", ".html", ".aspx")):
                    raise OSError("received a web page instead of the file")
                header = response.headers.get("Content-Length")
                expected = int(header) if header is not None else file.size
            with self.lock:
                os.makedirs(os.path.dirname(file.dest), exist_ok=True)
                open(file.partial, "ab").close()
            got = 0
            with open(file.partial, "r+b") as f:
                f.seek(start)
                while True:
                    data = response.read(1 << 17)
                    if not data:
                        break
                    f.write(data)
                    got += len(data)
                    with self.lock:
                        self.received += len(data)
                if not split:
                    f.truncate(got)
        if got != expected:
            raise OSError(f"incomplete download ({got} of {expected} bytes)")
        with self.lock:
            file.done.add(index)
            if len(file.done) == file.chunks:
                os.replace(file.partial, file.dest)
                if os.path.exists(file.state):
                    os.remove(file.state)
                if not split and got != file.size:
                    self.problems.append(f"SIZE DIFFERS (saved, please check it): {file.path} "
                                         f"is listed as {file.size} bytes, received {got}")
            else:
                with open(file.state + ".tmp", "w", encoding="utf-8") as f:
                    json.dump({"size": file.size, "chunk": CHUNK, "done": sorted(file.done)}, f)
                os.replace(file.state + ".tmp", file.state)

    def _fetch_with_retries(self, file, index):
        for attempt in range(ATTEMPTS):
            wait = min(2 ** attempt, 30)
            try:
                self._fetch(file, index)
                return
            except urllib.error.HTTPError as e:
                error = e
                if e.code in (401, 403, 404) and attempt:
                    # A rejection from your own OneDrive host means the cookies stopped working.
                    if e.code == 401 and file.host == self.session.host:
                        self.signed_out = True
                    break
                retry_after = e.headers.get("Retry-After") or ""
                if retry_after.isdigit():
                    wait = int(retry_after)
            except NETWORK_ERRORS as e:
                error = e
            if attempt < ATTEMPTS - 1:
                time.sleep(wait)
        with self.lock:
            if not file.failed:
                file.failed = True
                self.problems.append(f"FAILED: {file.path} ({error})")

    def _work(self, tasks):
        while True:
            try:
                file, index = tasks.get_nowait()
            except queue.Empty:
                return
            if file.failed or self.signed_out:
                continue
            try:
                self._fetch_with_retries(file, index)
            except Exception as e:  # e.g. disk full; keep the other downloads going
                with self.lock:
                    file.failed = True
                    self.problems.append(f"FAILED: {file.path} ({e})")

    def run(self, files):
        """Download files in the order given. Finished files are skipped."""
        tasks = queue.Queue()
        pending = [f for f in files if not is_complete(f)]
        print(f"{len(files) - len(pending)} file(s) already downloaded, {len(pending)} to go "
              f"({sum(f.size for f in pending) / 1e9:.2f} GB)", flush=True)
        for file in pending:
            self._prepare(file)
            for index in range(file.chunks):
                if index not in file.done:
                    tasks.put((file, index))
        threads = [threading.Thread(target=self._work, args=(tasks,), daemon=True)
                   for _ in range(self.workers)]
        for thread in threads:
            thread.start()
        last_bytes, last_time = 0, time.time()
        while any(t.is_alive() for t in threads):
            for _ in range(20):
                if not any(t.is_alive() for t in threads):
                    break
                time.sleep(0.5)
            now = time.time()
            with self.lock:
                speed = (self.received - last_bytes) / max(now - last_time, 0.001)
                finished = sum(len(f.done) == f.chunks for f in pending)
                saved = sum(min(len(f.done) * CHUNK, f.size) for f in pending)
                last_bytes, last_time = self.received, now
            total = sum(f.size for f in pending)
            left = max(total - saved, 0)
            eta = f", about {left / speed / 60:.0f} min left" if speed > 1000 and left else ""
            print(f"{time.strftime('%H:%M:%S')}  {finished}/{len(pending)} files  "
                  f"{saved / 1e9:.2f}/{total / 1e9:.2f} GB  {speed / 1e6:.1f} MB/s{eta}  "
                  f"problems: {len(self.problems)}", flush=True)

    def report(self, out, files):
        """Check what is on disk, write failed.txt, and return an exit code."""
        missing = [f for f in files if not os.path.isfile(f.dest)]
        reported = "\n".join(self.problems)
        lines = self.problems + [f"MISSING: {f.path}" for f in missing if f.path not in reported]
        path = os.path.join(out, "failed.txt")
        if lines:
            os.makedirs(out, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        elif os.path.exists(path):
            os.remove(path)
        print(f"\nSaved {len(files) - len(missing)} of {len(files)} listed files.")
        if self.signed_out:
            print("Your sign-in stopped working. Export a new cookies.txt and run this again.")
        if lines:
            print(f"There are {len(lines)} problem(s). See {path}")
        return 1 if lines else 0
