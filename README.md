\* Currently unstable \*

# OneDrive Data Exporter

Save your work or school OneDrive before your account is deleted, for example after you graduate.

| Script | Downloads | Saves to |
| --- | --- | --- |
| `download_my_drive.py` | Your own OneDrive | `My_Drive/` |
| `download_shared_with_me.py` | Files shared with you that SharePoint search can find | `Shared_with_me/` |

**Start early.** Large drives take hours, and you can't count on access after your account's end date.

The scripts sign in with your browser's cookies, so you don't need an app registration or administrator approval. They only read from OneDrive. They are for work and school accounts (`…-my.sharepoint.com`), not personal Microsoft accounts. Your organization may have rules about this, or block it.

## Setup

1. Install **Python 3.9 or newer**. There are no other packages to install.
2. Download this repository and open a terminal in its folder.
3. In your browser, sign in to OneDrive and open your files. The address should contain `-my.sharepoint.com`.
4. Export your cookies in **Netscape `cookies.txt` format** and save the file in this folder as `cookies.txt`. This usually needs a browser extension. An extension that exports cookies can read your sign-ins, so only install one you trust, and remove it afterwards.

> [!WARNING]
> **Treat `cookies.txt` like a password.** Anyone who has it may be able to use your account. An export of all cookies also includes other websites. Don't share or commit it. When you finish, delete it and sign out.
>
> The scripts only send the `FedAuth` and `rtFa` cookies, and only to `sharepoint.com` addresses. This repository's `.gitignore` excludes files named like `*cookies*.txt`.

## Download your own drive

On Windows, use `python` instead of `python3`.

```sh
python3 download_my_drive.py --list-only    # preview the files and total size
python3 download_my_drive.py                # download them
```

Check that you have enough free disk space for the total. To save somewhere else, such as an external drive, add a folder:

```sh
python3 download_my_drive.py "/path/to/backup/My_Drive"
```

## Download files shared with you

```sh
python3 download_shared_with_me.py --list-only
python3 download_shared_with_me.py
```

> [!IMPORTANT]
> **This will probably not get everything.** It uses SharePoint search to find items whose sharing details include your sign-in name, and it opens any shared folders. Items shared by link or through a group may be missed. **Compare the results with the Shared page in OneDrive, and download anything missing in your browser while you still can.**

- Shared folders can be very large, so check the preview first.
- To search for another name too, such as your last name, add `--also-search "Lastname"`. This can include things that were not shared with you directly.
- If the preview finds nothing, try `--user` with your sign-in name (the part before `@`).
- Files on team sites (`/sites/…` or `/teams/…`) may fail with `401 Unauthorized`. Download those in your browser.
- You may find other people's private information. Only keep what you're allowed to keep.

## Options for both scripts

| Option | Effect |
| --- | --- |
| `--list-only` | Show what was found without downloading |
| `--first TEXT` | Download paths containing `TEXT` first, such as `--first Pictures`. Repeat it to set an order |
| `--skip TEXT` | Leave out paths containing `TEXT`. Can be repeated |
| `--workers N` | Number of simultaneous downloads (default 12). Lower it if you see `429` errors |
| `--cookies FILE` | Use a different cookie file |

Without `--first`, smaller files download first, so that as many files as possible are saved if time runs out. **If particular files matter most, name them with `--first`.**

## If something goes wrong

**It is safe to stop (Ctrl+C) and run the same command again.** Finished files are skipped if their size matches, and large files resume. While a file is unfinished, you may see `.partial` and `.state` files next to it. Leave them alone.

- **Cookies rejected, or sign-in stopped working:** sign in again, export a new `cookies.txt`, and re-run.
- **Network changed, or progress stalls:** wait a minute. If nothing moves, press Ctrl+C and run it again.
- **Computer goes to sleep:** keep it plugged in, online and open. On a Mac, put `caffeinate -i` before the command to prevent idle sleep.
- **Windows path too long:** use a short output folder, such as `C:\od`.

## Check your backup

Do this **while you still have access**:

1. Read `failed.txt` in the output folder, if there is one.
2. Open some files, including your most important ones. The scripts check sizes, not contents.
3. Check OneDrive in your browser for anything that may not be covered, such as OneNote notebooks, Personal Vault, the recycle bin and shortcuts to other people's folders.
4. Keep a second copy somewhere else, such as an external drive.

Version history, comments and sharing settings are not saved. Email and other Microsoft 365 data are not covered.

> [!NOTE]
> **Why not use "Download" in the browser or Microsoft Graph?** For one large drive, a single browser zip download stopped early and left a broken file. Graph Explorer required administrator approval at that school for access to shared files, and Microsoft has [deprecated the `sharedWithMe` API](https://learn.microsoft.com/en-us/graph/api/drive-sharedwithme).

If you save downloads inside this folder under a different name, don't commit them.
