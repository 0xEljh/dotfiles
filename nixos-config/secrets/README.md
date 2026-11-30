# Secrets

Never commit plaintext secrets. Run these commands from `nixos-config/`.

## Edit a secret

The editing key is `~/.config/sops/age/keys.txt` on `sleeper-service`.

```sh
sops secrets/sleeper-service/telegram-bot.env
```

Rebuild the host to apply the change. ACME picks up new credentials on its
next timer run.

## Register a recipient

- For a host, run `ssh-to-age < /etc/ssh/ssh_host_ed25519_key.pub` locally.
  You don't need a running SSH server or a copy of its private key.
- For another editor, run `age-keygen -o ~/.config/sops/age/keys.txt` on the
  editor's machine.

Add the public key to [`.sops.yaml`](../.sops.yaml) and include it in the
appropriate creation rules. From a machine with an existing editing key, run
`sops updatekeys secrets/<host>/<file>` for each affected file.

## Bootstrap Mac code signing

Yabai and Skhd need the same `nix-codesign` identity after rebuilds to keep
their Accessibility grants. Register the Mac as a recipient before exporting
that identity from the login keychain.

The [bootstrap script](../scripts/bootstrap-codesign-secret.sh) currently
passes the `/tmp` export path to SOPS. No creation rule matches that path.
If bootstrap fails, remove `/tmp/nix-codesign-bootstrap.p12` (it contains
private key material) and do not commit the empty output file.

## Rotate legacy plaintext credentials

Rotate the Telegram bot token, Notion token, NameSilo API key, OpenRouter key,
and Supabase JWT secret that previously lived in plaintext. Update the
encrypted values before removing the old rollback copies:
`~/.config/personal-telegram-bot/bot.env`, `~/.config/kodo/api.env`, and
`/var/lib/secrets/acme-0xeljh.env`.
