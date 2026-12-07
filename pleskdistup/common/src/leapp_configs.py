# Copyright 2023-2026. WebPros International GmbH. All rights reserved.
import os
import json
import shutil
import typing

from enum import IntEnum
from datetime import datetime, timezone
from functools import partial

from . import files, log, rpm


PATH_TO_CONFIGFILES = "/etc/leapp/files"
LEAPP_REPOS_FILE_PATH = os.path.join(PATH_TO_CONFIGFILES, "leapp_upgrade_repositories.repo")
LEAPP_MAP_FILE_PATH = os.path.join(PATH_TO_CONFIGFILES, "repomap.csv")
LEAPP_MAP_JSON_PATH = os.path.join(PATH_TO_CONFIGFILES, "repomap.json")
LEAPP_PKGS_CONF_PATH = os.path.join(PATH_TO_CONFIGFILES, "pes-events.json")
LEAPP_VENDORS_DIR_PATH = os.path.join(PATH_TO_CONFIGFILES, "vendors.d")
LEAPP_EPEL_MAPPING_PATH = os.path.join(LEAPP_VENDORS_DIR_PATH, "epel_pes.json")
LEAPP_CONF_FORMAT_VERSION_DISTRO_TARGETS = "2.0.0"


def do_replacement(
    to_change: typing.Optional[str],
    replacement_list: typing.List[
        typing.Callable[[str], str]]
) -> typing.Optional[str]:
    if to_change is None:
        return None

    for replace in replacement_list:
        to_change = replace(to_change)
    return to_change


def _do_id_replacement(id: typing.Optional[str]) -> typing.Optional[str]:
    return do_replacement(id, [
        lambda to_change: "alma-" + to_change if not to_change.startswith("alma-") else to_change,
    ])


def _do_name_replacement(name: typing.Optional[str]) -> typing.Optional[str]:
    return do_replacement(name, [
        lambda to_change: "Alma " + to_change if not to_change.startswith("Alma ") else to_change,
        lambda to_change: to_change.replace("Enterprise Linux 7",  "Enterprise Linux 8"),
        lambda to_change: to_change.replace("EPEL-7", "EPEL-8"),
        lambda to_change: to_change.replace("$releasever", "8"),
    ])


def _fixup_old_php_urls(to_change: str) -> str:
    supported_old_versions = ["7.1", "7.2", "7.3"]
    for version in supported_old_versions:
        if "PHP_" + version in to_change:
            return to_change.replace("rpm-CentOS-7", "rpm-CentOS-8")

    return to_change


def _fix_rackspace_repository(to_change: str) -> str:
    if "mirror.rackspace.com" in to_change:
        return to_change.replace("centos7-amd64", "rhel8-amd64")

    return to_change


def _fix_mariadb_repository(to_change: str) -> str:
    # Mariadb official repository doesn't support short url for centos 8 since 10.11
    # Since there are short URL for rhel8 short for all versions, we could use it instead
    if "yum.mariadb.org" in to_change:
        return to_change.replace("centos7", "rhel8")

    return to_change


def _fix_postgresql_official_repository(to_change: str) -> str:
    # The default PostgreSQL official repository list includes a testing repository
    # intended for CentOS 7, which does not have an equivalent for RHEL-based 8.
    # This behavior is specific exactly for testing repository, srpms, common and debug
    # repositories are fine.
    # This issue is applicable to all PostgreSQL versions before 16.
    # Therefore, we need to create a mapping to the non-testing repository
    # to prevent errors during the conversion process.
    if "download.postgresql.org" in to_change:
        splited = to_change.split("/")
        for index, item in enumerate(splited):
            if item == "testing":
                # An exclusion for srpms repository. No rhel 8 repository when version is 14. Looks strange, maybe some kind of a mess
                if splited[index - 1] == "srpms" and splited[index + 1].isdigit() and int(splited[index + 1]) != 14:
                    return to_change
                if splited[index + 1] == "common" or splited[index + 1] == "debug":
                    return to_change
                if splited[index + 1].isdigit() and int(splited[index + 1]) >= 16:
                    return to_change

        return to_change.replace("/testing/", "/")

    return to_change


