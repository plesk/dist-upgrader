# Copyright 2023-2026. WebPros International GmbH. All rights reserved.

import os
import re
import shutil
import subprocess
import typing
import urllib.parse

from pleskdistup.common import action, dns, dpkg, files, log, motd, packages, plesk, rpm, systemd, util


class AssertPackageIsNotInstalled(action.CheckAction):
    def __init__(self, package_name: str, description: typing.Optional[str] = None):
        self.package_name = package_name
        self.name = f"checking if the '{package_name}' package is installed"
        if description:
            self.description = description
        else:
            self.description = f"The '{package_name}' package is installed. Please remove it to proceed with the conversion."

    def _do_check(self) -> bool:
        return not packages.is_package_installed(self.package_name)


class AssertAncientDebPackagesNotInstalled(action.CheckAction):
    ancientOSes: typing.List[str]

    def __init__(self, ancientOSes: typing.List[str]):
        self.name = "checking if any ancient package(s) installed"
        self.description = """Probably leaked, ancient package(s) found.
\tTo proceed with the conversion, please remove all those packages or run with `--skip-ancient-packages`:
\t- {}
"""
        self.ancientOSes = ancientOSes

    def _do_check(self) -> bool:
        ancients = []
        for pkg, ver in packages.get_installed_packages_list("*"):
            for o in self.ancientOSes:
                if o in ver:
                    ancients.append((pkg, ver))

        if not ancients:
            return True
        self.description = self.description.format(
            "\n\t- ".join([pkg + "-" + ver for pkg, ver in ancients]))
        return False


class ReinstallSystemd(action.ActiveAction):
    name: str

    def __init__(self, name: str = "reinstalling systemd"):
        self.name = name

    def _prepare_action(self) -> action.ActionResult:
        packages.install_packages(["systemd"])
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 30

    def estimate_post_time(self) -> int:
        return 0

    def estimate_revert_time(self) -> int:
        return 0


class InstallPackages(action.ActiveAction):
    packages_to_install: typing.List[str]
    _name: str
    post_remove: bool
    protected_packages: typing.List[str]

    # protected_packages = None means the default, pass [] to disable
    # protection against removal
    def __init__(
        self,
        packages_to_install: typing.Iterable[str],
        name: str = "installing packages",
        post_remove: bool = False,
        protected_packages: typing.Optional[typing.Iterable[str]] = None,
    ):
        self.packages_to_install = list(packages_to_install)
        self._name = name
        self.post_remove = post_remove
        self.protected_packages = list(protected_packages) if protected_packages is not None else ["plesk-core", "psa", "plesk-web-hosting"]

    @property
    def name(self) -> str:
        return f"{self._name}: {', '.join(self.packages_to_install)}"

    @name.setter
    def name(self, val: str) -> None:
        self._name = val

    def _prepare_action(self) -> action.ActionResult:
        dpkg.safely_install_packages(self.packages_to_install, protected_pkgs=self.protected_packages)
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        if self.post_remove:
            packages.remove_packages(self.packages_to_install)
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        packages.remove_packages(self.packages_to_install)
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 20 * len(self.packages_to_install)

    def estimate_post_time(self) -> int:
        if self.post_remove:
            return self.estimate_revert_time()
        return 0

    def estimate_revert_time(self) -> int:
        return self.estimate_prepare_time()


def _is_dns_served_by_systemd_resolved_only() -> bool:
    if not systemd.is_service_active("systemd-resolved.service"):
        return False
    return dns.is_resolv_conf_served_by_systemd_resolved_only()


class AddSystemdResolvedToDistupgradePackages(action.ActiveAction):
    """
    Install systemd-resolved during the dist-upgrade to a release where it is a package only
    recommended by systemd, so apt may leave it out and DNS stops working.
    """
    package_name: str = "systemd-resolved"

    def __init__(self, extra_packages_path: str, name: str = "adding systemd-resolved to the dist-upgrade packages"):
        self.extra_packages_path = extra_packages_path
        self.name = name

    def _is_required(self) -> bool:
        return _is_dns_served_by_systemd_resolved_only()

    def _prepare_action(self) -> action.ActionResult:
        packages.add_to_package_list(self.extra_packages_path, self.package_name)
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        packages.remove_from_package_list(self.extra_packages_path, self.package_name)
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        packages.remove_from_package_list(self.extra_packages_path, self.package_name)
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 1


