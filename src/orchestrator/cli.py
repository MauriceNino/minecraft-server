from __future__ import annotations

import os
import re
import secrets
import string
import uuid
from dataclasses import dataclass
from pathlib import Path

from orchestrator.constants import (
    BUNGEE_PLATFORMS,
    BUNGEE_RCON_URL,
    DATAPACK_PLATFORMS,
    DEFAULT_DATA_DIR,
    DEFAULT_MSMP_PORT,
    MOD_PLATFORMS,
    PLUGIN_PLATFORMS,
    PROVIDERS_BY_KIND,
    PROXY_PLATFORMS,
    RUNTIME_SUBDIR,
    SERVER_PLATFORMS,
    TEMPLATES_SUBDIR,
    VELOCIRCON_URL,
    ArtifactKind,
    PlatformType,
    PluginProviderType,
    PluginUpdateStrategy,
)
from orchestrator.http import ApiTokens
from orchestrator.plugins.base import PluginSpec
from orchestrator.server_properties import collect_server_properties, supports_server_properties
from orchestrator.sigils import DirSigil, parse_dir_sigil
from orchestrator.world import level_name

# Aikar's flags (https://docs.papermc.io/paper/aikars-flags)
_DEFAULT_SERVER_JVM_FLAGS = [
    "--add-modules=jdk.incubator.vector",
    "-XX:+UseG1GC",
    "-XX:+ParallelRefProcEnabled",
    "-XX:MaxGCPauseMillis=200",
    "-XX:+UnlockExperimentalVMOptions",
    "-XX:+DisableExplicitGC",
    "-XX:+AlwaysPreTouch",
    "-XX:G1HeapWastePercent=5",
    "-XX:G1MixedGCCountTarget=4",
    "-XX:InitiatingHeapOccupancyPercent=15",
    "-XX:G1MixedGCLiveThresholdPercent=90",
    "-XX:G1RSetUpdatingPauseTimePercent=5",
    "-XX:SurvivorRatio=32",
    "-XX:+PerfDisableSharedMem",
    "-XX:MaxTenuringThreshold=1",
    "-Dusing.aikars.flags=https://mcflags.emc.gs",
    "-Daikars.new.flags=true",
    "-XX:G1NewSizePercent=30",
    "-XX:G1MaxNewSizePercent=40",
    "-XX:G1HeapRegionSize=8M",
    "-XX:G1ReservePercent=20",
]

# Aikar's values for heaps of 12G and more, replacing the flags with the same name above
_LARGE_HEAP_BYTES = 12 * 1024**3
_LARGE_HEAP_SERVER_JVM_FLAGS = {
    "-XX:G1NewSizePercent": "40",
    "-XX:G1MaxNewSizePercent": "50",
    "-XX:G1HeapRegionSize": "16M",
    "-XX:G1ReservePercent": "15",
    "-XX:InitiatingHeapOccupancyPercent": "20",
}

# Recommended by Velocity (https://docs.papermc.io/velocity/tuning)
_DEFAULT_PROXY_JVM_FLAGS = [
    "-XX:+UseG1GC",
    "-XX:G1HeapRegionSize=4M",
    "-XX:+UnlockExperimentalVMOptions",
    "-XX:+ParallelRefProcEnabled",
    "-XX:+AlwaysPreTouch",
    "-XX:MaxInlineLevel=15",
]


