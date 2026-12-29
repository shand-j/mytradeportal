"""Root pytest configuration."""

import sys
from pathlib import Path

# Add service paths so pytest can import modules without PYTHONPATH tweaks.
ROOT = Path(__file__).parent
# Prefer this checkout's shared package over an editable install from another
# worktree; otherwise new Settings fields can silently disappear in test runs.
sys.path.insert(0, str(ROOT / "packages" / "shared" / "py"))
sys.path.insert(0, str(ROOT / "services" / "api"))
sys.path.insert(0, str(ROOT / "services" / "data-pipeline" / "src"))
