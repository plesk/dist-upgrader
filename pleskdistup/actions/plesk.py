# Copyright 2023-2026. WebPros International GmbH. All rights reserved.

import os
import subprocess
import typing

from pleskdistup.common import action, dist, motd, packages, plesk, log, util, version


def _change_plesk_components(
    add_components: typing.Optional[typing.Iterable[str]] = None,
    remove_components: typing.Optional[typing.Iterable[str]] = None,
) -> None:
    log.debug(f"Changing Plesk components. Add: {add_components}, remove: {remove_components}")
    if add_components is None and remove_components is None:
        raise ValueError("add_components and remove_components can't be both None")
    add_comp_list = list(add_components) if add_components else []
    rm_comp_list = list(remove_components) if remove_components else []
    if not add_comp_list and not rm_comp_list:
        return
    cmd = ["/usr/sbin/plesk", "installer", "--select-product-id", "plesk", "--select-release-current"]
    # Installation of "panel" is a precaution against accidentally
    # removing Plesk (e.g. removing Postfix without installing msmtp
    # at the same time on Ubuntu 18 has this effect)
    if rm_comp_list and "panel" not in add_comp_list:
        add_comp_list.append("panel")
    for c in add_comp_list:
        cmd += ["--install-component", c]
    for c in rm_comp_list:
        cmd += ["--remove-component", c]
    util.logged_check_call(cmd)


class RemoveMailComponents(action.ActiveAction):
    name: str
    state_dir: str

    def __init__(self, state_dir: str):
        self.name = "remove mail components, switch to msmtp"
        self.state_dir = state_dir

    @property
    def _removed_components_list_file(self) -> str:
        return os.path.join(self.state_dir, "plesk-dist-upgrade-removed_mail_components.txt")

    def _prepare_action(self) -> action.ActionResult:
        mail_components_2_packages = {
            "postfix": "postfix",
            "dovecot": "plesk-dovecot",
            "qmail": "psa-qmail",
            "courier": "psa-courier-imap",
            "spamassassin": "psa-spamassassin",
            "mailman": "psa-mailman",
        }

        log.debug("Checking if there are mail components to remove...")
        components_to_remove = []
        for component, package in mail_components_2_packages.items():
            if packages.is_package_installed(package):
                components_to_remove.append(component)
        if not components_to_remove:
            log.debug("No mail components to remove")
            return action.ActionResult()
        log.debug(f"Mail components to remove: {components_to_remove}")

        with open(self._removed_components_list_file, "w") as f:
            f.write("\n".join(components_to_remove))

        log.debug(f"Replacing {components_to_remove} with msmtp...")
        _change_plesk_components(add_components=["msmtp"], remove_components=components_to_remove)
        return action.ActionResult()

    def _reinstall_removed_components(self):
        if not os.path.exists(self._removed_components_list_file):
            log.warn("File with removed email components list does not exist. The reinstallation is skipped.")
            return action.ActionResult()

        log.debug("Checking if there are mail components to reinstall...")
        with open(self._removed_components_list_file, "r") as f:
            components_to_install = f.read().splitlines()
        if components_to_install:
            log.debug(f"Reinstalling removed mail components: {components_to_install}")
            _change_plesk_components(add_components=components_to_install)

        os.unlink(self._removed_components_list_file)

    def _post_action(self) -> action.ActionResult:
        self._reinstall_removed_components()
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        self._reinstall_removed_components()
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 2 * 60

    def estimate_post_time(self) -> int:
        return 3 * 60

    def estimate_revert_time(self) -> int:
        return 3 * 60


