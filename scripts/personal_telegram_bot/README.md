# personal-telegram-bot

Telegram bot (`@nervous_energy_bot`) for sleeper-service.

- Commands: [bot.py](personal_telegram_bot/bot.py); settings: [config.py](personal_telegram_bot/config.py)
- Services and schedules: [telegram-bot.nix](../../nixos-config/hosts/sleeper-service/services/telegram-bot.nix)

## Ops

```bash
# manual runs (from this directory)
uv run botctl send test
uv run botctl send morning --dry-run     # print, don't send
uv run botctl send morning --force       # bypass once-per-day dedupe
uv run botctl send hour --dry-run        # preview the previous hour's activity
uv run botctl send health --force        # full summary, not just transitions
uv run botctl send disk-health --host contents-may-differ --dry-run
uv run botctl send tailscale-keys --dry-run

# tests
uv run pytest

# systemd
systemctl status personal-telegram-bot.service
systemctl list-timers 'personal-telegram-bot-*'
journalctl -u personal-telegram-bot-morning.service
```

Manual runs can use `~/.config/personal-telegram-bot/bot.env` (chmod 600, outside
Git). Sleeper's systemd units use a root-managed SOPS environment file; do not
assume a manual-run file exists there.

State (digest dedupe, health transitions, audit log) is SQLite at
`~/.local/state/personal-telegram-bot/state.sqlite3`.

For a truncated health or key-expiry report, run `uv run botctl send health
--force --dry-run` or `uv run botctl send tailscale-keys --force --dry-run` in
the configured checkout. The latter covers only devices visible to sleeper.
Adjust its warning window with `TAILSCALE_KEY_EXPIRY_WARNING_DAYS`.
Set `AW_AI_REPORT_MIN_SECONDS` to `0` to include any recorded AI session in an
otherwise silent hourly report.

On `contents-may-differ`, `personal-telegram-bot-disk-health.service` reads its
bot token and chat ID from the SOPS-managed
`/run/secrets/telegram-disk-alert.env` and keeps independent transition state at
`/var/lib/personal-telegram-bot-disk-health/state.sqlite3`.

## Request a T3 pairing link

1. Connect the client device to Tailscale.
2. In the bot's owner-only private chat, send `/t3` for sleeper-service or
   `/t3 contents-may-differ` for the WSL host. WSL must already be running.
3. Open the link within five minutes. Each device needs its own single-use link.

Treat an unused link like a password. If you shared one by mistake, revoke its
grant from the host that issued it. If someone already redeemed the link,
revoke the session instead:

```sh
t3-operator auth pairing list --json
t3-operator auth pairing revoke GRANT_ID
t3-operator auth session list --json
t3-operator auth session revoke SESSION_ID
```

From the bot checkout on sleeper-service, run `uv run botctl send t3-link
--host HOST --dry-run` to check a host without minting or sending a link.

## Share the dev-3000 endpoint

In the owner-only private chat, send `/dev3000` for the current Basic Auth
credentials or `/dev3000 rotate` to replace them. The host restores the SOPS
baseline at boot or when `dev-3000-auth-init.service` runs again.

## Opt in to agent notifications

`notify_user` sends a private one-way message to the owner. Do not use it to
request approval. The host launcher is disabled by default.

### Prepare the sleeper launcher

1. On sleeper, prepare `.venv` from the reviewed `uv.lock` in
   `/home/elijah/dotfiles/scripts/personal_telegram_bot`. The
   [launcher](../../nixos-config/modules/sleeper-service/agent-notify-mcp.nix)
   needs `botctl serve-notify-mcp` and does not install dependencies.
2. Confirm that `elijah` can read the runtime credential file without weakening
   existing permissions. Supply `TELEGRAM_BOT_TOKEN`, `TELEGRAM_DEFAULT_CHAT_ID`,
   and `TELEGRAM_ALLOWED_USER_IDS` there. If no suitable file exists, stop.
3. Use only clients with existing noninteractive owner SSH access to
   `sleeper-service` and a verified host key. Do not copy an owner key solely
   for notifications: it grants full shell access.
4. Set the Home Manager options on sleeper, using the absolute credential path
   outside the Nix store:

```nix
services.agentNotifyMcp = {
	enable = true;
	environmentFile = "/absolute/operator-confirmed/bot.env";
};
```

If you increase `AGENT_NOTIFY_DEADLINE_SECONDS` above its 60-second default,
increase the client timeouts below to leave headroom.

### Register only the clients you choose

Run these examples from the project that needs notifications. Keep remote shell
startup output off stdout so it cannot corrupt protocol messages.

For a client running on sleeper, replace `ssh` and its arguments with the single
absolute launcher path. No Telegram credentials belong in client configuration.

#### OpenCode V2: project registration

```bash
opencode mcp add agent-notify -- ssh -T \
	-o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
	sleeper-service /etc/profiles/per-user/elijah/bin/agent-notify-mcp
```

In the project's `opencode.json` or `opencode.jsonc`, add
`"timeout": { "startup": 90000, "execution": 90000 }` to the new
`mcp.servers.agent-notify` entry. V2 uses milliseconds. Do not use `--global`:
Nix generates the global OpenCode config.

#### Claude Code: local project registration

```bash
claude mcp add-json --scope local agent-notify \
	'{"type":"stdio","command":"ssh","args":["-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=8","sleeper-service","/etc/profiles/per-user/elijah/bin/agent-notify-mcp"],"timeout":90000}'
MCP_TIMEOUT=90000 claude
```

The per-server `timeout` bounds tool calls. `MCP_TIMEOUT` applies to client
startup, not to the SSH server's environment. Local scope avoids the user-wide
MCP map that Home Manager replaces. Do not add this to the generated global map.

#### Codex: one invocation, no global MCP registration

```bash
codex \
	-c 'mcp_servers.agent-notify.command="ssh"' \
	-c 'mcp_servers.agent-notify.args=["-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=8","sleeper-service","/etc/profiles/per-user/elijah/bin/agent-notify-mcp"]' \
	-c 'mcp_servers.agent-notify.startup_timeout_sec=90' \
	-c 'mcp_servers.agent-notify.tool_timeout_sec=90'
```

For persistent project opt-in, put the equivalent `[mcp_servers.agent-notify]`
table in that trusted project's `.codex/config.toml`, not `~/.codex/config.toml`.

### Check discovery without sending

After authorized setup, inspect `opencode mcp list`, Claude's `/mcp`, or Codex's
`/mcp`. Confirm `agent-notify` connects and exposes `notify_user`. Discovery does
not send a notification. Do not call `notify_user` until live delivery is
authorized. `report-plain --validate-only` is not an offline check: it calls Telegram.

Telegram can display the message on a lock screen. Omit secrets, private logs,
source files, pairing grants, and credential-bearing links.

Treat `sent` as Telegram acceptance, not proof of attention. Repeated calls,
including calls with the same reference, can send again. `unknown` or a broken
connection can mean delivery occurred. Honor retry delays and avoid unbounded
retries. Report failures in the originating conversation, not recursively through
the notification tool.
