#!/usr/bin/env python3
"""Download files that other people have shared with you. See README.md.

Usage: python3 download_shared_with_me.py [output_folder] [options]

Microsoft is retiring the "sharedWithMe" API (it stops returning data after
November 2026), so there are three ways to find files:
  --source list     the sharedWithMe API
  --source search   Microsoft Search (work and school accounts only)
  --links FILE      sharing links that you paste into a text file, one per line
The default, --source auto, uses "list" and switches to "search" if "list"
fails or returns nothing.
"""
import argparse
import base64
import os
import re
import urllib.error
import urllib.parse

from graph_common import GRAPH, NETWORK_ERRORS, Downloader, get_token, safe


def owner_of(item):
    for source in (item.get("shared") or {}).get("owner"), item.get("createdBy"):
        name = ((source or {}).get("user") or {}).get("displayName")
        if name:
            return name
    return "unknown_owner"


def download_shared_item(dl, item):
    """Download one shared file or folder, grouped by owner."""
    remote = item.get("remoteItem") or item
    drive_id = (remote.get("parentReference") or {}).get("driveId")
    item_id = remote.get("id")
    name = remote.get("name") or item.get("name")
    if not drive_id or not item_id:
        dl.fail(name or "unnamed", "missing drive or item id")
        return
    base = os.path.join(dl.out, safe(owner_of(remote)))
    if "folder" in remote:
        dl.walk_folder(drive_id, item_id, dl.path_for(base, name, item_id))
    else:
        dl.download_file(drive_id, item_id, name, base)


def from_list(dl, list_only):
    items = list(dl.pages(f"{GRAPH}/me/drive/sharedWithMe?allowexternal=true"))
    # A fixed order keeps the names of same-named items stable between runs.
    items.sort(key=lambda i: (i.get("remoteItem") or i).get("id") or "")
    if not items:
        return False
    print(f"sharedWithMe returned {len(items)} top-level item(s).")
    print("The API is being retired, so this may be incomplete. Compare it with the Shared page "
          "in OneDrive on the web.\n")
    for item in items:
        remote = item.get("remoteItem") or item
        if list_only:
            print(f"{owner_of(remote)}: {remote.get('name') or item.get('name')}")
        else:
            download_shared_item(dl, item)
    return True


def search_hits(dl):
    """Yield every file that Microsoft Search says you can access."""
    start, size = 0, 200
    while True:
        body = {"requests": [{"entityTypes": ["driveItem"],
                              "query": {"queryString": "isDocument=true"},
                              "from": start, "size": size}]}
        containers = dl.get_json(f"{GRAPH}/search/query", body)["value"][0]["hitsContainers"]
        hits = containers[0].get("hits", []) if containers else []
        yield from hits
        if not hits or not containers[0].get("moreResultsAvailable"):
            return
        start += len(hits)


def from_search(dl, list_only, include_sites):
    own_drive = dl.get_json(f"{GRAPH}/me/drive")["id"]
    found = {}
    for hit in search_hits(dl):
        resource = hit.get("resource") or {}
        drive_id = (resource.get("parentReference") or {}).get("driveId")
        item_id = resource.get("id") or hit.get("hitId")
        url = urllib.parse.unquote(resource.get("webUrl") or "")
        personal = re.search(r"-my\.sharepoint\.[a-z]+/(?:.*?/)?personal/([^/?]+)", url)
        if not drive_id or not item_id or drive_id == own_drive:
            continue
        if not personal and not include_sites:
            continue
        site = re.search(r"/(?:sites|teams)/([^/?]+)", url)
        group = personal.group(1) if personal else (site.group(1) if site else "other_sites")
        found[(drive_id, item_id)] = (group, resource.get("name"))

    print(f"Search found {len(found)} file(s) in "
          + ("other people's OneDrives and SharePoint sites." if include_sites
             else "other people's OneDrives."))
    print("Search shows what you can access, which is not exactly your Shared with me list.\n")
    for (drive_id, item_id), (group, name) in sorted(found.items()):
        if list_only:
            print(f"{group}: {name}")
            continue
        try:
            meta = dl.get_json(f"{GRAPH}/drives/{drive_id}/items/{item_id}")
        except (urllib.error.HTTPError,) + NETWORK_ERRORS as e:
            dl.fail(f"{group}/{name}", e)
            continue
        # Recreate the owner's folder structure when Graph tells us what it is.
        path = (meta.get("parentReference") or {}).get("path") or ""
        parents = urllib.parse.unquote(path.partition("root:")[2]).split("/")
        folder = os.path.join(dl.out, safe(group), *(safe(p) for p in parents if p))
        dl.download_file(drive_id, item_id, meta.get("name") or name, folder, meta)


def from_links(dl, links_file, list_only):
    with open(links_file, encoding="utf-8-sig") as f:
        links = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    for link in links:
        share_id = "u!" + base64.urlsafe_b64encode(link.encode("utf-8")).decode().rstrip("=")
        try:
            item = dl.get_json(f"{GRAPH}/shares/{share_id}/driveItem")
        except (urllib.error.HTTPError,) + NETWORK_ERRORS as e:
            dl.fail(link, e)
            continue
        if list_only:
            print(f"{owner_of(item)}: {item.get('name')}")
        else:
            download_shared_item(dl, item)


def main():
    parser = argparse.ArgumentParser(description="Download files shared with you in OneDrive.")
    parser.add_argument("out", nargs="?", default="Shared_with_me", help="output folder")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--source", choices=("auto", "list", "search"), default="auto",
                     help="how to find shared files (default: auto)")
    how.add_argument("--links", metavar="FILE", help="download the sharing links in this file")
    parser.add_argument("--list-only", action="store_true",
                        help="show what was found without downloading")
    parser.add_argument("--include-sites", action="store_true",
                        help="with search, also include SharePoint and Teams site files")
    args = parser.parse_args()

    dl = Downloader(get_token(), args.out)
    try:
        if args.links:
            from_links(dl, args.links, args.list_only)
            return
        if args.source != "search":
            try:
                if from_list(dl, args.list_only):
                    return
                print("sharedWithMe returned nothing.")
            except (urllib.error.HTTPError,) + NETWORK_ERRORS as e:
                if args.source == "list":
                    raise
                print("sharedWithMe failed:", e)
            if args.source == "list":
                return
            print("Switching to Microsoft Search.\n")
        try:
            from_search(dl, args.list_only, args.include_sites)
        except urllib.error.HTTPError as e:
            dl.fail("Microsoft Search", f"{e} (it does not work with personal accounts; "
                                        "try --links instead)")
    finally:
        dl.finish()


if __name__ == "__main__":
    main()
