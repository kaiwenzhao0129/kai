"""Launch the desktop app: `kai-desktop` or `python -m kai.frontend`."""

from __future__ import annotations

import sys

from kai.config import load_config
from kai.errors import KaiError
from kai.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    del argv

    try:
        config = load_config()
    except KaiError as exc:
        print(f"kai-desktop: configuration error: {exc}", file=sys.stderr)
        return 2

    configure_logging(config)
    log = get_logger(__name__)

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print(
            "kai-desktop: PySide6 is not installed.\n"
            '  Install the desktop extra:  pip install -e ".[desktop]"',
            file=sys.stderr,
        )
        return 3

    from kai.frontend.client import BackendClient
    from kai.frontend.window import MainWindow

    log.info("desktop connecting to %s", config.backend.client_url)

    app = QApplication(sys.argv)
    app.setApplicationName("Kai")
    window = MainWindow(
        BackendClient(
            base_url=config.backend.client_url,
            auth_token=config.backend.auth_token,
        )
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
