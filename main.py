# main.py
# Purpose: Start the STAGESYNQ application.

import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)
sys.path.insert(0, BASE_DIR)

try:
    from ui import StageSynqApp
except ImportError as error:
    print("\nA required package is missing:", error)
    print("Install everything with:   python -m pip install -r requirements.txt\n")
    input("Press Enter to close...")
    sys.exit(1)

if __name__ == "__main__":
    app = StageSynqApp()
    app.mainloop()
