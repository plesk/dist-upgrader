# Copyright 1999-2026. WebPros International GmbH. All rights reserved.

import unittest
import os
import tempfile

import src.packages as packages


class TestPackages(unittest.TestCase):
    TMP_CONF_FILE = 'packagestests_tmp.conf'

    def setUp(self):
        pass

    def tearDown(self):
        self._rm_conflict(self.TMP_CONF_FILE)

    def _create_conflict(self, filepath: str) -> str:
        _, new_ext = packages.get_package_conflict_file_extensions()
        p = filepath + new_ext
        with open(p, 'w') as f:
            f.write("test test")
        return p

    def _rm_conflict(self, filepath: str) -> None:
        _, new_ext = packages.get_package_conflict_file_extensions()
        if os.path.exists(filepath + new_ext):
            os.remove(filepath + new_ext)

    def test_exists(self):
        conflict = self._create_conflict(self.TMP_CONF_FILE)
        self.assertEqual(
            conflict,
            packages.get_conflict_file(self.TMP_CONF_FILE)
        )

    def test_not_exists(self):
        self._rm_conflict(self.TMP_CONF_FILE)
        self.assertFalse(
            bool(packages.get_conflict_file(self.TMP_CONF_FILE))
        )


class TestPackageList(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "packages.list")

    def test_read_without_path(self):
        self.assertEqual(packages.read_package_list(None), set())

    def test_read_without_file(self):
        self.assertEqual(packages.read_package_list(self.path), set())

    def test_add_writes_sorted_unique_lines(self):
        for pkg in ("second", "first", "second"):
            packages.add_to_package_list(self.path, pkg)
        self.assertEqual(packages.read_package_list(self.path), {"first", "second"})
        with open(self.path) as f:
            self.assertEqual(f.read(), "first\nsecond\n")

    def test_remove_keeps_other_packages(self):
        packages.add_to_package_list(self.path, "first")
        packages.add_to_package_list(self.path, "second")
        packages.remove_from_package_list(self.path, "first")
        self.assertEqual(packages.read_package_list(self.path), {"second"})

    def test_remove_last_package_deletes_file(self):
        packages.add_to_package_list(self.path, "first")
        packages.remove_from_package_list(self.path, "first")
        self.assertFalse(os.path.exists(self.path))

    def test_remove_absent_package(self):
        packages.remove_from_package_list(self.path, "first")
        self.assertFalse(os.path.exists(self.path))
        packages.add_to_package_list(self.path, "second")
        packages.remove_from_package_list(self.path, "first")
        self.assertEqual(packages.read_package_list(self.path), {"second"})