class RemovePleskComponents(action.ActiveAction):
    _name: str
    components_to_remove: typing.List[str]
    state_dir: str
    post_reinstall: bool

    def __init__(
        self,
        components_to_remove: typing.Iterable[str],
        state_dir: str,
        name: str = "remove Plesk components",
        post_reinstall: bool = False,
    ):
        self._name = name
        self.components_to_remove = list(components_to_remove)
        self.state_dir = state_dir
        self.post_reinstall = post_reinstall

    @property
    def name(self) -> str:
        return f"{self._name}: {', '.join(self.components_to_remove)}"

    @name.setter
    def name(self, val: str) -> None:
        self._name = val

    @property
    def _removed_components_list_file(self) -> str:
        return os.path.join(self.state_dir, f"plesk-dist-upgrade-{self.__class__.__name__}.txt")

    def _prepare_action(self) -> action.ActionResult:
        log.debug(f"Going to remove Plesk components: {self.components_to_remove}")
        _change_plesk_components(remove_components=self.components_to_remove)
        with open(self._removed_components_list_file, "w") as f:
            f.write("\n".join(self.components_to_remove))

        return action.ActionResult()

    def _reinstall_removed_components(self) -> None:
        if not os.path.exists(self._removed_components_list_file):
            log.warn("File with removed components list does not exist. The reinstallation is skipped.")

        with open(self._removed_components_list_file, "r") as f:
            components_to_install = f.read().splitlines()

        if components_to_install:
            log.debug(f"Reinstalling removed Plesk components: {components_to_install}")
            _change_plesk_components(add_components=components_to_install)

        os.unlink(self._removed_components_list_file)

    def _post_action(self) -> action.ActionResult:
        if self.post_reinstall:
            self._reinstall_removed_components()
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        self._reinstall_removed_components()
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 2 * 60

    def estimate_post_time(self) -> int:
        return 3 * 60

    def estimate_revert_time(self) -> int:
        return 3 * 60


class UpdatePlesk(action.ActiveAction):
    name: str
    update_cmd_args: typing.List[str]

    def __init__(
        self,
        name: str = "update Plesk",
        update_cmd_args: typing.Optional[typing.Iterable[str]] = None,
    ):
        self.name = name
        self.update_cmd_args = list(update_cmd_args) if update_cmd_args is not None else []

    def _prepare_action(self) -> action.ActionResult:
        # The conversion process removes the python36-lxml package since it conflicts with python3-lxml from AlmaLinux.
        # If the conversion fails for any reason and there is no rollback, we need to reinstall the package.
        # Otherwise, the Plesk installer will encounter issues. The problem with conversion only occurs when
        # new Plesk packages have been published, such as hotfixes, so the impact of the problem is low.
        # However, because we don't do a rollback for every conversion failure, this scenario is possible
        # and could be confusing for users. Therefore, we've decided to handle it proactively.
        if dist.get_distro() == dist.CentOs("7") and not packages.is_package_installed("python36-lxml"):
            packages.install_packages(["python36-lxml"])

        util.logged_check_call(["/usr/sbin/plesk", "installer", "update"] + self.update_cmd_args)
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 3 * 60

    def estimate_post_time(self) -> int:
        return 0

    def estimate_revert_time(self) -> int:
        return 0


