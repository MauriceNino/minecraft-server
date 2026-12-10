/**
 * Looks up the versions and builds of a platform from its public API, so the builder doesn't carry a list
 * that goes stale. Every API here answers browser requests (CORS), the others only get a link.
 */

export type VersionSource = {
  /** A page where users can look up all versions themselves. */
  browse: { label: string; url: string };
  /** Where the suggestions come from, for platforms that have an API. */
  api?: string;
  versions?: () => Promise<string[]>;
  /** The builds of a version. */
  builds?: (version: string) => Promise<string[]>;
};

const cache = new Map<string, Promise<unknown>>();

function getJson<T>(url: string): Promise<T> {
  let request = cache.get(url) as Promise<T> | undefined;
  if (!request) {
    request = fetch(url).then((response) => {
      if (!response.ok) throw new Error(`${url}: ${response.status}`);
      return response.json() as Promise<T>;
    });
    // A failed request is tried again next time.
    request.catch(() => cache.delete(url));
    cache.set(url, request);
  }
  return request;
}

/** Versions without a suffix like `-rc1` or `-SNAPSHOT` first, the order inside each group is kept. */
const stableFirst = (versions: string[]) => [
  ...versions.filter((v) => !v.includes('-')),
  ...versions.filter((v) => v.includes('-')),
];

function papermc(project: string, browse: VersionSource['browse']): VersionSource {
  const base = `https://fill.papermc.io/v3/projects/${project}`;
  return {
    browse,
    api: 'the PaperMC API',
    versions: async () => {
      const data = await getJson<{ versions: Record<string, string[]> }>(base);
      return stableFirst(Object.values(data.versions).flat());
    },
    builds: async (version) => {
      const data = await getJson<{ id: number }[]>(
        `${base}/versions/${encodeURIComponent(version)}/builds`,
      );
      return data.map((b) => String(b.id)).sort((a, b) => Number(b) - Number(a));
    },
  };
}

/** The Minecraft version of a NeoForge version: `21.1.77` is for 1.21.1, `26.3.0.5` for 26.3. */
function neoforgeMinecraft(version: string): string | undefined {
  const [major, minor] = version.split('.').map(Number);
  if (!major || major < 20 || minor === undefined || Number.isNaN(minor)) return undefined;
  if (major >= 26) return `${major}.${minor}`;
  return minor === 0 ? `1.${major}` : `1.${major}.${minor}`;
}

const NEOFORGE_VERSIONS =
  'https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge';

async function neoforgeList() {
  const data = await getJson<{ versions: string[] }>(NEOFORGE_VERSIONS);
  return [...data.versions].reverse();
}

export const VERSION_SOURCES: Partial<Record<string, VersionSource>> = {
  PAPER: papermc('paper', { label: 'Paper downloads', url: 'https://papermc.io/downloads/paper' }),
  FOLIA: papermc('folia', { label: 'Folia downloads', url: 'https://papermc.io/downloads/folia' }),
  VELOCITY: papermc('velocity', {
    label: 'Velocity downloads',
    url: 'https://papermc.io/downloads/velocity',
  }),
  WATERFALL: papermc('waterfall', {
    label: 'Waterfall downloads',
    url: 'https://papermc.io/downloads/waterfall',
  }),
  PURPUR: {
    browse: { label: 'Purpur downloads', url: 'https://purpurmc.org/downloads' },
    api: 'the Purpur API',
    versions: async () => {
      const data = await getJson<{ versions: string[] }>('https://api.purpurmc.org/v2/purpur');
      return [...data.versions].reverse();
    },
    builds: async (version) => {
      const data = await getJson<{ builds: { all: string[] } }>(
        `https://api.purpurmc.org/v2/purpur/${encodeURIComponent(version)}`,
      );
      return [...data.builds.all].reverse();
    },
  },
  VANILLA: {
    browse: {
      label: 'All Minecraft versions',
      url: 'https://minecraft.wiki/w/Java_Edition_version_history',
    },
    api: "Mojang's version manifest",
    versions: async () => {
      const data = await getJson<{ versions: { id: string; type: string }[] }>(
        'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json',
      );
      return data.versions.filter((v) => v.type === 'release').map((v) => v.id);
    },
  },
  SPIGOT: { browse: { label: 'Spigot versions', url: 'https://getbukkit.org/download/spigot' } },
  BUKKIT: {
    browse: { label: 'CraftBukkit versions', url: 'https://getbukkit.org/download/craftbukkit' },
  },
  BUNGEECORD: {
    browse: { label: 'BungeeCord builds', url: 'https://ci.md-5.net/job/BungeeCord/' },
  },
  FABRIC: {
    browse: { label: 'Fabric versions', url: 'https://fabricmc.net/use/server/' },
    api: 'the Fabric API',
    versions: async () => {
      const data = await getJson<{ version: string; stable: boolean }[]>(
        'https://meta.fabricmc.net/v2/versions/game',
      );
      return data.filter((v) => v.stable).map((v) => v.version);
    },
    // The loader doesn't depend on the Minecraft version.
    builds: async () => {
      const data = await getJson<{ version: string; stable: boolean }[]>(
        'https://meta.fabricmc.net/v2/versions/loader',
      );
      return data.filter((v) => v.stable).map((v) => v.version);
    },
  },
  NEOFORGE: {
    browse: {
      label: 'NeoForge versions',
      url: 'https://projects.neoforged.net/neoforged/neoforge',
    },
    api: 'the NeoForged Maven',
    versions: async () => {
      const found = (await neoforgeList()).map(neoforgeMinecraft);
      return [...new Set(found.filter((v): v is string => !!v))];
    },
    builds: async (version) => {
      const [first, second] = version.replace(/^1\./, '').split('.');
      const prefix = `${first}.${second ?? '0'}.`;
      const matching = (await neoforgeList()).filter((v) => v.startsWith(prefix));
      return [
        ...matching.filter((v) => !v.includes('-')),
        ...matching.filter((v) => v.includes('-')),
      ];
    },
  },
};

/** What `BUILD` means on a platform. */
export const BUILD_FIELDS: Partial<
  Record<string, { label: string; hint: string; experimental: boolean }>
> = {
  PAPER: { label: 'Build', hint: 'A build number of the version.', experimental: true },
  FOLIA: { label: 'Build', hint: 'A build number of the version.', experimental: true },
  VELOCITY: { label: 'Build', hint: 'A build number of the version.', experimental: true },
  WATERFALL: { label: 'Build', hint: 'A build number of the version.', experimental: true },
  PURPUR: { label: 'Build', hint: 'A build number of the version.', experimental: false },
  BUNGEECORD: {
    label: 'Build',
    hint: 'A build number from the BungeeCord Jenkins.',
    experimental: false,
  },
  FABRIC: { label: 'Loader version', hint: 'The Fabric loader version.', experimental: false },
  NEOFORGE: {
    label: 'NeoForge version',
    hint: 'The NeoForge version for the Minecraft version.',
    experimental: false,
  },
};
