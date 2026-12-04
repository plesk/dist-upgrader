# Copyright 2023-2025. WebPros International GmbH. All rights reserved.
import shutil
import os
import unittest

import src.dns as dns


class TestGetIncludeFromBindConfiguration(unittest.TestCase):

    def tearDown(self):
        if os.path.exists("test.conf"):
            os.remove("test.conf")

        if os.path.exists("chroot"):
            shutil.rmtree("chroot")

    def test_no_config_file(self):
        with open("test.conf", "w") as test_bind_config:
            test_bind_config.write('''
options {
    allow-recursion {
        localnets;
    };
    directory "/var";
    pid-file "/var/run/named/named.pid";
};
''')
        self.assertEqual(dns.get_all_includes_from_bind_config("nonexistent.conf"), [])

    def test_one_include(self):
        with open("test.conf", "w") as test_file:
            test_file.write('''
options {
    include "/included.conf";
    allow-recursion {
        localnets;
    };
    directory "/var";
    pid-file "/var/run/named/named.pid";
};
''')

        self.assertEqual(dns.get_all_includes_from_bind_config("test.conf"), ["/included.conf"])

    def test_include_with_spaces(self):
        with open("test.conf", "w") as test_file:
            test_file.write('''
options {
    include    "/included   .conf"  ;  # comment
    allow-recursion {
        localnets;
    };
    directory "/var";
    pid-file "/var/run/named/named.pid";
};
''')
        self.assertEqual(dns.get_all_includes_from_bind_config("test.conf"), ["/included   .conf"])

    def test_include_with_tabs(self):
        with open("test.conf", "w") as test_file:
            test_file.write('''
options {
    include	"/included	.conf"	;
    allow-recursion {
        localnets;
    };
    directory "/var";
    pid-file "/var/run/named/named.pid";
};
''')
        self.assertEqual(dns.get_all_includes_from_bind_config("test.conf"), ["/included	.conf"])

    def test_multiple_includes(self):
        with open("test.conf", "w") as test_file:
            test_file.write('''
options {
    include "/included1.conf";
    include "/included2.conf";
    allow-recursion {
        localnets;
    };
    directory "/var";
    pid-file "/var/run/named/named.pid";
};
''')

        self.assertEqual(dns.get_all_includes_from_bind_config("test.conf"), ["/included1.conf", "/included2.conf"])

    def test_nested_includes(self):
        current_dir = os.getcwd()
        with open("test.conf", "w") as test_file:
            test_file.write(f'''
options {{
    include "{current_dir}/included1.conf";
    include "{current_dir}/included2.conf";
    allow-recursion {{
        localnets;
    }};
    directory "/var";
    pid-file "/var/run/named/named.pid";
}};
''')

        with open("included1.conf", "w") as test_file:
            test_file.write(f'include "{current_dir}/included3.conf";\n')

        with open("included2.conf", "w") as test_file:
            test_file.write(f'include "{current_dir}/included4.conf";\n')

        self.assertEqual(dns.get_all_includes_from_bind_config("test.conf"), [f"{current_dir}/included1.conf",
                                                                              f"{current_dir}/included2.conf",
                                                                              f"{current_dir}/included3.conf",
                                                                              f"{current_dir}/included4.conf"])

        os.remove("included1.conf")
        os.remove("included2.conf")

    def test_chroot_with_absolute_path(self):
        os.makedirs("chroot", exist_ok=True)

        with open("chroot/test.conf", "w") as test_file:
            test_file.write('''
options {
    include "/included.conf";
    allow-recursion {
        localnets;
    };
    directory "/var";
    pid-file "/var/run/named/named.pid";
};
''')
        self.assertEqual(dns.get_all_includes_from_bind_config("/test.conf", chroot_dir="chroot"), ["chroot/included.conf"])

    def test_nested_includes_with_chroot(self):
        os.makedirs("chroot", exist_ok=True)

        with open("chroot/test.conf", "w") as test_file:
            test_file.write('''
options {
    include "/included1.conf";
    include "/included2.conf";
    allow-recursion {
        localnets;
    };
    directory "/var";
    pid-file "/var/run/named/named.pid";
};
''')

        with open("chroot/included1.conf", "w") as test_file:
            test_file.write('include "/subdir/included3.conf";\n')

        with open("chroot/included2.conf", "w") as test_file:
            test_file.write('include "/subdir/included4.conf";\n')

        self.assertEqual(dns.get_all_includes_from_bind_config("test.conf", chroot_dir="chroot"), [
            "chroot/included1.conf",
            "chroot/included2.conf",
            "chroot/subdir/included3.conf",
            "chroot/subdir/included4.conf"
        ])


