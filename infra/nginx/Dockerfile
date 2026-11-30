ARG NODE_BASE=node:22-bookworm-slim
ARG NGINX_BASE=nginx:alpine
FROM ${NODE_BASE} AS build
WORKDIR /code
COPY package*.json ./
COPY apps/pc/package.json ./apps/pc/
COPY apps/h5/package.json ./apps/h5/
RUN npm ci --no-audit --no-fund
COPY apps ./apps
RUN npm run build

FROM ${NGINX_BASE}
COPY infra/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=build /code/apps/pc/dist /usr/share/nginx/html/pc
COPY --from=build /code/apps/h5/dist /usr/share/nginx/html/h5
