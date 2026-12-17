"""Play an interactive game directly from this checkout."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from yahtzee import play_interactive_game


if __name__ == "__main__":
    play_interactive_game()
