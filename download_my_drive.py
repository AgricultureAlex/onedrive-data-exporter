#!/usr/bin/env python3
"""Download all the files in your own work or school OneDrive. See README.md.

Usage: python3 download_my_drive.py [output_folder] [options]
"""
import sys

from common_args import parser, select
from downloader import Downloader, File, local_path
from sharepoint import Session


def list_my_files(session, site, out):
    libraries = session.get_json(session.api(
        site, "web/lists?$select=Id,Title,BaseTemplate&$expand=RootFolder"
              "&$filter=BaseTemplate%20eq%20700"))["value"]  # 700 = the OneDrive library
    if not libraries:
        sys.exit("Could not find the document library in your OneDrive.")
    files = []
    for library in libraries:
        root = library["RootFolder"]["ServerRelativeUrl"]
        url = session.api(site, f"web/lists(guid'{library['Id']}')/items"
                                "?$select=FileRef,FSObjType,File/Length&$expand=File&$top=1000")
        for item in session.values(url):
            if str(item["FSObjType"]) == "1":  # a folder
                continue
            path = item["FileRef"]
            if not item.get("File"):
                print("not a downloadable file:", path)
                continue
            dest = local_path(out, *path[len(root):].strip("/").split("/"))
            files.append(File(session.host, site, path, int(item["File"]["Length"]), dest))
        print(f"listed {len(files)} files", flush=True)
    return files


def main():
    args = parser("Download your own OneDrive.", "My_Drive").parse_args()
    session = Session(args.cookies)
    site = session.my_site()
    print(f"OneDrive: https://{session.host}{site}")
    files = select(list_my_files(session, site, args.out), args.first, args.skip)
    print(f"{len(files)} files, {sum(f.size for f in files) / 1e9:.2f} GB")
    if args.list_only:
        for file in sorted(files, key=lambda f: f.path):
            print(f"{file.size / 1e6:10.1f} MB  {file.path}")
        return 0
    downloader = Downloader(session, args.workers)
    downloader.run(files)
    return downloader.report(args.out, files)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run the same command again to resume.")
