"""Wrapper: ``python scripts/check_hf_access.py`` = ``python -m se363_experiment_a.hf_access``."""

import sys

from se363_experiment_a.hf_access import main

if __name__ == "__main__":
    sys.exit(main())