class UpdatePleskExtensions(action.ActiveAction):
    _name: str
    extensions_to_update: typing.Optional[typing.Set[str]]
    # An extension post-install fails when the background Plesk update manager takes the apt lock meanwhile
    max_attempts = 3

    # If extensions_to_update is None or empty, all installed extensions are updated
    def __init__(
        self,
        extensions_to_update: typing.Optional[typing.Iterable[str]] = None,
        name: str = "update Plesk extensions",
    ):
        self.extensions_to_update = set(extensions_to_update) if extensions_to_update is not None else None
        if not self.extensions_to_update:
            raise RuntimeError("extensions_to_update may not be empty")
        self._name = name
        self._pending_extensions: typing.Optional[typing.List[str]] = None

    @property
    def name(self):
        res = self._name
        if self.extensions_to_update:
            res += f": {', '.join(sorted(self.extensions_to_update))}"
        return res

    def _prepare_action(self) -> action.ActionResult:
        # A retry must not run the post-install of an already updated extension again
        if self._pending_extensions is None:
            self._pending_extensions = self._find_extensions_to_update()
        while self._pending_extensions:
            plesk.install_extension(self._pending_extensions[0])
            self._pending_extensions.pop(0)
        return action.ActionResult()

    def _find_extensions_to_update(self) -> typing.List[str]:
        try:
            installed_extensions = set(ext[0] for ext in plesk.list_installed_extensions())
        except plesk.PleskDatabaseIsDown:
            log.warn("Plesk database is down, can't retrieve installed extensions")
            installed_extensions = set()

        log.debug(f"Currently installed extensions: {installed_extensions}")
        res_ext = installed_extensions
        if self.extensions_to_update is not None:
            res_ext &= self.extensions_to_update
        ext_list = sorted(res_ext)
        log.debug(f"Going to update extensions: {ext_list}")
        return ext_list

    def _post_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        if self.extensions_to_update is not None:
            extnum = len(self.extensions_to_update)
        else:
            try:
                extnum = len(set(ext[0] for ext in plesk.list_installed_extensions()))
            except plesk.PleskDatabaseIsDown:
                extnum = 0
        return 20 * extnum

    def estimate_post_time(self) -> int:
        return 0

    def estimate_revert_time(self) -> int:
        return 0


class SwitchPleskRepositories(action.ActiveAction):
    to_os_version: str
    name: str

    def __init__(
        self,
        to_os_version: str,
        name: str = "switch Plesk repositories",
    ):
        self.to_os_version = to_os_version
        self.name = name

    def _prepare_action(self) -> action.ActionResult:
        util.logged_check_call([
            "/usr/sbin/plesk", "installer", "--override-os-version",
            self.to_os_version, "--check-updates", "--skip-cleanup",
        ])
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 2 * 60

    def estimate_post_time(self) -> int:
        return 0

    def estimate_revert_time(self) -> int:
        return 0


class EnableEnhancedSecurityMode(action.ActiveAction):
    name: str

    def __init__(
        self,
        name: str = "turn on the enhanced security mode in Plesk (encrypt passwords)",
    ):
        self.name = name

    def _prepare_action(self) -> action.ActionResult:
        util.logged_check_call([
            "/usr/sbin/plesk", "bin", "passwords", "--encrypt",
        ])
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 10

    def estimate_post_time(self) -> int:
        return 0

    def estimate_revert_time(self) -> int:
        return 0


