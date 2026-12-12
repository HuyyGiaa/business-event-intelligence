FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.11.14-slim-bookworm

COPY --from=uv /uv /uvx /bin/
WORKDIR /opt/se363

COPY infra/docker/collectors/pyproject.toml infra/docker/collectors/uv.lock /opt/se363/runtime/
RUN uv sync --project /opt/se363/runtime --locked --no-dev

COPY src /opt/se363/src
COPY contracts /opt/se363/contracts

ENV PATH="/opt/se363/runtime/.venv/bin:${PATH}" \
    PYTHONPATH=/opt/se363/src \
    PYTHONUNBUFFERED=1 \
    TZ=UTC

RUN useradd --uid 10001 --create-home se363 \
    && chown -R se363:se363 /opt/se363
USER 10001:10001

ENTRYPOINT ["python", "-m", "se363_collectors.cli"]
