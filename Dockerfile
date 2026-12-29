# The one image behind both the launcher and the Dev Container.
FROM python:3.13-slim-trixie

COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv

# git and pytest are here for the agent to use on your project.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --root-user-action=ignore pytest==9.2.0 \
    && git config --system --add safe.directory /workspace \
    && useradd --create-home --uid 1000 toprope \
    # On Linux the launcher runs as your own user id, which needs a writable home too.
    && chmod 0777 /home/toprope

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Toprope lives in its own environment, so it can't clash with your project's libraries.
WORKDIR /opt/toprope
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra app --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra app --no-editable \
    && ln -s /opt/toprope/.venv/bin/toprope-app /usr/local/bin/toprope-app

USER toprope
ENV HOME=/home/toprope
WORKDIR /workspace
CMD ["sleep", "infinity"]
