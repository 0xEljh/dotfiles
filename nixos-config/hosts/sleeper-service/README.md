## Sleeper Service Profile

### Flake target

- `.#sleeper-service`

### Web stack

- Routes and TLS: [nginx-acme.nix](services/nginx-acme.nix)
- App services, deploy jobs, and timers: [web-apps.nix](services/web-apps.nix)
- Firewall and host configuration: [default.nix](default.nix)

Deployment workflow per app:

```bash
cd ~/digital-garden && bun install --frozen-lockfile && bun run build
cd ~/tea-the-gathering && bun install --frozen-lockfile && bun run build
cd ~/vamp-tutor-website && bun install --frozen-lockfile && bun run build
cd ~/vamp-tutor-website/backend && uv sync --frozen

sudo systemctl restart digital-garden tea-the-gathering vamp-tutor-website vamp-tutor-backend
```

Useful checks:

```bash
sudo systemctl status nginx digital-garden tea-the-gathering vamp-tutor-website vamp-tutor-backend
sudo journalctl -u nginx -u digital-garden -u tea-the-gathering -u vamp-tutor-website -u vamp-tutor-backend -f
sudo systemctl status dotfiles-sync.timer
sudo journalctl -u dotfiles-sync.service -f
```
