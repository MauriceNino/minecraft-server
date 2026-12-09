from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from orchestrator import __version__


class PlatformType(StrEnum):
    PAPER = "PAPER"
    FOLIA = "FOLIA"
    VELOCITY = "VELOCITY"
    WATERFALL = "WATERFALL"
    BUNGEECORD = "BUNGEECORD"
    VANILLA = "VANILLA"
    BUKKIT = "BUKKIT"
    SPIGOT = "SPIGOT"
    PUMPKIN = "PUMPKIN"
    PURPUR = "PURPUR"
    FABRIC = "FABRIC"
    NEOFORGE = "NEOFORGE"
    CUSTOM = "CUSTOM"


class ArtifactKind(StrEnum):
    """What PLUGINS, MODS and DATAPACKS install.

    Plugins are for Bukkit-based servers and proxies, mods for mod loaders and datapacks for the world.
    """

    PLUGIN = "plugin"
    MOD = "mod"
    DATAPACK = "datapack"

    @property
    def plural(self) -> str:
        """E.g. `plugins`, also the lockfile section."""
        return f"{self}s"

    @property
    def variable(self) -> str:
        """The environment variable that lists them."""
        return self.plural.upper()


class PluginProviderType(StrEnum):
    MODRINTH = "modrinth"
    HANGAR = "hangar"
    SPIGET = "spiget"
    CURSEFORGE = "curseforge"
    GITHUB = "github"
    URL = "url"
    PUMPKIN = "pumpkin"


class PluginUpdateStrategy(StrEnum):
    FORCE = "force"
    AUTO = "auto"
    MANUAL = "manual"


SERVER_PLATFORMS = frozenset(
    {
        PlatformType.PAPER,
        PlatformType.FOLIA,
        PlatformType.VANILLA,
        PlatformType.BUKKIT,
        PlatformType.SPIGOT,
        PlatformType.PUMPKIN,
        PlatformType.PURPUR,
        PlatformType.FABRIC,
        PlatformType.NEOFORGE,
        PlatformType.CUSTOM,
    }
)

# Mod loaders, which load mods from mods/ instead of plugins
MOD_PLATFORMS = frozenset({PlatformType.FABRIC, PlatformType.NEOFORGE})

# Servers with a world, which loads datapacks from its datapacks/ folder
DATAPACK_PLATFORMS = SERVER_PLATFORMS - {PlatformType.PUMPKIN}

# The providers each list accepts: Hangar, Spiget and the Pumpkin Market only host plugins
_GENERAL_PROVIDERS = frozenset(
    {
        PluginProviderType.MODRINTH,
        PluginProviderType.CURSEFORGE,
        PluginProviderType.GITHUB,
        PluginProviderType.URL,
    }
)
PROVIDERS_BY_KIND: dict[ArtifactKind, frozenset[PluginProviderType]] = {
    ArtifactKind.PLUGIN: frozenset(PluginProviderType),
    ArtifactKind.MOD: _GENERAL_PROVIDERS,
    ArtifactKind.DATAPACK: _GENERAL_PROVIDERS,
}

PROXY_PLATFORMS = frozenset(
    {
        PlatformType.VELOCITY,
        PlatformType.WATERFALL,
        PlatformType.BUNGEECORD,
    }
)

# Proxies that run BungeeCord plugins and read its config.yml
BUNGEE_PLATFORMS = frozenset({PlatformType.WATERFALL, PlatformType.BUNGEECORD})

BUKKIT_BASED_PLATFORMS = frozenset(
    {
        PlatformType.PAPER,
        PlatformType.FOLIA,
        PlatformType.SPIGOT,
        PlatformType.BUKKIT,
        PlatformType.PUMPKIN,
        PlatformType.PURPUR,
        PlatformType.CUSTOM,
    }
)

PLUGIN_PLATFORMS = BUKKIT_BASED_PLATFORMS | PROXY_PLATFORMS

# Loader tags used by Modrinth to filter compatible versions, in order of preference
MODRINTH_PLATFORM_TAGS: dict[PlatformType, list[str]] = {
    PlatformType.PAPER: ["paper", "spigot", "bukkit"],
    PlatformType.FOLIA: ["folia"],
    PlatformType.VELOCITY: ["velocity"],
    PlatformType.WATERFALL: ["waterfall", "bungeecord"],
    PlatformType.BUNGEECORD: ["bungeecord", "waterfall"],
    PlatformType.SPIGOT: ["spigot", "bukkit"],
    PlatformType.BUKKIT: ["bukkit"],
    PlatformType.PUMPKIN: ["paper", "spigot", "bukkit"],
    PlatformType.PURPUR: ["purpur", "paper", "spigot", "bukkit"],
    PlatformType.CUSTOM: ["paper", "spigot", "bukkit"],
    PlatformType.FABRIC: ["fabric"],
    PlatformType.NEOFORGE: ["neoforge"],
}

# Modrinth loaders of plugins, mods and datapacks, to tell which of them a project is
MODRINTH_LOADERS_BY_KIND: dict[ArtifactKind, frozenset[str]] = {
    ArtifactKind.PLUGIN: frozenset(
        {"bukkit", "spigot", "paper", "folia", "purpur", "sponge", "velocity", "bungeecord", "waterfall"}
    ),
    ArtifactKind.MOD: frozenset({"fabric", "quilt", "forge", "neoforge", "liteloader", "modloader", "rift"}),
    ArtifactKind.DATAPACK: frozenset({"datapack"}),
}

# Loader names CurseForge lists among a file's game versions
CURSEFORGE_LOADER_NAMES: dict[PlatformType, str] = {
    PlatformType.FABRIC: "Fabric",
    PlatformType.NEOFORGE: "NeoForge",
}

# Hangar only knows PAPER, VELOCITY and WATERFALL
HANGAR_PLATFORM_TAGS: dict[PlatformType, str] = {
    PlatformType.PAPER: "PAPER",
    PlatformType.FOLIA: "PAPER",
    PlatformType.PURPUR: "PAPER",
    PlatformType.CUSTOM: "PAPER",
    PlatformType.VELOCITY: "VELOCITY",
    PlatformType.WATERFALL: "WATERFALL",
    PlatformType.BUNGEECORD: "WATERFALL",
}

# The Minecraft version of platforms that don't have one (BungeeCord, CUSTOM without VERSION).
# Plugins skip their version checks for it.
UNKNOWN_MC_VERSION = "unknown"

DEFAULT_DATA_DIR = Path("/data")
TEMPLATES_SUBDIR = "templates"
RUNTIME_SUBDIR = "runtime"

SERVER_LOCK_FILENAME = "server-lock.json"
# Pumpkin's only config file, read from its working directory, the runtime directory
PUMPKIN_CONFIG_FILENAME = "pumpkin.toml"
# Written next to the server files so `mc-rcon` can connect when RCON_PASSWORD was auto-generated
RCON_PASSWORD_FILENAME = ".rcon-password"  # noqa: S105
# The same for `mc-msmp` and the Minecraft Server Management Protocol secret
MSMP_SECRET_FILENAME = ".msmp-secret"  # noqa: S105
DEFAULT_MSMP_PORT = 25585

USER_AGENT = f"MauriceNino/minecraft-server/{__version__} (https://github.com/MauriceNino/minecraft-server)"

# RCON bridge plugins for proxies
VELOCIRCON_URL = "https://github.com/code-lime/Velocircon/releases/download/1.0.7/Velocircon-1.0.7.jar"
BUNGEE_RCON_URL = "https://github.com/orblazer/bungee-rcon/releases/download/v1.0.0/bungee-rcon-1.0.0.jar"
