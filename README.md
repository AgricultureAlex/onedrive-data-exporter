# OneDrive Data Exporter

Scripts to save your OneDrive files before your account is deleted, for example after you graduate.

| Script | Downloads | Saves to |
| --- | --- | --- |
| `download_my_drive.py` | Your own OneDrive | `My_Drive/` |
| `download_shared_with_me.py` | Files other people shared with you | `Shared_with_me/` |

> **Act soon.** Microsoft says the `sharedWithMe` API that lists shared files will
> [stop returning data after November 2026](https://learn.microsoft.com/en-us/graph/api/drive-sharedwithme).
> It may fail or return only some of your files. See [Missing shared files](#missing-shared-files).

## Setup

1. Install Python 3.8 or newer. There are no other packages to install.
2. Download this repository and open a terminal in its folder.
3. Get an access token:
   1. Sign in to [Graph Explorer](https://developer.microsoft.com/en-us/graph/graph-explorer) with the account you want to export.
   2. Run any query, such as `https://graph.microsoft.com/v1.0/me/drive`.
   3. Open **Modify permissions** and consent to `Files.Read.All`. This is needed for shared files; `Files.Read` is enough for your own drive. If your school requires admin approval, ask your IT department.
   4. Run the query again, then copy the token from the **Access token** tab.
4. Set the token in your terminal:

   ```sh
   export GRAPH_TOKEN="<token>"      # macOS / Linux
   $env:GRAPH_TOKEN="<token>"        # Windows PowerShell
   set GRAPH_TOKEN=<token>           # Windows Command Prompt (no quotes)
   ```

**The token gives access to your files.** Don't share it or commit it.

## Usage

On Windows, use `python` instead of `python3`.

```sh
python3 download_my_drive.py
python3 download_shared_with_me.py
```

To save somewhere else, such as an external drive, add a folder path:

```sh
python3 download_my_drive.py "/path/to/backup"
```

Tokens last about an hour. If yours expires, set a new one and run the same command again. Files already downloaded at the same size are skipped.

## Missing shared files

First, preview what the script finds without downloading it, and compare that with the **Shared** page in OneDrive on the web:

```sh
python3 download_shared_with_me.py --list-only
```

If files are missing, try these:

**Microsoft Search** (work and school accounts only). By default, the script switches to this only if `sharedWithMe` fails or returns nothing. A partial list does not trigger it, so you have to ask for it:

```sh
python3 download_shared_with_me.py Shared_search --source search --list-only
python3 download_shared_with_me.py Shared_search --source search
```

- Search finds files you can access, so it may include files nobody sent to you directly (such as organization-wide shares) and miss others. Check the preview first.
- It only includes other people's OneDrives. Add `--include-sites` for SharePoint and Teams files too. **This could be a very large download.**
- Using a separate folder (`Shared_search`) keeps these results apart. Folder names differ from the default method, so some files may be downloaded twice.

**Sharing links** (use this for anything still missing). Copy each file's or folder's link from OneDrive or from the sharing email into `links.txt`, one per line, then run:

```sh
python3 download_shared_with_me.py --links links.txt
```

## Check your download

Do this **before your account is deleted**:

- Read `failed.txt` in the output folder, if there is one. It lists what could not be downloaded.
- Open a few files and compare folders with OneDrive on the web.
- Download these by hand if you need them:
  - OneNote notebooks.
  - Files whose owner or administrator has blocked downloading.
  - Anything in your Personal Vault.
- Shortcuts to shared folders ("Add to My files") are not downloaded by `download_my_drive.py`. Check that the shared script got them.
- Version history, comments, and sharing settings are not exported. Email and other Microsoft 365 data are not covered.

On Windows, very long folder paths can fail. Use a short output path such as `C:\od`.
