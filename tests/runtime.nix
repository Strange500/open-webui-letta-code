# The official self-contained x86_64 distribution includes its own Node.
# Only the loader changes for Nix. The application stays out of the web package.
{pkgs, python, bridge}: let
  wheel = pkgs.fetchurl {
    url = "https://files.pythonhosted.org/packages/c7/b1/5368f201c4461e8ee076c72b3df09ff305666e9aa243492529abb2f4d4a1/letta-0.34.12-py3-none-manylinux_2_28_x86_64.whl";
    hash = "sha256-+YwWNDmVxGpQR97tfxMUvTr/mv/Wm4wuEFrkVLbRiyQ=";
  };
in
  pkgs.runCommand "personnel-offline-runtime" {
    nativeBuildInputs = [pkgs.gitMinimal pkgs.unzip pkgs.patchelf pkgs.bash];
  } ''
    export HOME="$TMPDIR/home"
    mkdir -m700 "$HOME"
    export PYTHONPATH=${bridge}/share/open-webui-letta-code
    export PERSONNEL_PDF_WORKER=$PYTHONPATH/read-pdf
    cp "$PYTHONPATH/personnel-research.md" .
    cp -r ${./.} tests
    unzip -q ${wheel} 'letta_code/_payload/*'
    patchelf --set-interpreter ${pkgs.stdenv.cc.bintools.dynamicLinker} \
      --force-rpath --set-rpath ${pkgs.stdenv.cc.cc.lib}/lib letta_code/_payload/bin/node
    # Exercise native modules in the Nix sandbox with a disposable HOME.
    DO_NOT_TRACK=1 LETTA_LOCAL_BACKEND_EXECUTOR=deterministic \
      letta_code/_payload/bin/node letta_code/_payload/app/letta.js --backend local \
      agents create --name Check --pinned --model openai/gpt-6-astra >/dev/null
    ${python}/bin/python -B tests/wheel.py letta_code/_payload
    touch "$out"
  ''
