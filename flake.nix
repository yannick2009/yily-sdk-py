{
  description = "Official Python SDK for Yily, a self-hosted secret management server.";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        pkgs = import nixpkgs { inherit system; };

        name = "yily-sdk-py";

        pythonEnv = pkgs.python312.withPackages (
          ps: with ps; [
            build
            hatchling
            mypy
            pip
            pytest
          ]
        );

        # Tools needed to lint, type check, test, and build the SDK.
        checkPkgs = [
          pythonEnv
          pkgs.just
          pkgs.ruff
        ];

        # Tools available in `nix develop`.
        devPkgs = checkPkgs ++ [ pkgs.nixfmt ];
      in
      {
        # `nix develop` provides Python, Ruff, Mypy, Pytest, build tools, and Just.
        devShells.default = pkgs.mkShell {
          buildInputs = devPkgs;
          shellHook = ''
            dev_env="''${TMPDIR:-/tmp}/${name}-dev-''${UID:-$(id -u)}"
            marker="$dev_env/.nix-python-env"

            if [ ! -x "$dev_env/bin/python" ] || [ ! -f "$marker" ] || [ "$(cat "$marker")" != "${pythonEnv}" ]; then
              rm -rf "$dev_env"
              python -m venv --system-site-packages "$dev_env"
              printf '%s\n' "${pythonEnv}" > "$marker"
            fi

            "$dev_env/bin/pip" install --quiet --disable-pip-version-check --no-build-isolation --no-deps -e .
            export PATH="$dev_env/bin:$PATH"
            echo "welcome to the ${name} dev shell!"
          '';
        };

        # `nix fmt` formats every Nix file (nixfmt via treefmt).
        formatter = pkgs.nixfmt-tree;

        # `nix flake check` runs `just check` in a clean, offline Nix sandbox.
        checks.default = pkgs.stdenv.mkDerivation {
          pname = "${name}-checks";
          version = "0.0.0";
          src = ./.;
          nativeBuildInputs = checkPkgs;

          buildPhase = ''
            runHook preBuild

            export HOME=$TMPDIR
            export RUFF_CACHE_DIR=$TMPDIR/ruff-cache
            export MYPY_CACHE_DIR=$TMPDIR/mypy-cache

            check_env="$TMPDIR/venv"
            python -m venv --system-site-packages "$check_env"
            "$check_env/bin/pip" install --quiet --disable-pip-version-check --no-build-isolation --no-deps -e .
            export PATH="$check_env/bin:$PATH"

            just check

            runHook postBuild
          '';

          installPhase = ''
            runHook preInstall
            mkdir -p $out
            runHook postInstall
          '';
        };
      }
    );
}
