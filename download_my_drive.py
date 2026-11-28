#!/usr/bin/env python3
"""Download all the files in your own OneDrive. See README.md.

Usage: python3 download_my_drive.py [output_folder]
"""
import argparse

from graph_common import GRAPH, Downloader, get_token


def main():
    parser = argparse.ArgumentParser(description="Download your own OneDrive.")
    parser.add_argument("out", nargs="?", default="My_Drive", help="output folder")
    args = parser.parse_args()

    dl = Downloader(get_token(), args.out)
    drive_id = dl.get_json(f"{GRAPH}/me/drive")["id"]
    root_id = dl.get_json(f"{GRAPH}/me/drive/root")["id"]
    try:
        dl.walk_folder(drive_id, root_id, args.out)
    finally:
        dl.finish()


if __name__ == "__main__":
    main()
