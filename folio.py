"""Folio desktop entry point. The project library is independent of this checkout."""

import ctypes
import logging
import os
import socket
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path

HERE = Path(__file__).parent.resolve()
BIN = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AutoAudiobook" / "bin"
os.environ["PATH"] = os.pathsep.join([str(BIN), str(BIN / "node"), os.environ.get("PATH", "")])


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

    from studio.api import ASSISTANT_TOKEN, TOKEN, WEB, app, job
    from studio.bridge import announce

    if not (WEB / "index.html").exists():
        raise RuntimeError("The interface is missing. Run setup.cmd first.")
    testing = "--test-server" in sys.argv
    if not testing:
        import win32api
        import win32event
        import win32gui

        mutex = win32event.CreateMutex(None, False, "Local\\FolioAudioStudio")
        if win32api.GetLastError() == 183:
            hwnd = win32gui.FindWindow(None, "Folio · Audiobook studio")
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
        with announce(sock.getsockname()[1], ASSISTANT_TOKEN) if isolated else nullcontext():
            print(url, flush=True)
            server.run(sockets=[sock])
        return
    import webview

    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        if not thread.is_alive():
            raise RuntimeError("Could not start the local service.")
        time.sleep(0.025)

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
    with announce(sock.getsockname()[1], ASSISTANT_TOKEN):
        webview.start(gui="edgechromium", icon=str(WEB / "folio.ico"))
    server.should_exit = True
    thread.join(timeout=3)
    mutex.Close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        logging.exception("Startup failed")
        if sys.executable.lower().endswith("pythonw.exe"):
            ctypes.windll.user32.MessageBoxW(
                0, f"{error}\n\nRun setup.cmd to repair the installation.", "Folio", 16
            )
        else:
            raise
