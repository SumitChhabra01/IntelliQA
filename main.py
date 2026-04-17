"""IntelliQA entrypoint.

Examples
--------
    python main.py generate RTM-101
    python main.py generate RTM-101 RTM-102
    python main.py run RTM-101
    python main.py run --suite smoke
    python main.py run --suite regression
    python main.py run --path tests/manual
    python main.py sync-jira RTM-101
    python main.py cache clear
    python main.py validate RTM-101
"""

from __future__ import annotations

from src.cli.app import app


if __name__ == "__main__":
    app()