def _fix_rackspace_epel_repository(to_change: str) -> str:
    # The Rackspace EPEL repository for version 8 has a slightly different path, including 'Everything' in it
    # Additionally, some repositories use '7Server' instead of 7.
    # Therefore, we need to handle these cases specifically.
    if "iad.mirror.rackspace.com/epel/7/" in to_change:
        return to_change.replace("7", "8/Everything")
    if "iad.mirror.rackspace.com/epel/7Server" in to_change:
        return to_change.replace("7Server", "8/Everything")
    return to_change


def _do_url_replacement(url: typing.Optional[str]) -> typing.Optional[str]:
    return do_replacement(url, [
        _fixup_old_php_urls,
        _fix_rackspace_repository,
        _fix_mariadb_repository,
        _fix_postgresql_official_repository,
        _fix_rackspace_epel_repository,
        lambda to_change: to_change.replace("archives.fedoraproject.org/pub/archive/epel/7", "dl.fedoraproject.org/pub/epel/8/Everything"),
        lambda to_change: to_change.replace("rpm-CentOS-7", "rpm-RedHat-el8"),
        lambda to_change: to_change.replace("CloudLinux-7", "CloudLinux-8"),
        lambda to_change: to_change.replace("cloudlinux/7", "cloudlinux/8"),
        lambda to_change: to_change.replace("epel-7", "epel-8"),
        lambda to_change: to_change.replace("epel/7", "epel/8"),
        lambda to_change: to_change.replace("epel-debug-7", "epel-debug-8"),
        lambda to_change: to_change.replace("epel-source-7", "epel-source-8"),
        lambda to_change: to_change.replace("centos7", "centos8"),
        lambda to_change: to_change.replace("centos/7", "centos/8"),
        lambda to_change: to_change.replace("rhel/7", "rhel/8"),
        lambda to_change: to_change.replace("rhel7", "rhel8"),
        lambda to_change: to_change.replace("CentOS_7", "CentOS_8"),
        lambda to_change: to_change.replace("rhel-$releasever", "rhel-8"),
        lambda to_change: to_change.replace("$releasever", "8"),
        lambda to_change: to_change.replace("autoinstall.plesk.com/PMM_0.1.10", "autoinstall.plesk.com/PMM_0.1.11"),
        lambda to_change: to_change.replace("autoinstall.plesk.com/PMM0", "autoinstall.plesk.com/PMM_0.1.11"),
        lambda to_change: to_change.replace("mirror.pp.plesk.tech/cloudlinux/8/os/", "mirror.pp.plesk.tech/cloudlinux/8/cloudlinux-x86_64-server-8/"),
    ])


def _do_gpgkey_replacement(gpgkey: typing.Optional[str]) -> typing.Optional[str]:
    return do_replacement(gpgkey, [
        lambda to_change: to_change.replace("EPEL-7", "EPEL-8"),
    ])


def _do_common_replacement(line: typing.Optional[str]) -> typing.Optional[str]:
    return do_replacement(line, [
        lambda to_change: to_change.replace("EPEL-7", "EPEL-8"),
        # We can't check repository gpg because the key is not stored in the temporary file system
        # ToDo: Maybe we could find a way to put the key into the file system
        lambda to_change: to_change.replace("repo_gpgcheck = 1", "repo_gpgcheck = 0"),
    ])


def is_repo_ok(
    repository: rpm.Repository
) -> bool:
    if repository.name is None:
        log.warn(f"Repository info for [{repository.id}] has no a name")
        return False

    if repository.url is None and repository.metalink is None and repository.mirrorlist is None:
        log.warn(f"Repository info for [{repository.id}] has no baseurl and metalink")
        return False

    return True