class InstallSystemdResolvedSplitFromSystemd(action.ActiveAction):
    """Keep DNS working across the dist-upgrade that splits systemd-resolved out of systemd (251.3) into a package."""
    finish_message_fmt: str = """\tsystemd-resolved could not be installed after the dist-upgrade: {error}
\tThe server resolves names through the servers listed in {resolv_conf}. To return to systemd-resolved, call:
\t- apt-get install systemd-resolved
"""

    def __init__(self, name: str = "switching DNS to the upstream servers of systemd-resolved until its new package is installed"):
        self.name = name

    def _is_required(self) -> bool:
        return _is_dns_served_by_systemd_resolved_only()

    def _is_revert_after_fail_required(self) -> bool:
        return True

    def _prepare_action(self) -> action.ActionResult:
        if not files.backup_exists(dns.RESOLV_CONF_PATH):
            files.backup_file(dns.RESOLV_CONF_PATH, keep_symlink=True)
        # Removed first: copying onto a symlink would change the files of systemd-resolved in /run instead
        os.remove(dns.RESOLV_CONF_PATH)
        shutil.copyfile(dns.SYSTEMD_RESOLVED_UPLINK_RESOLV_CONF_PATH, dns.RESOLV_CONF_PATH)
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        # We don't restore the original file but rewrite it here instead, because we expect
        # the new systemd-resolved to install its own file and likely won't work properly with the old one.
        files.backup_file(dns.RESOLV_CONF_PATH)
        try:
            dpkg.install_packages(["systemd-resolved"])
        except Exception as ex:
            log.err(f"Unable to install systemd-resolved: {ex}")
            files.restore_file_from_backup(dns.RESOLV_CONF_PATH)
            motd.add_finish_ssh_login_message(self.finish_message_fmt.format(error=ex, resolv_conf=dns.RESOLV_CONF_PATH))
            return action.ActionResult()

        files.remove_backup(dns.RESOLV_CONF_PATH)
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        files.restore_file_from_backup(dns.RESOLV_CONF_PATH)
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 1

    def estimate_post_time(self) -> int:
        return 20

    def estimate_revert_time(self) -> int:
        return 1


class RemoveReplacePackages(action.ActiveAction):
    """
    Removes or replaces packages by saving to rollback accordingly
    """
    packmap: typing.Dict[str, str]
    tmpsavepath: str

    def __init__(
        self,
        packmap: typing.Dict[str, str],
        tmpsavepath: str,
        display_name: typing.Optional[str] = None,
    ):
        self.packmap = packmap
        self.tmpsavepath = tmpsavepath
        os.makedirs(os.path.dirname(self.tmpsavepath),
                    exist_ok=True)
        self.name = display_name or f"remove/replace packages {packmap.keys()}"

    def _is_required(self) -> bool:
        return bool(packages.filter_installed_packages(
            [k for k in self.packmap.keys()]))

    def _prepare_action(self) -> action.ActionResult:
        if os.path.isfile(self.tmpsavepath):
            return action.ActionResult()

        already_installed = packages.filter_installed_packages(self.packmap.keys())
        with open(self.tmpsavepath, "w") as f:
            f.write("\n".join(already_installed))
        packages.remove_packages(already_installed)
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        if os.path.isfile(self.tmpsavepath):
            with open(self.tmpsavepath) as f:
                packages.install_packages(
                    [self.packmap[dep] for dep in f.read().splitlines() if self.packmap[dep]]
                )
        os.unlink(self.tmpsavepath)
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        if os.path.isfile(self.tmpsavepath):
            with open(self.tmpsavepath) as f:
                packages.install_packages(f.read().splitlines())
            os.unlink(self.tmpsavepath)
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 10

    def estimate_post_time(self) -> int:
        return 1

    def estimate_revert_time(self) -> int:
        return 10


class TemporaryRemovePackage(action.ActiveAction):
    """
    Temporarily removes a package during the prepare phase and reinstalls it
    during the post phase (finish) and revert phase (rollback).
    """
    package_name: str

    def __init__(
        self,
        package_name: str,
        name: typing.Optional[str] = None,
    ):
        self.package_name = package_name
        self.name = name or f"temporarily removing {package_name}"

    def _is_required(self) -> bool:
        return packages.is_package_installed(self.package_name)

    def _prepare_action(self) -> action.ActionResult:
        packages.remove_packages([self.package_name])
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        packages.install_packages([self.package_name])
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        packages.install_packages([self.package_name])
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 10

    def estimate_post_time(self) -> int:
        return 20

    def estimate_revert_time(self) -> int:
        return 20


