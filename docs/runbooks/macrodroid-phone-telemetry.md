# Runbook — MacroDroid phone telemetry (re-setup)

After a MacroDroid reinstall, recreate the macros below. OwnTracks and
Sleep-as-Android do not need to be reconfigured.

All macros POST JSON to the public ingest endpoint:

```
https://hooks.0xeljh.com/ingest/phone/<TOKEN>
```

- `<TOKEN>` is `LIFE_INGEST_TOKEN` (from sops `telegram-bot.env`; do not paste it
  into anything shared).
- Method **POST**, header `Content-Type: application/json`.
- `ts` is **optional** — omit it and the server stamps receive time, which is
  fine since events arrive in near-real-time. Include it only if you want exact
  phone-clock timestamps (ISO-8601, e.g. `2026-06-28T21:05:00`).

Exempt MacroDroid from battery optimization (Settings → Battery → Unrestricted),
or Android will throttle the triggers.

---

## Macro 1 — App foreground (per-app usage)

- **Trigger:** *Application Launched* → **All applications** (Pro also exposes a
  "Foreground app changed" trigger; either works).
- **Action:** *HTTP Request* (POST), URL above, body:

```json
{ "event": "app_foreground", "app": "{app_name}", "package": "{package_name}" }
```

Insert MacroDroid's magic-text variables for the launched app's **name** and
**package** (names vary by trigger — e.g. `[app_name]` / the package variable the
*Application Launched* trigger exposes). `app` is **required**; `package` is
optional but improves launcher/system-UI filtering.

## Macro 2 — Screen on/off

- **Triggers:** *Device Events → Display OFF* and *Display ON* (two triggers, one
  macro, or two macros).
- **Action:** *HTTP Request* (POST), same URL, body:

```json
{ "event": "screen_off" }
```

```json
{ "event": "screen_on" }
```

---

## Verify

1. From the phone, trigger an app switch and a screen off/on.
2. On the server, confirm events landed (no token needed):

```
botctl phone-summary --date $(date +%F) --json
```

   You should see apps under `hours`, and a fresh `screen_off`/`screen_on` will
   show up as boundaries (they carry no app time of their own).
3. Or watch ingest logs: `journalctl -u personal-telegram-bot-ingest -f`
   (the token is redacted to `<token>` in the logs).
