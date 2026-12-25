"""Exercise the real WebView2 host without interacting with any user windows or books."""

import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import webview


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
        except Exception as e:
            errors.append(e)
        finally:
            window.destroy()

    original = webview.create_window

    def create(*args, **kwargs):
        w = original(*args, **kwargs, hidden=True)
        w.events.loaded += check
        return w

    with TemporaryDirectory() as folder:
        os.environ["AUTOBOOK_HOME"] = folder
        import folio

        webview.create_window = create
        try:
            folio.main()
        finally:
            import logging

            logging.shutdown()
    if errors:
        raise errors[0]
    print("WebView2 opened the library, imported the sample and rendered a line.")


if __name__ == "__main__":
    smoke()
