# Copyright 2023-2026. WebPros International GmbH. All rights reserved.
import os
import typing

from . import dist, dpkg, rpm


def filter_installed_packages(lookup_pkgs: typing.Iterable[str]) -> typing.List[str]:
    return [pkg for pkg in lookup_pkgs if is_package_installed(pkg)]


def is_package_installed(pkg: str) -> bool:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.is_package_installed(pkg)
    elif started_on.rhel_based:
        return rpm.is_package_installed(pkg)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def install_packages(pkgs: typing.List[str], repository: typing.Optional[str] = None, force_package_config: bool = False) -> None:
    started_on = dist.get_distro()
    if started_on.deb_based:
        dpkg.install_packages(pkgs, repository, force_package_config)
    elif started_on.rhel_based:
        rpm.install_packages(pkgs, repository, force_package_config)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def remove_packages(pkgs: typing.List[str]) -> None:
    started_on = dist.get_distro()
    if started_on.deb_based:
        dpkg.remove_packages(pkgs)
    elif started_on.rhel_based:
        rpm.remove_packages(pkgs)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def find_related_repofiles(repofiles_mask: str) -> typing.List[str]:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.find_related_repofiles(repofiles_mask)
    elif started_on.rhel_based:
        return rpm.find_related_repofiles(repofiles_mask)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def is_locked() -> bool:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.is_locked()
    elif started_on.rhel_based:
        # yum and dnf wait for their lock by themselves, so a caller never has to
        return False
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def update_package_list() -> None:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.update_package_list()
    elif started_on.rhel_based:
        return rpm.update_package_list()
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def upgrade_packages(
    pkgs: typing.Optional[typing.List[str]] = None,
    allow_downgrade: bool = False,
) -> None:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.upgrade_packages(pkgs, allow_downgrade=allow_downgrade)
    elif started_on.rhel_based:
        return rpm.upgrade_packages(pkgs)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def autoremove_outdated_packages() -> None:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.autoremove_outdated_packages()
    elif started_on.rhel_based:
        return rpm.autoremove_outdated_packages()
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def get_installed_packages_list(regex: str) -> typing.List[typing.Tuple[str, str]]:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.get_installed_packages_list(regex)
    elif started_on.rhel_based:
        return rpm.get_installed_packages_list(regex)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def get_package_conflict_file_extensions() -> typing.Tuple[str, str]:
    started_on = dist.get_distro()

    old_suffix: str = ""
    new_suffix: str = ""
    if started_on.rhel_based:
        old_suffix = ".rpmsave"
        new_suffix = ".rpmnew"
    elif started_on.deb_based:
        old_suffix = ".dpkg-old"
        new_suffix = ".dpkg-dist"
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")
    return (old_suffix, new_suffix)


def get_conflict_file(filepath: str) -> str:
    _, new_ext = get_package_conflict_file_extensions()
    full_path = filepath + new_ext
    if os.path.exists(full_path):
        return full_path
    return ''


def handle_configuration_files_conflict(configuration_file_path: str) -> typing.Optional[str]:
    """
    Make sure that configuration file from the new package will be used
    and the old one will be saved in distro specific backup format.
    :param configuration_file_path: path to the configuration file
    :return: path to the preserved configuration file
    """
    started_on = dist.get_distro()

    old_suffix, new_suffix = get_package_conflict_file_extensions()
    # If there are no configuration files we do not need to do anything
    if not os.path.exists(configuration_file_path + old_suffix) and not os.path.exists(configuration_file_path + new_suffix):
        return None

    # When there is old_suffix file we actually do not need to do anything
    # because package manager already did everything for us
    # But when there is new_suffix file we need to handle it
    if os.path.exists(configuration_file_path + new_suffix):
        if started_on.deb_based:
            dpkg.handle_dpkg_dist(configuration_file_path)
        elif started_on.rhel_based:
            rpm.handle_rpmnew(configuration_file_path)

    return configuration_file_path + old_suffix


def get_repositories_urls(repofile: str) -> typing.Set[str]:
    """
    Get the list of repository URLs
    :return: list of repository URLs
    """
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.get_repositories_urls(repofile)
    elif started_on.rhel_based:
        return rpm.get_repositories_urls(repofile)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def get_repository_metafile_url(repository_url: str) -> str:
    """
    Get the repository metafile URL from the given repository URL.
    """
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.get_repository_metafile_url(repository_url)
    elif started_on.rhel_based:
        return rpm.get_repository_metafile_url(repository_url)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def is_package_available(package_name: str) -> bool:
    """
    Check if the package could be installed on the system.
    :param package_name: name of the package to check
    :return: True if the package is available, False otherwise
    """
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.is_package_available(package_name)
    elif started_on.rhel_based:
        return rpm.is_package_available(package_name)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def prohibit_package_from_repository(package: str, repository: str) -> None:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.prohibit_package_from_repository(package, repository)
    elif started_on.rhel_based:
        return rpm.prohibit_package_from_repository(package, repository)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def allow_package_from_repository(package: str, repository: str) -> None:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.allow_package_from_repository(package, repository)
    elif started_on.rhel_based:
        return rpm.allow_package_from_repository(package, repository)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def is_repository_url_enabled(repository_url: str) -> bool:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.is_repository_url_enabled(repository_url)
    elif started_on.rhel_based:
        return rpm.is_repository_url_enabled(repository_url)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def get_package_installed_version(package_name: str) -> typing.Optional[str]:
    started_on = dist.get_distro()
    if started_on.deb_based:
        return dpkg.get_package_installed_version(package_name)
    elif started_on.rhel_based:
        return rpm.get_package_installed_version(package_name)
    else:
        raise NotImplementedError(f"Unsupported distro {started_on}")


def read_package_list(path: typing.Optional[str]) -> typing.Set[str]:
    """Return the package names of a list file, one per line; empty when there is no path or no file."""
    if path is None or not os.path.exists(path):
        return set()

    with open(path, encoding="utf-8") as f:
        return set(f.read().split())


def _write_package_list(path: str, pkgs: typing.Set[str]) -> None:
    with open(path + ".next", "w", encoding="utf-8") as f:
        f.writelines(f"{pkg}\n" for pkg in sorted(pkgs))
    os.replace(path + ".next", path)


def add_to_package_list(path: str, pkg: str) -> None:
    _write_package_list(path, read_package_list(path) | {pkg})


def remove_from_package_list(path: str, pkg: str) -> None:
    """Remove the package from the list file; the file is deleted with its last package."""
    pkgs = read_package_list(path)
    if pkg not in pkgs:
        return

    pkgs.remove(pkg)
    if pkgs:
        _write_package_list(path, pkgs)
    else:
        os.remove(path)
