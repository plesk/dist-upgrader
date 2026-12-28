# Copyright 2023-2026. WebPros International GmbH. All rights reserved.
import os
import shutil
import typing

from pleskdistup.common import action, files


class PrepareLeappConfigurationBackup(action.ActiveAction):
    leapp_configs: typing.List[str]

    def __init__(self) -> None:
        self.name = "prepare leapp configuration backup"
        self.leapp_configs = ["/etc/leapp/files/leapp_upgrade_repositories.repo",
                              "/etc/leapp/files/repomap.csv",
                              "/etc/leapp/files/repomap.json",
                              "/etc/leapp/files/pes-events.json"]

    def _prepare_action(self) -> action.ActionResult:
        for file in self.leapp_configs:
            if os.path.exists(file):
                files.backup_file(file)

        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        for file in self.leapp_configs:
            if os.path.exists(file):
                files.remove_backup(file)

        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        for file in self.leapp_configs:
            if os.path.exists(file):
                files.restore_file_from_backup(file)

        return action.ActionResult()


class UseSystemResolveForLeappContainer(action.ActiveAction):
    path_to_src: str

    def __init__(self) -> None:
        self.name = "configure leapp container to use host's /etc/resolv.conf"
        self.path_to_resolve = "/etc/resolv.conf"
        self.path_to_src = "/etc/leapp/files/resolv.conf"

    def is_required(self) -> bool:
        return os.path.exists(self.path_to_resolve)

    def _prepare_action(self) -> action.ActionResult:
        shutil.copy(self.path_to_resolve, self.path_to_src)
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()
