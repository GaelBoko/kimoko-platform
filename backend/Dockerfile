# kimoko-backend: api, public-api, worker-default, worker-publisher, migrate (DEPLOYMENT.md §4).
# Build from backend/:  docker build -f backend/Dockerfile -t kimoko-backend:<version> backend
#
# - base images pinned by digest; multi-stage: no build tool (uv) in the final image;
# - locked dependencies (uv.lock, --frozen), no development group;
# - the project is installed in editable mode so that `kimoko migrate` finds /app/alembic.ini
#   next to src/ (kimoko.core.migrations.ALEMBIC_INI);
# - non-root user 10001, read-only root filesystem friendly (no bytecode written at run time);
# - no secret, no data, no .env (see .dockerignore): configuration arrives at run time.
# WeasyPrint, its fonts and veraPDF serve the synchronous archiving preview (E5, ADR 0029). They
# only ever read files that Kimoko itself produces or has already verified clean.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f
# Only the Java archive is taken from this image (pure Java, used under the MPL 2.0).
ARG VERAPDF_IMAGE=verapdf/cli:v1.30.3@sha256:d74b7026c18a0f171e73c153b617fe6520e1511feb24ca98a348b2bb897669fb

FROM ${UV_IMAGE} AS uv

FROM ${VERAPDF_IMAGE} AS verapdf

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Dependencies first: this layer changes only with the lock file.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY migrations ./migrations
COPY alembic.ini ./
RUN uv sync --frozen --no-dev

FROM ${PYTHON_IMAGE} AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="kimoko-backend" \
      org.opencontainers.image.version="${VERSION}"
# - libmagic: real file type by magic bytes (SEC-07, E3.3c);
# - Pango and HarfBuzz: WeasyPrint; Noto: free fonts embedded in the PDF/A (no CJK, ADR 0029);
# - headless Java runtime: veraPDF.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libmagic1 \
       libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core \
       openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*
COPY --from=verapdf /opt/verapdf/bin /opt/verapdf/bin
RUN groupadd --system --gid 10001 kimoko \
    && useradd --system --uid 10001 --gid kimoko --no-create-home --home-dir /nonexistent \
       --shell /usr/sbin/nologin kimoko
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_CACHE_HOME=/tmp
WORKDIR /app
COPY --from=build --chown=root:root /app /app
# Class data archive of veraPDF: about 40 % off the start of each validation. The sample is also a
# build-time check: the build fails if veraPDF rejects what WeasyPrint produces. The JVM options
# and class path must stay those of the validator, or the archive is silently ignored.
RUN python -c "from weasyprint import HTML; \
HTML(string='<html lang=\"fr\"><title>x</title><p>x</p>').write_pdf('/tmp/sample.pdf', pdf_variant='pdf/a-3b')" \
    && java -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:-UsePerfData -Xmx256m \
       -XX:ArchiveClassesAtExit=/opt/verapdf/verapdf.jsa -cp '/opt/verapdf/bin/*' \
       org.verapdf.apps.GreenfieldCliWrapper --flavour 3b --format text /tmp/sample.pdf \
    && test -s /opt/verapdf/verapdf.jsa \
    && rm -rf /tmp/*
USER 10001:10001
EXPOSE 8000
# Private API by default; Compose overrides the URL (public-api) or disables it (one-shots).
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=5 \
    CMD ["kimoko", "healthcheck"]
ENTRYPOINT ["kimoko"]
CMD ["api"]
