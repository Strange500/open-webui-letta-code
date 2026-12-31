{
  description = "Open WebUI Pipe for the local Letta Code WebSocket server";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs = {nixpkgs, ...}: let
    forLinux = nixpkgs.lib.genAttrs ["x86_64-linux" "aarch64-linux"];
    package = pkgs:
      pkgs.runCommand "open-webui-letta-code" {} ''
        target=$out/share/open-webui-letta-code
        install -Dm444 ${./pipe.py} "$target/pipe.py"
        install -Dm444 ${./register.py} "$target/register.py"
        install -Dm444 ${./personnel-research.md} "$target/personnel-research.md"
        # WebUI loads Python source. Keep bytecode out of the installation.
        PYTHONPYCACHEPREFIX=$TMPDIR/pycache ${pkgs.python3}/bin/python -m py_compile "$target/"*.py
      '';
  in {
    packages = forLinux (system: {
      default = package nixpkgs.legacyPackages.${system};
    });

    checks = forLinux (system: let
      pkgs = nixpkgs.legacyPackages.${system};
      python = pkgs.python3.withPackages (ps: [ps.aiohttp ps.pydantic ps.lxml ps.yarl ps.pillow]);
      bridge = package pkgs;
    in {
      contract = pkgs.runCommand "letta-websocket-tests" {} ''
        export PYTHONPATH=${bridge}/share/open-webui-letta-code
        # Exercise the offline broker separately. Never install it in WebUI.
        cp ${./publication.py} "$TMPDIR/publication.py"
        PYTHONPATH=$PYTHONPATH:$TMPDIR ${python}/bin/python -B ${./tests/test_publication.py} -v
        ${python}/bin/python -B ${./tests/test_pipe.py} -v
        touch $out
      '';
    });
  };
}
