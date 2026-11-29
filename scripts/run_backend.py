"""Print or run a reference inference backend with its GPU and recorded flags."""

import argparse
import json
import os
from pathlib import Path
import shutil


def main():
    config_path = Path(__file__).resolve().parents[1] / "configs" / "backends.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    backends = {backend["id"]: backend for backend in config["backends"]}

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=backends)
    parser.add_argument("--gpu", type=int, help="Override the recorded physical GPU index")
    parser.add_argument("--print", action="store_true", dest="preview",
                        help="Print the arguments without loading weights")
    args = parser.parse_args()
    backend = backends[args.backend]
    gpu = backend["gpu"] if args.gpu is None else args.gpu
    if gpu < 0:
        parser.error("--gpu must be nonnegative")

    keys = [backend[f"{role}_from"] for role in ("server", "weights", "projector")]
    missing = [key for key in keys if not os.environ.get(key)]
    if missing and not args.preview:
        parser.error("set " + ", ".join(missing))
    server, weights, projector = [os.environ.get(key) or f"<{key}>" for key in keys]
    command = [server, *config["common_flags"], *backend["flags"],
               "-m", weights, "--mmproj", projector]
    environment = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu))
    if args.preview:
        print(json.dumps({"CUDA_VISIBLE_DEVICES": str(gpu), "argv": command}, ensure_ascii=False))
        return
    if not shutil.which(server) or not all(Path(file).is_file() for file in (weights, projector)):
        parser.error("provide an executable server and existing weights and vision projector files")
    os.execvpe(server, command, environment)


if __name__ == "__main__":
    main()
