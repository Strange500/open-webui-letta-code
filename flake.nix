{
  description = "Open WebUI Pipe for the local Letta Code WebSocket server";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs = {nixpkgs, ...}: let
    forLinux = nixpkgs.lib.genAttrs ["x86_64-linux" "aarch64-linux"];
    package = pkgs: let
      reader = pkgs.python3.withPackages (ps: [ps.pypdf]);
      worker = pkgs.writeShellScript "read-pdf" ''
        exec ${reader}/bin/python -B -P ${./pdf_worker.py} ${pkgs.lib.getLib pkgs.libseccomp}/lib/libseccomp.so.2 "$@"
      '';
    in
      pkgs.runCommand "open-webui-letta-code" {} ''
        target=$out/share/open-webui-letta-code
        install -Dm555 ${worker} "$target/read-pdf"
        install -Dm444 ${./pipe.py} "$target/pipe.py"
        install -Dm444 ${./personnel_memory.py} "$target/personnel_memory.py"
        install -Dm444 ${./personnel_export.py} "$target/personnel_export.py"
        install -Dm444 ${./personnel_acp.py} "$target/personnel_acp.py"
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
      python = pkgs.python3.withPackages (ps: [ps.aiohttp ps.pydantic ps.lxml ps.yarl ps.pillow ps.pypdf]);
      bridge = package pkgs;
    in {
      contract = pkgs.runCommand "letta-websocket-tests" {} ''
        export PYTHONPATH=${bridge}/share/open-webui-letta-code
        ${python}/bin/python -B ${./tests/test_pipe.py} -v
        export PERSONNEL_PDF_WORKER=$PYTHONPATH/read-pdf
        ${python}/bin/python -B ${./tests}/test_pdf.py -v
        for suite in acp memory export integration mcp; do
          ${python}/bin/python -B ${./tests}/test_$suite.py -v
        done
        # The publication simulator is intentionally absent from the package.
        cp ${./publication.py} "$TMPDIR/publication.py"
        PYTHONPATH=$PYTHONPATH:$TMPDIR ${python}/bin/python -B ${./tests}/test_publication.py -v
        touch $out
      '';
    } // pkgs.lib.optionalAttrs (system == "x86_64-linux") {
      runtime = import ./tests/runtime.nix {inherit pkgs python bridge;};
    });
  };
}
