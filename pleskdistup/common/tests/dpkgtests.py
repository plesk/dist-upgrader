# Copyright 2023-2026. WebPros International GmbH. All rights reserved.
import os
import subprocess
import unittest
import unittest.mock as mock
import shutil
import sys
import tempfile

import src.dpkg as dpkg


class TestGetDPKGRepositoriesUrls(unittest.TestCase):

    def tearDown(self):
        if os.path.exists("test.list"):
            os.remove("test.list")

    def test_no_config_file(self):
        self.assertEqual(dpkg.get_repositories_urls("nonexistent.list"), set())

    def test_simple_repository(self):
        with open("test.list", "w") as test_file:
            test_file.write('''
deb http://example.com/repo/ubuntu focal main
deb-src http://example.com/repo/ubuntu focal main
''')
        self.assertEqual(dpkg.get_repositories_urls("test.list"), set(["http://example.com/repo/ubuntu/dists/focal"]))

    def test_repository_with_comments(self):
        with open("test.list", "w") as test_file:
            test_file.write('''
deb http://example.com/repo/ubuntu focal main
# This is a comment
deb-src http://example.com/repo/ubuntu focal main
# Another comment
''')
        self.assertEqual(dpkg.get_repositories_urls("test.list"), set(["http://example.com/repo/ubuntu/dists/focal"]))

    def test_repository_with_spaces(self):
        with open("test.list", "w") as test_file:
            test_file.write('''
deb    http://example.com/repo/ubuntu    focal    main
deb-src    http://example.com/repo/ubuntu    focal    main
''')
        self.assertEqual(dpkg.get_repositories_urls("test.list"), set(["http://example.com/repo/ubuntu/dists/focal"]))

    def test_repository_with_tabs(self):
        with open("test.list", "w") as test_file:
            test_file.write('''
deb\thttp://example.com/repo/ubuntu\tfocal\tmain
deb-src http://example.com/repo/ubuntu focal main
''')
        self.assertEqual(dpkg.get_repositories_urls("test.list"), set(["http://example.com/repo/ubuntu/dists/focal"]))

    def test_https_repository(self):
        with open("test.list", "w") as test_file:
            test_file.write('''
deb https://example.com/repo/ubuntu focal main
deb-src http://example.com/repo/ubuntu focal main
''')
        self.assertEqual(dpkg.get_repositories_urls("test.list"), set(["https://example.com/repo/ubuntu/dists/focal", "http://example.com/repo/ubuntu/dists/focal"]))


class TestGetDPKGRepositoryMetafileUrl(unittest.TestCase):

    def test_simple_case(self):
        self.assertEqual(dpkg.get_repository_metafile_url("http://example.com/repo/ubuntu/dists/focal"), "http://example.com/repo/ubuntu/dists/focal/Release")


class TestFindEnabledRepository(unittest.TestCase):
    TEST_DIR = "./test.list.d"

    def setUp(self):
        os.makedirs(self.TEST_DIR, exist_ok=True)

    def tearDown(self):
        if os.path.exists(self.TEST_DIR):
            shutil.rmtree(self.TEST_DIR)

        if os.path.exists(os.path.join(self.TEST_DIR, "test.list")):
            os.remove(os.path.join(self.TEST_DIR, "test.list"))

    def test_no_config_file(self):
        self.assertFalse(dpkg.is_repository_url_enabled("example.com"))

    def test_repository_not_present(self):
        with open(os.path.join(self.TEST_DIR, "test.list"), "w") as test_file:
            test_file.write('''
deb http://example.com/repo/ubuntu focal main
deb-src http://example.com/repo/ubuntu focal main
''')
        self.assertFalse(dpkg.is_repository_url_enabled("nonexistent.repo", sources_dir=self.TEST_DIR))

    def test_repository_present(self):
        with open(os.path.join(self.TEST_DIR, "test.list"), "w") as test_file:
            test_file.write('''
deb http://example.com/repo/ubuntu focal main
deb-src http://example.com/repo/ubuntu focal main
''')
        self.assertTrue(dpkg.is_repository_url_enabled("example.com/repo/ubuntu", sources_dir=self.TEST_DIR))

    def test_repository_present_but_commented(self):
        with open(os.path.join(self.TEST_DIR, "test.list"), "w") as test_file:
            test_file.write('''
deb http://example2.com/repo/ubuntu focal main
deb-src http://example2.com/repo/ubuntu focal main
# deb http://example.com/repo/ubuntu focal main
# deb-src http://example.com/repo/ubuntu focal main
''')
        self.assertFalse(dpkg.is_repository_url_enabled("example.com/repo/ubuntu", sources_dir=self.TEST_DIR))

    def test_multiple_files(self):
        with open(os.path.join(self.TEST_DIR, "test1.list"), "w") as test_file:
            test_file.write('''
deb http://example1.com/repo/ubuntu focal main
deb-src http://example1.com/repo/ubuntu focal main
''')
        with open(os.path.join(self.TEST_DIR, "test2.list"), "w") as test_file:
            test_file.write('''
deb http://example2.com/repo/ubuntu focal main
deb-src http://example2.com/repo/ubuntu focal main
''')
        self.assertTrue(dpkg.is_repository_url_enabled("example1.com/repo/ubuntu", sources_dir=self.TEST_DIR))
        self.assertTrue(dpkg.is_repository_url_enabled("example2.com/repo/ubuntu", sources_dir=self.TEST_DIR))

    def test_repository_in_sources_list(self):
        sources_list = os.path.join(self.TEST_DIR, "sources.list")
        os.makedirs(os.path.join(self.TEST_DIR, "sources.list.d"))
        with open(sources_list, "w") as test_file:
            test_file.write("deb http://example.com/repo/ubuntu focal main\n")
        self.assertTrue(dpkg.is_repository_url_enabled(
            "example.com/repo/ubuntu", sources_dir=os.path.join(self.TEST_DIR, "sources.list.d"), sources_list=sources_list,
        ))
        self.assertFalse(dpkg.is_repository_url_enabled(
            "example2.com/repo/ubuntu", sources_dir=os.path.join(self.TEST_DIR, "sources.list.d"), sources_list=sources_list,
        ))

    def test_no_sources_list(self):
        with open(os.path.join(self.TEST_DIR, "test.list"), "w") as test_file:
            test_file.write("deb http://example.com/repo/ubuntu focal main\n")
        self.assertTrue(dpkg.is_repository_url_enabled(
            "example.com/repo/ubuntu", sources_dir=self.TEST_DIR, sources_list=os.path.join(self.TEST_DIR, "nonexistent.list"),
        ))


