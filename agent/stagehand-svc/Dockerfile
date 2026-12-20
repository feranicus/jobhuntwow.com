# Stagehand AI sidecar. No browser download needed — it attaches to the existing Chrome over CDP.
FROM node:22-slim
WORKDIR /svc
# EXACTLY THE COMMITTED LOCKFILE (2026-12-20): `npm install` with ranges and no lockfile held undici 5.29.0
# (request smuggling GHSA-2mjp-6q6p-2qxm, decompression GHSA-g9mf-h72j-4rw9) and @fastify/busboy 2.1.1 under
# the AI SDK. package.json overrides undici to 6.29.2; npm audit on this lockfile: 0.
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund
COPY server.ts ./
ENV PORT=8081
EXPOSE 8081
CMD ["node","--experimental-strip-types","server.ts"]