@dataclass(frozen=True, slots=True)
class Config:
    platform: PlatformType
    version: str
    build: str
    data_dir: Path
    templates_dir: Path
    runtime_dir: Path
    plugins_dir: Path
    # Pumpkin's WebAssembly plugins, from the Pumpkin Market. The same as plugins_dir on other platforms.
    wasm_plugins_dir: Path
    mods_dir: Path

    plugin_specs: list[PluginSpec]
    mod_specs: list[PluginSpec]
    datapack_specs: list[PluginSpec]
    # (sigil, path relative to the runtime dir, raw content)
    config_overrides: list[tuple[DirSigil, str, str]]
    applied_templates: list[str]
    # Set by the shortcut variables, e.g. MOTD -> motd
    server_properties: dict[str, str]
    # URL or path of the server icon
    icon: str | None
    # URL or path of a world to import on the first start
    world: str | None

    rcon_enabled: bool
    rcon_password: str
    rcon_port: int

    msmp_enabled: bool
    msmp_secret: str
    msmp_port: int

    memory: str
    jvm_flags: list[str]

    verbose: bool
    accept_eula: bool
    downloads_update_strategy: PluginUpdateStrategy
    downloads_check_cache_seconds: int
    api_tokens: ApiTokens

    @property
    def artifact_kinds(self) -> list[ArtifactKind]:
        """The lists the platform installs: plugins and/or mods, and datapacks if it has a world.

        A custom JAR may be a plugin server, a mod loader or a hybrid of both, so it takes both lists.
        """
        kinds: list[ArtifactKind] = []
        if self.platform in PLUGIN_PLATFORMS:
            kinds.append(ArtifactKind.PLUGIN)
        if self.platform in MOD_PLATFORMS or self.platform == PlatformType.CUSTOM:
            kinds.append(ArtifactKind.MOD)
        if self.platform in DATAPACK_PLATFORMS:
            kinds.append(ArtifactKind.DATAPACK)
        return kinds

    def specs(self, kind: ArtifactKind) -> list[PluginSpec]:
        match kind:
            case ArtifactKind.PLUGIN:
                return self.plugin_specs
            case ArtifactKind.MOD:
                return self.mod_specs
            case ArtifactKind.DATAPACK:
                return self.datapack_specs

    def artifact_dir(self, kind: ArtifactKind) -> Path:
        """Where the list is installed.

        Datapacks go into the world, named by `level-name` in server.properties, so call this once templates and
        configs are applied.
        """
        match kind:
            case ArtifactKind.PLUGIN:
                return self.plugins_dir
            case ArtifactKind.MOD:
                return self.mods_dir
            case ArtifactKind.DATAPACK:
                return self.runtime_dir / level_name(self.runtime_dir) / "datapacks"


_MSMP_SECRET_CHARS = string.ascii_letters + string.digits

_MEMORY_UNITS = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}


def _memory_bytes(memory: str) -> int:
    """Convert a validated `MEMORY` value like `2G` or `1536M` into bytes, as the JVM reads `-Xmx`."""
    unit = memory[-1].lower() if memory[-1].isalpha() else ""
    return int(memory.rstrip("KkMmGgTt")) * _MEMORY_UNITS[unit]


def _default_jvm_flags(platform: PlatformType, memory: str) -> list[str]:
    if platform in PROXY_PLATFORMS:
        return list(_DEFAULT_PROXY_JVM_FLAGS)
    if platform not in SERVER_PLATFORMS:
        return []
    if _memory_bytes(memory) < _LARGE_HEAP_BYTES:
        return list(_DEFAULT_SERVER_JVM_FLAGS)
    flags: list[str] = []
    for flag in _DEFAULT_SERVER_JVM_FLAGS:
        name = flag.partition("=")[0]
        flags.append(f"{name}={_LARGE_HEAP_SERVER_JVM_FLAGS[name]}" if name in _LARGE_HEAP_SERVER_JVM_FLAGS else flag)
    return flags


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in ("true", "1", "yes")


def _parse_multiline(value: str) -> list[str]:
    """Split a newline-separated env var into non-empty stripped lines."""
    return [line.strip() for line in value.splitlines() if line.strip()]


def _collect_config_overrides(
    environ: dict[str, str],
) -> list[tuple[DirSigil, str, str]]:
    """Parse `CONFIG_PATHS` + `CONFIG_<key>` env vars into override entries.

    `CONFIG_PATHS` holds one `[<sigil>]<key> -> <relative/path>` mapping per line, e.g.:

        CONFIG_PATHS: |
          !force:server_properties -> server.properties
          luckperms -> plugins/luckperms/config.yml

    The content for each line is read from `CONFIG_<key>`. Lines without content are skipped,
    except for `!delete:` lines, which don't need any. Malformed lines are skipped as well.
    """
    result: list[tuple[DirSigil, str, str]] = []

    for line in _parse_multiline(environ.get("CONFIG_PATHS", "")):
        lhs, arrow, rhs = (part.strip() for part in line.partition("->"))
        if not arrow or not lhs or not rhs:
            continue

        sigil, key = parse_dir_sigil(lhs)
        if sigil == DirSigil.DELETE:
            result.append((sigil, rhs, ""))
            continue

        raw_content = environ.get(f"CONFIG_{key}", "")
        if raw_content.strip():
            result.append((sigil, rhs, raw_content))

    return result


