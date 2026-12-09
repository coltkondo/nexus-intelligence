FROM node:24.22.3-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS dependencies
WORKDIR /app
RUN chown node:node /app
COPY --chown=node:node package.json package-lock.json .npmrc ./
USER node
RUN npm ci --no-audit --no-fund

FROM dependencies AS development
COPY --chown=node:node . .
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

FROM development AS build
RUN npm run build

FROM nginx/nginx-unprivileged:1.30.8-alpine@sha256:00dd7b9d89a7683b2681184cbaa9535aa98d93d3a138ddd9ad323a16f000e35c AS production
ARG NEXUS_GIT_COMMIT=unknown
ARG NEXUS_BUILD_DATE=unknown
LABEL org.opencontainers.image.revision="$NEXUS_GIT_COMMIT" \
      org.opencontainers.image.created="$NEXUS_BUILD_DATE" \
      org.opencontainers.image.title="nexus-intelligence-web"
# The nginx runtime user is UID 101. A checkout cloned under umask 077 would
# otherwise leave root-owned mode 0600 files that nginx cannot read. Copy with
# explicit modes and normalize again so both the configuration and every
# compiled asset and parent directory are readable.
# The base image already sets USER nginx, so the normalization step must run
# as root. The final USER restores the non-root runtime user.
USER root
COPY --chmod=0644 nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=0755 --from=build /app/dist/ /usr/share/nginx/html/
RUN chmod a+rx /etc/nginx /etc/nginx/conf.d /usr/share/nginx \
    && chmod a+r /etc/nginx/conf.d/default.conf \
    && chmod -R a+rX /usr/share/nginx/html \
    && test -r /etc/nginx/conf.d/default.conf \
    && test -r /usr/share/nginx/html/index.html
USER 101:101
