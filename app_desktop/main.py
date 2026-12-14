"""EV Siting Lab · Kraków – aplikacja okienkowa (pywebview).

Uruchomienie z katalogu repozytorium:

    .venv/bin/python app_desktop/main.py

Okno korzysta z systemowego silnika WebKit (macOS) – bez przeglądarki i bez serwera HTTP.
"""
from __future__ import annotations

import sys
from pathlib import Path

import webview

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from backend import Api  # noqa: E402

TITLE = "EV Siting Lab · Kraków"


def _mac_chrome(window: webview.Window) -> None:
    """macOS: przezroczysty pasek tytułu – treść sięga pod „światła” okna, jak w natywnych aplikacjach."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSWindowStyleMaskFullSizeContentView, NSWindowTitleHidden
        from PyObjCTools import AppHelper
    except ImportError as exc:  # brak pyobjc – zostaje zwykły pasek tytułu
        print(f"[ui] zwykły pasek tytułu: {exc}", file=sys.stderr)
        return

    def apply() -> None:  # wątek główny (AppKit)
        ns = window.native
        if ns is None:
            return
        ns.setTitlebarAppearsTransparent_(True)
        ns.setTitleVisibility_(NSWindowTitleHidden)
        ns.setStyleMask_(ns.styleMask() | NSWindowStyleMaskFullSizeContentView)

    AppHelper.callAfter(apply)
    # evaluate_js czeka na wynik – wołamy go z wątku zdarzeń, nie z wątku głównego
    window.evaluate_js("document.documentElement.classList.add('mac-chrome')")


def main(debug: bool = False) -> None:
    api = Api()
    window = webview.create_window(TITLE, url=str(HERE / "ui" / "index.html"), js_api=api,
                                   width=1480, height=940, min_size=(1100, 720), background_color="#070B14",
                                   text_select=True)
    api._window = window
    window.events.loaded += lambda: _mac_chrome(window)
    webview.start(debug=debug, private_mode=False)


if __name__ == "__main__":
    main(debug="--debug" in sys.argv)
