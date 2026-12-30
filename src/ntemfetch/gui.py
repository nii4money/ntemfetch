"""Desktop window (Tkinter, ships with Python on Windows)."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .engine import DownloadEngine, DownloadTask, Status, human_bytes
from .server import start_bridge

CONFIG_DIR = Path.home() / ".ntemfetch"
HISTORY_FILE = CONFIG_DIR / "history.json"


def open_folder(path: Path) -> None:
    folder = path if path.is_dir() else path.parent
    if sys.platform.startswith("win"):
        os.startfile(folder)  # noqa: S606 - user's own folder
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("NtemFetch")
        for _icon in (Path(__file__).resolve().parents[2] / "assets" / "logo.png",
                      Path.cwd() / "assets" / "logo.png"):
            if _icon.exists():
                try:
                    self.iconphoto(True, tk.PhotoImage(file=str(_icon)))
                except tk.TclError:
                    pass
                break
        self.geometry("980x560")
        self.minsize(820, 440)
        self.tasks: list[DownloadTask] = []
        self.threads: dict[int, threading.Thread] = {}
        self.inbox: queue.Queue = queue.Queue()
        self._build()
        try:
            start_bridge(lambda url, name=None: self.inbox.put((url, name)))
            self.bridge_label.config(text="Chrome bridge: on (127.0.0.1:8765)")
        except OSError:
            self.bridge_label.config(text="Chrome bridge: port busy, is NtemFetch already open?")
        self.after(300, self._poll)
        # If a link was copied before opening the app, offer it ready to go.
        try:
            clip = self.clipboard_get().strip()
            if clip.lower().startswith(("http://", "https://")):
                self.url_var.set(clip)
        except tk.TclError:
            pass

    def _build(self):
        pad = {"padx": 10, "pady": 6}
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="Download link:").pack(side="left")
        self.url_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.url_var)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        entry.bind("<Return>", lambda _e: self.add_download())
        ttk.Button(top, text="Add download", command=self.add_download).pack(side="left")
        ttk.Button(top, text="Paste", command=self._paste).pack(side="left", padx=(6, 0))

        opts = ttk.Frame(self)
        opts.pack(fill="x", **pad)
        ttk.Label(opts, text="Save to:").pack(side="left")
        self.dir_var = tk.StringVar(value=str(Path.home() / "Downloads"))
        ttk.Entry(opts, textvariable=self.dir_var, width=42).pack(side="left", padx=6)
        ttk.Button(opts, text="Browse", command=self._browse).pack(side="left")
        ttk.Label(opts, text="Connections:").pack(side="left", padx=(16, 4))
        self.conn_var = tk.IntVar(value=8)
        ttk.Spinbox(opts, from_=1, to=16, width=4, textvariable=self.conn_var).pack(side="left")
        ttk.Label(opts, text="Speed limit KB/s (0 = full):").pack(side="left", padx=(16, 4))
        self.limit_var = tk.IntVar(value=0)
        ttk.Spinbox(opts, from_=0, to=100000, increment=100, width=7,
                    textvariable=self.limit_var).pack(side="left")
        self.cat_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Sort into folders", variable=self.cat_var).pack(side="left", padx=12)

        columns = ("file", "size", "progress", "speed", "eta", "status")
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=14)
        for col, title, width in [
            ("file", "File", 360), ("size", "Size", 100), ("progress", "Progress", 110),
            ("speed", "Speed", 110), ("eta", "Time left", 100), ("status", "Status", 150),
        ]:
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="w" if col == "file" else "center")
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.bind("<Double-1>", lambda _e: self.open_selected())

        bar = ttk.Frame(self)
        bar.pack(fill="x", **pad)
        for text, cmd in [("Pause", self.pause_selected), ("Resume", self.resume_selected),
                          ("Cancel", self.cancel_selected), ("Open folder", self.open_selected),
                          ("Clear finished", self.clear_finished)]:
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=(0, 6))
        self.bridge_label = ttk.Label(bar, text="Chrome bridge: starting...")
        self.bridge_label.pack(side="right")

    # ---- actions -------------------------------------------------------
    def _paste(self):
        try:
            self.url_var.set(self.clipboard_get().strip())
        except tk.TclError:
            pass

    def _browse(self):
        chosen = filedialog.askdirectory(initialdir=self.dir_var.get())
        if chosen:
            self.dir_var.set(chosen)

    def add_download(self, url=None, filename=None):
        url = (url or self.url_var.get()).strip()
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showwarning("NtemFetch", "Paste a link starting with http:// or https://")
            return
        task = DownloadTask(
            url=url, dest_dir=Path(self.dir_var.get()), filename=filename,
            connections=int(self.conn_var.get()), speed_limit_kbps=int(self.limit_var.get()),
            use_categories=bool(self.cat_var.get()),
        )
        self.tasks.append(task)
        self.tree.insert("", "end", iid=str(id(task)), values=self._row(task))
        if url == self.url_var.get().strip():
            self.url_var.set("")
        self._start(task)

    def _start(self, task):
        thread = threading.Thread(target=self._run, args=(task,), daemon=True)
        self.threads[id(task)] = thread
        thread.start()

    def _run(self, task):
        DownloadEngine().run(task)
        if task.status is Status.COMPLETED:
            self._save_history(task)

    def _selected(self):
        selection = self.tree.selection()
        if not selection:
            return None
        return next((t for t in self.tasks if str(id(t)) == selection[0]), None)

    def pause_selected(self):
        if task := self._selected():
            task.pause()

    def resume_selected(self):
        task = self._selected()
        if task and task.status in (Status.PAUSED, Status.FAILED):
            self._start(task)

    def cancel_selected(self):
        if task := self._selected():
            task.cancel()

    def open_selected(self):
        task = self._selected()
        if task and task.final_path:
            open_folder(task.final_path)

    def clear_finished(self):
        keep = []
        for task in self.tasks:
            if task.status in (Status.COMPLETED, Status.CANCELLED):
                self.tree.delete(str(id(task)))
            else:
                keep.append(task)
        self.tasks = keep

    # ---- display -------------------------------------------------------
    @staticmethod
    def _row(task):
        name = task.final_path.name if task.final_path else task.url.rsplit("/", 1)[-1][:80]
        size = human_bytes(task.total_bytes) if task.total_bytes else "-"
        progress = f"{task.progress * 100:.0f}%" if task.total_bytes else "-"
        speed = f"{human_bytes(task.speed_bps)}/s" if task.speed_bps else "-"
        eta = "-"
        if task.eta_seconds is not None and task.status is Status.DOWNLOADING:
            mins, secs = divmod(int(task.eta_seconds), 60)
            eta = f"{mins}m {secs:02d}s" if mins else f"{secs}s"
        status = task.status.value + (f": {task.error}" if task.error else "")
        return (name, size, progress, speed, eta, status[:90])

    def _poll(self):
        while not self.inbox.empty():
            url, filename = self.inbox.get()
            self.add_download(url, filename)
            self.lift()
        for task in self.tasks:
            if self.tree.exists(str(id(task))):
                self.tree.item(str(id(task)), values=self._row(task))
        self.after(400, self._poll)

    @staticmethod
    def _save_history(task):
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            history = []
            if HISTORY_FILE.exists():
                history = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            history.append({"url": task.url, "file": str(task.final_path),
                            "bytes": task.downloaded_bytes})
            HISTORY_FILE.write_text(json.dumps(history[-200:], indent=2), encoding="utf-8")
        except Exception:
            pass


def launch():
    App().mainloop()