_DURATION_MULTIPLIERS: dict[str, int] = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
}


def _parse_duration(value: str) -> int:
    """Parse a duration like `30s`, `2m`, `3h` or `1d` into seconds."""
    value = value.strip().lower()
    if not value:
        raise ValueError("empty duration string")
    suffix = value[-1]
    if suffix not in _DURATION_MULTIPLIERS:
        raise ValueError(f"unsupported duration unit {suffix!r}. Use one of: s, m, h, d")
    try:
        amount = int(value[:-1])
    except ValueError:
        raise ValueError(f"invalid duration {value!r}: numeric part must be an integer") from None
    if amount < 0:
        raise ValueError(f"duration must be non-negative, got {value!r}")
    return amount * _DURATION_MULTIPLIERS[suffix]


def _normalize_version_spec(raw: str) -> str:
    """Map the `stable` and `beta` aliases to `latest` and `experimental`, leave anything else as-is."""
    lower = raw.strip().lower()
    if lower in ("latest", "stable"):
        return "latest"
    if lower in ("experimental", "beta"):
        return "experimental"
    return raw.strip()


# Params run up to the last `]`, so values like regexes may contain brackets themselves
_SPEC_RE = re.compile(
    r"^(?P<provider>[a-z]+):(?P<id>[^\[@]+?)(?:\[(?P<params>.*)\])?(?:@(?P<version>[^!@\]]+?)(?P<force>!)?)?$"
)
# Only split on commas that start a new `key=` pair, so values may contain commas
_PARAM_SEPARATOR_RE = re.compile(r",(?=\s*\w+\s*=)")


def _parse_params(raw_params: str | None) -> dict[str, str]:
    if not raw_params:
        return {}
    result: dict[str, str] = {}
    for part in _PARAM_SEPARATOR_RE.split(raw_params):
        key, sep, value = part.partition("=")
        if sep:
            result[key.strip()] = value.strip()
    return result


def _parse_plugin_spec(raw: str, kind: ArtifactKind = ArtifactKind.PLUGIN) -> PluginSpec:
    raw = raw.strip()
    if not raw:
        msg = "Empty plugin spec"
        raise ValueError(msg)

    match = _SPEC_RE.match(raw)
    if not match:
        msg = f"Invalid plugin spec: {raw!r}. Expected format: provider:id[params]@version"
        raise ValueError(msg)

    try:
        provider = PluginProviderType(match.group("provider"))
    except ValueError:
        valid = ", ".join(p.value for p in PluginProviderType)
        raise ValueError(f"Unknown plugin provider in {raw!r}. Valid providers: {valid}") from None
    if provider not in PROVIDERS_BY_KIND[kind]:
        valid = ", ".join(p.value for p in PluginProviderType if p in PROVIDERS_BY_KIND[kind])
        raise ValueError(f"{provider} has no {kind.plural}, in {raw!r}. Valid providers: {valid}")

    raw_version = match.group("version") or "latest"
    return PluginSpec(
        provider=provider,
        identifier=match.group("id").strip(),
        version=_normalize_version_spec(raw_version),
        force=match.group("force") is not None,
        params=_parse_params(match.group("params")),
        kind=kind,
    )


def _parse_plugin_lines(raw: str, kind: ArtifactKind = ArtifactKind.PLUGIN) -> list[PluginSpec]:
    """Parse multiple plugin (or mod) spec lines, skipping blanks and comments."""
    return [_parse_plugin_spec(line, kind) for line in _parse_multiline(raw) if not line.startswith("#")]


