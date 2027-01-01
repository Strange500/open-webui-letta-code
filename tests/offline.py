"""One Linux entry point for Cloud and Actions. Never installs dependencies."""

import argparse
import hashlib
import importlib
import os
from pathlib import Path
from shlex import quote
import shutil
import socket
import subprocess
import sys
import tempfile


WHEEL_SHA256 = "f98c16343995c46a5047deed7f1314bd3aff9affd69b8c2e105ae454b6d18b24"
ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, help="verify and test the official Letta 0.34.12 Linux x86_64 wheel")
    args = parser.parse_args()
    paths = set()
    for spec in (ROOT / "tests/requirements.txt").read_text().splitlines():
        name, version = spec.split("==")
        module = importlib.import_module("PIL" if name == "pillow" else name)
        paths.add(Path(module.__file__).resolve().parents[1])
        if module.__version__ != version:
            parser.error(f"requires {spec}, found {module.__version__}")
    import pypdf

    with tempfile.TemporaryDirectory() as tmp:
        worker = Path(tmp) / "read-pdf"
        # The Pipe clears its child environment. Pin the reader to the same
        # dependency directory even when Cloud uses a local source checkout.
        worker.write_text(
            "#!/bin/sh\n"
            f"export PYTHONPATH={quote(str(Path(pypdf.__file__).resolve().parents[1]))}\n"
            f"exec {quote(sys.executable)} -B -P {quote(str(ROOT / 'pdf_worker.py'))} "
            'libseccomp.so.2 "$@"\n'
        )
        worker.chmod(0o700)
        deps = [path for path in sys.path if path and Path(path).resolve() in paths]
        env = dict(PATH=os.environ["PATH"], HOME=tmp, PERSONNEL_PDF_WORKER=str(worker),
                   PYTHONPATH=os.pathsep.join([str(ROOT), *deps]))
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.bind(str(Path(tmp) / "probe"))
        except PermissionError:
            print("Named Unix sockets unavailable. Using ACP socket pairs.", flush=True)
            env["ACP_TEST_SOCKETPAIR"] = "1"
        cmd = [sys.executable, "-B"]
        subprocess.run(cmd + ["-m", "unittest", "discover", "-s", "tests", "-v"],
                       check=True, cwd=ROOT, env=env)
        if args.wheel:
            archive = Path(tmp) / "letta.whl"
            # Verify the private copy passed to unzip, even if the input changes.
            shutil.copyfile(args.wheel, archive)
            with archive.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != WHEEL_SHA256:
                    parser.error("unexpected Letta wheel digest")
            subprocess.run(["unzip", "-q", archive, "letta_code/_payload/*"],
                           check=True, cwd=tmp, env=env)
            subprocess.run(cmd + ["tests/wheel.py", str(Path(tmp) / "letta_code/_payload")],
                           check=True, cwd=ROOT, env=env, timeout=360)


if __name__ == "__main__":
    main()
