# dotfiles

- [Host configurations](nixos-config/hosts/) for macOS, WSL, and sleeper-service. The flake originated in [dustinlyons/nixos-config](https://github.com/dustinlyons/nixos-config).
- [Neovim configuration](nvim/) for LazyVim and [kitty SSH configuration](kitty/ssh.conf).
- [Global agent instructions and skills](ai-tools/), [automation scripts](scripts/), and [operator runbooks](docs/runbooks/).

## Set up a host

**macOS:** Install the Xcode command-line tools (`xcode-select --install`) and use the official Nix installer rather than Determinate Nix. Before switching, [set up the signing identity](nixos-config/secrets/README.md#bootstrap-mac-code-signing). If you need to create it, use **Keychain Access → Certificate Assistant → Create a Certificate**, name `nix-codesign`, identity type **Self Signed Root**, certificate type **Code Signing**.

```bash
sh <(curl --proto '=https' --tlsv1.2 -L https://nixos.org/nix/install)
cd ~/dotfiles/nixos-config
chmod +x apps/$(uname -m | sed 's/arm64/aarch64/')-darwin/*
nix run --extra-experimental-features 'nix-command flakes' .#apply
nix run --extra-experimental-features 'nix-command flakes' .#build-switch
```

After the first switch, grant Accessibility in **System Settings → Privacy & Security** to `/Applications/Yabai.app`, `/Applications/Skhd.app`, and `/Applications/Nix Apps/kitty.app`.

**Linux:** See the [WSL installation instructions](nixos-config/modules/wsl/README.md) or the [sleeper-service first-boot instructions](nixos-config/hosts/sleeper-service/README.md). For later WSL rebuilds, use `nh os switch`. To check Nix edits, run `nix run .#lint` and `nix fmt` from `nixos-config/`.

## Connect to remote agents

1. Bring up Tailscale: `sudo tailscale up --ssh` on sleeper-service, `sudo tailscale up` on WSL, or sign into Tailscale.app on macOS. If `tailscale serve` prints a consent URL, enable HTTPS certificates in the admin console.
2. Start from [secrets.env.example](ai-tools/secrets.env.example). Set a strong `OPENCODE_SERVER_PASSWORD` in `~/.config/ai-tools/secrets.env` and restrict it to mode `0600`. Direct OpenCode uses username `opencode` on HTTPS port `8779`.
3. For T3, pair from the desktop client using the QR code or URL from `journalctl --user -u t3-serve -f` on the Linux host. The direct OpenCode password is separate. Linking a host opens an authenticated public T3 Connect tunnel. Do not expose either backend through Funnel or public nginx.

For managed search, use `EXA_MCP_API_KEY`. OpenCode's native Exa integration puts a global `EXA_API_KEY` in the request URL.

## Launch Persona

Install `PersonaAgent` and its avatar separately. On macOS, open **Applications → Nix Apps → Persona** after switching. On Windows, run `nix run ./nixos-config#persona-start-menu` once from the checkout in WSL, then open **Persona** from Start. To uninstall the shortcut, delete `Persona.lnk` from `shell:programs`.

For agent control, start `start-relay.sh` on macOS or `Start-Relay.ps1` on Windows from the native `PersonaAgent` folder after Persona starts.

## Publish Markdown to Notion

Set `NOTION_TOKEN` and `NOTION_CAT_DATA_SOURCE_ID`, then run `notion-cat report.md`. Each invocation creates a page. For local images and interactive HTML, see the [artifact syntax](ai-tools/shared/skills/design-docs/SKILL.md#publish-local-screenshotsdiagrams). Bundle assets in the HTML file; Notion uploads only that file and applies its own sandbox. Inspect the upload selection without credentials with `notion-cat --dry-run --suppress-output report.md`.
