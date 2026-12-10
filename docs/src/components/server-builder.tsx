'use client';

import { Check, Copy, Download } from 'lucide-react';
import { DynamicCodeBlock } from 'fumadocs-ui/components/dynamic-codeblock';
import Link from 'next/link';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { BUILD_FIELDS, VERSION_SOURCES } from './server-versions';

type PlatformId =
  | 'PAPER'
  | 'PURPUR'
  | 'FOLIA'
  | 'VANILLA'
  | 'SPIGOT'
  | 'BUKKIT'
  | 'FABRIC'
  | 'NEOFORGE'
  | 'PUMPKIN'
  | 'CUSTOM'
  | 'VELOCITY'
  | 'WATERFALL'
  | 'BUNGEECORD';

type Platform = {
  id: PlatformId;
  label: string;
  group: 'Game servers' | 'Proxies';
  plugins: boolean;
  mods: boolean;
  datapacks: boolean;
  /** Runs on the JVM, so the Java image and `MEMORY` apply. */
  java: boolean;
  /** Reads `server.properties`, so the shortcut variables and the EULA apply. */
  properties: boolean;
  /** Has RCON built in or through a bridge plugin. */
  rcon: boolean;
  /** The port the server listens on inside the container. */
  port: number;
};

const platform = (id: PlatformId, label: string, features: Partial<Platform> = {}): Platform => ({
  id,
  label,
  group: 'Game servers',
  plugins: false,
  mods: false,
  datapacks: false,
  java: true,
  properties: true,
  rcon: true,
  port: 25565,
  ...features,
});

const proxy = { group: 'Proxies', plugins: true, properties: false, port: 25577 } as const;

const PLATFORMS: Platform[] = [
  platform('PAPER', 'Paper', { plugins: true, datapacks: true }),
  platform('PURPUR', 'Purpur', { plugins: true, datapacks: true }),
  platform('FOLIA', 'Folia', { plugins: true, datapacks: true }),
  platform('VANILLA', 'Vanilla', { datapacks: true }),
  platform('SPIGOT', 'Spigot', { plugins: true, datapacks: true }),
  platform('BUKKIT', 'Bukkit', { plugins: true, datapacks: true }),
  platform('FABRIC', 'Fabric', { mods: true, datapacks: true }),
  platform('NEOFORGE', 'NeoForge', { mods: true, datapacks: true }),
  platform('PUMPKIN', 'Pumpkin (experimental)', {
    plugins: true,
    java: false,
    properties: false,
    rcon: false,
  }),
  platform('CUSTOM', 'Custom JAR', { plugins: true, mods: true, datapacks: true }),
  platform('VELOCITY', 'Velocity', proxy),
  platform('WATERFALL', 'Waterfall', proxy),
  platform('BUNGEECORD', 'BungeeCord', proxy),
];

const DISTRIBUTIONS = [
  { value: 'temurin', label: 'Temurin (Eclipse Adoptium)' },
  { value: 'corretto', label: 'Corretto (Amazon)' },
  { value: 'microsoft', label: 'Microsoft' },
  { value: 'azul', label: 'Azul (Zulu)' },
  { value: 'graalvm', label: 'GraalVM (Oracle)' },
];

const JAVA_VERSIONS = [25, 23, 21, 17, 11, 8];

type Option = { value: string; label: string };

/**
 * A `server.properties` setting. Settings with an `env` have their own variable, all others are written
 * through `CONFIG_PATHS`.
 */
type PropField = {
  key: string;
  env?: string;
  label: string;
  kind: 'bool' | 'number' | 'text' | 'select';
  options?: Option[];
  placeholder?: string;
  hint?: ReactNode;
  /** A text with several lines, shown over the full width. */
  multiline?: boolean;
};

const bool = (key: string, label: string, hint?: ReactNode, env?: string): PropField => ({
  key,
  env,
  label,
  kind: 'bool',
  hint,
});
const num = (
  key: string,
  label: string,
  placeholder: string,
  hint?: ReactNode,
  env?: string,
): PropField => ({ key, env, label, kind: 'number', placeholder, hint });
const text = (
  key: string,
  label: string,
  placeholder: string,
  hint?: ReactNode,
  env?: string,
): PropField => ({ key, env, label, kind: 'text', placeholder, hint });
const choice = (
  key: string,
  label: string,
  options: Option[],
  hint?: ReactNode,
  env?: string,
): PropField => ({ key, env, label, kind: 'select', options, hint });

const GENERAL_FIELDS: PropField[] = [
  {
    ...text(
      'motd',
      'Message of the day',
      '§aMy Server',
      'Shown in the server list, in up to two lines. § color codes work.',
      'MOTD',
    ),
    multiline: true,
  },
];

const WORLD_FIELDS: PropField[] = [
  choice(
    'difficulty',
    'Difficulty',
    [
      { value: 'peaceful', label: 'Peaceful' },
      { value: 'easy', label: 'Easy' },
      { value: 'normal', label: 'Normal' },
      { value: 'hard', label: 'Hard' },
    ],
    undefined,
    'DIFFICULTY',
  ),
  choice(
    'gamemode',
    'Game mode',
    [
      { value: 'survival', label: 'Survival' },
      { value: 'creative', label: 'Creative' },
      { value: 'adventure', label: 'Adventure' },
      { value: 'spectator', label: 'Spectator' },
    ],
    undefined,
    'GAMEMODE',
  ),
  bool('force-gamemode', 'Force game mode', 'Players get the game mode on every join.'),
  bool('hardcore', 'Hardcore', 'Players are banned when they die.'),
  bool('pvp', 'PvP', undefined, 'PVP'),
  text('level-name', 'World name', 'world', undefined, 'LEVEL_NAME'),
  text('level-seed', 'Seed', 'random', undefined, 'SEED'),
  choice('level-type', 'World type', [
    { value: 'minecraft:normal', label: 'Default' },
    { value: 'minecraft:flat', label: 'Superflat' },
    { value: 'minecraft:large_biomes', label: 'Large biomes' },
    { value: 'minecraft:amplified', label: 'Amplified' },
  ]),
  bool('generate-structures', 'Generate structures', 'Villages, strongholds and so on.'),
  bool('allow-nether', 'Nether'),
  bool('spawn-animals', 'Spawn animals'),
  bool('spawn-monsters', 'Spawn monsters'),
  bool('spawn-npcs', 'Spawn villagers'),
  bool('enable-command-block', 'Command blocks'),
  num(
    'spawn-protection',
    'Spawn protection',
    '16',
    'Radius in blocks around the spawn, 0 turns it off.',
  ),
  num('view-distance', 'View distance', '10', 'In chunks. Lower is faster.', 'VIEW_DISTANCE'),
  num(
    'simulation-distance',
    'Simulation distance',
    '10',
    'In chunks. How far from players the world ticks.',
    'SIMULATION_DISTANCE',
  ),
  num('max-world-size', 'Max world size', '29999984', 'The world border radius in blocks.'),
  num('entity-broadcast-range-percentage', 'Entity range', '100', 'In percent, from 10 to 1000.'),
];

