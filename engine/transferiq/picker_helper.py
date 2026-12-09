"""Standalone GUI helper used by the frozen Linux engine to show a folder picker."""
from __future__ import annotations

import json


def main() -> None:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        selected = filedialog.askdirectory(
            parent=root, title="Choose a TransferIQ folder", mustexist=True
        )
    finally:
        root.destroy()
    print(json.dumps(selected or None))


if __name__ == "__main__":
    main()
