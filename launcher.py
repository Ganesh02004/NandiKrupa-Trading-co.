"""
Business ERP desktop launcher.

Runs the ERP server on this computer and opens it in the browser.
Other staff on the same network open the address shown in the window.
"""
import os
import socket
import sys
import threading
import time
import webbrowser

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "erp_project.settings")
if getattr(sys, "frozen", False):
    sys.path.insert(0, getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def port_free(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def prepare():
    import django
    django.setup()
    from django.core.management import call_command
    call_command("migrate", interactive=False, verbosity=0)
    from django.conf import settings
    return settings


def serve(settings, host, port):
    from waitress import serve as wserve
    from erp_project.wsgi import application
    wserve(application, host=host, port=port, threads=8, ident="BusinessERP")


def main():
    settings = prepare()
    host = settings.SERVER_HOST
    port = settings.SERVER_PORT
    local_url = f"http://127.0.0.1:{port}/"
    lan_url = f"http://{lan_ip()}:{port}/"

    if not port_free(host, port):
        # Already running (e.g. opened twice): just open the browser.
        webbrowser.open(local_url)
        return

    t = threading.Thread(target=serve, args=(settings, host, port), daemon=True)
    t.start()
    time.sleep(1.5)
    webbrowser.open(local_url)

    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception:  # no GUI available: run in the console
        print(f"Business ERP is running.\n  This computer: {local_url}\n  Other staff:   {lan_url}\n"
              f"  Data folder:   {settings.DATA_DIR}\nPress Ctrl+C to stop.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return

    root = tk.Tk()
    root.title("Business ERP")
    root.geometry("460x300")
    root.resizable(False, False)
    frm = ttk.Frame(root, padding=20)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text="Business ERP is running", font=("Segoe UI", 15, "bold")).pack(anchor="w")
    ttk.Label(frm, text="ವ್ಯಾಪಾರ ERP ಚಾಲನೆಯಲ್ಲಿದೆ").pack(anchor="w", pady=(0, 12))
    ttk.Label(frm, text="Staff on the same Wi-Fi/network open:").pack(anchor="w")
    e = ttk.Entry(frm, width=40)
    e.insert(0, lan_url)
    e.configure(state="readonly")
    e.pack(anchor="w", pady=(2, 12))
    ttk.Label(frm, text=f"Data folder: {settings.DATA_DIR}", foreground="#706e6b").pack(anchor="w")
    btns = ttk.Frame(frm)
    btns.pack(anchor="w", pady=(16, 0))
    ttk.Button(btns, text="Open ERP", command=lambda: webbrowser.open(local_url)).pack(side="left")
    ttk.Button(btns, text="Open data folder", command=lambda: open_folder(settings.DATA_DIR)).pack(side="left", padx=8)
    ttk.Button(btns, text="Stop and exit", command=root.destroy).pack(side="left")
    ttk.Label(frm, text="Closing this window stops the ERP for everyone.", foreground="#ba0517").pack(anchor="w", pady=(14, 0))
    root.mainloop()


def open_folder(path):
    import subprocess
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "manage":
        # e.g. "BusinessERP manage createsuperuser" for support tasks
        import django
        django.setup()
        from django.core.management import execute_from_command_line
        execute_from_command_line([sys.argv[0]] + sys.argv[2:])
    else:
        main()
