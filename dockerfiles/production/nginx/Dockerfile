FROM ghcr.io/astral-sh/uv:0.13-python3.13-trixie-slim AS docs
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev --extra docs
COPY docs/ docs/
RUN uv run --no-sync sphinx-build -b html docs/ /build

FROM nginx:mainline-alpine
COPY ./dockerfiles/production/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=docs /build /usr/share/nginx/docs/
