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
- `ts` is optional. Without it the server uses receive time and cannot reliably
  recognize retries. If you queue or retry deliveries, capture an ISO 8601
  timestamp at the trigger (for example, `2026-06-28T21:05:00.125+08:00`).
  **Reuse the original timestamp on every retry.**
- Include fractions of a second when available. The server uses up to six
  fractional digits to distinguish rapid switches and screen changes, even
  when they arrive out of order. Two identical events at the same instant
  are indistinguishable from a retry. Different events tied at that instant
  have no reliable order.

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
*Application Launched* trigger exposes). `app` is required. Include `package`
to identify T3 Code and filter launchers and system UI.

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

## Measure T3 Code on Android

1. Install [T3 Code by T3 Tools](https://play.google.com/store/apps/details?id=com.t3tools.t3code).
   Open it from Google Play to distinguish it from the Chrome shortcut.
2. Connect the phone to Tailscale. In the app, add the existing server with
   a fresh [manual pairing link or QR code](https://github.com/pingdotgg/t3code/blob/v0.1.18/docs/user/remote-access.md).
   Keep the link private. Open an existing thread to check the connection.
3. Use this app for reading and writing. Keep the two macros above.
   Check that **All applications** includes the newly installed app. The
   foreground macro must send the actual package for each app, never a
   hard-coded value. No extra trigger, page title, or URL is needed.

Only the native package `com.t3tools.t3code` earns the `T3 Code` label on
new events. The shortcut can briefly report the same name before handing
control to Chrome. Such launches appear as `Other app`. Chrome stays Chrome.

### Check a reading session

Read in the native app for two minutes without sending a prompt. Switch to
Chrome for one minute. Return to the native app for one minute, then turn
the screen off for one minute. On the ingest host, run:

```sh
sqlite3 -readonly ~/.local/state/personal-telegram-bot/life_events.sqlite3 <<'SQL'
SELECT strftime('%H:%M:%f', observed_at) AS utc,
       CASE
         WHEN event_type != 'app_foreground' THEN event_type
         WHEN payload_json ->> 'package' = 'com.t3tools.t3code'
           THEN CASE WHEN payload_json ->> 'app' = 'T3 Code'
                     THEN 'native T3 Code' ELSE 'check ingest label' END
         WHEN payload_json ->> 'package' = 'com.android.chrome' THEN 'Chrome'
         ELSE 'other switch'
       END
FROM life_events
WHERE source = 'phone' AND observed_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-7 minutes')
ORDER BY observed_at, rowid;
SQL
```

Look for `native T3 Code`, `Chrome`, `native T3 Code`, then `screen_off`.
With no intervening switches, expect about three minutes of T3 Code and
one minute of Chrome. Screen-off time earns nothing. If the native rows
are missing, check the launch icon and Macro 1's package variable.
After unlocking, counting resumes on a fresh foreground event. If needed,
switch away and back. A missing end event can count up to one hour, or
to the end of the hour for the last event in the query.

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
