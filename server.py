#!/usr/bin/env python3
"""Darkroom — local photo backup web app.

Copies only photo files from a source folder into an existing destination
folder, preserving subfolder structure and skipping photos that are already
backed up. Standard library only; run with:  python3 server.py
"""

import json
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = 8743

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(ROOT, "static")

PHOTO_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp",
    ".heic", ".heif", ".avif", ".jxl",
    ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf",
    ".pef", ".srw", ".x3f",
}

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}

MAX_LISTED_FILES = 1000


def is_photo(filename):
    return os.path.splitext(filename)[1].lower() in PHOTO_EXTS


def classify(target, size):
    """Classify a source photo against its destination path.

    A photo counts as already backed up if the target (or one of the numbered
    copies a previous conflict produced) has the same size, so re-running a
    backup never copies the same photo twice.
    """
    if not os.path.exists(target):
        return "new"

    def same_size(path):
        try:
            return os.path.getsize(path) == size
        except OSError:
            return False

    if same_size(target):
        return "duplicate"
    stem, ext = os.path.splitext(target)
    n = 1
    while True:
        candidate = f"{stem} ({n}){ext}"
        if not os.path.exists(candidate):
            return "conflict"
        if same_size(candidate):
            return "duplicate"
        n += 1


def build_plan(source, dest):
    """Walk source for photos and classify each against the destination.

    Statuses: "new" (not in dest), "duplicate" (same relative path and size,
    skipped), "conflict" (same relative path, different size — copied under a
    numbered name so nothing is ever overwritten).
    """
    plan = []
    stats = {
        "photos": 0, "new": 0, "duplicate": 0, "conflict": 0,
        "new_bytes": 0, "total_bytes": 0,
    }
    for dirpath, dirnames, filenames in os.walk(source):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in sorted(filenames):
            if fn.startswith(".") or not is_photo(fn):
                continue
            src_path = os.path.join(dirpath, fn)
            try:
                size = os.path.getsize(src_path)
            except OSError:
                continue
            rel = os.path.relpath(src_path, source)
            target = os.path.join(dest, rel)
            status = classify(target, size)
            stats["photos"] += 1
            stats["total_bytes"] += size
            stats[status] += 1
            if status != "duplicate":
                stats["new_bytes"] += size
            plan.append({"rel": rel, "size": size, "status": status})
    return plan, stats


def unique_target(path):
    """Return a path that doesn't exist yet by appending ' (n)' to the stem."""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 1
    while True:
        candidate = f"{stem} ({n}){ext}"
        if not os.path.exists(candidate):
            return candidate
        n += 1


class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.state = "idle"  # idle | running | done | error
        self.total_files = 0
        self.total_bytes = 0
        self.done_files = 0
        self.done_bytes = 0
        self.skipped = 0
        self.conflicts = 0
        self.current = ""
        self.errors = []
        self.message = ""

    def snapshot(self):
        with self.lock:
            return {
                "state": self.state,
                "total_files": self.total_files,
                "total_bytes": self.total_bytes,
                "done_files": self.done_files,
                "done_bytes": self.done_bytes,
                "skipped": self.skipped,
                "conflicts": self.conflicts,
                "current": self.current,
                "errors": self.errors[-20:],
                "error_count": len(self.errors),
                "message": self.message,
            }


JOB = Job()


def run_copy(source, dest):
    plan, stats = build_plan(source, dest)
    to_copy = [f for f in plan if f["status"] != "duplicate"]
    with JOB.lock:
        JOB.total_files = len(to_copy)
        JOB.total_bytes = stats["new_bytes"]
        JOB.skipped = stats["duplicate"]

    for f in to_copy:
        src_path = os.path.join(source, f["rel"])
        target = os.path.join(dest, f["rel"])
        with JOB.lock:
            JOB.current = f["rel"]
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if f["status"] == "conflict":
                target = unique_target(target)
                with JOB.lock:
                    JOB.conflicts += 1
            shutil.copy2(src_path, target)
            with JOB.lock:
                JOB.done_files += 1
                JOB.done_bytes += f["size"]
        except OSError as exc:
            with JOB.lock:
                JOB.errors.append({"rel": f["rel"], "error": str(exc)})

    with JOB.lock:
        JOB.state = "done"
        JOB.current = ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}

    def serve_static(self, path):
        if path == "/":
            path = "/index.html"
        full = os.path.normpath(os.path.join(STATIC_DIR, path.lstrip("/")))
        if not full.startswith(STATIC_DIR) or not os.path.isfile(full):
            self.send_json({"error": "not found"}, 404)
            return
        ext = os.path.splitext(full)[1].lower()
        with open(full, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ----- API -----

    def api_browse(self, query):
        path = (query.get("path", [""])[0] or os.path.expanduser("~"))
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(path):
            self.send_json({"error": f"Not a folder: {path}"}, 400)
            return
        dirs = []
        try:
            for entry in sorted(os.scandir(path), key=lambda e: e.name.lower()):
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        dirs.append(entry.name)
                except OSError:
                    continue
        except PermissionError:
            self.send_json({"error": f"No permission to read {path}"}, 403)
            return
        parent = os.path.dirname(path)
        self.send_json({
            "path": path,
            "parent": parent if parent != path else None,
            "dirs": dirs,
        })

    def validate_folders(self, data, dest_must_differ=True):
        source = os.path.abspath(os.path.expanduser(data.get("source", "")))
        dest = os.path.abspath(os.path.expanduser(data.get("dest", "")))
        if not data.get("source") or not os.path.isdir(source):
            return None, None, "Source folder doesn't exist."
        if not data.get("dest") or not os.path.isdir(dest):
            return None, None, "Destination folder doesn't exist — backups go to an existing folder."
        if dest_must_differ:
            if source == dest:
                return None, None, "Source and destination are the same folder."
            if (dest + os.sep).startswith(source + os.sep):
                return None, None, "Destination is inside the source folder."
            if (source + os.sep).startswith(dest + os.sep):
                return None, None, "Source is inside the destination folder."
        return source, dest, None

    def api_scan(self):
        source, dest, err = self.validate_folders(self.read_json())
        if err:
            self.send_json({"error": err}, 400)
            return
        plan, stats = build_plan(source, dest)
        self.send_json({
            "source": source,
            "dest": dest,
            "stats": stats,
            "files": plan[:MAX_LISTED_FILES],
            "truncated": len(plan) > MAX_LISTED_FILES,
        })

    def api_copy(self):
        source, dest, err = self.validate_folders(self.read_json())
        if err:
            self.send_json({"error": err}, 400)
            return
        with JOB.lock:
            if JOB.state == "running":
                self.send_json({"error": "A backup is already running."}, 409)
                return
            JOB.reset()
            JOB.state = "running"
        threading.Thread(target=run_copy, args=(source, dest), daemon=True).start()
        self.send_json({"ok": True})

    # ----- routing -----

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/browse":
            self.api_browse(parse_qs(parsed.query))
        elif parsed.path == "/api/progress":
            self.send_json(JOB.snapshot())
        else:
            self.serve_static(parsed.path)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/scan":
            self.api_scan()
        elif parsed.path == "/api/copy":
            self.api_copy()
        else:
            self.send_json({"error": "not found"}, 404)


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Darkroom photo backup running at http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