class AssertPleskComponents(action.CheckAction):
    installed: typing.Set[str]
    not_installed: typing.Set[str]
    installed_description: str
    not_installed_description: str
    installed_violations: typing.Set[str]
    not_installed_violations: typing.Set[str]
    is_installer_locked: bool
    _name: str

    def __init__(
        self,
        installed: typing.Optional[typing.Iterable[str]] = None,
        not_installed: typing.Optional[typing.Iterable[str]] = None,
        name: str = "check Plesk components state:",
        installed_description: typing.Optional[str] = None,
        not_installed_description: typing.Optional[str] = None,
    ):
        if installed is None and not_installed is None:
            raise ValueError("'installed' and 'not_installed' can't be both None")
        self.installed = set(installed) if installed is not None else set()
        self.not_installed = set(not_installed) if not_installed is not None else set()
        self._name = name
        self.installed_violations = set()
        self.not_installed_violations = set()

        self._installed_description = "These not installed Plesk components need to be installed before upgrading to the new OS version: {installed_violations}. Please install them using Plesk installer."
        if installed_description is not None:
            self._installed_description = installed_description

        self._not_installed_description = "These installed Plesk components need to be removed before upgrading to the new OS version: {not_installed_violations}. Please remove them using Plesk installer."
        if not_installed_description is not None:
            self._not_installed_description = not_installed_description

        self.is_installer_locked = False

    @property
    def name(self) -> str:
        res = self._name
        if res.endswith(":"):
            comp_list = [f"+{c}" for c in self.installed]
            comp_list += [f"-{c}" for c in self.not_installed]
            comp_list.sort()
            res += f" {', '.join(comp_list)}"
        return res

    @name.setter
    def name(self, val: str) -> None:
        self._name = val

    @property
    def description(self) -> str:
        if self.is_installer_locked:
            return "Plesk Installer is currently running. Please wait until it finishes or call 'plesk installer stop' to abort it."

        desc: typing.List[str] = []
        if self._installed_description and self.installed_violations:
            desc.append(self._installed_description.format(installed_violations=self.installed_violations))
        if self._not_installed_description and self.not_installed_violations:
            desc.append(self._not_installed_description.format(not_installed_violations=self.not_installed_violations))
        if desc:
            return "\n".join(desc)
        return "Plesk components state check passed"

    @description.setter
    def description(self, val: str) -> None:
        raise NotImplementedError

    def _do_check(self) -> bool:
        try:
            comp_list = plesk.list_installed_components()
        except plesk.PleskInstallerBusy:
            log.warn("Plesk Installer is busy, can't retrieve installed components")
            self.is_installer_locked = True
            return False

        log.debug(f"Detected installed Plesk components: {comp_list}")
        # TODO error out for unknown components
        self.installed_violations = set(comp for comp in self.installed if comp not in comp_list or not comp_list[comp].is_installed)
        log.debug(f"Components we want, but don't have: {self.installed_violations}")
        self.not_installed_violations = set(comp for comp in self.not_installed if comp in comp_list and comp_list[comp].is_installed)
        log.debug(f"Components we have, but don't want: {self.not_installed_violations}")
        return not self.installed_violations and not self.not_installed_violations


class AssertPleskInstallerNotInProgress(action.CheckAction):
    def __init__(self):
        self.name = "check if Plesk installer is in progress"
        self.description = """The conversion process cannot continue because Plesk Installer is working.
\tPlease wait until it finishes or call 'plesk installer stop' to abort it.
"""

    def _do_check(self) -> bool:
        installer_status = subprocess.check_output(
            ["/usr/sbin/plesk", "installer", "--query-status", "--enable-xml-output"],
            universal_newlines=True,
        )
        return ("query_ok" in installer_status)


class AssertMinPleskVersion(action.CheckAction):
    min_version: version.PleskVersion
    _name: str
    _description: str

    def __init__(
        self,
        min_version: str,
        name: str = "check for minimal Plesk version {min_version}",
        description: str = "Only Plesk Obsidian {min_version} or later is supported. Please upgrade Plesk and try again.",
    ):
        self.min_version = version.PleskVersion(min_version)
        self._name = name
        self._description = description

    @property
    def name(self) -> str:
        return self._name.format(min_version=self.min_version)

    @name.setter
    def name(self, val: str) -> None:
        self._name = val

    @property
    def description(self) -> str:
        return self._description.format(min_version=self.min_version)

    @description.setter
    def description(self, val: str) -> None:
        self._description = val

    def _do_check(self) -> bool:
        try:
            cur_version = plesk.get_plesk_version()
            log.debug(f"Checking if cur_version >= min_version ({cur_version} >= {self.min_version})")
            return cur_version >= self.min_version
        except Exception as e:
            log.err(f"Checking Plesk version has failed with error: {e}")
            raise


