# syntax=docker/dockerfile:1
# VeriClaim frontend image. Build context: this folder (src/frontend).
#   dev  : `next dev` with hot reload. compose.yaml builds this stage and mounts the source over /app.
#   run  : the production build as a standalone server (the default target, no source mounted):
#          docker build --target run -t vericlaim-frontend src/frontend
# If a public/ folder is added later, add to the run stage:
#   COPY --from=build --chown=node:node /app/public ./public

# ---- dev: used by compose.yaml -------------------------------------------------------------
FROM node:22-alpine AS dev
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000
# node owns /app, node_modules and .next, so the volumes mounted over them are writable.
RUN chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN --mount=type=cache,target=/home/node/.npm,uid=1000,gid=1000 npm ci --no-audit --no-fund
RUN mkdir .next
COPY --chown=node:node . .
EXPOSE 3000
# The first request compiles the page, so the check allows more time than the production one.
HEALTHCHECK --interval=10s --timeout=15s --start-period=40s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0"]

# ---- production build ---------------------------------------------------------------------
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund

FROM node:22-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS run
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["node", "server.js"]
