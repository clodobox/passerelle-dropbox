# Passerelle for Dropbox

[Version française](README.fr.md)

A simple graphical application to use Dropbox on Linux without ever opening a terminal. It is powered by [rclone](https://rclone.org), which is included in the package.

![My files](docs/files-en.png)

## What it does

- **My files:** browse, upload (drag and drop works), download, rename, delete, create share links.
- **One Dropbox folder:** your whole Dropbox appears in the file manager. Files are streamed, which means downloaded only when you open them.
- **Offline folders:** the folders you choose are fully kept on the computer and synced both ways. They stay in their place in the Dropbox folder, marked with an arrow, and work without Internet.
- **Tray icon:** shows whether everything is up to date, syncing, or needs attention.
- **Folder copies:** copy a folder to or from Dropbox, on demand or on a schedule. Copies never delete anything.
- **Disk space settings:** cache size and duration, free space to preserve, and what to do when space runs out.
- **English and French,** following the system language or chosen in the menu.

![On this computer](docs/computer-en.png)

## Install

1. Download the `.deb` file from the Releases page.
2. Double-click it and choose Install.
3. Open **Passerelle for Dropbox** and connect your account.

It needs a 64-bit PC (amd64) with Ubuntu 22.04, Debian 12, Linux Mint 21 or newer. The few dependencies (Python 3, GTK 3, FUSE, AppIndicator) are already present on most desktops.

## Status

The tests run against a simulated Dropbox (sign-in, transfers, streaming, sync conflicts, interrupted syncs, full disk). Use with a real Dropbox account has had little testing so far, so start with an unimportant folder: in offline folders, deletions also go to Dropbox.

## Good to know

- Accounts are stored in the usual rclone configuration (`~/.config/rclone/rclone.conf`). Anyone who can read this file can access the account.
- Offline files are stored in `~/.local/share/passerelle-dropbox/local` (this can be changed) and appear in the Dropbox folder as links. Uninstalling the application doesn't delete them.
- Plain GNOME, as on Debian, hides tray icons unless the AppIndicator extension is enabled. Ubuntu, KDE, Cinnamon and Xfce show them.
- If a newer rclone is installed on the system, the application uses that one.
- If more than half of an offline folder disappears on one side, syncing stops and asks you before deleting anything.

## Build

```sh
./build.sh        # downloads rclone, checks its SHA-256, writes dist/*.deb
sudo ./tests/run.sh
```

Creating a release on GitHub with a tag such as `v1.4.1` (or pushing that tag) builds the package, tests it and attaches it to the release.

## Add a language

Copy `src/lang/en.json` to `src/lang/<code>.json` (for example `de.json`), translate the values and set `_name`. The keys are the French texts used in the code. `python3 tests/test_langue.py` reports anything missing.

## License

[MIT](LICENSE). rclone is also under the MIT License. This is an independent project, not affiliated with Dropbox, Inc.
