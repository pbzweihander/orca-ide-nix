{
  description = "Native Orca IDE for the user Nix profile";
  inputs.nixpkgs.url = "github:nixos/nixpkgs?ref=nixos-26.05";
  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      eachSystem = nixpkgs.lib.genAttrs systems;
    in
    {
      packages = eachSystem (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          orca-ide = pkgs.callPackage ./default.nix { };
          default = self.packages.${system}.orca-ide;
          setup = pkgs.writeShellApplication {
            name = "orca-ide-setup";
            runtimeInputs = [
              pkgs.nix
              pkgs.jq
              pkgs.coreutils
              pkgs.systemd
            ];
            text = builtins.readFile ./scripts/setup.sh;
          };
          update = pkgs.writeShellApplication {
            name = "orca-ide-update";
            runtimeInputs = [
              pkgs.nix
              pkgs.jq
            ];
            text = builtins.readFile ./scripts/update-user.sh;
          };
        }
      );
      devShells = eachSystem (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          default = pkgs.mkShell {
            packages = with pkgs; [
              python3
              curl
              jq
              yq-go
              git
              coreutils
            ];
          };
        }
      );
      formatter = eachSystem (system: nixpkgs.legacyPackages.${system}.nixfmt);
    };
}