def get_adapted_repository(
        repository: rpm.Repository,
        keep_id: bool = False
) -> rpm.Repository:
    id = _do_id_replacement(repository.id) if not keep_id else repository.id
    name = _do_name_replacement(repository.name)

    if id is None or name is None:
        raise ValueError(f"Repository {repository.id!r} with name {name!r} has no next id or next name")

    if repository.url is None and repository.metalink is None and repository.mirrorlist is None:
        raise ValueError(f"Repository {repository.id!r} has no next baseurl, metalink or mirrorlist")

    gpgkey_replacement = [_do_gpgkey_replacement(gpgkey) for gpgkey in repository.gpgkeys] if repository.gpgkeys else []

    return rpm.Repository(
        id,
        name=name,
        url=_do_url_replacement(repository.url) if repository.url else None,
        metalink=_do_url_replacement(repository.metalink) if repository.metalink else None,
        mirrorlist=_do_url_replacement(repository.mirrorlist) if repository.mirrorlist else None,
        enabled=repository.enabled,
        gpgcheck=repository.gpgcheck,
        gpgkeys=[gpgkey for gpgkey in gpgkey_replacement if gpgkey is not None] if gpgkey_replacement else None,
        additional=[sline for sline in (_do_common_replacement(line) for line in repository.additional) if sline is not None]
    )


def adopt_repositories(
    repofile: str,
    ignore: typing.Optional[typing.List[str]] = None,
    do_adapt_repository: typing.Callable[[rpm.Repository], rpm.Repository] = get_adapted_repository,
) -> None:
    if ignore is None:
        ignore = []

    log.debug(f"Adopt repofile '{repofile}'")

    if not os.path.exists(repofile):
        log.warn("The repository adapter has tried to open an unexistent file: {filename}".format(filename=repofile))
        return

    with open(repofile + ".next", "a") as dst:
        for repo in rpm.extract_repodata(repofile):
            if repo.id is None or not is_repo_ok(repo):
                continue

            if repo.id in ignore:
                log.debug(f"Skip repository {repo.id!r} adaptation since it is in ignore list.")
                continue

            log.debug(f"Adopt repository with id {repo.id!r} is extracted.")

            new_repo = do_adapt_repository(repo)
            dst.write(repr(new_repo))

    shutil.move(repofile + ".next", repofile)


def _add_repository_mapping_to_json(mapjson_path: str,
                                    old_id: str, new_id: str,
                                    distro: str = "",
                                    source_major_version: str = "7",
                                    target_major_version: str = "8") -> None:
    if not os.path.exists(mapjson_path):
        # If the mapping file doesn't exist, we need to create it with the basic structure
        mapping_json = {
            "datetime": datetime.now(timezone.utc).strftime("%Y%m%d%H%MZ"),
            "mapping": [
                {
                    "entries": []
                }
            ],
            "repositories": []
        }
    else:
        with open(mapjson_path, "r") as mapjson_file:
            mapping_json = json.load(mapjson_file)

    _add_repository_mapping_entry(mapping_json, old_id, new_id, distro,
                                  source_major_version, target_major_version)

    log.debug(f"Write json into '{mapjson_path}'")
    files.rewrite_json_file(mapjson_path, mapping_json)