const PLAYER_FIELDS: PropField[] = [
  num('max-players', 'Max players', '20', undefined, 'MAX_PLAYERS'),
  bool(
    'online-mode',
    'Online mode',
    'Off lets players without a Minecraft account join.',
    'ONLINE_MODE',
  ),
  bool(
    'white-list',
    'Whitelist',
    <>
      Add players with <code>docker compose exec minecraft mc-rcon whitelist add Name</code>.
    </>,
  ),
  bool(
    'enforce-whitelist',
    'Enforce whitelist',
    'Kicks players who aren’t listed when the whitelist is turned on.',
  ),
  bool(
    'allow-flight',
    'Allow flight',
    'Stops the server from kicking players for flying, which mods often need.',
  ),
  choice(
    'op-permission-level',
    'Operator level',
    [
      { value: '1', label: '1: Bypass spawn protection' },
      { value: '2', label: '2: Command blocks and cheats' },
      { value: '3', label: '3: Manage players' },
      { value: '4', label: '4: Everything, including /stop' },
    ],
    'What operators are allowed to do.',
  ),
  num(
    'player-idle-timeout',
    'Idle timeout',
    '0',
    'Minutes until idle players are kicked, 0 turns it off.',
  ),
  bool('hide-online-players', 'Hide player list', 'The server list doesn’t show who is online.'),
  num(
    'pause-when-empty-seconds',
    'Pause when empty',
    '60',
    'Seconds without players until the server pauses, -1 turns it off. Minecraft 1.21.2 and newer.',
  ),
];

const NETWORK_FIELDS: PropField[] = [
  bool('enable-status', 'Answer status pings', 'Off hides the server from the server list.'),
  bool(
    'enforce-secure-profile',
    'Enforce signed chat',
    'Off lets players without a signed chat key join. Minecraft 1.19 and newer.',
  ),
  bool('prevent-proxy-connections', 'Block proxies and VPNs'),
  bool(
    'accepts-transfers',
    'Accept transfers',
    'Lets other servers send players here. Minecraft 1.20.5 and newer.',
  ),
  bool('use-native-transport', 'Native transport', 'Faster networking on Linux.'),
  num(
    'network-compression-threshold',
    'Compression threshold',
    '256',
    'Packet size in bytes from which packets are compressed, -1 turns it off.',
  ),
  num(
    'rate-limit',
    'Rate limit',
    '0',
    'Packets per second until a player is kicked, 0 turns it off.',
  ),
];

const RESOURCE_PACK_FIELDS: PropField[] = [
  text(
    'resource-pack',
    'Resource pack URL',
    'https://example.com/pack.zip',
    'Players are offered to download it when they join.',
  ),
  text('resource-pack-id', 'Resource pack ID', '', 'A UUID. Minecraft 1.20.3 and newer.'),
  text(
    'resource-pack-prompt',
    'Prompt',
    '{"text":"Please install the pack"}',
    'A JSON text component.',
  ),
  bool('require-resource-pack', 'Required', 'Players who decline are kicked.'),
];

const TECHNICAL_FIELDS: PropField[] = [
  num(
    'max-tick-time',
    'Max tick time',
    '60000',
    'Milliseconds a tick may take until the watchdog stops the server, -1 turns it off.',
  ),
  bool('sync-chunk-writes', 'Sync chunk writes', 'Safer for the world, slower on busy servers.'),
  choice('region-file-compression', 'Region compression', [
    { value: 'deflate', label: 'Deflate' },
    { value: 'lz4', label: 'LZ4' },
    { value: 'none', label: 'None' },
  ]),
];

const ALL_FIELDS = [
  ...GENERAL_FIELDS,
  ...WORLD_FIELDS,
  ...PLAYER_FIELDS,
  ...NETWORK_FIELDS,
  ...RESOURCE_PACK_FIELDS,
  ...TECHNICAL_FIELDS,
];

type State = {
  type: PlatformId;
  version: string;
  build: string;
  customJar: string;
  java: string;
  distribution: string;
  memoryMb: number;
  memoryCustom: boolean;
  memory: string;
  eula: boolean;
  port: string;
  /** The values of the `server.properties` settings, by key. */
  props: Record<string, string>;
  plugins: string;
  mods: string;
  datapacks: string;
  world: string;
  icon: string;
  jvmFlags: string;
  updateStrategy: string;
  rcon: string;
  rconPort: string;
  rconPassword: string;
  msmp: string;
  msmpPort: string;
  msmpSecret: string;
  user: string;
  extraProps: string;
  extraEnv: string;
  backup: boolean;
  backupSchedule: string;
  backupHourly: string;
  backupDaily: string;
  backupWeekly: string;
  backupMonthly: string;
  backupLocal: boolean;
  backupS3: boolean;
  backupS3Url: string;
};

const INITIAL: State = {
  type: 'PAPER',
  version: 'latest',
  build: '',
  customJar: '',
  java: 'auto',
  distribution: 'temurin',
  memoryMb: 2048,
  memoryCustom: false,
  memory: '2G',
  eula: false,
  port: '25565',
  props: {},
  plugins: '',
  mods: '',
  datapacks: '',
  world: '',
  icon: '',
  jvmFlags: '',
  updateStrategy: '',
  rcon: '',
  rconPort: '',
  rconPassword: '',
  msmp: '',
  msmpPort: '',
  msmpSecret: '',
  user: '',
  extraProps: '',
  extraEnv: '',
  backup: false,
  backupSchedule: 'daily',
  backupHourly: '',
  backupDaily: '3',
  backupWeekly: '2',
  backupMonthly: '2',
  backupLocal: true,
  backupS3: false,
  backupS3Url: '',
};

const platformOf = (id: PlatformId) => PLATFORMS.find((p) => p.id === id)!;

/** The Java version the Minecraft version needs, see "Java Versions" in the Docker docs. */
function suggestJava(version: string): number {
  const match = /^(\d+)\.(\d+)(?:\.(\d+))?/.exec(version.trim());
  if (!match) return 25;
  const major = Number(match[1]);
  const minor = Number(match[2]);
  const patch = Number(match[3] ?? 0);
  if (major !== 1) return 25;
  if (minor > 20 || (minor === 20 && patch >= 5)) return 21;
  if (minor >= 17) return 17;
  if (minor >= 13) return 11;
  return 8;
}

function distributionsFor(java: number) {
  if (java <= 11) return DISTRIBUTIONS.filter((d) => d.value === 'temurin');
  if (java === 23) return DISTRIBUTIONS.filter((d) => d.value !== 'microsoft');
  return DISTRIBUTIONS;
}

function resolveImage(s: State, p: Platform) {
  const java = s.java === 'auto' ? (p.java ? suggestJava(s.version) : 25) : Number(s.java);
  const available = distributionsFor(java);
  const distribution = available.some((d) => d.value === s.distribution)
    ? s.distribution
    : 'temurin';
  const tag = java === 25 && distribution === 'temurin' ? 'latest' : `java${java}-${distribution}`;
  return { java, distribution, available, tag };
}

const NUMBER_LIKE = /^[-+]?(\d[\d_]*\.?[\d_]*|\.\d+)([eE][-+]?\d+)?$|^0[xob][0-9a-f]+$/i;
const RESERVED = /^(true|false|yes|no|on|off|null|y|n|~|[-+]?\.(inf|nan))$/i;

