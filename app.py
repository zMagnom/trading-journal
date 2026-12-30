"""Windows app: runs the journal and shows a small control window."""
import logging
import os
import subprocess
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox

import server
from journal import updater
from journal.db import Database
from journal.paths import RESOURCES, data_dir
from journal.version import UPDATE_REPO, VERSION

URL = "http://127.0.0.1"


def main():
    data = data_dir()
    data.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=data / "journal.log", level=logging.INFO,
                        format="%(asctime)s %(message)s")
    root = tk.Tk()
    root.title(f"Trading Journal {VERSION}")
    root.resizable(False, False)
    db = Database(data / "journal.db")
    token = server.load_token(data)
    try:
        httpd = server.make_server(db, token, 80)
    except OSError:
        root.withdraw()
        messagebox.showinfo("Trading Journal", "Port 80 is already in use.\n\nThe journal may already "
                            "be running. If not, stop the other program using port 80 (often IIS).")
        webbrowser.open(URL)
        return
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def copy_token():
        root.clipboard_clear()
        root.clipboard_append(token)
        status.set("Sync token copied. Paste it into the MT5 EA.")

    def in_background(work, done):
        """Run network work off the UI thread; Tk is only touched from the main thread."""
        result = {}

        def run():
            try:
                result["value"] = work()
            except Exception as e:
                logging.exception("update failed")
                result["error"] = e

        thread = threading.Thread(target=run, daemon=True)
        thread.start()

        def poll():
            if thread.is_alive():
                root.after(200, poll)
            else:
                done(result.get("value"), result.get("error"))
        poll()

    def check_updates(quiet=False):
        def found(update, error):
            button.config(state="normal")
            if error:
                status.set("" if quiet else f"Could not check: {error}")
            elif not update:
                status.set("" if quiet else "You have the latest version.")
            elif messagebox.askyesno("Update available", f"Version {update['version']} is available.\n\n"
                                     f"{update['notes'][:600]}\n\nInstall now? Your data is backed up first."):
                install(update)
        button.config(state="disabled")
        in_background(updater.check, found)

    def install(update):
        def work():
            updater.backup(db.path, data / "backups")
            return updater.download(update)

        def finished(path, error):
            button.config(state="normal")
            if error:
                status.set("")
                messagebox.showerror("Update not installed", str(error))
                return
            subprocess.Popen([str(path), "/SILENT", "/CLOSEAPPLICATIONS"])
            root.destroy()
        button.config(state="disabled")
        status.set("Downloading update...")
        in_background(work, finished)

    frame = tk.Frame(root, padx=24, pady=18)
    frame.pack()
    tk.Label(frame, text="Journal is running. Keep this window open (minimise is fine).").pack(pady=(0, 10))
    for text, command in (("Open journal", lambda: webbrowser.open(URL)),
                          ("Copy sync token", copy_token),
                          ("Open MT5 file folder", lambda: os.startfile(RESOURCES / "mt5")),
                          ("Open my data folder", lambda: os.startfile(data))):
        tk.Button(frame, text=text, width=28, command=command).pack(pady=2)
    button = tk.Button(frame, text="Check for updates", width=28, command=check_updates)
    button.pack(pady=2)
    status = tk.StringVar()
    tk.Label(frame, textvariable=status, wraplength=300).pack(pady=(8, 0))
    if UPDATE_REPO:
        root.after(1500, lambda: check_updates(quiet=True))
    else:
        button.config(state="disabled")
    webbrowser.open(URL)
    root.mainloop()
    httpd.shutdown()


if __name__ == "__main__":
    main()