def _runtime_subdir(env: dict[str, str], name: str, runtime_dir: Path, default: Path) -> Path:
    """A folder inside the runtime directory, set by *name* as a path relative to it."""
    raw = env.get(name, "").strip()
    if not raw:
        return default
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise SystemExit(f"Invalid {name}={raw!r}: use a path inside the runtime directory, like plugins")
    return runtime_dir / path


def _renamed_variable(env: dict[str, str], name: str, old_name: str, default: str) -> tuple[str, str]:
    """The name and value of a renamed variable. The old name still works, so existing setups don't break."""
    for candidate in (name, old_name):
        if candidate in env:
            return candidate, env[candidate]
    return name, default


def load_config(environ: dict[str, str] | None = None) -> Config:
    env = environ if environ is not None else dict(os.environ)

    platform_raw = env.get("TYPE", "PAPER").upper()
    try:
        platform = PlatformType(platform_raw)
    except ValueError:
        valid = ", ".join(t.value for t in PlatformType)
        msg = f"Unknown platform TYPE={platform_raw!r}. Valid options: {valid}"
        raise SystemExit(msg) from None

    version = _normalize_version_spec(env.get("VERSION", "latest"))
    build = _normalize_version_spec(env.get("BUILD", "latest"))
    if platform == PlatformType.CUSTOM:
        # The custom JAR's source is its build: it is downloaded again when it changes
        build = env.get("CUSTOM_JAR", "").strip()
        if not build:
            raise SystemExit("TYPE=CUSTOM needs CUSTOM_JAR: a URL or a path to the server JAR in the container")
    data_dir = Path(env.get("DATA_DIR", str(DEFAULT_DATA_DIR)))

    templates_dir = data_dir / TEMPLATES_SUBDIR
    runtime_dir = data_dir / RUNTIME_SUBDIR
    if platform == PlatformType.PUMPKIN:
        plugins_dir = runtime_dir / "patchbukkit" / "patchbukkit-plugins"
    else:
        plugins_dir = runtime_dir / "plugins"
    # For servers that load plugins or mods from other folders than the usual ones, mostly custom JARs
    plugins_dir = _runtime_subdir(env, "CUSTOM_PLUGINS_DIR", runtime_dir, plugins_dir)
    mods_dir = _runtime_subdir(env, "CUSTOM_MODS_DIR", runtime_dir, runtime_dir / "mods")

    try:
        plugin_specs = _parse_plugin_lines(env.get("PLUGINS", ""))
    except ValueError as e:
        raise SystemExit(f"Invalid PLUGINS entry: {e}") from None
    try:
        mod_specs = _parse_plugin_lines(env.get("MODS", ""), ArtifactKind.MOD)
    except ValueError as e:
        raise SystemExit(f"Invalid MODS entry: {e}") from None
    try:
        datapack_specs = _parse_plugin_lines(env.get("DATAPACKS", ""), ArtifactKind.DATAPACK)
    except ValueError as e:
        raise SystemExit(f"Invalid DATAPACKS entry: {e}") from None
    applied_templates = _parse_multiline(env.get("APPLIED_TEMPLATES", ""))
    config_overrides = _collect_config_overrides(env)
    try:
        server_properties = collect_server_properties(env, platform)
    except ValueError as e:
        raise SystemExit(str(e)) from None

    rcon_enabled = _parse_bool(env.get("RCON_ENABLED", "true"))
    rcon_password = env.get("RCON_PASSWORD") or str(uuid.uuid4())
    rcon_port_raw = env.get("RCON_PORT", "25575")
    if not rcon_port_raw.strip().isdigit() or not 0 < int(rcon_port_raw) < 65536:
        raise SystemExit(f"Invalid RCON_PORT={rcon_port_raw!r}: must be a port number between 1 and 65535")
    rcon_port = int(rcon_port_raw)

    # The Minecraft Server Management Protocol, only servers offer it
    msmp_enabled = _parse_bool(env.get("MSMP_ENABLED", "true"))
    msmp_secret = env.get("MSMP_SECRET") or "".join(secrets.choice(_MSMP_SECRET_CHARS) for _ in range(40))
    if not re.fullmatch(r"[A-Za-z0-9]{40}", msmp_secret):
        raise SystemExit("Invalid MSMP_SECRET: must be exactly 40 letters (A-Z, a-z) and digits")
    msmp_port_raw = env.get("MSMP_PORT", str(DEFAULT_MSMP_PORT))
    if not msmp_port_raw.strip().isdigit() or not 0 < int(msmp_port_raw) < 65536:
        raise SystemExit(f"Invalid MSMP_PORT={msmp_port_raw!r}: must be a port number between 1 and 65535")
    msmp_port = int(msmp_port_raw)

    # Proxies have no built-in RCON, so a bridge plugin is installed for them
    if rcon_enabled:
        if platform == PlatformType.VELOCITY:
            plugin_specs.append(PluginSpec(PluginProviderType.URL, VELOCIRCON_URL, "latest", False, {}))
        elif platform in BUNGEE_PLATFORMS:
            plugin_specs.append(PluginSpec(PluginProviderType.URL, BUNGEE_RCON_URL, "latest", False, {}))

    memory = env.get("MEMORY", "1G").strip()
    if not re.fullmatch(r"\d+[KkMmGgTt]?", memory):
        raise SystemExit(f"Invalid MEMORY={memory!r}: use a size like 1536M or 2G")
    jvm_flags = env.get("JVM_FLAGS", "").split() or _default_jvm_flags(platform, memory)
    jvm_flags += env.get("JVM_EXTRA_FLAGS", "").split()

    verbose = _parse_bool(env.get("VERBOSE", "false"))
    accept_eula = _parse_bool(env.get("ACCEPT_EULA", "false"))

    strategy_name, strategy_raw = _renamed_variable(env, "DOWNLOADS_UPDATE_STRATEGY", "PLUGINS_UPDATE_STRATEGY", "auto")
    try:
        downloads_update_strategy = PluginUpdateStrategy(strategy_raw.strip().lower())
    except ValueError:
        valid = ", ".join(t.value for t in PluginUpdateStrategy)
        msg = f"Unknown {strategy_name}={strategy_raw!r}. Valid options: {valid}"
        raise SystemExit(msg) from None

    cache_name, cache_raw = _renamed_variable(env, "DOWNLOADS_CHECK_CACHE", "PLUGINS_CHECK_CACHE", "5m")
    try:
        downloads_check_cache_seconds = _parse_duration(cache_raw)
    except ValueError as e:
        raise SystemExit(f"Invalid {cache_name}={cache_raw.strip()!r}: {e}") from None

    api_tokens = ApiTokens(
        github=env.get("GITHUB_TOKEN", "").strip() or None,
        curseforge=env.get("CURSEFORGE_API_KEY", "").strip() or None,
        pumpkin_market=env.get("PUMPKIN_MARKET_TOKEN", "").strip() or None,
    )

    return Config(
        platform=platform,
        version=version,
        build=build,
        data_dir=data_dir,
        templates_dir=templates_dir,
        runtime_dir=runtime_dir,
        plugins_dir=plugins_dir,
        wasm_plugins_dir=runtime_dir / "plugins",
        mods_dir=mods_dir,
        plugin_specs=plugin_specs,
        mod_specs=mod_specs,
        datapack_specs=datapack_specs,
        config_overrides=config_overrides,
        applied_templates=applied_templates,
        server_properties=server_properties,
        icon=env.get("ICON", "").strip() or None,
        world=(env.get("WORLD", "").strip() or None) if supports_server_properties(platform) else None,
        rcon_enabled=rcon_enabled,
        rcon_password=rcon_password,
        rcon_port=rcon_port,
        msmp_enabled=msmp_enabled,
        msmp_secret=msmp_secret,
        msmp_port=msmp_port,
        memory=memory,
        jvm_flags=jvm_flags,
        verbose=verbose,
        accept_eula=accept_eula,
        downloads_update_strategy=downloads_update_strategy,
        downloads_check_cache_seconds=downloads_check_cache_seconds,
        api_tokens=api_tokens,
    )
