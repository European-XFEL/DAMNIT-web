"""Where the proposals sit on GPFS, and where DAMNIT keeps its files in one."""

from pathlib import Path

# MyMdC gives every proposal's path under it, whatever the data root.
DEFAULT_DATA_ROOT = Path("/gpfs/exfel/exp")

DAMNIT_PATH = "usr/Shared/amore"
