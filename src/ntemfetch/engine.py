"""Core download engine for NtemFetch.

Standard-library only, so the app runs anywhere Python 3.10+ runs.
Features: multi-connection segmented downloads, pause/resume from
partial segment files, retries, a global speed limit, categories,
duplicate-name handling and optional SHA-256 verification.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

USER_AGENT = "NtemFetch/1.0 (+https://github.com/)"
CHUNK = 256 * 1024

CATEGORIES = {
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v"},
    "Music": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"},
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico"},
    "Documents": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
                  ".txt", ".md", ".epub", ".csv", ".odt"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},
    "Programs": {".exe", ".msi", ".dmg", ".pkg", ".deb", ".rpm", ".apk"},
}


def category_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for name, exts in CATEGORIES.items():
        if ext in exts:
            return name
    return "Other"


def sanitize_filename(name: str) -> str:
    name = urllib.parse.unquote(name or "").strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = name.strip(". ")
    return name[:180] or "download"


def filename_from_response(url: str, headers) -> str:
    disposition = headers.get("Content-Disposition", "") if headers else ""
    match = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", disposition, re.I)
    if not match:
        match = re.search(r'filename\s*=\s*"?([^";]+)"?', disposition, re.I)
    if match:
        return sanitize_filename(match.group(1))
    path_name = Path(urllib.parse.urlparse(url).path).name
    if path_name:
        return sanitize_filename(path_name)
    content_type = (headers.get("Content-Type", "") if headers else "").split(";")[0]
    ext = mimetypes.guess_extension(content_type) or ""
    return sanitize_filename(f"download{ext}")


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix, parent = path.stem, path.suffix, path.parent
    for i in range(1, 10000):
        candidate = parent / f"{stem} ({i}){suffix}"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Too many files named like {path.name}")


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


class Status(Enum):
    QUEUED = "Queued"
    PROBING = "Connecting"
    DOWNLOADING = "Downloading"
    PAUSED = "Paused"
    MERGING = "Finishing"
    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


class SpeedLimiter:
    """Shared token bucket so the limit applies across all segments."""

    def __init__(self, bytes_per_second: int = 0):
        self.rate = max(0, bytes_per_second)
        self._lock = threading.Lock()
        self._next_free = time.monotonic()

    def wait(self, nbytes: int) -> None:
        if not self.rate:
            return
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_free)
            self._next_free = start + nbytes / self.rate
            delay = start - now
        if delay > 0:
            time.sleep(delay)


@dataclass
class DownloadTask:
    url: str
    dest_dir: Path
    filename: str | None = None
    connections: int = 8
    speed_limit_kbps: int = 0
    sha256: str | None = None
    use_categories: bool = True
    headers: dict = field(default_factory=dict)

    status: Status = Status.QUEUED
    total_bytes: int | None = None
    downloaded_bytes: int = 0
    speed_bps: float = 0.0
    error: str | None = None
    final_path: Path | None = None
    resumable: bool = False

    _pause: threading.Event = field(default_factory=threading.Event, repr=False)
    _cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _last_sample: tuple = field(default_factory=lambda: (time.monotonic(), 0), repr=False)

    @property
    def progress(self) -> float:
        if not self.total_bytes:
            return 0.0
        return min(1.0, self.downloaded_bytes / self.total_bytes)

    @property
    def eta_seconds(self) -> float | None:
        if not self.total_bytes or self.speed_bps <= 0:
            return None
        return max(0.0, (self.total_bytes - self.downloaded_bytes) / self.speed_bps)

    def pause(self) -> None:
        self._pause.set()

    def cancel(self) -> None:
        self._cancel.set()
        self._pause.set()

    def _add_bytes(self, n: int) -> None:
        with self._lock:
            self.downloaded_bytes += n
            now = time.monotonic()
            last_t, last_b = self._last_sample
            if now - last_t >= 0.5:
                instant = (self.downloaded_bytes - last_b) / (now - last_t)
                self.speed_bps = instant if not self.speed_bps else 0.6 * self.speed_bps + 0.4 * instant
                self._last_sample = (now, self.downloaded_bytes)


class DownloadEngine:
    def __init__(self, on_update=None):
        self.on_update = on_update or (lambda task: None)

    def _notify(self, task: DownloadTask) -> None:
        try:
            self.on_update(task)
        except Exception:
            pass

    def _request(self, task, url, method="GET", extra_headers=None):
        headers = {"User-Agent": USER_AGENT, **task.headers, **(extra_headers or {})}
        return urllib.request.Request(url, headers=headers, method=method)

    def probe(self, task: DownloadTask):
        """Return (final_url, size_or_None, accepts_ranges, suggested_name)."""
        try:
            with urllib.request.urlopen(self._request(task, task.url, "HEAD"), timeout=30) as r:
                size = r.headers.get("Content-Length")
                ranges = "bytes" in (r.headers.get("Accept-Ranges", "").lower())
                name = filename_from_response(r.geturl(), r.headers)
                if size is not None:
                    return r.geturl(), int(size), ranges, name
        except Exception:
            pass  # Many servers reject HEAD; fall through to a 1-byte range GET.
        req = self._request(task, task.url, extra_headers={"Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            name = filename_from_response(r.geturl(), r.headers)
            content_range = r.headers.get("Content-Range", "")
            m = re.search(r"/(\d+)\s*$", content_range)
            if r.status == 206 and m:
                return r.geturl(), int(m.group(1)), True, name
            size = r.headers.get("Content-Length")
            return r.geturl(), (int(size) if size else None), False, name

    def run(self, task: DownloadTask) -> DownloadTask:
        task._pause.clear()
        task._cancel.clear()
        task.error = None
        task.status = Status.PROBING
        self._notify(task)
        try:
            final_url, size, accepts_ranges, suggested = self.probe(task)
            task.total_bytes = size
            task.resumable = bool(accepts_ranges and size)
            filename = sanitize_filename(task.filename or suggested)
            out_dir = Path(task.dest_dir).expanduser()
            if task.use_categories:
                out_dir = out_dir / category_for(filename)
            out_dir.mkdir(parents=True, exist_ok=True)
            dest = out_dir / filename
            # Resume keeps the original destination; a fresh name avoids clobbering.
            meta_path = dest.with_name(dest.name + ".ntemfetch.json")
            if dest.exists() and not meta_path.exists():
                dest = unique_path(dest)
                meta_path = dest.with_name(dest.name + ".ntemfetch.json")
            task.final_path = dest

            connections = max(1, min(16, int(task.connections or 1)))
            segmented = bool(size and accepts_ranges and size >= 1024 * 1024 and connections > 1)
            if not segmented:
                connections = 1
            segments = self._segments(size, connections) if size else [(0, None)]
            self._write_meta(meta_path, task, final_url, size, segments)

            task.downloaded_bytes = sum(
                min(self._part_path(dest, i).stat().st_size if self._part_path(dest, i).exists() else 0,
                    (end - start + 1) if end is not None else 10**18)
                for i, (start, end) in enumerate(segments)
            ) if accepts_ranges else 0
            if not accepts_ranges:
                for i in range(len(segments)):
                    self._part_path(dest, i).unlink(missing_ok=True)
            task._last_sample = (time.monotonic(), task.downloaded_bytes)
            task.status = Status.DOWNLOADING
            self._notify(task)

            limiter = SpeedLimiter(task.speed_limit_kbps * 1024)
            errors: list[Exception] = []
            threads = [
                threading.Thread(target=self._segment_worker,
                                 args=(task, final_url, dest, i, start, end, limiter, errors),
                                 daemon=True)
                for i, (start, end) in enumerate(segments)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            if task._cancel.is_set():
                task.status = Status.CANCELLED
                self._cleanup_parts(dest, len(segments), meta_path)
                return task
            if task._pause.is_set():
                task.status = Status.PAUSED
                task.speed_bps = 0
                self._notify(task)
                return task
            if errors:
                raise errors[0]

            task.status = Status.MERGING
            self._notify(task)
            self._merge(dest, len(segments))
            if size is not None and dest.stat().st_size != size:
                raise IOError(f"Size mismatch: got {dest.stat().st_size}, expected {size}")
            if task.sha256:
                digest = self._sha256(dest)
                if digest.lower() != task.sha256.strip().lower():
                    raise IOError(f"SHA-256 mismatch: got {digest}")
            self._cleanup_parts(dest, len(segments), meta_path, keep_dest=True)
            task.downloaded_bytes = dest.stat().st_size
            task.total_bytes = task.total_bytes or task.downloaded_bytes
            task.speed_bps = 0
            task.status = Status.COMPLETED
        except Exception as exc:  # surfaced to the user, partial files kept for resume
            task.status = Status.FAILED
            task.error = str(exc) or exc.__class__.__name__
            task.speed_bps = 0
        self._notify(task)
        return task

    @staticmethod
    def _segments(size: int, count: int):
        count = max(1, min(count, size))
        base, extra = divmod(size, count)
        segments, start = [], 0
        for i in range(count):
            length = base + (1 if i < extra else 0)
            segments.append((start, start + length - 1))
            start += length
        return segments

    @staticmethod
    def _part_path(dest: Path, index: int) -> Path:
        return dest.with_name(f"{dest.name}.part{index}")

    @staticmethod
    def _write_meta(meta_path, task, final_url, size, segments):
        meta_path.write_text(json.dumps({
            "url": task.url, "final_url": final_url, "size": size,
            "segments": segments, "filename": meta_path.name.replace(".ntemfetch.json", ""),
        }, indent=2), encoding="utf-8")

    def _segment_worker(self, task, url, dest, index, start, end, limiter, errors):
        part = self._part_path(dest, index)
        expected = (end - start + 1) if end is not None else None
        for attempt in range(6):
            if task._pause.is_set() or task._cancel.is_set():
                return
            have = part.stat().st_size if part.exists() else 0
            if expected is not None and have >= expected:
                if have > expected:
                    with open(part, "r+b") as f:
                        f.truncate(expected)
                return
            headers = {}
            if end is not None or have:
                range_end = "" if end is None else str(end)
                headers["Range"] = f"bytes={start + have}-{range_end}"
            try:
                req = self._request(task, url, extra_headers=headers)
                with urllib.request.urlopen(req, timeout=60) as response:
                    if headers.get("Range") and response.status != 206 and have:
                        # Server ignored our range; restarting this segment is the
                        # only safe option, and only correct for a single segment.
                        if start != 0:
                            raise IOError("Server stopped supporting resume (range requests).")
                        task.downloaded_bytes -= have
                        have = 0
                    mode = "ab" if have and response.status == 206 else "wb"
                    if mode == "wb" and have:
                        task.downloaded_bytes -= have
                    with open(part, mode) as out:
                        while True:
                            if task._pause.is_set() or task._cancel.is_set():
                                return
                            chunk = response.read(CHUNK)
                            if not chunk:
                                break
                            if expected is not None:
                                remaining = expected - have
                                chunk = chunk[:max(0, remaining)]
                                if not chunk:
                                    break
                            limiter.wait(len(chunk))
                            out.write(chunk)
                            have += len(chunk)
                            task._add_bytes(len(chunk))
                            self._notify(task)
                have = part.stat().st_size if part.exists() else 0
                if expected is None or have >= expected:
                    return
                raise IOError(f"Connection closed early ({have}/{expected} bytes in segment {index + 1})")
            except Exception as exc:
                if task._pause.is_set() or task._cancel.is_set():
                    return
                if attempt == 5:
                    errors.append(exc)
                    return
                time.sleep(min(2 ** attempt, 15))

    @staticmethod
    def _merge(dest: Path, count: int) -> None:
        tmp = dest.with_name(dest.name + ".merging")
        with open(tmp, "wb") as out:
            for i in range(count):
                part = DownloadEngine._part_path(dest, i)
                with open(part, "rb") as src:
                    while chunk := src.read(1024 * 1024):
                        out.write(chunk)
        os.replace(tmp, dest)

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _cleanup_parts(dest: Path, count: int, meta_path: Path, keep_dest=False):
        for i in range(count):
            DownloadEngine._part_path(dest, i).unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)
        if not keep_dest:
            dest.with_name(dest.name + ".merging").unlink(missing_ok=True)
