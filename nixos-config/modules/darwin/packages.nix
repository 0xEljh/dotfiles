{ pkgs, fff }:

with pkgs;
let shared-packages = import ../shared/packages.nix { inherit pkgs fff; }; in
shared-packages ++ [
  dockutil

  yabai
  skhd

]
