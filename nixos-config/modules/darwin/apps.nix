{ config, pkgs, lib, ... }:

# Use macOS aliases rather than symlinks to preserve Accessibility grants
# when a rebuild changes an application's store path.

{
  system.activationScripts.applications.text = let
    env = pkgs.buildEnv {
      name = "system-applications";
      paths = config.environment.systemPackages;
      pathsToLink = [ "/Applications" ];
    };
  in
    lib.mkForce ''
      echo "setting up /Applications/Nix Apps..." >&2

      rm -rf /Applications/Nix\ Apps
      mkdir -p /Applications/Nix\ Apps

      find ${env}/Applications -maxdepth 1 -type l -exec readlink '{}' + |
      while read -r src; do
        app_name=$(basename "$src")
        echo "aliasing $src -> /Applications/Nix Apps/$app_name" >&2
        ${pkgs.mkalias}/bin/mkalias "$src" "/Applications/Nix Apps/$app_name"
      done
    '';
}
