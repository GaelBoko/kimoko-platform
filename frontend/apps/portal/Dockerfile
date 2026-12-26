# kimoko-portal: the public portal, Next.js in standalone mode (DEPLOYMENT.md §4).
# Build from frontend/:  docker build -f frontend/apps/portal/Dockerfile -t kimoko-portal:<version> frontend
#
# - base image pinned by digest; multi-stage: the final image holds the standalone server only
#   (traced dependencies), no pnpm nor source tree;
# - locked dependencies (pnpm-lock.yaml, --frozen-lockfile);
# - the portal calls the public API only (INV-3, ADR 0003): it receives no private variable;
# - non-root user 10001.

ARG NODE_IMAGE=node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb

FROM ${NODE_IMAGE} AS build
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
    NEXT_TELEMETRY_DISABLED=1
RUN corepack enable
WORKDIR /src
COPY . .
RUN pnpm install --frozen-lockfile --filter "@kimoko/portal..." \
    && pnpm --filter @kimoko/portal build

FROM ${NODE_IMAGE} AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="kimoko-portal" \
      org.opencontainers.image.version="${VERSION}"
RUN groupadd --system --gid 10001 kimoko \
    && useradd --system --uid 10001 --gid kimoko --no-create-home --home-dir /nonexistent \
       --shell /usr/sbin/nologin kimoko
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
WORKDIR /app
COPY --from=build --chown=root:root /src/apps/portal/.next/standalone ./
COPY --from=build --chown=root:root /src/apps/portal/.next/static ./apps/portal/.next/static
USER 10001:10001
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/api/health').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"]
CMD ["node", "apps/portal/server.js"]
