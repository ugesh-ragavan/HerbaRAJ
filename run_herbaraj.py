"""Entry point for HerbaRAJ — Bold Botanical Wellness-Tech AI Workspace."""
from __future__ import annotations

import sys

if __name__ == "__main__":
    if "--hud" in sys.argv:
        import main
        main.main()
    else:
        from herbaraj.ui.workspace import launch_workspace
        sys.exit(launch_workspace())