class AssertPleskVersionIsAvailable(action.CheckAction):
    _description_template: str

    def __init__(self, allow_unavailable_version: bool = False):
        self.name = "check if currently installed Plesk version is available"
        self.description = "Currently installed Plesk version is not available on autoinstall.plesk.com. Please upgrade Plesk to the latest version by 'plesk installer'"
        self._description_template = (
            "Currently installed Plesk version {current_version} is not available on autoinstall.plesk.com. "
            "If this is an outdated version, please upgrade Plesk to the latest version by 'plesk installer'. "
            "If this is a Testing/in-progress build, use --allow-unavailable-plesk-version to proceed with the conversion anyway."
        )
        self._allow_unavailable_version = allow_unavailable_version

    def _do_check(self) -> bool:
        try:
            available_versions = plesk.get_available_plesk_versions()
            if available_versions == []:
                log.warn("Unable to retrieve available versions from autoinstall.plesk.com")
                self.description = "Unable to verify whether the currently installed Plesk version is available on autoinstall.plesk.com. Please check network connectivity to autoinstall.plesk.com and try again."
                return False
            current_version = plesk.get_plesk_version()
            # The product list does not contain information about hotfixes, so our comparison can't be so accurate
            # However, we are attempting to determine if the Plesk repository is accessible. Repositories are
            # linked to the main part of the version (e.g., 18.0.50,18.0.51) and are shared between hotfix
            # Therefore, we should not compare hotfix part in this case, as we are aware that the repository
            # for the currently installed version is available.
            current_version.hotfix = 0

            log.debug(f"Received available versions of plesk are: {available_versions}")
            log.debug(f"Plesk version installed on the host is '{current_version}'")

            if current_version not in available_versions:
                if self._allow_unavailable_version:
                    log.warn(
                        f"Plesk version {current_version} is not available on autoinstall.plesk.com, "
                        "continuing anyway due to --allow-unavailable-plesk-version"
                    )
                    return True
                self.description = self._description_template.format(current_version=current_version)
                return False

            return True
        except Exception as e:
            log.err(f"Checking Plesk version has failed with error: {e}")
            raise


class PostRetrieveLicenseKeys(action.ActiveAction):
    """Some additional licenses, such as TuxCare ELS, should be regenerated for the new OS.

        Retrieving all keys may pose a risk, as some keys could become corrupted or invalid after conversion, which is not intended.
        All keys are retrieved because it is currently not possible to retrieve the key only for a specific product using the CLI.
        Changes in the CLI would tie the implementation to the Plesk version.
        By using this action, you accept the associated risk.
    """

    def __init__(self) -> None:
        self.name = "retrieve license keys"

    def _prepare_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        util.logged_check_call([
            "/usr/sbin/plesk", "bin", "license", "--retrieve",
        ])
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 0

    def estimate_post_time(self) -> int:
        return 30

    def estimate_revert_time(self) -> int:
        return 0


class RestoreMissingNginx(action.ActiveAction):
    nginx_config_path: str

    def __init__(self, nginx_config_path: str = "/etc/nginx/nginx.conf") -> None:
        self.name = "restore nginx if it was removed during the conversion"
        self.nginx_config_path = nginx_config_path
        self.motd_preserved_message_fmt: str = (
            "The nginx configuration file {config_path!r} was replaced with the one from the new package."
            "Your previous configuration has been preserved as {preserved_path!r}."
        )

    def _is_required(self) -> bool:
        return packages.is_package_installed("sw-nginx")

    def _prepare_action(self) -> action.ActionResult:
        return action.ActionResult()

    # When sw-nginx is reinstalled or updated and the original nginx config file has been customized,
    # we replace the config with the one from the file, so we should notify the user.
    def _notify_about_preserved_configuration(self) -> None:
        old_suffix, _ = packages.get_package_conflict_file_extensions()
        preserved_config_path = self.nginx_config_path + old_suffix
        if not os.path.exists(preserved_config_path):
            return

        log.warn(
            f"The customized nginx configuration {self.nginx_config_path!r} was replaced"
        )
        motd.add_finish_ssh_login_message(self.motd_preserved_message_fmt.format(
            config_path=self.nginx_config_path,
            preserved_path=preserved_config_path,
        ))

    def _post_action(self) -> action.ActionResult:
        if not packages.is_package_installed("sw-nginx"):
            util.logged_check_call(["/usr/sbin/plesk", "installer", "add", "--components", "nginx"])

        self._notify_about_preserved_configuration()
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_post_time(self) -> int:
        return 3 * 60
