# Copyright 1999 - 2026. WebPros International GmbH. All rights reserved.

import os

from pleskdistup.common import util
from .systemd import StopStartServices


# ToDo. Implement DEB-based support: _is_required shells out to chkconfig,
# RHEL-family legacy init tooling with no DEB equivalent (would need
# "systemctl is-enabled proftpd" or checking /etc/xinetd.d instead).
class PostStartProftpd(StopStartServices):
    def __init__(self) -> None:
        super().__init__(["proftpd.socket"], disable_on_prep=False)

    def _is_required(self) -> bool:
        try:
            out = util.logged_check_call(["/usr/sbin/chkconfig", "ftp_psa", "--list"])
            for line in out.splitlines():
                parts = line.split()
                if len(parts) > 1 and parts[0] == "ftp_psa":
                    if parts[1] == "on":
                        return True
                    return False
        except Exception:
            pass
        return os.path.isfile("/etc/xinetd.d/ftp_psa")