def add_repositories_mapping(repofiles: typing.List[str], ignore: typing.Optional[typing.List[str]] = None,
                             leapp_repos_file_path: str = LEAPP_REPOS_FILE_PATH,
                             mapfile_path: str = LEAPP_MAP_FILE_PATH,
                             skip_disabled: bool = False,
                             do_adapt_repository: typing.Callable[[rpm.Repository], rpm.Repository] = get_adapted_repository,
                             ) -> None:
    if ignore is None:
        ignore = []

    with open(leapp_repos_file_path, "a") as leapp_repos_file, open(mapfile_path, "a") as map_file:
        for file in repofiles:
            log.debug("Processing repofile '{filename}' into leapp configuration".format(filename=file))

            if not os.path.exists(file):
                log.warn("The repository mapper has tried to open an unexistent file: {filename}".format(filename=file))
                continue

            for repo in rpm.extract_repodata(file):
                if repo.id in ignore:
                    log.debug(f"Skip repository {repo.id!r} since it is in ignore list.")
                    continue

                if skip_disabled and repo.enabled == "0":
                    log.debug(f"Skip disabled repository {repo.id!r} since skip_disabled is enabled.")
                    continue

                log.debug(f"Repository entry with id '{repo.id!r}' is extracted.")
                if not is_repo_ok(repo):
                    log.debug(f"Skip the repository '{repo.id!r}'")
                    continue

                try:
                    after_repository = do_adapt_repository(repo)
                    leapp_repos_file.write(repr(after_repository))
                except ValueError as e:
                    log.err(f"Skip repository. Error during repository adaptation: {e}")
                    continue

                # Special case for plesk repository. We need to add dist repository to install some of plesk packages
                # We support metalink for plesk repository, regardless of the fact we don't use them now
                if repo.id.startswith("PLESK_18_0") and "extras" in repo.id and repo.name is not None and repo.url is not None:
                    dist_repository_description = rpm.Repository(
                        repo.id.replace("-extras", ""),
                        name=repo.name.replace("extras", ""),
                        url=repo.url.replace("extras", "dist"),
                        metalink=None,
                        mirrorlist=None,
                        enabled="1\n",
                        gpgcheck="1\n",
                    )
                    after_dist_repository = do_adapt_repository(dist_repository_description)
                    leapp_repos_file.write(repr(after_dist_repository))
                    if after_dist_repository is not None:
                        map_file.write("{oldrepo},{newrepo},{newrepo},all,all,x86_64,rpm,ga,ga\n".format(oldrepo=repo.id, newrepo=after_dist_repository.id))

                leapp_repos_file.write("\n")

                map_file.write("{oldrepo},{newrepo},{newrepo},all,all,x86_64,rpm,ga,ga\n".format(oldrepo=repo.id, newrepo=after_repository.id))

        map_file.write("\n")


def add_repositories_mapping_json(repofiles: typing.List[str],
                                  ignore: typing.List[str] = [],
                                  leapp_repos_file_path: str = LEAPP_REPOS_FILE_PATH,
                                  skip_disabled: bool = False,
                                  do_adapt_repository: typing.Callable[[rpm.Repository], rpm.Repository] = get_adapted_repository,
                                  mapjson_path: str = "",
                                  distro: str = "",
                                  source_major_version: str = "",
                                  target_major_version: str = "",
                                  ) -> None:
    with open(leapp_repos_file_path, "a") as leapp_repos_file:
        for file in repofiles:
            log.debug("Processing repofile '{filename}' into leapp configuration".format(filename=file))

            if not os.path.exists(file):
                log.warn("The repository mapper has tried to open an unexistent file: {filename}".format(filename=file))
                continue

            for repo in rpm.extract_repodata(file):
                if repo.id in ignore:
                    log.debug(f"Skip repository {repo.id!r} since it is in ignore list.")
                    continue

                if skip_disabled and repo.enabled == "0":
                    log.debug(f"Skip disabled repository {repo.id!r} since skip_disabled is enabled.")
                    continue

                log.debug(f"Repository entry with id '{repo.id!r}' is extracted.")
                if not is_repo_ok(repo):
                    log.debug(f"Skip the repository '{repo.id!r}'")
                    continue

                try:
                    after_repository = do_adapt_repository(repo)
                    leapp_repos_file.write("\n")
                    leapp_repos_file.write(repr(after_repository))
                except ValueError as e:
                    log.err(f"Skip repository. Error during repository adaptation: {e}")
                    continue

                leapp_repos_file.write("\n")
                if mapjson_path:
                    _add_repository_mapping_to_json(mapjson_path,
                                                    repo.id, after_repository.id,
                                                    distro, source_major_version, target_major_version)


