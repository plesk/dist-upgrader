# Copyright 2023-2026. WebPros International GmbH. All rights reserved.

from pleskdistup.common import action, postgres


class AssertOutdatedPostgresNotInstalled(action.CheckAction):
    def __init__(self, postgres_version_on_target: int) -> None:
        self.name = f"checking Postgres version {postgres_version_on_target} or later is installed"
        self.postgres_version_on_target = postgres_version_on_target
        self.description = f'''PostgreSQL version is less then {postgres_version_on_target} . This means the database should be upgraded.
\tIt might lead to data loss. Please make backup of your database and call the script with --upgrade-postgres.
\tOr update PostgreSQL to version {postgres_version_on_target} and upgrade your databases.'''

    def _do_check(self) -> bool:
        return not postgres.is_postgres_installed() or not postgres.is_database_initialized() or not postgres.is_database_major_version_lower(self.postgres_version_on_target)
