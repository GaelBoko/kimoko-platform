# MinIO server and `mc` client built from the official sources (AGPL-3.0).
# Upstream no longer publishes container images: building from a pinned commit keeps the
# supply chain verifiable and hosted on site (ADR 0010). Base images are pinned by digest.
ARG GO_IMAGE=golang:1.24-bookworm@sha256:1a6d4452c65dea36aac2e2d606b01b4a029ec90cc1ae53890540ce6173ea77ac
ARG RUNTIME_IMAGE=debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e

FROM ${GO_IMAGE} AS build
# RELEASE.2025-10-15T17-29-55Z
ARG MINIO_COMMIT=9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a
# RELEASE.2025-08-13T08-35-41Z
ARG MC_COMMIT=7394ce0dd2a80935aded936b09fa12cbb3cb8096
ENV CGO_ENABLED=0 GOFLAGS=-trimpath
WORKDIR /src
RUN git init -q minio && cd minio \
    && git fetch -q --depth 1 https://github.com/minio/minio.git "${MINIO_COMMIT}" \
    && git checkout -q FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "${MINIO_COMMIT}" \
    && go build -ldflags "-s -w" -o /out/minio .
RUN git init -q mc && cd mc \
    && git fetch -q --depth 1 https://github.com/minio/mc.git "${MC_COMMIT}" \
    && git checkout -q FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "${MC_COMMIT}" \
    && go build -ldflags "-s -w" -o /out/mc .

FROM ${RUNTIME_IMAGE}
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 minio \
    && useradd --system --uid 10001 --gid minio --home-dir /data minio \
    && mkdir -p /data && chown minio:minio /data
COPY --from=build /out/minio /out/mc /usr/local/bin/
USER 10001:10001
EXPOSE 9000
HEALTHCHECK --interval=10s --timeout=5s --retries=12 \
    CMD curl -fsS http://localhost:9000/minio/health/live || exit 1
ENTRYPOINT ["minio"]
CMD ["server", "/data"]
