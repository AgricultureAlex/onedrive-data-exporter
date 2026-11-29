#!/usr/bin/env python3
"""Download files that other people shared with you. See README.md.

Usage: python3 download_shared_with_me.py [output_folder] [options]

SharePoint search is used to find items shared with your account by name. It
does NOT necessarily find everything on the "Shared" page in OneDrive.
"""
import sys
import urllib.parse

from common_args import parser, select
from downloader import Downloader, File, local_path
from sharepoint import Session


def search(session, query):
    start = 0
    while True:
        params = urllib.parse.urlencode({
            "querytext": f"'{query}'", "rowlimit": 500, "startrow": start,
            "trimduplicates": "false", "selectproperties": "'Path,IsDocument'"})
        result = session.get_json(session.api("", "search/query?" + params))
        relevant = (result.get("PrimaryQueryResult") or {}).get("RelevantResults")
        if not relevant:
            return
        rows = relevant["Table"]["Rows"]
        for row in rows:
            yield {cell["Key"]: cell["Value"] for cell in row["Cells"]}
        start += len(rows)
        if not rows or start >= relevant["TotalRows"]:
            return


class Finder:
    """Turns search results into a list of files, opening shared folders."""

    def __init__(self, session, out):
        self.session, self.out = session, out
        self.files = {}  # (host, path) -> File
        self.problems = []

    def add(self, host, site, path, size):
        # /personal/<owner>/Documents/... is saved as <owner>/Documents/...
        parts = path.strip("/").split("/")
        if parts[0].lower() in ("personal", "sites", "teams"):
            parts = parts[1:]
        self.files[(host, path)] = File(host, site, path, size, local_path(self.out, *parts))

    def walk(self, host, site, path):
        base = "web/GetFolderByServerRelativePath(decodedurl=@f)"
        try:
            files = list(self.session.values(self.session.api(
                site, base + "/Files?$select=ServerRelativeUrl,Length", path, host)))
            folders = list(self.session.values(self.session.api(
                site, base + "/Folders?$select=ServerRelativeUrl,Name", path, host)))
        except Exception as e:
            self.problems.append(f"FAILED to open folder: {path} ({e})")
            return
        print(f"folder: {path} ({len(files)} files, {len(folders)} subfolders)", flush=True)
        for file in files:
            self.add(host, site, file["ServerRelativeUrl"], int(file["Length"]))
        for folder in folders:
            if folder["Name"] != "Forms":  # SharePoint's internal pages
                self.walk(host, site, folder["ServerRelativeUrl"])

    def resolve(self, url, is_document):
        """Handle one result: a file, a folder, or a "DispForm.aspx?ID=n" placeholder."""
        parts = urllib.parse.urlsplit(url)
        host, path = parts.netloc.lower(), urllib.parse.unquote(parts.path)
        site = "/".join(path.split("/")[:3])
        session = self.session
        if path.endswith("/DispForm.aspx"):
            item_id = int(urllib.parse.parse_qs(parts.query)["ID"][0])
            library = path[:path.index("/Forms/DispForm.aspx")]
            item = session.get_json(session.api(
                site, f"web/GetList(@f)/items({item_id})"
                      "?$select=FileRef,FSObjType,File/Length&$expand=File", library, host))
            if str(item["FSObjType"]) == "1":
                self.walk(host, site, item["FileRef"])
            else:
                self.add(host, site, item["FileRef"], int(item["File"]["Length"]))
        elif is_document:
            # "#" is part of a file name here, not a URL fragment.
            path = urllib.parse.unquote(url.split(host, 1)[-1]) if "#" in url else path
            info = session.get_json(session.api(
                site, "web/GetFileByServerRelativePath(decodedurl=@f)?$select=Length", path, host))
            self.add(host, site, path, int(info["Length"]))
        else:
            self.walk(host, site, path)


def main():
    p = parser("Download files shared with you in OneDrive.", "Shared_with_me")
    p.add_argument("--user", metavar="ID",
                   help="your sign-in name without @domain (detected automatically)")
    p.add_argument("--also-search", action="append", default=[], metavar="NAME",
                   help="also match this name in sharing details, such as your last name; "
                        "this may include things not shared with you directly")
    args = p.parse_args()

    session = Session(args.cookies)
    my_site = session.my_site()
    user = args.user
    if not user:
        me = session.get_json(session.api(my_site, "web/currentuser?$select=Email,LoginName"))
        user = (me.get("Email") or me.get("LoginName", "").split("|")[-1]).split("@")[0]
    if not user:
        sys.exit("Could not detect your sign-in name. Pass it with --user.")

    results = {}
    for term in [user] + args.also_search:
        term = term.replace("'", "").replace('"', "")
        for row in search(session, f'SharedWithUsersOWSUSER:"{term}"'):
            results[row["Path"]] = str(row.get("IsDocument")).lower() == "true"
    mine = f"https://{session.host}{my_site}/".lower()
    results = {url: doc for url, doc in results.items()
               if not urllib.parse.unquote(url).lower().startswith(mine)}
    print(f"Search matched {len(results)} item(s) shared with '{user}'.\n")

    finder = Finder(session, args.out)
    for url, is_document in sorted(results.items()):
        try:
            finder.resolve(url, is_document)
        except Exception as e:
            finder.problems.append(f"FAILED to look up: {url} ({e})")

    files = select(list(finder.files.values()), args.first, args.skip)
    print(f"\n{len(files)} files, {sum(f.size for f in files) / 1e9:.2f} GB")
    print("This may not be everything. Compare it with the Shared page in OneDrive.")
    downloader = Downloader(session, args.workers)
    downloader.problems.extend(finder.problems)
    if args.list_only:
        for file in sorted(files, key=lambda f: f.path):
            print(f"{file.size / 1e6:10.1f} MB  {file.path}")
        for problem in finder.problems:
            print(problem)
        return 0
    downloader.run(files)
    return downloader.report(args.out, files)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run the same command again to resume.")
