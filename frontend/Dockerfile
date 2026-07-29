FROM node:24.16.0-bookworm-slim AS build

WORKDIR /app

ARG VITE_GIT_SHA
ARG VITE_APP_VERSION
ARG VITE_APP_CHANNEL
ARG VITE_WORKSPACE_ORIGIN

RUN test -n "${VITE_GIT_SHA}" \
    && test -n "${VITE_APP_VERSION}" \
    && test -n "${VITE_APP_CHANNEL}" \
    && test -n "${VITE_WORKSPACE_ORIGIN}"

ENV VITE_GIT_SHA=${VITE_GIT_SHA}
ENV VITE_APP_VERSION=${VITE_APP_VERSION}
ENV VITE_APP_CHANNEL=${VITE_APP_CHANNEL}
ENV VITE_WORKSPACE_ORIGIN=${VITE_WORKSPACE_ORIGIN}

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

FROM nginx:1.29.0-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=3s --retries=10 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