def set_package_repository(package: str, repository: str, leapp_pkgs_conf_path: str = LEAPP_PKGS_CONF_PATH) -> None:
    pkg_mapping = None
    log.debug(f"Reconfigure mapping for package '{package}' to repository '{repository}'")
    with open(leapp_pkgs_conf_path, "r") as pkg_mapping_file:
        pkg_mapping = json.load(pkg_mapping_file)
        for info in pkg_mapping["packageinfo"]:
            if not info["out_packageset"] or not info["out_packageset"]["package"]:
                continue

            for outpkg in info["out_packageset"]["package"]:
                if outpkg["name"] == package:
                    log.debug(f"Change '{package}' package repository in info '{info['id']}' -> out packageset '{info['out_packageset']['set_id']}'")
                    outpkg["repository"] = repository

    log.debug(f"Write json into '{leapp_pkgs_conf_path}'")
    files.rewrite_json_file(leapp_pkgs_conf_path, pkg_mapping)


def take_free_packageset_id(pkg_mapping: dict) -> int:
    max_id: int = 0
    if "packageinfo" not in pkg_mapping:
        return 1

    for info in pkg_mapping["packageinfo"]:
        input_set_id = 0
        if "in_packageset" in info and info["in_packageset"] and info["in_packageset"]["set_id"]:
            input_set_id = int(info["in_packageset"]["set_id"])

        output_set_id = 0
        if "out_packageset" in info and info["out_packageset"] and info["out_packageset"]["set_id"]:
            output_set_id = int(info["out_packageset"]["set_id"])

        max_id = max(max_id, input_set_id, output_set_id)

    return max_id + 1


def set_package_mapping(
        in_package: str,
        source_repository: str,
        out_package: str,
        target_repository: str,
        leapp_pkgs_conf_path: str = LEAPP_PKGS_CONF_PATH
) -> None:
    pkg_mapping = None
    log.debug(f"Reconfigure mapping for package {in_package!r} from repository {source_repository!r} to package {out_package!r} from repository {target_repository!r}")
    with open(leapp_pkgs_conf_path, "r") as pkg_mapping_file:
        pkg_mapping = json.load(pkg_mapping_file)
        for info in pkg_mapping["packageinfo"]:
            if not info["in_packageset"] or not info["in_packageset"]["package"]:
                continue

            if all(inpkg["name"] != in_package or inpkg["repository"] != source_repository for inpkg in info["in_packageset"]["package"]):
                continue

            log.debug(f"Change '{in_package}' package repository in info '{info['id']}' -> in packageset '{info['in_packageset']['set_id']}'")
            if "out_packageset" not in info or not info["out_packageset"]:
                info["out_packageset"] = {"set_id": take_free_packageset_id(pkg_mapping), "package": []}
                info["out_packageset"]["package"].append({"name": out_package, "repository": target_repository})
            else:
                info["out_packageset"]["package"] = []
                info["out_packageset"]["package"].append({"name": out_package, "repository": target_repository})

    log.debug(f"Write json into '{leapp_pkgs_conf_path}'")
    files.rewrite_json_file(leapp_pkgs_conf_path, pkg_mapping)


# The following types are defined in the leapp-repository repository and can be used
# to define the action type of the package in the pes-events.json file.
class LeappActionType(IntEnum):
    PRESENT = 0
    REMOVED = 1
    DEPRECATED = 2
    REPLACED = 3
    SPLIT = 4
    MERGED = 5
    MOVED = 6
    RENAMED = 7