class TestParseAptGetPrintUris(unittest.TestCase):
    def test_empty_output(self):
        self.assertEqual(dpkg._parse_apt_get_print_uris(""), [])

    def test_several_packages(self):
        # apt 2.2 prints no hash for a package from a Packages index without one, apt 3 prints MD5Sum
        data = (
            "'http://deb.debian.org/debian-security/pool/updates/main/s/sysstat/sysstat_12.5.2-2%2bdeb11u1_amd64.deb' "
            "sysstat_12.5.2-2+deb11u1_amd64.deb 603460 \n"
            "'https://example.com/debian/pool/main/b/bind9/bind9_1%3a9.16.50-1~deb11u2_amd64.deb' "
            "bind9_1%3a9.16.50-1~deb11u2_amd64.deb 503012 MD5Sum:4567ef01\n"
        )
        self.assertEqual(dpkg._parse_apt_get_print_uris(data), [
            "http://deb.debian.org/debian-security/pool/updates/main/s/sysstat/sysstat_12.5.2-2%2bdeb11u1_amd64.deb",
            "https://example.com/debian/pool/main/b/bind9/bind9_1%3a9.16.50-1~deb11u2_amd64.deb",
        ])

    def test_other_lines_ignored(self):
        data = (
            "Reading package lists...\n"
            "W: Some warning with 'quotes' inside\n"
            "'http://example.com/pool/a/a_1_all.deb' a_1_all.deb 10 SHA256:00\n"
        )
        self.assertEqual(dpkg._parse_apt_get_print_uris(data), ["http://example.com/pool/a/a_1_all.deb"])


class TestGetUpgradeDownloadUris(unittest.TestCase):
    @mock.patch("subprocess.check_output", return_value="'http://example.com/pool/a/a_1_all.deb' a_1_all.deb 10 \n")
    def test_command(self, check_output):
        self.assertEqual(dpkg.get_upgrade_download_uris(), ["http://example.com/pool/a/a_1_all.deb"])
        self.assertEqual(check_output.call_args[0][0], ["/usr/bin/apt-get", "--print-uris", "-qq", "upgrade"])
        self.assertEqual(check_output.call_args[1]["env"]["LC_ALL"], "C")

    @mock.patch("subprocess.check_output", return_value="")
    def test_allow_downgrade(self, check_output):
        dpkg.get_upgrade_download_uris(allow_downgrade=True)
        self.assertEqual(check_output.call_args[0][0], ["/usr/bin/apt-get", "--print-uris", "-qq", "upgrade", "--allow-downgrades"])


def _dpkg_query_result(returncode: int, stdout: str) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


