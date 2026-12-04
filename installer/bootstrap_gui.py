"""Explicit first-run/update interface for the Windows bootstrap."""
import json
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def run_gui(root, *, discover, fetch, update, restore, launch, active, smoke=False):
    root = Path(root).resolve()
    window = tk.Tk()
    window.title("EZ-CAD | Installation and updates")
    window.geometry("650x440")
    window.minsize(570, 400)
    window.configure(bg="#171c20")
    style = ttk.Style(window)
    style.theme_use("clam")
    style.configure("TFrame", background="#171c20")
    style.configure("TLabel", background="#171c20", foreground="#e2e8ed")
    style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"), foreground="#bcf36b")
    style.configure("TButton", padding=8)
    style.configure("TCheckbutton", background="#171c20", foreground="#e2e8ed")
    panel = ttk.Frame(window, padding=20)
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(0, weight=1)
    ttk.Label(panel, text="EZ-CAD", style="Title.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(panel, text="Install, update or restore your local CAD workspace.").grid(row=1, column=0, sticky="w", pady=(0, 14))
    tag = tk.StringVar()
    local = tk.StringVar()
    offline = tk.BooleanVar(value=False)
    status = tk.StringVar(value="Choose a release or a local manifest. No automatic updates.")
    installed = tk.StringVar()
    result_queue = queue.Queue()
    busy = False
    controls = []

    def refresh():
        try:
            path = active(root)
            installed.set("Installed: ready to open" if path else "No bootstrap-managed installation yet")
        except Exception as exc:
            installed.set("Installation state unavailable: " + str(exc))

    def set_busy(value):
        nonlocal busy
        busy = value
        for widget in controls:
            widget.configure(state="disabled" if value else "normal")
        if value:
            progress.start(12)
        else:
            progress.stop()

    def start(label, operation, success=None):
        if busy:
            return
        set_busy(True)
        status.set(label)
        def work():
            try:
                result_queue.put((True, operation(), success))
            except Exception as exc:
                result_queue.put((False, str(exc), None))
        threading.Thread(target=work, daemon=False).start()

    def poll():
        try:
            ok, value, success = result_queue.get_nowait()
        except queue.Empty:
            pass
        else:
            set_busy(False)
            if ok:
                status.set(success(value) if success else "Completed.")
            else:
                status.set("Failed: " + value + "\nYour previously selected installation was not intentionally replaced.")
            refresh()
        window.after(100, poll)

    def found(value):
        tag.set(value)
        local.set("")
        offline.set(False)
        return "Found release " + value + ". Select Install / Update to proceed."

    def choose():
        path = filedialog.askopenfilename(parent=window, title="Select EZ-CAD release manifest",
                                         filetypes=[("JSON manifest", "*.json"), ("All files", "*")])
        if path:
            local.set(path)

    def install():
        release = tag.get().strip()
        manifest_file = local.get().strip()
        cached_only = offline.get()
        if cached_only and not manifest_file:
            status.set("Offline installation requires a local release manifest.")
            return
        if not manifest_file and not release:
            status.set("Enter a release tag or use Find published release.")
            return
        source = manifest_file or release
        if not messagebox.askyesno("EZ-CAD installation",
                                   "Install or update using:\n" + source + "\n\nClose any open CAD workspace first. Continue?",
                                   parent=window):
            return
        def operation():
            manifest = (json.loads(Path(manifest_file).read_text(encoding="utf-8"))
                        if manifest_file else fetch(release))
            return update(root, manifest, offline=cached_only)
        start("Verifying packages and staging installation. This can take several minutes.",
              operation, lambda _: "Installation activated. Select Open EZ-CAD.")

    def rollback_click():
        if messagebox.askyesno("Restore previous installation",
                               "Close any open CAD workspace before restoring. Continue?", parent=window):
            start("Checking previous installation...", lambda: restore(root),
                  lambda _: "Previous installation restored.")

    def button(parent, text, action, row, column=0, **kwargs):
        widget = ttk.Button(parent, text=text, command=action)
        widget.grid(row=row, column=column, **kwargs)
        controls.append(widget)
        return widget

    release_row = ttk.Frame(panel)
    release_row.grid(row=2, column=0, sticky="ew")
    release_row.columnconfigure(0, weight=1)
    ttk.Label(release_row, text="Published release tag").grid(row=0, column=0, sticky="w")
    entry = ttk.Entry(release_row, textvariable=tag)
    entry.grid(row=1, column=0, sticky="ew", padx=(0, 8))
    controls.append(entry)
    button(release_row, "Find published release", lambda: start("Checking GitHub releases...", discover, found),
           1, 1, sticky="ew")
    local_row = ttk.Frame(panel)
    local_row.grid(row=3, column=0, sticky="ew", pady=(12, 0))
    local_row.columnconfigure(0, weight=1)
    ttk.Label(local_row, text="Or use local manifest (takes precedence)").grid(row=0, column=0, sticky="w")
    local_entry = ttk.Entry(local_row, textvariable=local)
    local_entry.grid(row=1, column=0, sticky="ew", padx=(0, 8))
    controls.append(local_entry)
    button(local_row, "Browse...", choose, 1, 1, sticky="ew")
    check = ttk.Checkbutton(panel, text="Offline: use only verified cached packages", variable=offline)
    check.grid(row=4, column=0, sticky="w", pady=8)
    controls.append(check)
    actions = ttk.Frame(panel)
    actions.grid(row=5, column=0, sticky="ew", pady=4)
    for col in range(3):
        actions.columnconfigure(col, weight=1)
    button(actions, "Install / Update", install, 0, 0, sticky="ew", padx=(0, 4))
    button(actions, "Open EZ-CAD", lambda: start("Opening CAD workspace...", lambda: launch(root),
           lambda _: "CAD launcher started."), 0, 1, sticky="ew", padx=4)
    button(actions, "Restore previous", rollback_click, 0, 2, sticky="ew", padx=(4, 0))
    ttk.Label(panel, textvariable=installed).grid(row=6, column=0, sticky="w", pady=(10, 0))
    progress = ttk.Progressbar(panel, mode="indeterminate")
    progress.grid(row=7, column=0, sticky="ew", pady=6)
    ttk.Label(panel, textvariable=status, wraplength=580).grid(row=8, column=0, sticky="w")
    ttk.Label(panel, text="Installation location: " + str(root), wraplength=580).grid(row=9, column=0, sticky="w", pady=(8, 0))
    window.protocol("WM_DELETE_WINDOW", lambda: None if busy else window.destroy())
    refresh()
    if smoke:
        window.update_idletasks()
        assert len(controls) == 8 and not busy
        window.destroy()
        return 0
    window.after(100, poll)
    window.mainloop()
    return 0
