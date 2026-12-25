"""Exercise the real WebView2 host without interacting with any user windows or books."""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import webview
import win32event


def smoke():
    sys.path.insert(0, str(Path(__file__).parents[1]))
    errors = []

    def check(window):
        try:
            for _ in range(100):
                if window.evaluate_js("document.querySelector('.sample') !== null"):
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("The library did not load")
            window.evaluate_js("document.querySelector('.sample button').click()")
            for _ in range(100):
                if window.evaluate_js("document.querySelector('.bookHome') !== null"):
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("The overview did not open")
            window.evaluate_js(
                "Array.from(document.querySelectorAll('aside button'))"
                ".find(b=>b.textContent.trim()==='Script').click()"
            )
            for _ in range(100):
                if window.evaluate_js("document.querySelectorAll('.line').length") == 12:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("Could not open the sample book")
            window.evaluate_js("document.querySelector('.line .icon').click()")
            for _ in range(140):
                if window.evaluate_js("document.querySelectorAll('.line.ready').length") == 1:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("Could not render a sample line")
            for page, selector in (("Notebook", ".notebook-empty"), ("Assistant", ".assistant-access")):
                window.evaluate_js(
                    "Array.from(document.querySelectorAll('aside button'))"
                    f".find(b=>b.textContent.trim()==='{page}').click()"
                )
                for _ in range(100):
                    if window.evaluate_js(f"document.querySelector('{selector}') !== null"):
                        break
                    time.sleep(0.1)
                else:
                    raise AssertionError(f"Could not open {page}")
        except Exception as e:
            errors.append(e)
        finally:
            window.destroy()

    original = webview.create_window
    opened = False

    def create(*args, **kwargs):
        nonlocal opened
        opened = True
        w = original(*args, **kwargs, hidden=True)
        w.events.loaded += check
        return w

    with TemporaryDirectory() as folder:
        os.environ["AUTOBOOK_HOME"] = folder
        import folio

        def open_desktop():
            # A shortcut launch must attach to the headless worker for this
            # library instead of starting a second copy or activating a user's UI.
            home = Path(folder)
            try:
                deadline = time.monotonic() + 15
                while not (home / "unattended.session").is_file():
                    assert time.monotonic() < deadline, "The background service did not start"
                    time.sleep(0.1)
                subprocess.run(
                    [sys.executable, str(folio.HERE / "folio.py")],
                    check=True,
                    timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except Exception as exc:
                errors.append(exc)
                win32event.SetEvent(
                    win32event.CreateEvent(None, True, False, folio.instance_name(home) + "-show")
                )

        try:
            with (
                patch.object(webview, "create_window", create),
                patch.object(sys, "argv", ["folio.py", "--background"]),
                patch.object(folio, "BACKGROUND_IDLE", 35),
            ):
                launcher = threading.Thread(target=open_desktop, daemon=True)
                launcher.start()
                folio.main()
                launcher.join(timeout=5)
                assert not launcher.is_alive() and opened, "Shortcut didn't attach to the worker"
        finally:
            import logging

            logging.shutdown()
    if errors:
        raise errors[0]
    print("WebView2 imported the sample, rendered a line and opened Notebook and Assistant.")


if __name__ == "__main__":
    smoke()
