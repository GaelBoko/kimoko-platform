# kimoko-web: the private PWA, static files served by Nginx (DEPLOYMENT.md §4).
# Build from frontend/:  docker build -f frontend/apps/web/Dockerfile -t kimoko-web:<version> frontend
#
# - base images pinned by digest; multi-stage: no Node.js nor pnpm in the final image;
# - locked dependencies (pnpm-lock.yaml, --frozen-lockfile);
# - non-root user 10001, unprivileged port 8080; TLS and security headers are set by Caddy.

ARG NODE_IMAGE=node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb
ARG NGINX_IMAGE=nginx:1.28-alpine@sha256:a8b39bd9cf0f83869a2162827a0caf6137ddf759d50a171451b335cecc87d236

FROM ${NODE_IMAGE} AS build
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
WORKDIR /src
COPY . .
RUN pnpm install --frozen-lockfile --filter "@kimoko/web..." \
    && pnpm --filter @kimoko/web build

FROM ${NGINX_IMAGE} AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="kimoko-web" \
      org.opencontainers.image.version="${VERSION}"
RUN addgroup -S -g 10001 kimoko \
    && adduser -S -D -H -u 10001 -G kimoko -s /sbin/nologin kimoko \
    && rm -f /etc/nginx/conf.d/default.conf \
    && mkdir -p /tmp/nginx \
    && chown -R 10001:10001 /tmp/nginx
COPY apps/web/nginx.conf /etc/nginx/nginx.conf
COPY --from=build --chown=root:root /src/apps/web/dist /usr/share/nginx/html
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=5 \
    CMD ["wget", "-q", "--spider", "http://127.0.0.1:8080/"]
CMD ["nginx", "-g", "daemon off;"]