class TestPackageStatus(unittest.TestCase):

    @mock.patch("src.dpkg.log.warn")
    @mock.patch("src.dpkg.subprocess.run", return_value=_dpkg_query_result(1, ""))
    def test_unknown_package(self, _, mock_warn):
        self.assertIsNone(dpkg.get_package_status("grub-pc"))
        self.assertFalse(dpkg.is_package_installed("grub-pc"))
        self.assertFalse(dpkg.is_package_present("grub-pc"))
        mock_warn.assert_not_called()

    @mock.patch("src.dpkg.log.warn")
    @mock.patch("src.dpkg.subprocess.run", return_value=_dpkg_query_result(2, ""))
    def test_dpkg_query_fatal_error(self, _, mock_warn):
        self.assertIsNone(dpkg.get_package_status("grub-pc"))
        self.assertFalse(dpkg.is_package_installed("grub-pc"))
        self.assertFalse(dpkg.is_package_present("grub-pc"))
        mock_warn.assert_called()

    @mock.patch("src.dpkg.subprocess.run", return_value=_dpkg_query_result(0, "not-installed"))
    def test_not_installed(self, _):
        self.assertEqual(dpkg.get_package_status("grub-pc"), "not-installed")
        self.assertFalse(dpkg.is_package_installed("grub-pc"))
        self.assertFalse(dpkg.is_package_present("grub-pc"))

    @mock.patch("src.dpkg.subprocess.run", return_value=_dpkg_query_result(0, "config-files"))
    def test_config_files_only(self, _):
        self.assertEqual(dpkg.get_package_status("grub-pc"), "config-files")
        self.assertFalse(dpkg.is_package_installed("grub-pc"))
        self.assertFalse(dpkg.is_package_present("grub-pc"))

    @mock.patch("src.dpkg.subprocess.run", return_value=_dpkg_query_result(0, "half-configured"))
    def test_half_configured(self, _):
        self.assertEqual(dpkg.get_package_status("grub-pc"), "half-configured")
        self.assertFalse(dpkg.is_package_installed("grub-pc"))
        self.assertTrue(dpkg.is_package_present("grub-pc"))

    @mock.patch("src.dpkg.subprocess.run", return_value=_dpkg_query_result(0, "unpacked"))
    def test_unpacked(self, _):
        self.assertEqual(dpkg.get_package_status("grub-pc"), "unpacked")
        self.assertFalse(dpkg.is_package_installed("grub-pc"))
        self.assertTrue(dpkg.is_package_present("grub-pc"))

    @mock.patch("src.dpkg.subprocess.run", return_value=_dpkg_query_result(0, "installed"))
    def test_installed(self, mock_run):
        self.assertEqual(dpkg.get_package_status("grub-pc"), "installed")
        self.assertTrue(dpkg.is_package_installed("grub-pc"))
        self.assertTrue(dpkg.is_package_present("grub-pc"))
        for call in mock_run.call_args_list:
            self.assertEqual(call[0][0], ["/usr/bin/dpkg-query", "--showformat", "${db:Status-status}", "--show", "grub-pc"])


class TestDoDistupgrade(unittest.TestCase):
    BASE_CMD = ["apt-get", "dist-upgrade", "-y"] + dpkg.APT_CHOOSE_OLD_FILES_OPTIONS

    @mock.patch("src.dpkg._exec_retry_when_locked")
    def test_without_extra_packages(self, mock_exec):
        dpkg.do_distupgrade()
        mock_exec.assert_called_once_with(self.BASE_CMD, None)

    @mock.patch("src.dpkg._exec_retry_when_locked")
    def test_extra_packages_and_retry_intervals(self, mock_exec):
        dpkg.do_distupgrade([1, 2], extra_packages={"second", "first"})
        mock_exec.assert_called_once_with(self.BASE_CMD + ["first", "second"], [1, 2])


class TestPackageManagerLock(unittest.TestCase):
    HOLD_LOCK_SCRIPT = (
        "import fcntl, sys, time\n"
        "f = open(sys.argv[1], 'w')\n"
        "fcntl.lockf(f, fcntl.LOCK_EX)\n"
        "print('locked', flush=True)\n"
        "time.sleep(float(sys.argv[2]))\n"
    )

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.lock_file = os.path.join(self.tmpdir, "lock")
        open(self.lock_file, "w").close()

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def _hold_lock(self, seconds: float) -> subprocess.Popen:
        holder = subprocess.Popen([sys.executable, "-c", self.HOLD_LOCK_SCRIPT, self.lock_file, str(seconds)],
                                  stdout=subprocess.PIPE, universal_newlines=True)
        assert holder.stdout is not None
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.addCleanup(holder.stdout.close)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        return holder

    def test_missing_file_is_free(self):
        self.assertIsNone(dpkg.get_lock_holder(os.path.join(self.tmpdir, "missing")))

    def test_unlocked_file_is_free(self):
        self.assertIsNone(dpkg.get_lock_holder(self.lock_file))

    def test_holder_pid(self):
        holder = self._hold_lock(30)
        self.assertEqual(dpkg.get_lock_holder(self.lock_file), holder.pid)

    def test_is_locked_free(self):
        self.assertFalse(dpkg.is_locked([self.lock_file, os.path.join(self.tmpdir, "missing")]))

    def test_is_locked_held(self):
        other_file = os.path.join(self.tmpdir, "other")
        open(other_file, "w").close()
        self._hold_lock(30)
        self.assertTrue(dpkg.is_locked([other_file, self.lock_file]))
