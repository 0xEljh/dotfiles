{ lib, ... }:

let
  # Fresh checkouts can evaluate before scripts/bootstrap-codesign-secret.sh creates the identity.
  codesignP12 = ../../secrets/darwin/nix-codesign.p12;
  haveCodesignP12 = builtins.pathExists codesignP12;
in
{
  # Matching age recipient: host_darwin_macbook in ../../.sops.yaml.
  sops.age.sshKeyPaths = [ "/etc/ssh/ssh_host_ed25519_key" ];

  # Only root activation needs the identity: accessibility.nix imports it into
  # the System keychain to keep Yabai and Skhd signatures pinned to the same cert.
  sops.secrets = lib.mkIf haveCodesignP12 {
    "nix-codesign.p12" = {
      format = "binary";
      sopsFile = codesignP12;
    };
  };
}
