# Persona Broadcast MCP

Configure MCP clients on the service host to use `http://127.0.0.1:47835/mcp`.
Each control goes to every configured desktop. The endpoint trusts local processes.
Do not expose it through a public proxy, a wildcard listener, or Tailscale Serve.

## Run locally

From this directory with Bun 1.3.13 and Node 24 or later:

```bash
bun install --frozen-lockfile
bun run check
bun run start -- config.example.json
```

Use [config.example.json](config.example.json) for the Windows and macOS relay
ports, or pass an absolute path to your configuration. Start the desktop apps
and tunnels separately. A recovered tunnel does not require a gateway restart.

Allow headroom below Persona's eight-session limit when changing
`maxConcurrentPerDevice`. Other clients also use sessions. A busy device
receives no request; a sleeping device can take the full work and cleanup budgets.

Do not retry a partial or uncertain control automatically, even if MCP reports
an error. A device may have acted or may still act; repeating `toggle` could
undo the first request. `cleanup: "unconfirmed"` does not undo an acknowledged
control. Use `get_status` to inspect individual devices; `GET /health` only
checks the gateway process.

## Operate the server deployment

On sleeper-service, the deployed copy is `~/.local/share/persona-broadcast`.

```bash
systemctl --user status persona-broadcast
journalctl --user -u persona-broadcast -n 50
systemctl --user stop persona-broadcast
```

The transient unit is not enabled at boot. To launch it again:

```bash
systemd-run --user --unit=persona-broadcast \
  --working-directory="$HOME/.local/share/persona-broadcast" \
  --property=Restart=on-failure --property=RestartSec=2s \
  --property=TimeoutStopSec=10s \
  "$(command -v node)" "$HOME/.local/share/persona-broadcast/dist/main.js" \
  "$HOME/.local/share/persona-broadcast/config.example.json"
```
