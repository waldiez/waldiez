# waldiez in a container: the editor for a folder of flows (the default), any other
# `waldiez` command, and `wactorz` with waldiez in it (the dashboard tab, the flow runner).
#
#     podman build -t waldiez .                  (docker build -f Containerfile -t waldiez .)
#
# Each base is pinned by digest, so every build starts from the same bytes, and named with its
# registry: podman assumes none.

# At build time only: it turns uv.lock into the list the install checks every package against.
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

# The editor's page, the dashboard tab and the notebook view, written into waldiez/.
FROM docker.io/oven/bun:1.5.0-slim@sha256:87bb0c95059d336a4f0eeb75385e4035a6027e7323ac0d91587c2fa83e44123d AS pages
WORKDIR /src
COPY frontend/ frontend/
COPY tests/flows/ tests/flows/
COPY examples/ examples/
COPY waldiez/ waldiez/
WORKDIR /src/frontend
RUN bun install --frozen-lockfile && bun run build

FROM docker.io/library/python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS python

# The package, built with the backend uv.lock pins: nothing is taken that it has no hash for.
FROM python AS wheel
WORKDIR /build
COPY pyproject.toml uv.lock README.md LICENSE NOTICE.md ./
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    uv export --quiet --frozen --only-group build --format requirements.txt --output-file build.txt \
    && pip install --no-cache-dir --require-hashes -r build.txt
COPY --from=pages /src/waldiez/ waldiez/
RUN pip wheel --no-cache-dir --no-deps --no-build-isolation --wheel-dir /wheel /build

FROM python

# Debian's fixes since the base was made: a newer base brings them only when it is next built.
RUN apt-get update && apt-get upgrade --yes && rm -rf /var/lib/apt/lists/*

# The dependencies from the lockfile alone: their layer is most of the image, and is reused
# until the lockfile changes. Installed as root, so what runs cannot rewrite its own code.
WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    uv export --quiet --frozen --no-emit-project --extra llm --extra mcp --extra cron \
        --extra ag2 --extra langgraph --format requirements.txt --output-file requirements.txt \
    && pip install --no-cache-dir --require-hashes -r requirements.txt

WORKDIR /flows
# Nothing is left to resolve, nor to build.
RUN --mount=from=wheel,source=/wheel,target=/wheel \
    pip install --no-cache-dir --no-deps --no-index /wheel/*.whl && rm -rf /build \
    && useradd --uid 1000 --no-create-home waldiez \
    && install -d -m 1777 /state

# HOME and the state are writable by any user: `--user` names the one who owns the flows.
# The dashboard listens on every interface of the container, as a published port needs;
# wactorz then asks for an API_KEY, or WACTORZ_EXPOSED_OK=1 when the port is on loopback only.
ENV HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    WACTORZ_BIND_HOST=0.0.0.0 \
    WACTORZ_EXTENSIONS=waldiez \
    WACTORZ_STATE_DIR=/state

USER 1000
EXPOSE 8765 8888
# As Ctrl-C does, which both programs stop on.
STOPSIGNAL SIGINT
CMD ["waldiez", "edit", "--in-container", "--port", "8765"]
