# The Docker image

An image with proofmass-check, the Newton engine and the GUI in one Python. With it, you do not
install Newton and usd-core yourself. PhysX is not in it (section 6).

## 1. What the image has

- Python 3.12 on Debian (`python:3.12-slim-trixie`), with one environment in `/opt/proofmass`:
  proofmass-check from this repository, Newton 1.7.0 with Warp 1.19.0 and MuJoCo Warp 3.15.0, and
  usd-core 26.8 for `inspect`. `docker/requirements.txt` lists every package, with its version
  and hash.
- The GUI starts by default:
  `proofmass-check gui --host 0.0.0.0 --port 8765 --no-browser --workspace /work`.
- `PROOFMASS_NEWTON_PYTHON=/opt/proofmass/bin/python`, so the GUI finds Newton's Python with no
  settings (docs/gui.md, section 4.1). PhysX has no Python in the image.
- It runs as user 1000 (`proofmass`), not as root. `/work` is the workspace.

Each release publishes it as `ghcr.io/proofmass/proofmass-check`, with the release's version as
its tag, and as `latest`.

## 2. What you need

- Linux with an NVIDIA GPU, its driver, Docker, and the NVIDIA Container Toolkit, which gives a
  container the GPU (`--gpus all`). Warp 1.19 needs a driver of the R580 series or newer, and a GPU
  of the Turing generation or newer.
- On Windows, Docker Desktop with WSL 2 can give a container the GPU. We have not run Newton that
  way yet.
- Without a GPU, the GUI, `inspect` and the results work. A Newton run stops at once with "the
  newton engine needs an NVIDIA GPU with CUDA", and status 2.

## 3. Start the GUI

```bash
mkdir -p work
docker run --rm --gpus all -p 127.0.0.1:8765:8765 \
  -v "$PWD/work:/work" -v /path/to/assets:/assets:ro \
  -v proofmass-cache:/home/proofmass/.cache \
  ghcr.io/proofmass/proofmass-check
```

On Windows, in PowerShell:

```powershell
docker run --rm --gpus all -p 127.0.0.1:8765:8765 -v "${PWD}\work:/work" -v "C:\assets:/assets:ro" -v proofmass-cache:/home/proofmass/.cache ghcr.io/proofmass/proofmass-check
```

It prints the page's address, `http://127.0.0.1:8765/?token=...`. Open it in a browser on the same
machine.

- `-p 127.0.0.1:8765:8765`: the same port inside and outside, and only on the host's 127.0.0.1.
  The GUI answers only its own port. Without `127.0.0.1:`, other machines on the network can reach
  the page (docs/gui.md, section 4.2).
- `-v .../work:/work`: the workspace. The batches and their results stay in this folder on the host
  when the container ends.
- `-v .../assets:/assets:ro`: the assets, read only. In the GUI, give `/assets` as the folder of a
  new batch. The GUI and `results.json` show the container's paths.
- `-v proofmass-cache:...`: a Docker volume for the kernels that Warp compiles on the first Newton
  run. Without it, each new container compiles them again.
- `docker stop` or Ctrl+C stops the GUI, and with it the worker that runs.

The container runs as user 1000. On Linux, that user must be able to write in the work folder. On a
machine with one user, that is usually you (`id -u` prints 1000). If it is not, give the folder to
user 1000: `sudo chown 1000:1000 work`. Docker Desktop has no such limit.

## 4. The command line

A command after the image's name runs in place of the GUI:

```bash
docker run --rm --gpus all -v "$PWD/work:/work" -v /path/to/assets:/assets:ro \
  -v proofmass-cache:/home/proofmass/.cache ghcr.io/proofmass/proofmass-check \
  proofmass-check run /assets/robot.usd --engine newton --out /work/robot
```

`inspect` needs no GPU:

```bash
docker run --rm -v /path/to/assets:/assets:ro ghcr.io/proofmass/proofmass-check \
  proofmass-check inspect /assets/robot.usd --engine newton
```

## 5. How the image is built and tested

- `docker/requirements.in` pins Newton, and the packages that change how it simulates: Warp,
  MuJoCo, MuJoCo Warp, usd-core, the Newton USD schemas, CoACD and trimesh. The pins are the
  versions that the Newton GPU tests passed with. `docker/requirements.txt` is made from it with uv,
  for Linux and Python 3.12, and its header gives the command. The Dockerfile installs from it with
  `pip --require-hashes`, so a new build gets the same files.
- `docker/overrides.txt` leaves out open3d. Newton's importers ask for it on Python 3.12, but its
  USD importer never imports it.
- CI (`.github/workflows/docker.yml`) builds the image for each pull request that changes the image
  or the source, and runs `docker/smoke_test.py` on it. The runner has no GPU, so the test checks:
  - the command and its version;
  - `inspect` on the test arm of `tests/usd_assets.py`;
  - that a Newton run stops with its one-line error and status 2;
  - the GUI through two published ports: the page, the API with the token, and Newton's Python
    from the image;
  - 403 for another published port, for another Host, and for a request without the token;
  - that `docker stop` ends the GUI in a few seconds, with status 0.
- A version tag (`v1.2.3`) runs the same test, checks that the image has the tag's version, and
  pushes the image to ghcr.io with that version and as `latest`.
- CI cannot run Newton's checks. Before a release that changes `docker/requirements.txt`, run the
  Newton GPU tests (CONTRIBUTING.md) with the new versions, and run a real asset in the image on a
  machine with a GPU.

To move to another version of Newton:

1. Change the versions in `docker/requirements.in`.
2. Write `docker/requirements.txt` again with the command in its header, from the repository's
   root.
3. Run the Newton GPU tests with those versions.

To test the image on your own machine:

```bash
docker build --tag proofmass-check:test .
python docker/smoke_test.py proofmass-check:test
```

## 6. PhysX

Isaac Sim is not in the image. Its licence (NVIDIA Isaac Sim Additional Software and Materials
License, section 2.2) does not let others distribute it, also inside a container. For PhysX,
install proofmass-check in Isaac Sim's Python (README, "Install").

## 7. Licences

proofmass-check is under Apache-2.0, and the fonts of its GUI under the SIL OFL 1.1. The image also
has the packages of `docker/requirements.txt`, each under its own licence: Newton, Warp, MuJoCo and
MuJoCo Warp under Apache-2.0, usd-core under the Tomorrow Open Source Technology License 1.0, CoACD
and trimesh under MIT, and others. Each package's licence is in its `*.dist-info` folder in
`/opt/proofmass/lib/python3.12/site-packages`. The Debian packages of the base image have theirs in
`/usr/share/doc/*/copyright`.
