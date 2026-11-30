{ user }:
{ config, lib, pkgs, ... }:
let
  home = config.users.users.${user}.home;
  botDir = "${home}/dotfiles/scripts/personal_telegram_bot";
  envFile = config.sops.secrets."telegram-disk-alert.env".path;
  sender = pkgs.writeShellScript "send-agent-sync-alert" ''
    # This host's disk alert credentials explicitly configure the sole recipient.
    # The report adapter also confirms that Telegram considers it a private chat.
    export TELEGRAM_ALLOWED_USER_IDS="''${TELEGRAM_ALLOWED_USER_IDS:-$TELEGRAM_DEFAULT_CHAT_ID}"
    exec ${lib.escapeShellArg "${botDir}/.venv/bin/botctl"} report-plain
  '';
in
{
  systemd.services.ai-agent-sync-alert = {
    description = "Send Claude Agent validation alerts to Telegram";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    serviceConfig = {
      Type = "oneshot";
      User = user;
      WorkingDirectory = botDir;
      Environment = [ "HOME=${home}" ];
      EnvironmentFile = envFile;
      StateDirectory = "ai-agent-sync-alert";
      StateDirectoryMode = "0700";
      UMask = "0077";
      TimeoutStartSec = "90s";
      ExecStart = lib.escapeShellArgs [
        (lib.getExe pkgs.python3) "-I" "${./agent-sync-alert.py}"
        "/etc/profiles/per-user/${user}/bin/ai-agents-sync" "${sender}"
        "/var/lib/ai-agent-sync-alert/delivered.json" config.networking.hostName
      ];
    };
  };

  systemd.timers.ai-agent-sync-alert = {
    description = "Check for new Claude Agent validation alerts";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "minutely";
      AccuracySec = "5s";
    };
  };
}