class RemovingPleskConflictPackages(action.ActiveAction):
    """
    Removes third-party packages known to conflict with Plesk during the
    prepare phase, and reinstalls them on revert.
    """
    packages_to_remove: typing.List[str]

    def __init__(self, packages_to_remove: typing.List[str]) -> None:
        self.name = "remove plesk conflict packages"
        self.packages_to_remove = packages_to_remove

    def _prepare_action(self) -> action.ActionResult:
        packages.remove_packages(rpm.filter_installed_packages(self.packages_to_remove))
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        # Only the installed packages were removed by _prepare_action, and some of
        # the conflicting packages are not provided by the target OS repositories
        # at all, so reinstalling the whole list unconditionally fails the revert.
        available = [pkg for pkg in self.packages_to_remove if rpm.is_package_available(pkg)]
        for pkg in self.packages_to_remove:
            if pkg not in available:
                log.warn(f"Package {pkg!r} is not available in the repositories, skip reinstalling it on revert")

        if available:
            packages.install_packages(available)
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 2

    def estimate_revert_time(self) -> int:
        return 10


class AssertRepositorySubstitutionAvailable(action.CheckAction):
    """
    Check if the repository substitution is available.
    """

    def __init__(
        self,
        target_repository_file: str,
        substitution_rule: typing.Callable[[str], str],
        name: str = "asserting repository substitution available",
        description_addition: str = "",
    ):
        self.name = name
        self.description = "Target platform repository '{}' is not available."
        self.target_repository_file = target_repository_file
        self.substitution_rule = substitution_rule
        self.description_addition = description_addition

    def _do_check(self) -> bool:
        # We don't care if there is not such repository
        if not os.path.exists(self.target_repository_file):
            return True

        for url in packages.get_repositories_urls(self.target_repository_file):
            metafile_url = packages.get_repository_metafile_url(url)
            next_metafile_url = self.substitution_rule(metafile_url)
            result = subprocess.run(["curl", "-s", "-o", "/dev/null", "-f", next_metafile_url], check=False)
            if result.returncode != 0:
                self.description = self.description.format(url) + "\n" + self.description_addition
                return False

        return True


class AssertPackageAvailable(action.CheckAction):
    """
    Check if the package is available in the target repository.
    """

    def __init__(self, package_name: str, name: str = "asserting package available", recommendation: str = ""):
        self.name = name
        self.package_name = package_name
        self.description = f"Package '{package_name}' is not available."
        if recommendation:
            self.description += f" {recommendation}"

    def _do_check(self) -> bool:
        if not packages.is_package_available(self.package_name) and not packages.is_package_installed(self.package_name):
            return False
        return True


class AssertAptUpgradePackagesDownloadable(action.CheckAction):
    """
    Check that the apt repositories still serve the package files 'apt-get upgrade' would download.
    """
    MISSING_HTTP_CODES = ("404", "410")
    CURL_PATH = "/usr/bin/curl"

    def __init__(
        self,
        allow_downgrade: bool = False,
        description_addition: str = "",
        skip_if_repository_enabled: typing.Optional[str] = None,
    ):
        self.name = "checking if the packages to upgrade can be downloaded"
        self.description = """The following package files cannot be downloaded from the configured repositories (HTTP 404 or 410),
\tso the upgrade of packages would fail:
\t- {}

\tRun 'apt-get update' and make sure the repositories still provide these packages.
"""
        self.description_addition = description_addition
        self.allow_downgrade = allow_downgrade
        self.skip_if_repository_enabled = skip_if_repository_enabled

    def _do_check(self) -> bool:
        if not os.path.exists(self.CURL_PATH):
            log.warn(f"{self.CURL_PATH} is not found, skipping the check of the packages to upgrade")
            return True

        if self.skip_if_repository_enabled is not None and dpkg.is_repository_url_enabled(self.skip_if_repository_enabled):
            log.debug(f"Repository {self.skip_if_repository_enabled!r} is enabled, skipping the check")
            return True

        missing = []
        unreachable_hosts: typing.Set[str] = set()
        for uri in dpkg.get_upgrade_download_uris(self.allow_downgrade):
            parsed = urllib.parse.urlparse(uri)
            if parsed.scheme not in ("http", "https") or parsed.netloc in unreachable_hosts:
                continue
            # A source line may carry credentials in the URI; logs end up in feedback archives
            shown_uri = parsed._replace(netloc=parsed.netloc.rpartition("@")[2]).geturl()
            result = subprocess.run(
                [self.CURL_PATH, "-s", "-I", "-L", "-o", "/dev/null", "-w", "%{http_code}",
                 "--connect-timeout", "5", "--max-time", "10", uri],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                universal_newlines=True,
                check=False,
            )
            log.debug(f"HTTP code of {shown_uri}: {result.stdout!r}")
            if result.stdout in self.MISSING_HTTP_CODES:
                missing.append(shown_uri)
            elif result.stdout == "000":
                # apt may reach the host through a proxy of its own; one timeout per host is enough
                unreachable_hosts.add(parsed.netloc)

        if missing:
            self.description = self.description.format("\n\t- ".join(missing)) + self.description_addition
            return False
        return True


