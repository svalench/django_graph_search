"""Entry point for the standalone demo."""

import os
import sys

from django.core.management import execute_from_command_line

if __name__ == "__main__":
    # Keep PyTorch and FAISS on one OpenMP thread on Apple Silicon.
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "store_settings")
    execute_from_command_line(sys.argv)
