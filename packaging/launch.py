"""Frozen-app entry point (PyInstaller). Keeps freeze_support first so spawned
simulation worker processes re-enter cleanly."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from speakersim_app.main import main
    sys.exit(main())