def rm_package_from_pes_events(package: str,
                               repository: typing.Optional[str] = None,
                               action: typing.Optional[LeappActionType] = None,
                               leapp_pkgs_conf_path: str = LEAPP_PKGS_CONF_PATH,
                               ) -> None:
    pkg_mapping = None
    log.debug(f"Try remove package '{package}' from pes-events.json")
    with open(leapp_pkgs_conf_path, "r") as pkg_mapping_file:
        pkg_mapping = json.load(pkg_mapping_file)
        if not pkg_mapping["packageinfo"]:
            return
        for info in pkg_mapping["packageinfo"]:
            if action is not None and info["action"] != action:
                continue
            if not info["in_packageset"] or not info["in_packageset"]["package"]:
                continue
            for inpkg in info["in_packageset"]["package"]:
                if repository is not None and inpkg["repository"] != repository:
                    continue
                if inpkg["name"] == package:
                    log.debug(f"Remove '{package}' package from repository '{inpkg['repository']}' from info '{info['id']}' -> in packageset '{info['in_packageset']['set_id']}'")
                    info["in_packageset"]["package"].remove(inpkg)

    log.debug(f"Write json into '{leapp_pkgs_conf_path}'")
    files.rewrite_json_file(leapp_pkgs_conf_path, pkg_mapping)


def set_package_action(package: str, actionType: LeappActionType, leapp_pkgs_conf_path: str = LEAPP_PKGS_CONF_PATH):
    pkg_mapping = None
    log.debug(f"Reconfigure action for package '{package}' to type '{actionType}'")
    with open(leapp_pkgs_conf_path, "r") as pkg_mapping_file:
        pkg_mapping = json.load(pkg_mapping_file)
        for info in pkg_mapping["packageinfo"]:
            if not info["in_packageset"] or not info["in_packageset"]["package"]:
                continue

            for inpackage in info["in_packageset"]["package"]:
                if inpackage["name"] == package:
                    log.debug(f"Change '{package}' package action in info '{info['id']}' -> out packageset '{info['in_packageset']['set_id']}'")
                    info["action"] = actionType

    log.debug(f"Write json into '{leapp_pkgs_conf_path}'")
    files.rewrite_json_file(leapp_pkgs_conf_path, pkg_mapping)


def remove_package_action(package: str, repository: str, leapp_pkgs_conf_path: str = LEAPP_PKGS_CONF_PATH):
    log.debug(f"Remove action for package '{package}' from repository '{repository}'")

    def is_action_for_target_package(action: dict) -> bool:
        if "in_packageset" not in action or action["in_packageset"] is None or "package" not in action["in_packageset"]:
            return False
        return any(inpackage["name"] == package and inpackage["repository"] == repository for inpackage in action["in_packageset"]["package"])

    pkg_mapping = None
    with open(leapp_pkgs_conf_path, "r") as pkg_mapping_file:
        pkg_mapping = json.load(pkg_mapping_file)
        if "packageinfo" not in pkg_mapping:
            return

        pkg_mapping["packageinfo"] = [action for action in pkg_mapping["packageinfo"] if not is_action_for_target_package(action)]

    log.debug(f"Write json into '{leapp_pkgs_conf_path}'")
    files.rewrite_json_file(leapp_pkgs_conf_path, pkg_mapping)


def _add_repository_mapping_entry(dst: dict, id: typing.Optional[str],
                                  new_id: typing.Optional[str],
                                  distro: str = "",
                                  source_major_version: str = "7",
                                  target_major_version: str = "8") -> None:
    """
    Add a repository mapping entry to the given JSON object. The JSON object format specified by leapp.
    Format was originally taken from /etc/leapp/files/vendor.d/mariadb_map.json. Leapp version - 0.18.0-2
    The shape of the mapping target follows the "version_format" of the JSON object.

    Args:
        dst (dict): The JSON object to which the mapping entry will be added.
        id (str): The original repository ID.
        new_id (str): The new repository ID to map to.
    """
    if id is None or new_id is None:
        raise ValueError(f"Repository {id!r} has no new_id mapping {new_id!r}")

    target: typing.Union[typing.List[str], typing.Dict[str, typing.List[str]]] = [new_id]
    # Format 2.0.0 (leapp-repository 0.25) keys the targets by the target distro and
    # rejects a mapping entry without the "default" key.
    if dst.get("version_format") == LEAPP_CONF_FORMAT_VERSION_DISTRO_TARGETS:
        target = {"default": [new_id]}

    dst["mapping"][0]["entries"].append({
        "source": id,
        "target": target,
    })

    src_entry = {
        "major_version": source_major_version,
        "repoid": id,
        "arch": "x86_64",
        "channel": "ga",
        "repo_type": "rpm"
    }
    dst_entry = {
        "major_version": target_major_version,
        "repoid": new_id,
        "arch": "x86_64",
        "channel": "ga",
        "repo_type": "rpm"
    }
    if distro:
        src_entry["distro"] = distro
        dst_entry["distro"] = distro

    orig_repo_description = {
        "pesid": id,
        "entries": [
            src_entry
        ]
    }

    after_repo_description = {
        "pesid": new_id,
        "entries": [
            dst_entry
        ]
    }

    dst["repositories"].append(orig_repo_description)
    dst["repositories"].append(after_repo_description)


