FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
# frontend/.env (public VITE_* values only) is part of the copied sources and read by Vite.
# VITE_SITE_URL (optional build arg) makes sitemap.xml and social-image URLs absolute, e.g. for the
# public domain in compose.edge.yml. Empty keeps the previous behaviour.
ARG VITE_SITE_URL=""
ENV VITE_SITE_URL=$VITE_SITE_URL
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY infrastructure/docker/frontend.nginx.main.conf /etc/nginx/nginx.conf
COPY infrastructure/docker/frontend.nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
