# NtemFetch

**Download faster. Never start over.**

NtemFetch (say en-TEM-fetch, from the Twi word *ntɛm*, quickly) is an open-source
internet download manager by Kelvin Aryee. No ads, no fake download
buttons, no 30-day trial popup. MIT licensed, so you can use it, change it,
share it, or build a product on top of it.

Built with Python's standard library only, so there is nothing to install
besides Python itself.

## What version 1 does

- **Multi-connection downloads** - splits a file into up to 16 segments and
  downloads them at the same time (the core IDM trick). Works when the
  server supports range requests, which most file hosts do.
- **Pause and resume** - partial segments are kept on disk, so pausing,
  closing the app, or losing your connection does not restart the file.
- **Queue** - add many links; each shows size, progress, speed and time left.
- **Speed limit** - cap total bandwidth in KB/s so downloads do not choke
  everything else on a shared connection.
- **Auto-sort folders** - Videos, Music, Images, Documents, Archives,
  Programs and Other, inside your chosen download folder.
- **Chrome companion** - right-click any link, video, audio or image in
  Chrome and choose "Download with NtemFetch".
- **Safe filenames, no overwriting** - duplicates become `file (1).zip`.
- **SHA-256 check** - optional, from the command line.
- **Retries** - each segment retries with backoff if the connection drops.
- **History** - completed downloads are logged to
  `~/.ntemfetch/history.json`.

## Run it on Windows

1. Install Python 3.10 or newer from python.org and tick
   **"Add python.exe to PATH"** during setup.
2. Unzip this folder.
3. Double-click **`run_windows.bat`**. That is it.

Or from a terminal:

```
python main.py                              # opens the app window
python main.py add https://example.com/file.zip --connections 8
python main.py add <url> --out D:\Downloads --speed-limit-kbps 500
python main.py add <url> --sha256 <expected-hash>
```

## Install the Chrome companion

1. Open the NtemFetch app first (it listens on 127.0.0.1:8765, your PC only).
2. In Chrome go to `chrome://extensions`, turn on **Developer mode**.
3. Click **Load unpacked** and choose the `browser-extension` folder.
4. Right-click any download link and choose
   **Download with NtemFetch**.

## Make a single .exe (no Python needed for other people)

Double-click **`build_windows_exe.bat`** on Windows. It installs PyInstaller
and produces `dist\NtemFetch.exe`.

If you put this project on GitHub, the included workflow
(`.github/workflows/build-windows.yml`) builds the .exe for you on every
push and lets you download it from the Actions tab. That is the easiest way
to share it with people who do not have Python.

## Honest limits of version 1

- It does not yet grab every download automatically the way IDM does;
  use the right-click menu, the extension popup, or paste the link.
- Streaming video (HLS/DASH playlists, most "watch online" players) is not
  supported yet. Direct file links (`.mp4`, `.zip`, `.pdf`, installers...)
  work.
- Links behind a login may fail, because the app does not carry your
  browser cookies yet.
- Only download content you have the right to download.

## Roadmap ideas

- Cookie import from Chrome for logged-in downloads
- HLS/DASH stream capture with ffmpeg merging
- Scheduler (download at night when data is cheaper)
- Download-complete sound and Windows toast notification
- Clipboard watcher that offers to grab copied links
- A proper installer and code signing

## Project layout

```
main.py                  entry point (GUI or CLI)
src/ntemfetch/engine.py        segmented download engine, pause/resume, limits
src/ntemfetch/gui.py           desktop window
src/ntemfetch/cli.py           terminal interface
src/ntemfetch/server.py        localhost bridge for the Chrome extension
browser-extension/       Chrome MV3 companion
tests/test_engine.py     tests with a local range-capable server
```

Run the tests with `python tests/test_engine.py`.

## License

MIT. See `LICENSE`. Copyright Kelvin Aryee.
