"""One Folio service per library, with a desktop window on demand."""

import ctypes
import logging
import os
import socket
import sys
import threading
import time
import uuid
from contextlib import nullcontext
from pathlib import Path

HERE = Path(__file__).parent.resolve()
BIN = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AutoAudiobook" / "bin"
os.environ["PATH"] = os.pathsep.join([str(BIN), str(BIN / "node"), os.environ.get("PATH", "")])
BACKGROUND_IDLE = 15 * 60


def instance_name(root):
    name = "Local\\FolioAudioStudio"
    # Keep the existing mutex for the normal library. Isolated libraries must
    # never activate the normal window or compete for its session file.
    if root.resolve() != BIN.parent.resolve():
        name += "-" + uuid.uuid5(uuid.NAMESPACE_URL, os.path.normcase(str(root.resolve()))).hex
    return name


def main():
    from studio.db import ROOT

    ROOT.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=ROOT / "folio.log",
        encoding="utf-8",
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # Windowless Python has no standard streams. Some native workers expect both.
    if sys.stderr is None:
        sys.stderr = open(ROOT / "desktop.log", "a", encoding="utf-8")
        sys.stdout = sys.stderr
    import uvicorn

    from studio.api import ASSISTANT_TOKEN, TOKEN, UNATTENDED_TOKEN, WEB, app, job
    from studio.bridge import announce

    background = "--background" in sys.argv
    testing = "--test-server" in sys.argv
    if not background and not (WEB / "index.html").exists():
        raise RuntimeError("The interface is missing. Run setup.cmd first.")
    if not testing:
        import win32api
        import win32event
        import win32gui

        name = instance_name(ROOT)
        wake = win32event.CreateEvent(None, True, False, name + "-show")
        mutex = win32event.CreateMutex(None, False, name)
        if win32api.GetLastError() == 183:
            if background:
                return
            win32event.SetEvent(wake)
            hwnd = (
                win32gui.FindWindow(None, "Folio · Audiobook studio")
                if ROOT.resolve() == BIN.parent.resolve()
                else None
            )
            if hwnd:
                win32gui.ShowWindow(hwnd, 9)
                try:
                    win32gui.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            return
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/#{TOKEN}"
    config = uvicorn.Config(app, log_config=None, access_log=False, log_level="warning", ws="none")
    server = uvicorn.Server(config)
    if testing:
        # A standalone test server must not replace a running desktop's session file.
        isolated = ROOT.resolve() != BIN.parent.resolve()
        with (
            announce(sock.getsockname()[1], ASSISTANT_TOKEN, UNATTENDED_TOKEN)
            if isolated
            else nullcontext()
        ):
            print(url, flush=True)
            server.run(sockets=[sock])
        return
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        if not thread.is_alive():
            raise RuntimeError("Could not start the local service.")
        time.sleep(0.025)

    opened = threading.Event()

    def show_window():
        # A regular MCP connection may arrive after an unattended one. Give
        # that client its normal desktop for the picker and approval dialogs.
        win32event.SetEvent(wake)
        if not opened.wait(15):
            raise ValueError("Could not open the Folio window. Run setup.cmd and try again.")

    if background:
        app.state.show_window = show_window
    try:
        with announce(sock.getsockname()[1], ASSISTANT_TOKEN, UNATTENDED_TOKEN):
            if background:
                app.state.last_activity = time.monotonic()
                while win32event.WaitForSingleObject(wake, 5000) == win32event.WAIT_TIMEOUT:
                    if not thread.is_alive():
                        return
                    if job.active:
                        app.state.last_activity = time.monotonic()
                    elif time.monotonic() - app.state.last_activity >= BACKGROUND_IDLE:
                        return
            desktop(app, job, url, WEB, opened)
    finally:
        server.should_exit = True
        thread.join(timeout=3)
        mutex.Close()
        wake.Close()


def desktop(app, job, url, web, opened):
    import webview

    def close():
        if job.active:
            answer = ctypes.windll.user32.MessageBoxW(
                0,
                "A task is still running. Close Folio and stop it? Finished lines are saved. To keep recording, choose No and minimize the window.",
                "Folio",
                0x134,
            )
            if answer != 6:
                return False
            job.cancel()
        return True

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Folio.AudiobookStudio")
    window = webview.create_window(
        "Folio · Audiobook studio",
        url,
        width=1330,
        height=850,
        min_size=(900, 640),
        background_color="#f7f7f2",
        text_select=True,
        zoomable=True,
    )
    app.state.choose_folder = lambda directory: window.create_file_dialog(
        webview.FileDialog.FOLDER, directory=directory
    )
    app.state.choose_book = lambda: window.create_file_dialog(
        webview.FileDialog.OPEN, file_types=("Books (*.epub;*.pdf;*.docx;*.txt;*.md;*.markdown)",)
    )
    window.events.closing += close
    window.events.shown += opened.set
    webview.start(gui="edgechromium", icon=str(web / "folio.ico"))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        logging.exception("Startup failed")
        if sys.executable.lower().endswith("pythonw.exe") and "--background" not in sys.argv:
            ctypes.windll.user32.MessageBoxW(
                0, f"{error}\n\nRun setup.cmd to repair the installation.", "Folio", 16
            )
        else:
            raise