class TestGetResolvConfNameservers(unittest.TestCase):
    TEST_FILE = "resolv.conf.test"

    def tearDown(self):
        if os.path.exists(self.TEST_FILE):
            os.remove(self.TEST_FILE)

    def _write(self, content: str) -> None:
        with open(self.TEST_FILE, "w", encoding="utf-8") as f:
            f.write(content)

    def test_no_file(self):
        self.assertEqual(dns.get_resolv_conf_nameservers("nonexistent.conf"), [])

    def test_systemd_resolved_stub(self):
        self._write("""# This is /run/systemd/resolve/stub-resolv.conf managed by man:systemd-resolved(8).
nameserver 127.0.0.53
options edns0 trust-ad
search example.com
""")
        self.assertEqual(dns.get_resolv_conf_nameservers(self.TEST_FILE), ["127.0.0.53"])

    def test_several_nameservers_in_order(self):
        self._write("""nameserver 127.0.0.53
nameserver 10.0.0.1
   nameserver   2001:db8::1
""")
        self.assertEqual(dns.get_resolv_conf_nameservers(self.TEST_FILE), ["127.0.0.53", "10.0.0.1", "2001:db8::1"])

    def test_comments_and_other_keywords_ignored(self):
        self._write("""#nameserver 10.0.0.2
; nameserver 10.0.0.3
nameservers 10.0.0.4
nameserver
domain example.com
nameserver 10.0.0.1
""")
        self.assertEqual(dns.get_resolv_conf_nameservers(self.TEST_FILE), ["10.0.0.1"])

    def test_no_nameservers(self):
        self._write("""search example.com
""")
        self.assertEqual(dns.get_resolv_conf_nameservers(self.TEST_FILE), [])


class TestIsResolvConfServedBySystemdResolvedOnly(unittest.TestCase):
    TEST_FILE = "resolv.conf.test"
    UPLINK_FILE = os.path.abspath("uplink-resolv.conf.test")

    def tearDown(self):
        for path in (self.TEST_FILE, self.UPLINK_FILE):
            if os.path.lexists(path):
                os.remove(path)

    def _write(self, path: str, content: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    def _check(self) -> bool:
        return dns.is_resolv_conf_served_by_systemd_resolved_only(self.TEST_FILE, self.UPLINK_FILE)

    def test_no_file(self):
        self.assertFalse(self._check())

    def test_stub_only(self):
        self._write(self.TEST_FILE, """nameserver 127.0.0.53
options edns0 trust-ad
""")
        self.assertTrue(self._check())

    def test_stub_and_other_server(self):
        self._write(self.TEST_FILE, """nameserver 127.0.0.53
nameserver 10.0.0.1
""")
        self.assertFalse(self._check())

    def test_other_server_only(self):
        self._write(self.TEST_FILE, """nameserver 10.0.0.1
""")
        self.assertFalse(self._check())

    def test_symlink_to_uplink_file(self):
        self._write(self.UPLINK_FILE, """nameserver 10.0.0.1
""")
        # Relative, as /etc/resolv.conf -> ../run/systemd/resolve/resolv.conf
        os.symlink(os.path.basename(self.UPLINK_FILE), self.TEST_FILE)
        self.assertTrue(self._check())

    def test_dangling_symlink_to_uplink_file(self):
        os.symlink(self.UPLINK_FILE, self.TEST_FILE)
        self.assertTrue(self._check())
