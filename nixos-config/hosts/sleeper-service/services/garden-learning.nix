{ lib, pkgs, ... }:

let
  name = "garden-learning";
  key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJHDcPVYl/ML203CkU1ke3bgEjIYMXbICPG8wKAO8N2n";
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

  root = "/var/lib/${name}";
  control = "${root}-control";
  active = "/nix/var/nix/gcroots/${name}";
  # Pin Bun and flock with the renderer. A system switch only stages this file.
  candidate = pkgs.writeShellScript "${name}-candidate" ''
    set -eu
    cd ${release}
    exec ${pkgs.coreutils}/bin/env -i HOME=/var/empty \
      PATH=${lib.makeBinPath [ pkgs.util-linux ]} \
      GARDEN_LEARNING_TARGET=public GARDEN_LEARNING_ROOT=${root} \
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
      openssh.authorizedKeys.keys = [ ''restrict,command="${publish}" ${key}'' ];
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

  services.nginx.virtualHosts."0xeljh.com".locations = {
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
    '';
  };

  systemd.tmpfiles.rules = [
    "d ${root} 0750 ${name} ${name} -"
    "d ${control} 0755 root root -"
  ];
}