/** Quotes a string when YAML would read it as something else, e.g. `1.20` as the number `1.2`. */
function yamlValue(value: string): string {
  const plain = /^[A-Za-z0-9_./][A-Za-z0-9_./ -]*$/.test(value) && !value.endsWith(' ');
  if (plain && !NUMBER_LIKE.test(value) && !RESERVED.test(value)) return value;
  return `'${value.replace(/'/g, "''")}'`;
}

const lines = (value: string) =>
  value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);

/** Non-ASCII characters have to be escaped in a `.properties` file. */
const escapeProperty = (value: string) =>
  value.replace(/[^ -~]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`);

/** Below 4 GB in MB, from there in GB. */
const formatMemory = (mb: number) => (mb >= 4096 && mb % 1024 === 0 ? `${mb / 1024}G` : `${mb}M`);

const validMemory = (value: string) => /^\d+[KMGkmg]$/.test(value.trim());
const validPort = (value: string) =>
  /^\d+$/.test(value.trim()) && Number(value) >= 1 && Number(value) <= 65535;
const validSecret = (value: string) => /^[A-Za-z0-9]{40}$/.test(value.trim());
const validUser = (value: string) => /^\d+(:\d+)?$/.test(value.trim());

function validNumber(field: PropField, value: string) {
  const v = value.trim();
  return !v || (field.env ? /^\d+$/.test(v) : /^-?\d+$/.test(v));
}

/** A value is only written when it is set and valid. */
function propValue(field: PropField, value: string | undefined) {
  const v = (value ?? '').trim();
  if (!v) return '';
  if (field.kind === 'number' && !validNumber(field, v)) return '';
  return v;
}

function buildCompose(s: State): string {
  const p = platformOf(s.type);
  const image = resolveImage(s, p);
  const env: [string, string][] = [['TYPE', s.type]];

  if (s.type !== 'BUNGEECORD') env.push(['VERSION', s.version.trim() || 'latest']);
  if (BUILD_FIELDS[s.type] && s.build.trim() && s.build.trim() !== 'latest') {
    env.push(['BUILD', s.build.trim()]);
  }
  if (s.type === 'CUSTOM')
    env.push(['CUSTOM_JAR', s.customJar.trim() || 'https://example.com/server.jar']);
  if (p.java) {
    const memory = s.memoryCustom ? s.memory.trim() : formatMemory(s.memoryMb);
    if (memory) env.push(['MEMORY', memory]);
    if (s.jvmFlags.trim()) env.push(['JVM_EXTRA_FLAGS', s.jvmFlags.trim()]);
  }
  if (p.properties && s.eula) env.push(['ACCEPT_EULA', 'true']);

  const properties: string[] = [];
  if (p.properties) {
    for (const field of ALL_FIELDS) {
      const value = propValue(field, s.props[field.key]);
      if (!value) continue;
      if (field.env) env.push([field.env, value]);
      else properties.push(`${field.key}=${escapeProperty(value)}`);
    }
    properties.push(...lines(s.extraProps).map(escapeProperty));
  }

  if (s.updateStrategy) env.push(['DOWNLOADS_UPDATE_STRATEGY', s.updateStrategy]);
  if (p.rcon) {
    if (s.rcon) env.push(['RCON_ENABLED', s.rcon]);
    if (s.rcon !== 'false') {
      if (validPort(s.rconPort)) env.push(['RCON_PORT', s.rconPort.trim()]);
      if (s.rconPassword) env.push(['RCON_PASSWORD', s.rconPassword]);
    }
  }
  if (p.group === 'Game servers') {
    if (s.msmp) env.push(['MSMP_ENABLED', s.msmp]);
    if (s.msmp !== 'false') {
      if (validPort(s.msmpPort)) env.push(['MSMP_PORT', s.msmpPort.trim()]);
      if (validSecret(s.msmpSecret)) env.push(['MSMP_SECRET', s.msmpSecret.trim()]);
    }
  }
  if (p.properties && s.world.trim()) env.push(['WORLD', s.world.trim()]);
  if (s.icon.trim()) env.push(['ICON', s.icon.trim()]);

  const blocks: [string, string[]][] = [
    ['PLUGINS', p.plugins ? lines(s.plugins) : []],
    ['MODS', p.mods ? lines(s.mods) : []],
    ['DATAPACKS', p.datapacks ? lines(s.datapacks) : []],
  ];

  const out: string[] = [
    'services:',
    '  minecraft:',
    `    image: ghcr.io/mauricenino/minecraft-server:${image.tag}`,
    '    restart: unless-stopped',
    '    environment:',
  ];
  for (const [key, value] of env) {
    if (value.includes('\n')) {
      // A quoted scalar would fold the line breaks into spaces.
      out.push(`      ${key}: |-`, ...value.split('\n').map((line) => `        ${line}`));
    } else {
      out.push(`      ${key}: ${yamlValue(value)}`);
    }
  }
  for (const [key, list] of blocks) {
    if (list.length === 0) continue;
    out.push(`      ${key}: |`);
    for (const line of list) out.push(`        ${line}`);
  }
  if (properties.length > 0) {
    out.push('      CONFIG_PATHS: |', '        !force:server_properties -> server.properties');
    out.push('      CONFIG_server_properties: |');
    for (const line of properties) out.push(`        ${line}`);
  }
  for (const line of lines(s.extraEnv)) {
    const index = line.indexOf('=');
    if (index > 0)
      out.push(`      ${line.slice(0, index).trim()}: ${yamlValue(line.slice(index + 1).trim())}`);
  }
  if (blocks.some(([, list]) => list.some((line) => line.startsWith('curseforge:')))) {
    out.push(
      '      CURSEFORGE_API_KEY: ${CURSEFORGE_API_KEY} # put it in a .env file next to this one',
    );
  }

  const hostPort = validPort(s.port) ? s.port.trim() : String(p.port);
  out.push(
    '    volumes:',
    '      - ./data:/data/runtime',
    '    ports:',
    `      - '${hostPort}:${p.port}'`,
  );
  if (p.properties || s.type === 'PUMPKIN') out.push('    stop_grace_period: 2m');
  if (validUser(s.user) && s.user.trim())
    out.push(
      `    user: '${s.user.trim().includes(':') ? s.user.trim() : `${s.user.trim()}:${s.user.trim()}`}'`,
    );
  if (s.backup) out.push(...backupLabels(s, p), ...backupService(s));
  return out.join('\n') + '\n';
}

/** The labels MauriceNino/backup reads, see the Backups page. */
function backupLabels(s: State, p: Platform): string[] {
  const exclude = [
    '*.jar',
    'cache',
    'libraries',
    ...(p.group === 'Proxies' ? [] : ['versions']),
    'logs',
  ];
  const out = [
    '    labels:',
    "      backup.enable: 'true'",
    '      backup.paths: /data/runtime',
    `      backup.exclude: '${exclude.join(',')}'`,
  ];
  // The hooks save the worlds through RCON, so they need a server with a world and RCON.
  if (p.rcon && p.group === 'Game servers' && s.rcon !== 'false') {
    out.push(
      '      backup.pre: |',
      '        mc-rcon save-off',
      '        mc-rcon "save-all flush"',
      '      backup.post: |',
      '        mc-rcon save-on',
    );
  }
  return out;
}

const RETENTION: [keyof State, string][] = [
  ['backupHourly', 'hourly'],
  ['backupDaily', 'daily'],
  ['backupWeekly', 'weekly'],
  ['backupMonthly', 'monthly'],
];

/** The backup container, with the secret and the volumes it needs. */
function backupService(s: State): string[] {
  const local = s.backupLocal || !s.backupS3;
  const cron = SCHEDULES.find((x) => x.value === s.backupSchedule)?.cron ?? SCHEDULES[0]!.cron;
  const password = '          password_file: /run/secrets/restic-password';
  const locations = [...(local ? ['local'] : []), ...(s.backupS3 ? ['s3'] : [])];

  const out = [
    '',
    '  backup:',
    '    image: ghcr.io/mauricenino/backup:latest',
    '    environment:',
    '      BACKUP_LOCATIONS: |',
  ];
  if (local) out.push('        local:', '          repository: /repos/local', password);
  if (s.backupS3) {
    const url =
      s.backupS3Url.trim() || 's3:https://s3.eu-central-1.amazonaws.com/my-bucket/minecraft';
    out.push(
      '        s3:',
      `          repository: ${url}`,
      password,
      '          env:',
      '            AWS_ACCESS_KEY_ID: ${AWS_ACCESS_KEY_ID}',
      '            AWS_SECRET_ACCESS_KEY: ${AWS_SECRET_ACCESS_KEY}',
    );
  }
  out.push(
    '      BACKUP_JOBS: |',
    '        defaults:',
    `          schedule: '${cron}'`,
    `          locations: [${locations.join(', ')}]`,
  );
  const retention = RETENTION.filter(([key]) => /^\d+$/.test(String(s[key])) && Number(s[key]) > 0);
  if (retention.length > 0) {
    out.push('          retention:');
    for (const [key, name] of retention) out.push(`            ${name}: ${s[key]}`);
  }
  out.push(
    '    secrets:',
    '      - restic-password',
    '    volumes:',
    '      - /var/run/docker.sock:/var/run/docker.sock:ro',
  );
  if (local) out.push('      - ./backups:/repos/local');
  out.push(
    '      - backup-state:/state',
    '',
    'secrets:',
    '  restic-password:',
    '    file: ./restic-password.txt',
    '',
    'volumes:',
    '  backup-state:',
  );
  return out;
}

const inputClass =
  'w-full rounded-md border border-fd-border bg-fd-background px-3 py-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-fd-ring';

function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: ReactNode;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="font-medium">{label}</span>
      {children}
      {error ? (
        <span className="text-xs text-red-500">{error}</span>
      ) : hint ? (
        <span className="text-xs text-fd-muted-foreground">{hint}</span>
      ) : null}
    </label>
  );
}

function TextInput(props: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  hint?: ReactNode;
  error?: string;
  list?: string[];
  multiline?: boolean;
}) {
  const listId = props.list ? `sb-${props.label.replace(/\W+/g, '-')}` : undefined;
  return (
    <Field label={props.label} hint={props.hint} error={props.error}>
      {props.multiline ? (
        <textarea
          className={`${inputClass} min-h-16`}
          rows={2}
          value={props.value}
          placeholder={props.placeholder}
          spellCheck={false}
          onChange={(e) => props.onChange(e.target.value)}
        />
      ) : (
        <input
          className={inputClass}
          value={props.value}
          placeholder={props.placeholder}
          list={listId}
          spellCheck={false}
          onChange={(e) => props.onChange(e.target.value)}
        />
      )}
      {listId && (
        <datalist id={listId}>
          {props.list!.map((item) => (
            <option key={item} value={item} />
          ))}
        </datalist>
      )}
    </Field>
  );
}

function Select({
  label,
  value,
  onChange,
  options,
  hint,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Option[];
  hint?: ReactNode;
}) {
  return (
    <Field label={label} hint={hint}>
      <select className={inputClass} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Field>
  );
}

const DEFAULT_OPTION = { value: '', label: 'Server default' };
const BOOLEAN_OPTIONS = [
  DEFAULT_OPTION,
  { value: 'true', label: 'On' },
  { value: 'false', label: 'Off' },
];

function ListInput({
  label,
  value,
  onChange,
  placeholder,
  hint,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  hint?: ReactNode;
}) {
  return (
    <Field label={label} hint={hint}>
      <textarea
        className={`${inputClass} min-h-24 font-mono text-xs`}
        value={value}
        placeholder={placeholder}
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
      />
    </Field>
  );
}

function PropInput({
  field,
  value,
  onChange,
}: {
  field: PropField;
  value: string;
  onChange: (value: string) => void;
}) {
  if (field.kind === 'bool') {
    return (
      <Select
        label={field.label}
        value={value}
        onChange={onChange}
        options={BOOLEAN_OPTIONS}
        hint={field.hint}
      />
    );
  }
  if (field.kind === 'select') {
    return (
      <Select
        label={field.label}
        value={value}
        onChange={onChange}
        options={[DEFAULT_OPTION, ...field.options!]}
        hint={field.hint}
      />
    );
  }
  return (
    <TextInput
      label={field.label}
      value={value}
      onChange={onChange}
      placeholder={field.placeholder}
      hint={field.hint}
      multiline={field.multiline}
      error={
        field.kind === 'number' && !validNumber(field, value) ? 'Use a whole number.' : undefined
      }
    />
  );
}

function PropGrid({
  fields,
  props,
  onChange,
}: {
  fields: PropField[];
  props: Record<string, string>;
  onChange: (key: string, value: string) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {fields.map((field) => (
        <div key={field.key} className={field.multiline ? 'sm:col-span-2' : undefined}>
          <PropInput
            field={field}
            value={props[field.key] ?? ''}
            onChange={(value) => onChange(field.key, value)}
          />
        </div>
      ))}
    </div>
  );
}

/** The sizes the slider snaps to, in MB: every 512 MB up to 4 GB, then every 1 GB up to 32 GB. */
const MEMORY_STOPS = [
  ...Array.from({ length: 8 }, (_, i) => (i + 1) * 512),
  ...Array.from({ length: 28 }, (_, i) => (i + 5) * 1024),
];
/** The sizes that get a label below the slider. */
const MEMORY_LABELS = [512, 4096, 8192, 16384, 24576, 32768];

function MemoryInput({
  state,
  set,
}: {
  state: State;
  set: <K extends keyof State>(key: K, value: State[K]) => void;
}) {
  const label = formatMemory(state.memoryMb).replace('G', ' GB').replace('M', ' MB');
  const index = Math.max(0, MEMORY_STOPS.indexOf(state.memoryMb));
  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="flex items-baseline justify-between">
        <span className="font-medium">Memory</span>
        <span className="font-mono text-xs">
          {state.memoryCustom ? state.memory || 'default' : label}
        </span>
      </div>
      <input
        type="range"
        aria-label="Memory"
        min={0}
        max={MEMORY_STOPS.length - 1}
        step={1}
        value={index}
        disabled={state.memoryCustom}
        className="w-full accent-fd-primary disabled:opacity-40"
        onChange={(e) => set('memoryMb', MEMORY_STOPS[Number(e.target.value)]!)}
      />
      <div className="relative mx-2 h-4 text-xs text-fd-muted-foreground">
        {MEMORY_LABELS.map((mb) => (
          <span
            key={mb}
            className="absolute -translate-x-1/2"
            style={{ left: `${(MEMORY_STOPS.indexOf(mb) / (MEMORY_STOPS.length - 1)) * 100}%` }}
          >
            {formatMemory(mb)}
          </span>
        ))}
      </div>
      <label className="flex items-center gap-2 text-xs">
        <input
          type="checkbox"
          checked={state.memoryCustom}
          onChange={(e) => {
            set('memoryCustom', e.target.checked);
            if (e.target.checked) set('memory', formatMemory(state.memoryMb));
          }}
        />
        Enter a custom value
      </label>
      {state.memoryCustom && (
        <TextInput
          label="Custom memory"
          value={state.memory}
          onChange={(v) => set('memory', v)}
          placeholder="2G"
          error={
            validMemory(state.memory) || !state.memory.trim()
              ? undefined
              : 'Use a number and a unit, like 12G or 1536M.'
          }
        />
      )}
      <span className="text-xs text-fd-muted-foreground">
        The Java heap. Leave a gigabyte or two for the system.
      </span>
    </div>
  );
}

function TemplatesTab() {
  const link = 'underline';
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p>
        Environment variables cover the common settings. For everything else, a <b>template</b> is a
        folder of config files that you keep next to your compose file and that the image applies to
        the server before it starts. Use them for:
      </p>
      <ul className="list-disc space-y-1 pl-5">
        <li>
          the settings of your plugins and mods, like <code>plugins/LuckPerms/config.yml</code>,
          which are far too long for an environment variable,
        </li>
        <li>
          server files such as <code>server.properties</code>, <code>bukkit.yml</code> or{' '}
          <code>paper-global.yml</code>,
        </li>
        <li>
          settings that several servers share: one base template for all of them, and a small one on
          top for each.
        </li>
      </ul>
      <p>
        Every file in a template is <b>merged </b>into the server&apos;s own file when it starts, so
        you only write the keys you want to change, and the rest of the file stays as the server
        made it. YAML, JSON, TOML, HOCON and properties files are merged key by key, and other files
        are copied. Prefix a file or key with <code>!force:</code>, <code>!replace:</code> or{' '}
        <code>!delete:</code> to create, overwrite or remove it instead. Templates can also read
        environment variables with <code>$[NAME]</code>, so one file can serve many servers.
      </p>
      <p>To use them, mount the folder and list the templates in the order they are applied:</p>
      <DynamicCodeBlock
        lang="yaml"
        code={`services:
  minecraft:
    environment:
      APPLIED_TEMPLATES: |
        shared-base
        survival-overrides
    volumes:
      - ./templates:/data/templates:ro`}
        codeblock={{ allowCopy: false, className: 'my-0' }}
      />
      <p className="text-xs text-fd-muted-foreground">
        The builder doesn&apos;t write templates for you, since they are your own files. For a
        single file, <code>CONFIG_PATHS</code> writes it from an environment variable instead, and
        the &ldquo;More server.properties&rdquo; box in Advanced uses it for you.
      </p>
      <p>
        <Link className={link} href="/docs/templates">
          Templates
        </Link>
        {' · '}
        <Link className={link} href="/docs/sigils">
          Sigils
        </Link>
        {' · '}
        <Link className={link} href="/docs/merging">
          Deep merging
        </Link>
        {' · '}
        <Link className={link} href="/docs/interpolation">
          Variable interpolation
        </Link>
        {' · '}
        <Link className={link} href="/docs/config">
          Configuration injection
        </Link>
      </p>
    </div>
  );
}

const ON_OFF = [
  { value: '', label: 'On (default)' },
  { value: 'false', label: 'Off' },
];

function RemoteTab({
  state,
  set,
}: {
  state: State;
  set: <K extends keyof State>(key: K, value: State[K]) => void;
}) {
  const p = platformOf(state.type);
  const portError = (v: string) =>
    !v.trim() || validPort(v) ? undefined : 'Use a number from 1 to 65535.';
  return (
    <>
      {p.rcon && (
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-1 text-sm font-semibold">RCON</legend>
          <p className="text-xs text-fd-muted-foreground">
            A remote console, used by <code>mc-rcon</code> inside the container
            {p.group === 'Proxies' ? ' through a bridge plugin' : ''}. It is not encrypted, so
            don&apos;t publish its port.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Select
              label="RCON"
              value={state.rcon}
              onChange={(v) => set('rcon', v)}
              options={ON_OFF}
            />
            {state.rcon !== 'false' && (
              <>
                <TextInput
                  label="Port"
                  value={state.rconPort}
                  onChange={(v) => set('rconPort', v)}
                  placeholder="25575"
                  error={portError(state.rconPort)}
                />
                <TextInput
                  label="Password"
                  value={state.rconPassword}
                  onChange={(v) => set('rconPassword', v)}
                  placeholder="random"
                  hint="Random on every start by default, which works for mc-rcon."
                />
              </>
            )}
          </div>
        </fieldset>
      )}
      {p.group === 'Game servers' && (
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-1 text-sm font-semibold">Management protocol</legend>
          <p className="text-xs text-fd-muted-foreground">
            A JSON-RPC API for <code>mc-msmp</code>, on Minecraft 1.21.9 and newer. It has no TLS,
            so don&apos;t publish its port.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Select
              label="Management protocol"
              value={state.msmp}
              onChange={(v) => set('msmp', v)}
              options={ON_OFF}
            />
            {state.msmp !== 'false' && (
              <>
                <TextInput
                  label="Port"
                  value={state.msmpPort}
                  onChange={(v) => set('msmpPort', v)}
                  placeholder="25585"
                  error={portError(state.msmpPort)}
                />
                <TextInput
                  label="Secret"
                  value={state.msmpSecret}
                  onChange={(v) => set('msmpSecret', v)}
                  placeholder="random"
                  error={
                    !state.msmpSecret.trim() || validSecret(state.msmpSecret)
                      ? undefined
                      : 'Exactly 40 letters and digits.'
                  }
                  hint="Random on every start by default, which works for mc-msmp."
                />
              </>
            )}
          </div>
        </fieldset>
      )}
    </>
  );
}

const SCHEDULES: (Option & { cron: string })[] = [
  { value: 'daily', label: 'Every day at 4:00', cron: '0 4 * * *' },
  { value: '12h', label: 'Every 12 hours', cron: '0 */12 * * *' },
  { value: '6h', label: 'Every 6 hours', cron: '0 */6 * * *' },
  { value: 'hourly', label: 'Every hour', cron: '@hourly' },
  { value: 'weekly', label: 'Every Sunday at 4:00', cron: '0 4 * * 0' },
];

function BackupsTab({
  state,
  set,
}: {
  state: State;
  set: <K extends keyof State>(key: K, value: State[K]) => void;
}) {
  const retention: [keyof State, string][] = [
    ['backupHourly', 'Hourly'],
    ['backupDaily', 'Daily'],
    ['backupWeekly', 'Weekly'],
    ['backupMonthly', 'Monthly'],
  ];
  return (
    <>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={state.backup}
          onChange={(e) => set('backup', e.target.checked)}
        />
        <span>
          Back up this server with{' '}
          <a
            className="underline"
            href="https://github.com/MauriceNino/backup"
            target="_blank"
            rel="noreferrer"
          >
            MauriceNino/backup
          </a>
          . The backups are incremental, deduplicated and encrypted with restic. See{' '}
          <Link className="underline" href="/docs/backups">
            Backups
          </Link>
          .
        </span>
      </label>
      {state.backup && (
        <>
          <Select
            label="Schedule"
            value={state.backupSchedule}
            onChange={(v) => set('backupSchedule', v)}
            options={SCHEDULES}
          />
          <div className="flex flex-col gap-1 text-sm">
            <span className="font-medium">Snapshots to keep</span>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {retention.map(([key, label]) => (
                <TextInput
                  key={key}
                  label={label}
                  value={String(state[key])}
                  onChange={(v) => set(key, v as never)}
                  placeholder="0"
                  error={/^\d*$/.test(String(state[key])) ? undefined : 'Whole number'}
                />
              ))}
            </div>
            <span className="text-xs text-fd-muted-foreground">
              The newest snapshot of each hour, day, week or month. Leave empty for none.
            </span>
          </div>
          <div className="flex flex-col gap-2 text-sm">
            <span className="font-medium">Where to store them</span>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={state.backupLocal}
                onChange={(e) => set('backupLocal', e.target.checked)}
              />
              <span>
                On this machine, in <code>./backups</code>
              </span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={state.backupS3}
                onChange={(e) => set('backupS3', e.target.checked)}
              />
              S3 compatible storage
            </label>
            {!state.backupLocal && !state.backupS3 && (
              <span className="text-xs text-red-500">
                Pick at least one place, <code>./backups</code> is used instead.
              </span>
            )}
          </div>
          {state.backupS3 && (
            <TextInput
              label="S3 repository"
              value={state.backupS3Url}
              onChange={(v) => set('backupS3Url', v)}
              placeholder="s3:https://s3.eu-central-1.amazonaws.com/my-bucket/minecraft"
              hint={
                <>
                  The keys are read from <code>AWS_ACCESS_KEY_ID</code> and{' '}
                  <code>AWS_SECRET_ACCESS_KEY</code> in a <code>.env</code> file next to the compose
                  file.
                </>
              }
            />
          )}
          <p className="text-xs text-fd-muted-foreground">
            The restic password is read from <code>restic-password.txt</code> next to the compose
            file. Create it and keep a copy somewhere other than the server: without it, backups
            can&apos;t be restored.
          </p>
        </>
      )}
    </>
  );
}

function useSuggestions(type: PlatformId, version: string) {
  const source = VERSION_SOURCES[type];
  const [versions, setVersions] = useState<string[]>([]);
  const [builds, setBuilds] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setVersions([]);
    if (!source?.versions) return;
    let cancelled = false;
    setLoading(true);
    source
      .versions()
      .then((found) => !cancelled && setVersions(found))
      .catch(() => {})
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [source]);

  const trimmed = version.trim();
  const aliases = ['', 'latest', 'stable', 'experimental', 'beta'];
  const target = aliases.includes(trimmed) ? versions[0] : trimmed;

  useEffect(() => {
    setBuilds([]);
    if (!source?.builds) return;
    // The loader of Fabric doesn't depend on the Minecraft version.
    if (!target && type !== 'FABRIC') return;
    let cancelled = false;
    const timer = setTimeout(() => {
      source
        .builds?.(target ?? '')
        .then((found) => !cancelled && setBuilds(found))
        .catch(() => {});
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [source, target, type]);

  return { source, versions: versions.slice(0, 300), builds: builds.slice(0, 150), loading };
}

const MC_COLORS: Record<string, string> = {
  '0': '#000000',
  '1': '#0000aa',
  '2': '#00aa00',
  '3': '#00aaaa',
  '4': '#aa0000',
  '5': '#aa00aa',
  '6': '#ffaa00',
  '7': '#aaaaaa',
  '8': '#555555',
  '9': '#5555ff',
  a: '#55ff55',
  b: '#55ffff',
  c: '#ff5555',
  d: '#ff55ff',
  e: '#ffff55',
  f: '#ffffff',
};

type Span = {
  text: string;
  color?: string;
  bold?: boolean;
  italic?: boolean;
  underline?: boolean;
  strike?: boolean;
};

/** Splits a MOTD with `§` codes into styled pieces. A color resets the formatting, like in the game. */
function parseMotd(input: string): Span[] {
  const spans: Span[] = [];
  let style: Omit<Span, 'text'> = {};
  let buffer = '';
  const flush = () => {
    if (buffer) spans.push({ text: buffer, ...style });
    buffer = '';
  };
  for (let i = 0; i < input.length; i++) {
    const char = input[i]!;
    const code = char === '§' ? input[i + 1]?.toLowerCase() : undefined;
    if (code !== undefined && (code in MC_COLORS || 'lonmkr'.includes(code))) {
      flush();
      if (code in MC_COLORS) style = { color: MC_COLORS[code] };
      else if (code === 'r') style = {};
      else if (code === 'l') style = { ...style, bold: true };
      else if (code === 'o') style = { ...style, italic: true };
      else if (code === 'n') style = { ...style, underline: true };
      else if (code === 'm') style = { ...style, strike: true };
      i++;
      continue;
    }
    buffer += char;
  }
  flush();
  return spans;
}

/** The MOTD a server gets when none is set. */
const DEFAULT_MOTD = '§7powered by §fMauriceNino/minecraft-server';

/** How the server shows up in the multiplayer list. */
function ServerListPreview({
  type,
  motd,
  icon,
  maxPlayers,
}: {
  type: PlatformId;
  motd: string;
  icon: string;
  maxPlayers: string;
}) {
  const [failed, setFailed] = useState('');
  const url = icon.trim();
  const showIcon = /^https?:\/\//.test(url) && failed !== url;
  const base = process.env.NEXT_PUBLIC_BASE_PATH || '';
  // Shown without an icon of your own: the icon of this project.
  const defaultIcon = `${base}/icon.png`;
  // Shown without a MOTD of your own: the branded default.
  const spans = parseMotd(motd.trim() || DEFAULT_MOTD);
  const players = /^\d+$/.test(maxPlayers.trim()) ? maxPlayers.trim() : '20';

  return (
    <div className="flex flex-col gap-2">
      <span className="text-sm font-medium">Preview</span>
      <div className="flex gap-3 rounded-lg bg-[#1b1b1b] p-3 font-mono text-sm text-[#aaaaaa]">
        <div className="size-16 shrink-0 bg-[#2d2d2d]">
          {/* oxlint-disable-next-line nextjs/no-img-element */}
          <img
            src={showIcon ? url : defaultIcon}
            alt=""
            className="size-16 object-contain"
            onError={() => setFailed(url)}
          />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex justify-between gap-2 text-white">
            <span>Minecraft Server</span>
            <span className="text-[#aaaaaa]">0/{players}</span>
          </div>
          <div className="break-words whitespace-pre-wrap">
            {spans.map((span, i) => (
              <span
                key={i}
                style={{
                  color: span.color,
                  fontWeight: span.bold ? 'bold' : undefined,
                  fontStyle: span.italic ? 'italic' : undefined,
                  textDecoration:
                    [span.underline && 'underline', span.strike && 'line-through']
                      .filter(Boolean)
                      .join(' ') || undefined,
                }}
              >
                {span.text}
              </span>
            ))}
          </div>
        </div>
      </div>
      {/&[0-9a-fk-or]/i.test(motd) && (
        <span className="text-xs text-red-500">
          <code>&amp;</code> color codes aren&apos;t converted, use <code>§</code>.
        </span>
      )}
      {type === 'PUMPKIN' ? (
        <span className="text-xs text-fd-muted-foreground">
          Pumpkin reads its MOTD from <code>pumpkin.toml</code>, set it with a template.
        </span>
      ) : (
        <span className="text-xs text-fd-muted-foreground">
          Design a MOTD in the{' '}
          <a
            className="underline"
            href="https://mctools.org/motd-creator"
            target="_blank"
            rel="noreferrer"
          >
            MCTools MOTD creator
          </a>{' '}
          or on{' '}
          <a
            className="underline"
            href="https://minecraft.tools/en/motd.php"
            target="_blank"
            rel="noreferrer"
          >
            minecraft.tools
          </a>{' '}
          and paste the text with the <code>§</code> codes.
        </span>
      )}
    </div>
  );
}

type TabId =
  | 'general'
  | 'world'
  | 'players'
  | 'content'
  | 'templates'
  | 'remote'
  | 'backups'
  | 'advanced';

const TABS: { id: TabId; label: string; properties: boolean }[] = [
  { id: 'general', label: 'General', properties: false },
  { id: 'world', label: 'World', properties: true },
  { id: 'players', label: 'Players', properties: true },
  { id: 'content', label: 'Content', properties: false },
  { id: 'templates', label: 'Templates', properties: false },
  { id: 'remote', label: 'Remote access', properties: false },
  { id: 'backups', label: 'Backups', properties: false },
  { id: 'advanced', label: 'Advanced', properties: false },
];

export function ServerBuilder() {
  const [state, setState] = useState<State>(INITIAL);
  const [tab, setTab] = useState<TabId>('general');
  const [copied, setCopied] = useState(false);

  const p = platformOf(state.type);
  const image = resolveImage(state, p);
  const compose = useMemo(() => buildCompose(state), [state]);
  const suggestions = useSuggestions(state.type, state.version);

  const tabs = TABS.filter((t) => !t.properties || p.properties);
  const active = tabs.some((t) => t.id === tab) ? tab : 'general';

  const set = <K extends keyof State>(key: K, value: State[K]) =>
    setState((s) => ({ ...s, [key]: value }));
  const setProp = (key: string, value: string) =>
    setState((s) => ({ ...s, props: { ...s.props, [key]: value } }));

  const setType = (type: PlatformId) =>
    setState((s) => {
      const previous = platformOf(s.type);
      const next = platformOf(type);
      const pumpkinVersion = ['latest', 'experimental'].includes(s.version) ? s.version : 'latest';
      return {
        ...s,
        type,
        version: type === 'PUMPKIN' ? pumpkinVersion : s.version,
        // Builds belong to one platform.
        build: '',
        // Keep a port the user chose, only follow the default of the platform.
        port: s.port === String(previous.port) ? String(next.port) : s.port,
      };
    });

  const copy = async () => {
    await navigator.clipboard.writeText(compose);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([compose], { type: 'text/yaml' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'docker-compose.yml';
    link.click();
    URL.revokeObjectURL(url);
  };

  const groups = ['Game servers', 'Proxies'] as const;

  return (
    <div className="not-prose grid gap-6 lg:grid-cols-2 lg:items-start">
      <div className="flex min-w-0 flex-col gap-4">
        <div role="tablist" className="flex flex-wrap gap-1 rounded-lg bg-fd-muted p-1">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active === t.id}
              onClick={() => setTab(t.id)}
              className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                active === t.id
                  ? 'bg-fd-background shadow-sm'
                  : 'text-fd-muted-foreground hover:text-fd-foreground'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div
          role="tabpanel"
          className="flex flex-col gap-4 rounded-xl border border-fd-border bg-fd-card p-4"
        >
          {active === 'general' && (
            <>
              <Field label="Platform">
                <select
                  className={inputClass}
                  value={state.type}
                  onChange={(e) => setType(e.target.value as PlatformId)}
                >
                  {groups.map((group) => (
                    <optgroup key={group} label={group}>
                      {PLATFORMS.filter((x) => x.group === group).map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.label}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </Field>

              {state.type === 'PUMPKIN' ? (
                <Select
                  label="Version"
                  value={state.version}
                  onChange={(v) => set('version', v)}
                  options={[
                    { value: 'latest', label: 'Latest stable release' },
                    { value: 'experimental', label: 'Nightly build' },
                  ]}
                />
              ) : state.type !== 'BUNGEECORD' ? (
                <TextInput
                  label="Version"
                  value={state.version}
                  onChange={(v) => set('version', v)}
                  placeholder="latest"
                  list={['latest', 'experimental', ...suggestions.versions]}
                  hint={
                    <>
                      <code>latest</code> picks the newest stable version, <code>experimental</code>{' '}
                      also allows snapshots.
                      {suggestions.source && (
                        <>
                          {' '}
                          {suggestions.loading
                            ? 'Loading suggestions… '
                            : suggestions.versions.length > 0
                              ? `Suggestions from ${suggestions.source.api}. `
                              : ''}
                          <a
                            className="underline"
                            href={suggestions.source.browse.url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {suggestions.source.browse.label}
                          </a>
                        </>
                      )}
                    </>
                  }
                />
              ) : null}

              {BUILD_FIELDS[state.type] && (
                <TextInput
                  label={BUILD_FIELDS[state.type]!.label}
                  value={state.build}
                  onChange={(v) => set('build', v)}
                  placeholder="latest"
                  list={[
                    'latest',
                    ...(BUILD_FIELDS[state.type]!.experimental ? ['experimental'] : []),
                    ...suggestions.builds,
                  ]}
                  hint={
                    <>
                      {BUILD_FIELDS[state.type]!.hint} Leave it on <code>latest</code> for the
                      newest stable one.
                      {state.type === 'BUNGEECORD' && suggestions.source && (
                        <>
                          {' '}
                          <a
                            className="underline"
                            href={suggestions.source.browse.url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {suggestions.source.browse.label}
                          </a>
                        </>
                      )}
                    </>
                  }
                />
              )}

              {state.type === 'CUSTOM' && (
                <TextInput
                  label="Server JAR"
                  value={state.customJar}
                  onChange={(v) => set('customJar', v)}
                  placeholder="https://example.com/server.jar"
                  hint="A URL, or a path inside the container."
                />
              )}

              {p.properties && (
                <label className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={state.eula}
                    onChange={(e) => set('eula', e.target.checked)}
                  />
                  <span>
                    I accept the{' '}
                    <a
                      className="underline"
                      href="https://aka.ms/MinecraftEULA"
                      target="_blank"
                      rel="noreferrer"
                    >
                      Minecraft EULA
                    </a>
                    . Java servers don&apos;t start without it.
                  </span>
                </label>
              )}

              {p.java && <MemoryInput state={state} set={set} />}

              <TextInput
                label="Port"
                value={state.port}
                onChange={(v) => set('port', v)}
                placeholder={String(p.port)}
                error={
                  validPort(state.port)
                    ? undefined
                    : `Use a number from 1 to 65535, ${p.port} is used instead.`
                }
                hint="The port players connect to on your machine."
              />

              {p.properties && (
                <PropGrid fields={GENERAL_FIELDS} props={state.props} onChange={setProp} />
              )}

              <TextInput
                label="Server icon"
                value={state.icon}
                onChange={(v) => set('icon', v)}
                placeholder="https://example.com/logo.png"
                hint="An image URL. Any format works, it is converted to 64×64."
              />

              {(p.properties || state.type === 'PUMPKIN') && (
                <ServerListPreview
                  type={state.type}
                  motd={state.props.motd ?? ''}
                  icon={state.icon}
                  maxPlayers={state.props['max-players'] ?? ''}
                />
              )}
            </>
          )}

          {active === 'world' && (
            <PropGrid fields={WORLD_FIELDS} props={state.props} onChange={setProp} />
          )}

          {active === 'players' && (
            <PropGrid fields={PLAYER_FIELDS} props={state.props} onChange={setProp} />
          )}

          {active === 'content' && (
            <>
              {p.plugins && (
                <ListInput
                  label="Plugins"
                  value={state.plugins}
                  onChange={(v) => set('plugins', v)}
                  placeholder={'modrinth:luckperms\nhangar:ViaVersion'}
                  hint="One per line, as provider:identifier@version."
                />
              )}
              {p.mods && (
                <ListInput
                  label="Mods"
                  value={state.mods}
                  onChange={(v) => set('mods', v)}
                  placeholder={'modrinth:fabric-api\nmodrinth:lithium'}
                  hint="One per line, as provider:identifier@version."
                />
              )}
              {p.datapacks && (
                <ListInput
                  label="Datapacks"
                  value={state.datapacks}
                  onChange={(v) => set('datapacks', v)}
                  placeholder="modrinth:veinminer"
                  hint="One per line, as provider:identifier@version."
                />
              )}
              <Select
                label="Update strategy"
                value={state.updateStrategy}
                onChange={(v) => set('updateStrategy', v)}
                options={[
                  { value: '', label: 'Auto (default)' },
                  { value: 'manual', label: 'Manual' },
                  { value: 'force', label: 'Force' },
                ]}
                hint={
                  <>
                    How plugins, mods and datapacks are updated on startup. <b>Auto</b> installs new
                    entries, removes deleted ones and updates the rest, and starts the server even
                    if a download fails. <b>Manual</b> never updates what is installed, use{' '}
                    <code>mc-orchestrator update</code> for that. <b>Force</b> works like Auto, but
                    stops the start when a download fails.
                  </>
                }
              />
              {p.properties && (
                <>
                  <TextInput
                    label="World to import"
                    value={state.world}
                    onChange={(v) => set('world', v)}
                    placeholder="https://example.com/maps/spawn.zip"
                    hint="A .zip or tar archive, only imported when the server has no world yet."
                  />
                  <PropGrid fields={RESOURCE_PACK_FIELDS} props={state.props} onChange={setProp} />
                </>
              )}
            </>
          )}

          {active === 'templates' && <TemplatesTab />}

          {active === 'remote' && <RemoteTab state={state} set={set} />}

          {active === 'backups' && <BackupsTab state={state} set={set} />}

          {active === 'advanced' && (
            <>
              {p.java && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <Select
                    label="Java version"
                    value={state.java}
                    onChange={(v) => set('java', v)}
                    options={[
                      { value: 'auto', label: `Automatic (Java ${image.java})` },
                      ...JAVA_VERSIONS.map((v) => ({ value: String(v), label: `Java ${v}` })),
                    ]}
                    hint="Automatic picks the version your Minecraft version needs."
                  />
                  <Select
                    label="Java distribution"
                    value={image.distribution}
                    onChange={(v) => set('distribution', v)}
                    options={image.available}
                    hint={
                      image.java <= 11 ? 'Java 11 and 8 are only built for Temurin.' : undefined
                    }
                  />
                </div>
              )}
              <div className="grid gap-3 sm:grid-cols-2">
                <TextInput
                  label="Run as user"
                  value={state.user}
                  onChange={(v) => set('user', v)}
                  placeholder="1000:1000"
                  error={
                    !state.user.trim() || validUser(state.user)
                      ? undefined
                      : 'Use a UID, or a UID and GID like 1000:1000.'
                  }
                  hint="So the files in ./data belong to your account."
                />
              </div>
              {p.properties && (
                <PropGrid
                  fields={[...NETWORK_FIELDS, ...TECHNICAL_FIELDS]}
                  props={state.props}
                  onChange={setProp}
                />
              )}
              {p.java && (
                <TextInput
                  label="Extra JVM flags"
                  value={state.jvmFlags}
                  onChange={(v) => set('jvmFlags', v)}
                  placeholder="-Dpaper.playerconnection.keepalive=60"
                  hint="Added to Aikar's flags, which are the default."
                />
              )}
              {p.properties && (
                <ListInput
                  label="More server.properties"
                  value={state.extraProps}
                  onChange={(v) => set('extraProps', v)}
                  placeholder={
                    'max-chained-neighbor-updates=1000000\nbug-report-link=https://example.com'
                  }
                  hint="One key=value per line, for settings that have no field here."
                />
              )}
              <ListInput
                label="More environment variables"
                value={state.extraEnv}
                onChange={(v) => set('extraEnv', v)}
                placeholder={'VERBOSE=true\nGITHUB_TOKEN=ghp_...'}
                hint="One KEY=value per line."
              />
            </>
          )}
        </div>
      </div>

      <div className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-20">
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-semibold">docker-compose.yml</span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={copy}
              className="inline-flex items-center gap-1.5 rounded-md border border-fd-border bg-fd-secondary px-3 py-1.5 text-sm hover:bg-fd-accent"
            >
              {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
              {copied ? 'Copied' : 'Copy'}
            </button>
            <button
              type="button"
              onClick={download}
              className="inline-flex items-center gap-1.5 rounded-md bg-fd-primary px-3 py-1.5 text-sm text-fd-primary-foreground hover:opacity-90"
            >
              <Download className="size-4" />
              Download
            </button>
          </div>
        </div>
        <DynamicCodeBlock
          lang="yaml"
          code={compose}
          codeblock={{ allowCopy: false, className: 'my-0 max-h-[70vh] overflow-auto' }}
        />
        {p.properties && !state.eula && (
          <p className="text-xs text-fd-muted-foreground">
            Accept the EULA in the General tab to add <code>ACCEPT_EULA</code>, otherwise the server
            stops right after starting.
          </p>
        )}
      </div>
    </div>
  );
}
