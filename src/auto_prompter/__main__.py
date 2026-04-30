from __future__ import annotations

import logging
import os
from pathlib import Path

import webview

from .api import JsApi


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("AUTOPROMPTER_LOG", "INFO"),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    api = JsApi()
    frontend = Path(__file__).parent / "frontend" / "index.html"

    window = webview.create_window(
        title="auto-prompter",
        url=str(frontend),
        js_api=api,
        width=1280,
        height=720,
        background_color="#000000",
    )
    api.bind_window(window)
    webview.start()


if __name__ == "__main__":
    main()
