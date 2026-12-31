{ user }:
{ config, lib, pkgs, ... }:
let
  home = config.users.users.${user}.home;
  botDir = "${home}/dotfiles/scripts/personal_telegram_bot";
  envFile = config.sops.secrets."telegram-disk-alert.env".path;
  validator = lib.getExe config.home-manager.users.${user}.aiTools.sharedAgents.package;
  sender = pkgs.writeShellScript "send-claude-agent-alert" ''
    # This host's disk alert credentials explicitly configure the sole recipient.
    # The report adapter also confirms that Telegram considers it a private chat.
    export TELEGRAM_ALLOWED_USER_IDS="''${TELEGRAM_ALLOWED_USER_IDS:-$TELEGRAM_DEFAULT_CHAT_ID}"
    exec ${lib.escapeShellArg "${botDir}/.venv/bin/botctl"} report-plain
  '';
  service = name: description: args: {
    inherit description;
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    serviceConfig = {
      Type = "oneshot";
      User = user;
      WorkingDirectory = botDir;
      Environment = [ "HOME=${home}" ];
      EnvironmentFile = envFile;
      StateDirectory = name;
      StateDirectoryMode = "0700";
      UMask = "0077";
      TimeoutStartSec = "90s";
      ExecStart = lib.escapeShellArgs (
        [ (lib.getExe pkgs.python3) "-I" "${./agent-sync-alert.py}" ]
        ++ args
        ++ [ "${sender}" "/var/lib/${name}/delivered.json" config.networking.hostName ]
      );
    };
  };
  timer = description: {
    inherit description;
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "minutely";
      AccuracySec = "5s";
    };
  };
in
{
  systemd.services.ai-agent-sync-alert = service "ai-agent-sync-alert" "Send Claude Agent validation alerts to Telegram" [
    validator
  ];
  systemd.services.claude-review-alert = service "claude-review-alert" "Send OpenCode Claude review failure alerts to Telegram" [
    "--runtime" "${home}/.local/share/opencode/log/opencode.log"
  ];
  systemd.timers.ai-agent-sync-alert = timer "Check for new Claude Agent validation alerts";
  systemd.timers.claude-review-alert = timer "Check for recent Claude review failures";
}