def create_leapp_vendor_repository_adoption(
        repofile: str,
        leapp_vendors_dir: str = LEAPP_VENDORS_DIR_PATH,
        ignore: typing.Optional[typing.List[str]] = None,
        do_adapt_repository: typing.Callable[[rpm.Repository], rpm.Repository] = partial(get_adapted_repository, keep_id=False),
        distro: str = "",
        source_major_version: str = "7", target_major_version: str = "8",
        leapp_conf_format_version: str = "1.3.0",
) -> None:
    """
    Create a repository mapping configuration for leapp in /etc/leapp/files/vendors.d directory.

    Args:
        repofile (str): The path to the repository file to adapt.
        leapp_vendors_dir (str): The path to the leapp vendors directory. Used mostly for testing purposes.
        ignore (typing.Optional[typing.List[str]]): A list of repository IDs to ignore.
    """
    # Since leapp 0.18.0, we can store repository adoptions separately
    # in the vendors.d sub-directory of /etc/leapp/files.
    # Additionally, some repositories are already preconfigured by almalinux developers.
    # Unfortunately, they might not meet our needs, so we need to rewrite them occasionally.
    # Storing repositories in separate configuration files also seems logical,
    # so it is preferable to use this method for modern leapp.
    if ignore is None:
        ignore = []

    if not os.path.exists(repofile):
        log.warn("The repository adapter has tried to open an unexistent file: {filename}".format(filename=repofile))
        return

    if not os.path.exists(leapp_vendors_dir):
        # The new version of leapp may eliminate the vendor directory as there is no stable version yet.
        # This behavior might change, so raising an exception will help identify changes during development.
        raise FileNotFoundError(f"Leapp vendors directory {leapp_vendors_dir!r} does not exist")

    mapping_json = {
        "datetime": datetime.now(timezone.utc).strftime("%Y%m%d%H%MZ"),
        "version_format": leapp_conf_format_version,
        "mapping": [
            {
                "source_major_version": source_major_version,
                "target_major_version": target_major_version,
                "entries": [],
            },
        ],
        "repositories": [],
        "provided_data_streams": [
            "1.1",
            "2.0",
            "3.0",
            "3.1"
        ]
    }

    repofile_name: str = os.path.basename(repofile)
    json_file_name: str = repofile_name.split(".")[0] + "_map.json"
    target_repo_file: str = os.path.join(leapp_vendors_dir, repofile_name)
    log.debug(f"Adopt repofile into vendor directory with dst: {repofile!r} and {json_file_name!r}")

    with open(target_repo_file + ".next", "w") as dst:
        for repo in rpm.extract_repodata(repofile):
            if repo.id in ignore:
                log.debug(f"Skip repository {repo.id!r} adaptation since it is in ignore list.")
                continue

            log.debug(f"Repository entry with id '{repo.id!r}' is extracted.")
            if not is_repo_ok(repo):
                log.debug(f"Skip the repository '{repo.id!r}'")
                continue

            new_repo = do_adapt_repository(repo)
            dst.write(repr(new_repo))
            _add_repository_mapping_entry(mapping_json, repo.id,
                                          new_repo.id,
                                          distro=distro,
                                          source_major_version=source_major_version,
                                          target_major_version=target_major_version)

    if os.path.getsize(target_repo_file + ".next") == 0:
        os.remove(target_repo_file + ".next")
        return

    shutil.move(target_repo_file + ".next", target_repo_file)
    files.rewrite_json_file(os.path.join(leapp_vendors_dir, json_file_name), mapping_json)


