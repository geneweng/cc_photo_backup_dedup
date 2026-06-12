# Darkroom — photo backup

A local web app that backs up photos from one folder to an existing folder,
copying **only photo files** (jpg, png, gif, heic, webp, tiff, avif, and raw
formats like cr2/nef/arw/dng). Everything else — documents, videos, clutter —
stays behind.

## Run

```sh
python3 server.py
```

Then open **http://127.0.0.1:8743** in your browser. No dependencies — Python
standard library only.

## How it works

1. **Choose folders** — pick a source and an existing destination, by typing a
   path or with the built-in folder browser.
2. **Scan** — the app walks the source, finds every photo, and compares each
   against the destination (same relative path + same size = already backed
   up).
3. **Copy** — only new photos are copied, preserving the subfolder structure,
   with a live progress bar.

Safety guarantees:

- Nothing is ever deleted or overwritten. A photo whose name already exists in
  the destination but differs in size is saved alongside as `name (1).jpg`.
- Photos already backed up are skipped, so re-running a backup is cheap.
- The server binds to `127.0.0.1` only — nothing is exposed to the network.
- Hidden files and folders (dotfiles) are ignored.
