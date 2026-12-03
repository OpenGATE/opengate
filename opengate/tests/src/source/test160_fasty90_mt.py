#!/usr/bin/env python3
"""Multithreaded fastY90 emission and activity scheduling regression."""

from opengate.sources.fasty90 import get_fasty90_tables
from opengate.tests import utility
from opengate.tests.src.source import test160_fasty90

if __name__ == "__main__":
    paths = utility.get_default_test_paths(__file__, output_folder="test160_mt")
    tables = get_fasty90_tables().GetTables()
    test160_fasty90.check_fixed_count(paths.output / "multi", 3, tables)
    test160_fasty90.check_activity(paths.output / "activity", tables, threads=2)
    utility.test_ok(True)