def _extract_leapp_report_inhibitors_from_json(json_report_path: str) -> typing.List[str]:
    inhibitors: typing.List[str] = []
    if os.path.exists(json_report_path):
        try:
            with open(json_report_path) as report_file:
                report = json.load(report_file)

                if "entries" not in report:
                    log.warn(f"JSON report file '{json_report_path}' does not contain 'entries' key.")
                    return inhibitors

                for entry in report["entries"]:
                    if "flags" in entry and "inhibitor" in entry["flags"]:
                        ingibitor_description = entry["title"] if "title" in entry else ""

                        if "summary" in entry:
                            if ingibitor_description:
                                ingibitor_description += ":\n" + entry["summary"]
                            else:
                                ingibitor_description = entry["summary"]

                        if ingibitor_description:
                            inhibitors.append(ingibitor_description)

        except (OSError, json.JSONDecodeError) as e:
            log.err(f"Error reading or parsing the JSON report file '{json_report_path}': {e}")
    return inhibitors


def _extract_leapp_report_inhibitors_from_txt(txt_report_path: str) -> typing.List[str]:
    if not os.path.exists(txt_report_path):
        log.warn(f"Text report file does not exist: {txt_report_path}")
        return []

    inhibitors: typing.List[str] = []
    with open(txt_report_path) as report_file:
        current_risk_factor: typing.List[str] = []
        is_inhibitor = False
        for line in report_file:
            if line.startswith("Risk Factor: high (inhibitor)"):
                if is_inhibitor and current_risk_factor:
                    inhibitors.append("\n".join(current_risk_factor))

                current_risk_factor = []
                is_inhibitor = True
                current_risk_factor.append(line.strip().rstrip())
            elif line.startswith("------") and is_inhibitor and current_risk_factor:
                current_risk_factor.append(line.strip().rstrip())
                inhibitors.append("\n".join(current_risk_factor))
                current_risk_factor = []
                is_inhibitor = False
            elif is_inhibitor:
                current_risk_factor.append(line.strip().rstrip())

        # Just in case. Usually file ended with the separator
        if current_risk_factor:
            inhibitors.append("\n".join(current_risk_factor))
    return inhibitors


def extract_leapp_report_inhibitors(json_report_path: str = "/var/log/leapp/leapp-report.json", txt_report_path: str = "/var/log/leapp/leapp-report.txt") -> typing.List[str]:
    """
    Extracts the report inhibitors from the leapp report files.
    Usually both of the files represent the same information, but in different formats.
    JSON file has priority over the text file. So txt file will be read only if json file is not found.

    Args:
        json_report_path (str): The path to the json representation of leapp report.
        txt_report_path (str): The path to the text representation of leapp report.

    Returns:
        typing.List[str]: A list of inhibitors extracted from the report.
    """
    inhibitors: typing.List[str] = _extract_leapp_report_inhibitors_from_json(json_report_path)
    if not inhibitors:
        inhibitors = _extract_leapp_report_inhibitors_from_txt(txt_report_path)

    if not inhibitors:
        if os.path.isfile(txt_report_path):
            with open(txt_report_path, "r", encoding="utf-8") as f:
                log.err(f.read())
        else:
            log.err(f"Neither JSON report file '{json_report_path}' nor text report file '{txt_report_path}' could be accessed. Please check if the files exist and have the correct permissions.")

    return inhibitors
