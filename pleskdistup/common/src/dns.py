# Copyright 2023-2025. WebPros International GmbH. All rights reserved.
import os
from typing import Deque, List
from collections import deque

from . import log


RESOLV_CONF_PATH = "/etc/resolv.conf"
SYSTEMD_RESOLVED_STUB_ADDRESS = "127.0.0.53"
SYSTEMD_RESOLVED_UPLINK_RESOLV_CONF_PATH = "/run/systemd/resolve/resolv.conf"


def get_all_includes_from_bind_config(config_file: str, chroot_dir: str = "") -> List[str]:
    includes: List[str] = []

    if os.path.isabs(config_file):
        config_file = chroot_dir + config_file
    else:
        config_file = os.path.join(chroot_dir, config_file)

    if not os.path.exists(config_file):
        return includes

    queue: Deque[str] = deque([config_file])

    while queue:
        current_file = queue.popleft()
        if not os.path.exists(current_file):
            continue

        with open(current_file) as f:
            for line in f:
                line = line.strip()
                if line.startswith("include"):
                    include_file = line.split('"')[1]

                    if not os.path.isabs(include_file):
                        log.warn(f"Relative include path directive {line!r} from {current_file!r} is not supported. Skipping.")
                        continue

                    include_file = chroot_dir + include_file

                    includes.append(include_file)
                    queue.append(include_file)

    return includes


def get_resolv_conf_nameservers(path: str = RESOLV_CONF_PATH) -> List[str]:
    """Return the addresses of the nameserver lines of resolv.conf, in order; [] when there is no file."""
    if not os.path.exists(path):
        return []

    nameservers: List[str] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            fields = line.split()
            if len(fields) >= 2 and fields[0] == "nameserver":
                nameservers.append(fields[1])
    return nameservers


def is_resolv_conf_served_by_systemd_resolved_only(
    path: str = RESOLV_CONF_PATH,
    uplink_path: str = SYSTEMD_RESOLVED_UPLINK_RESOLV_CONF_PATH,
) -> bool:
    """Return whether resolv.conf leads to systemd-resolved only, so DNS stops working when systemd-resolved does."""
    # True when:
    # - only the stub address is in use, otherwise dns will just fallback to the next one in config
    # - config is a symlink to the file systemd-resolved uses and fills, because without
    #   systemd-resolved it will be a broken link
    return get_resolv_conf_nameservers(path) == [SYSTEMD_RESOLVED_STUB_ADDRESS] or os.path.realpath(path) == uplink_path
