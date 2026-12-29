{ lib, pkgs, ... }:

let
  # Supply distinct bare public keys (algorithm and blob only). Empty = no access.
  stagingKeys = [ ];
  publicKeys = [ ];
  backupMount = "/mnt/garden-learning-backup";
  releaseName = "garden-learning-9b060ea3e06794a9e2915b070be1eb72f096a470";
  release =
    pkgs.runCommandLocal releaseName
      {
        outputHashMode = "recursive";
        outputHash = "sha256-zpGgQfGkndTvCzmG0TOaIxb4/YezpwDoUZwWoklIIB4=";
      }
      ''
        echo "Import the frozen renderer: nix-store --add-fixed --recursive sha256 ${releaseName}" >&2
        exit 1
      '';

  destination =
    target: name: keys: host:
    let
      root = "/var/lib/${name}";
      control = "${root}-control";
      active = "/nix/var/nix/gcroots/${name}";
      backup = "${name}-backup";
      # Pin Bun and flock with the renderer. A system switch only stages this file.
      candidate = pkgs.writeShellScript "${name}-candidate" ''
        set -eu
        cd ${release}
        exec ${pkgs.coreutils}/bin/env -i HOME=/var/empty \
          PATH=${lib.makeBinPath [ pkgs.util-linux ]} \
          GARDEN_LEARNING_TARGET=${target} GARDEN_LEARNING_ROOT=${root} \
          SSH_ORIGINAL_COMMAND="''${SSH_ORIGINAL_COMMAND-}" \
          ${pkgs.bun}/bin/bun --no-install ${release}/scripts/garden-publish.ts "$@"
      '';
      # Hold the release gate through input, the writer's own flock and the receipt.
      # Ignore all argv, including the login shell's -c and command string.
      publishPackage = pkgs.writeShellScriptBin "${name}-publish" ''
        set -eu
        exec 9<${control}
        ${pkgs.util-linux}/bin/flock -s -w 30 9
        test -f ${control}/online
        exec ${active}
      '';
      publish = "${publishPackage}/bin/${name}-publish";
      # Never follow a writer-controlled symlink as root.
      snapshot = pkgs.writeShellScript "${name}-snapshot" ''
        set -eu
        cd ${root}
        archive=/dev/null
        if test -f withdrawn.json; then archive=withdrawn.json; fi
        exec ${pkgs.jq}/bin/jq -es --slurpfile archive "$archive" '
          if length != 1 then error("Expected one manifest") else .[0] end |
          if .target == "${target}" and .format == 1 and
             (.entries | type == "array") and (.reserved | type == "array") and
             ($archive == [.reserved] or ($archive == [] and .reserved == []))
          then {state: ., withdrawn: .reserved}
          else error("Check the manifest and reconcile interrupted withdrawals") end
        ' current/state.json
      '';
      headers = ''
        add_header Cache-Control "private, no-store" always;
        open_file_cache off;
        etag off;
        if_modified_since off;
      '';
      page = guard: files: {
        root = "${root}/current/public";
        tryFiles = files;
        extraConfig = headers + ''
          if ($request_uri !~ "${guard}(?:[?]|$)") { return 404; }
          if (!-f ${control}/online) { return 503; }
        '';
      };
    in
    {
      users = {
        groups.${name} = { };
        users.${name} = {
          isSystemUser = true;
          group = name;
          home = "/var/empty";
          shell = publish;
          openssh.authorizedKeys.keys = map (key: ''restrict,command="${publish}" ${key}'') keys;
        };
        users.nginx.extraGroups = [ name ];
      };
      services.openssh.extraConfig = lib.mkAfter ''
        Match User ${name}
          AuthenticationMethods publickey
          AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u
          DisableForwarding yes
          PermitTTY no
          PermitUserRC no
          ForceCommand ${publish}
        Match all
      '';
      environment.etc."garden-learning/${name}-candidate".source = candidate;

      services.nginx.virtualHosts.${host}.locations = {
        "= /learning" = page "^/learning" "/index.html =503";
        "~ ^/learning/(?<learning_slug>[a-z0-9]+(?:-[a-z0-9]+)*)$" =
          page "^/learning/[a-z0-9-]{1,80}" "/entry/$learning_slug.html =404";
        "/learning/".extraConfig = headers + "return 404;";
        # nginx normalizes dot segments before matching locations.
        "/".extraConfig = ''
          if ($request_uri ~ ^/learning/) {
            add_header Cache-Control "private, no-store" always;
            return 404;
          }
        ''
        + lib.optionalString (target == "staging") "return 404;";
      };

      systemd = {
        tmpfiles.rules = [
          "d ${root} 0750 ${name} ${name} -"
          "d ${control} 0755 root root -"
        ];
        services.${backup} = {
          description = "Archive ${target} Learning state and removal record";
          unitConfig = {
            ConditionPathExists = "${control}/backup-enabled";
            AssertPathIsMountPoint = backupMount;
          };
          path = [
            pkgs.coreutils
            pkgs.util-linux
          ];
          serviceConfig = {
            Type = "oneshot";
            UMask = "0077";
            TimeoutStartSec = "2min";
          };
          script = ''
            set -euo pipefail
            dir=${backupMount}/${name}
            mkdir -p "$dir"
            temp=$(mktemp "$dir/.pending.XXXXXXXX")
            trap 'rm -f "$temp"' EXIT
            setpriv --reuid=${name} --regid=${name} --clear-groups --no-new-privs \
              flock -s -w 30 ${root} ${snapshot} >"$temp"
            test -s "$temp"
            sync "$temp"
            mv -T "$temp" "$dir/$(date -u +%Y%m%dT%H%M%S.%NZ).json"
            sync "$dir"
          '';
        };
        timers.${backup} = {
          wantedBy = [ "timers.target" ];
          timerConfig = {
            OnCalendar = "hourly";
            Persistent = true;
            RandomizedDelaySec = "5min";
          };
        };
      };
    };
in
{
  config = lib.mkMerge [
    (destination "staging" "garden-learning-staging" stagingKeys "learning.localhost")
    (destination "public" "garden-learning" publicKeys "0xeljh.com")
    {
      assertions = [
        {
          assertion =
            lib.all (key: builtins.match "[^[:space:]]+ [A-Za-z0-9+/=]+" key != null) (
              stagingKeys ++ publicKeys
            )
            && lib.intersectLists stagingKeys publicKeys == [ ];
          message = "Provide separate Learning keys as algorithm and base64 only.";
        }
      ];
      services.nginx.virtualHosts."learning.localhost" = {
        listen = [
          {
            addr = "127.0.0.1";
            port = 3115;
          }
        ];
      };
    }
  ];
}
