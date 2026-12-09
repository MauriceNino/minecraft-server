from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from orchestrator.constants import ArtifactKind
from orchestrator.logging import console

if TYPE_CHECKING:
    from orchestrator.plugins.base import ResolvedPlugin

# Only bump for breaking changes. Older images refuse to start with a newer schema, while added
# fields need no bump because `_parse` ignores unknown keys.
SCHEMA_VERSION = 1


class NewerSchemaError(Exception):
    """The lockfile was written by a newer version with an incompatible format."""


@dataclass(slots=True)
class PluginLockEntry:
    display_name: str
    version: str
    sha256: str | None
    filename: str
    updated_at: str
    target_version: str | None  # the version spec (e.g. "latest") this entry was installed for
    etag: str | None = None
    last_modified: str | None = None


@dataclass(slots=True)
class ServerJarEntry:
    project: str
    version: str
    build: str
    sha256: str | None
    filename: str
    updated_at: str


@dataclass(slots=True)
class ExtraFileEntry:
    """A file a platform needs besides its executable, e.g. PatchBukkit for Pumpkin."""

    path: str  # relative to the runtime directory
    build: str
    sha256: str | None
    updated_at: str


@dataclass(slots=True)
class ServerLockfile:
    path: Path
    plugins: dict[str, PluginLockEntry]
    server: ServerJarEntry | None = None
    extras: dict[str, ExtraFileEntry] = field(default_factory=dict)
    # Tracked like plugins, each in its own section
    mods: dict[str, PluginLockEntry] = field(default_factory=dict)
    datapacks: dict[str, PluginLockEntry] = field(default_factory=dict)
    # ISO-8601 timestamp of the last complete, error-free check of each list, saved as e.g. `plugins_checked_at`
    checked_at: dict[ArtifactKind, str] = field(default_factory=dict)

    def entries(self, kind: ArtifactKind = ArtifactKind.PLUGIN) -> dict[str, PluginLockEntry]:
        """The installed plugins, mods or datapacks."""
        match kind:
            case ArtifactKind.PLUGIN:
                return self.plugins
            case ArtifactKind.MOD:
                return self.mods
            case ArtifactKind.DATAPACK:
                return self.datapacks

    @classmethod
    def load(cls, path: Path) -> ServerLockfile:
        if not path.exists():
            return cls(path=path, plugins={}, server=None)
        try:
            return cls._parse(path, json.loads(path.read_text(encoding="utf-8")))
        except NewerSchemaError as e:
            # Starting fresh would lose track of the installed server and plugins, so leave the file alone
            raise SystemExit(
                f"{path} was written by a newer version of this image ({e}). "
                "Use that version again, or delete the file to start fresh (everything is downloaded again)."
            ) from None
        except (ValueError, TypeError, AttributeError) as e:
            backup = path.with_name(f"{path.name}.corrupt-{datetime.now(UTC):%Y%m%d%H%M%S}")
            os.replace(path, backup)
            console.print(
                f"  [warning]⚠[/warning] Lockfile is unreadable ({e}), moved it to [label]{backup.name}[/label] "
                "and starting fresh. Everything is downloaded again."
            )
            return cls(path=path, plugins={}, server=None)

    @classmethod
    def _parse(cls, path: Path, raw: dict) -> ServerLockfile:
        schema_version = raw.get("schema_version", 1)
        if schema_version > SCHEMA_VERSION:
            raise NewerSchemaError(f"lockfile schema {schema_version}, this image supports up to {SCHEMA_VERSION}")
        server_raw = raw.get("server")

        def parse_entries(section: str) -> dict[str, PluginLockEntry]:
            return {
                key: PluginLockEntry(
                    display_name=val.get("display_name", ""),
                    version=val.get("version", "unknown"),
                    sha256=val.get("sha256"),
                    filename=val.get("filename", ""),
                    updated_at=val.get("updated_at", ""),
                    target_version=val.get("target_version"),
                    etag=val.get("etag"),
                    last_modified=val.get("last_modified"),
                )
                for key, val in raw.get(section, {}).items()
            }

        server: ServerJarEntry | None = None
        if server_raw:
            server = ServerJarEntry(
                project=server_raw.get("project", ""),
                version=server_raw.get("version", ""),
                build=str(server_raw.get("build", "")),
                sha256=server_raw.get("sha256"),
                filename=server_raw.get("filename", ""),
                updated_at=server_raw.get("updated_at", ""),
            )

        extras = {
            key: ExtraFileEntry(
                path=val.get("path", ""),
                build=str(val.get("build", "")),
                sha256=val.get("sha256"),
                updated_at=val.get("updated_at", ""),
            )
            for key, val in raw.get("extras", {}).items()
        }

        lockfile = cls(path=path, plugins={}, server=server, extras=extras)
        for kind in ArtifactKind:
            lockfile.entries(kind).update(parse_entries(kind.plural))
            if checked_at := raw.get(f"{kind.plural}_checked_at"):
                lockfile.checked_at[kind] = checked_at
        return lockfile

    def save(self) -> None:
        data: dict = {"schema_version": SCHEMA_VERSION}
        for kind in ArtifactKind:
            entries = self.entries(kind)
            # Plugins are always written, as before mods and datapacks existed
            if entries or kind == ArtifactKind.PLUGIN:
                data[kind.plural] = {k: asdict(v) for k, v in entries.items()}
            if kind in self.checked_at:
                data[f"{kind.plural}_checked_at"] = self.checked_at[kind]
        if self.server is not None:
            data["server"] = asdict(self.server)
        if self.extras:
            data["extras"] = {k: asdict(v) for k, v in self.extras.items()}

        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file first so a crash mid-write can't leave a truncated lockfile behind
        tmp_path = self.path.with_name(self.path.name + ".tmp")
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp_path, self.path)

    def record_plugins_checked(self, kind: ArtifactKind = ArtifactKind.PLUGIN) -> None:
        self.checked_at[kind] = datetime.now(UTC).isoformat()

    def is_plugins_check_fresh(self, ttl_seconds: int, kind: ArtifactKind = ArtifactKind.PLUGIN) -> bool:
        checked_at = self.checked_at.get(kind)
        if not checked_at:
            return False
        try:
            checked = datetime.fromisoformat(checked_at)
        except ValueError:
            return False

        return datetime.now(UTC) - checked < timedelta(seconds=ttl_seconds)

    def get_plugin(self, key: str, kind: ArtifactKind = ArtifactKind.PLUGIN) -> PluginLockEntry | None:
        return self.entries(kind).get(key)

    def update_plugin(
        self,
        key: str,
        resolved: ResolvedPlugin,
        file_path: Path,
        target_version: str,
        kind: ArtifactKind = ArtifactKind.PLUGIN,
    ) -> None:
        self.entries(kind)[key] = PluginLockEntry(
            display_name=resolved.display_name,
            version=resolved.version,
            sha256=_compute_sha256(file_path),
            filename=file_path.name,
            updated_at=datetime.now(UTC).isoformat(),
            target_version=target_version,
            etag=resolved.etag,
            last_modified=resolved.last_modified,
        )

    def update_server(
        self,
        project: str,
        version: str,
        build: str,
        file_path: Path,
    ) -> None:
        self.server = ServerJarEntry(
            project=project,
            version=version,
            build=build,
            sha256=_compute_sha256(file_path),
            filename=file_path.name,
            updated_at=datetime.now(UTC).isoformat(),
        )

    def update_extra(self, key: str, runtime_dir: Path, file_path: Path, build: str) -> None:
        self.extras[key] = ExtraFileEntry(
            path=file_path.relative_to(runtime_dir).as_posix(),
            build=build,
            sha256=_compute_sha256(file_path),
            updated_at=datetime.now(UTC).isoformat(),
        )

    def needs_server_update(self, project: str, version: str, build: str) -> bool:
        if self.server is None:
            return True
        return (self.server.project, self.server.version, self.server.build) != (project, version, build)


def file_matches(path: Path, sha256: str | None) -> bool:
    """Whether *path* is a file and, if a checksum is known, has that checksum."""
    if not path.is_file():
        return False
    return sha256 is None or _compute_sha256(path) == sha256


def _compute_sha256(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65_536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def make_lock_key(spec_provider: str, spec_identifier: str) -> str:
    return f"{spec_provider}:{spec_identifier}"