class AssertNoLibodbcFromMicrosoftRepository(action.CheckAction):
    name: str = "asserting no libodbc from microsoft repository"
    package_name: str = "libodbc1"
    microsoft_repo_url: str = "packages.microsoft.com"

    def __init__(self):
        self.description = f"""Package '{self.package_name}' from the Microsoft repository should be removed due
\tto a conflict with the Ubuntu 22 system package 'libodbc2'
\tTo proceed with distupgrade re-install {self.package_name} from the official Ubuntu repositories by calling:
\t- apt-get install libodbc1=2.3.6-0.1ubuntu0.1
"""

    def _do_check(self) -> bool:
        # The Microsoft package version 2.3.11-1 is the source of the conflict, as it includes the libodbc.so.2 file,
        # which clashes with the same file provided by the libodbc2 package on Ubuntu 22.
        # Interestingly, the libodbc1 package from the Ubuntu 22 Microsoft repository does not include libodbc.so.2,
        # making it compatible. However, its version is lower than 2.3.11-1, so it won't be selected during a dist-upgrade.
        return not (packages.is_package_installed(self.package_name) and
                    packages.is_repository_url_enabled(self.microsoft_repo_url) and
                    "2.3.11-1" == packages.get_package_installed_version(self.package_name))


class ProhibitLibodbcFromMicrosoftRepository(action.ActiveAction):
    name: str = "prohibiting libodbc from microsoft repository"
    suspicious_packages: typing.List[str] = ["libodbc1", "idbcinst", "odbcinst1debian2"]
    microsoft_repo_url: str = "packages.microsoft.com"

    def _is_required(self):
        return any(packages.is_package_installed(pkg) for pkg in self.suspicious_packages) and packages.is_repository_url_enabled(self.microsoft_repo_url)

    def _prepare_action(self) -> action.ActionResult:
        for pkg in self.suspicious_packages:
            packages.prohibit_package_from_repository(pkg, self.microsoft_repo_url)
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        for pkg in self.suspicious_packages:
            packages.allow_package_from_repository(pkg, self.microsoft_repo_url)
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        for pkg in self.suspicious_packages:
            packages.allow_package_from_repository(pkg, self.microsoft_repo_url)
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 5

    def estimate_post_time(self) -> int:
        return 5

    def estimate_revert_time(self) -> int:
        return 5


class RemovePackagesOnFinish(action.ActiveAction):
    """
    Removes packages during the finishing stage of the conversion.
    This action does nothing during prepare phase and removes specified
    packages during the post phase (after OS upgrade and reboot).
    """
    packages_to_remove: typing.List[str]
    _name: str

    def __init__(
        self,
        packages_to_remove: typing.Iterable[str],
        name: str = "removing packages on finish",
    ):
        self.packages_to_remove = list(packages_to_remove)
        self._name = name

    @property
    def name(self) -> str:
        return self._name.format(self=self)

    @name.setter
    def name(self, val: str) -> None:
        self._name = val

    def _prepare_action(self) -> action.ActionResult:
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        packages.remove_packages([package for package in self.packages_to_remove if packages.is_package_installed(package)])
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        return action.ActionResult()

    def estimate_post_time(self) -> int:
        return 5 * len(self.packages_to_remove)


