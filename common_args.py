"""Command-line options shared by both scripts."""
import argparse


def parser(description, default_out):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("out", nargs="?", default=default_out, help="output folder (default: %(default)s)")
    p.add_argument("--cookies", default="cookies.txt", help="cookie file (default: %(default)s)")
    p.add_argument("--list-only", action="store_true", help="show what was found, without downloading")
    p.add_argument("--first", action="append", default=[], metavar="TEXT",
                   help="download paths containing TEXT first (can be repeated)")
    p.add_argument("--skip", action="append", default=[], metavar="TEXT",
                   help="leave out paths containing TEXT (can be repeated)")
    p.add_argument("--workers", type=int, default=12, choices=range(1, 33), metavar="N",
                   help="simultaneous downloads, 1-32 (default: %(default)s)")
    return p


def select(files, first, skip):
    """Apply --skip and --first. Otherwise smaller files go first, to save as many as possible."""
    kept = [f for f in files if not any(s.lower() in f.path.lower() for s in skip)]

    def priority(file):
        matches = [i for i, text in enumerate(first) if text.lower() in file.path.lower()]
        return (matches[0] if matches else len(first)), file.size, file.path

    return sorted(kept, key=priority)
