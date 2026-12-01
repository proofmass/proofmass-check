# proofmass-check with the Newton engine and the GUI (docs/docker.md). One Python, /opt/proofmass,
# runs the GUI, inspect and Newton's worker. PhysX needs Isaac Sim, whose licence does not let us
# publish it in an image (docs/docker.md, section 6).
#
#   docker run --rm --gpus all -p 127.0.0.1:8765:8765 \
#     -v "$PWD/work:/work" -v /path/to/assets:/assets:ro ghcr.io/proofmass/proofmass-check
FROM python:3.12-slim-trixie

LABEL org.opencontainers.image.title="proofmass-check" \
      org.opencontainers.image.description="Physics checks for SimReady OpenUSD assets, with the Newton engine and the GUI" \
      org.opencontainers.image.source="https://github.com/proofmass/proofmass-check" \
      org.opencontainers.image.licenses="Apache-2.0 AND OFL-1.1"

# tini as process 1: it passes the stop signal on to the GUI, and reaps the processes its workers leave.
# Debian's current tini, not a pinned version: a pin stops building when a security update replaces it.
# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install -y --no-install-recommends tini \
    && rm -rf /var/lib/apt/lists/*

ENV PATH=/opt/proofmass/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# The packages of the lock, each file checked against its hash; then proofmass-check from this source.
COPY docker/requirements.txt /tmp/requirements.txt
RUN python -m venv /opt/proofmass \
    && pip install --no-deps --require-hashes -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt
COPY pyproject.toml README.md LICENSE NOTICE /tmp/proofmass-check/
COPY src /tmp/proofmass-check/src
RUN pip install --no-deps /tmp/proofmass-check && rm -rf /tmp/proofmass-check

# Not root. /work is the workspace. ~/.cache keeps the kernels that Warp compiles on the first run;
# a volume there keeps them for the next container.
RUN groupadd --gid 1000 proofmass \
    && useradd --create-home --uid 1000 --gid 1000 proofmass \
    && mkdir -p /work /home/proofmass/.cache \
    && chown proofmass:proofmass /work /home/proofmass/.cache
USER 1000:1000
WORKDIR /work

# Newton's Python for the GUI (docs/gui.md, section 4.1). It has pxr, so the GUI runs inspect in it too.
ENV PROOFMASS_NEWTON_PYTHON=/opt/proofmass/bin/python

EXPOSE 8765
# docker stop sends what Ctrl+C sends: the GUI stops the worker that runs, then ends.
STOPSIGNAL SIGINT
ENTRYPOINT ["tini", "--"]
CMD ["proofmass-check", "gui", "--host", "0.0.0.0", "--port", "8765", "--no-browser", "--workspace", "/work"]