# ToDo. Implement DEB-based support: this reads /etc/yum.repos.d repo files
# directly, DEB would need to read Plesk's apt sources.list.d files instead.
class AssertPleskRepositoriesNotNoneLink(action.CheckAction):
    def __init__(self):
        self.name = "checking if plesk repositories does not have a 'none' link"
        self.description = """There are plesk repositories with link set to 'none'. To proceed with the conversion, remove following repositories:
\t- {}
"""

    def _do_check(self) -> bool:
        none_link_repos = []
        for file in files.find_files_case_insensitive("/etc/yum.repos.d", ["plesk*.repo"]):
            for repo in rpm.extract_repodata(file):
                if rpm.repository_has_none_link(repo):
                    none_link_repos.append(f"{repo.id!r} from repofile {file!r}")

        if len(none_link_repos) == 0:
            return True

        self.description = self.description.format("\n\t- ".join(none_link_repos))
        return False


class CheckSourcePointsToArchiveURL(action.CheckAction):
    AUTOINSTALLERRC_PATH = os.path.expanduser('~/.autoinstallerrc')

    def __init__(self):
        self.name = "checking if SOURCE points to old archive"
        self.description = f"""Old archive doesn't serve up-to-date Plesk.
\tEdit {self.AUTOINSTALLERRC_PATH} and change SOURCE - i.e. https://autoinstall.plesk.com
""".format(self)

    def _do_check(self) -> bool:
        if not os.path.exists(self.AUTOINSTALLERRC_PATH):
            return True
        p = re.compile(r'^\s*SOURCE\s*=\s*https?://autoinstall-archives.plesk.com')
        with open(self.AUTOINSTALLERRC_PATH) as f:
            for line in f:
                if p.search(line):
                    return False
        return True


# ToDo. Implement DEB-based support: only the package lookup
# (rpm.filter_installed_packages) is RPM-specific, the rest already goes
# through the plesk installer.
class ReinstallRoundcubePleskComponents(action.ActiveAction):
    def __init__(self):
        self.name = "re-installing roundcube plesk components"

    def is_required(self) -> bool:
        return plesk.is_component_installed("roundcube")

    def _prepare_action(self) -> action.ActionResult:
        packages.remove_packages(rpm.filter_installed_packages(["plesk-roundcube"]))
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        util.logged_check_call(["/usr/sbin/plesk", "installer", "add", "--components", "roundcube"])
        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        util.logged_check_call(["/usr/sbin/plesk", "installer", "add", "--components", "roundcube"])
        systemd.restart_services(["sw-cp-server"])
        return action.ActionResult()

    def estimate_prepare_time(self):
        return 10

    def estimate_post_time(self):
        return 60

    def estimate_revert_time(self):
        return 3 * 60


# ToDo. Implement DEB-based support: same RPM-only package lookup
# (rpm.filter_installed_packages) as ReinstallRoundcubePleskComponents.
class ReinstallPhpmyadminPleskComponents(action.ActiveAction):
    def __init__(self) -> None:
        self.name = "re-installing plesk components"

    def _prepare_action(self) -> action.ActionResult:
        components_pkgs = [
            "psa-phpmyadmin",
        ]

        packages.remove_packages(rpm.filter_installed_packages(components_pkgs))
        return action.ActionResult()

    def _post_action(self) -> action.ActionResult:
        # We should reinstall psa-phpmyadmin over plesk installer to make sure every trigger
        # will be called. It's because triggers that creates phpmyadmin configuration files
        # expect plesk on board. Hence when we install the package in scope of temporary OS
        # the file can't be created.
        phpmyadmin_package_name: str = "psa-phpmyadmin"
        if packages.is_package_installed(phpmyadmin_package_name):
            packages.remove_packages([phpmyadmin_package_name])

        util.logged_check_call(["/usr/sbin/plesk", "installer", "update"])

        return action.ActionResult()

    def _revert_action(self) -> action.ActionResult:
        util.logged_check_call(["/usr/sbin/plesk", "installer", "update"])
        systemd.restart_services(["sw-cp-server"])
        return action.ActionResult()

    def estimate_prepare_time(self) -> int:
        return 10

    def estimate_post_time(self) -> int:
        return 60

    def estimate_revert_time(self) -> int:
        return 3 * 60
