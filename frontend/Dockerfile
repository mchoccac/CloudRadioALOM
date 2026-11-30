# Unified Dockerfile for Cloud Radio ALOM Frontend
# Supports both development (hot-reload) and production modes via ARG NODE_ENV

FROM node:20-alpine AS base
WORKDIR /app

# Build argument to switch between development and production
ARG NODE_ENV=development
ENV NODE_ENV=$NODE_ENV

ENV NEXT_TELEMETRY_DISABLED=1

# Copy package files
COPY package.json package-lock.json* ./

# Install all dependencies (including devDependencies for development mode)
RUN npm install

# Copy source code
COPY . .

# Copy and prepare entrypoint script
COPY entrypoint.sh .
RUN chmod +x /app/entrypoint.sh

EXPOSE 3000

ENV PORT=3000
ENV HOSTNAME="0.0.0.0"

# Production: build the Next.js application
RUN if [ "$NODE_ENV" = "production" ]; then \
      npm run build; \
    fi

# Run as non-root user (node, uid 1000)
RUN chown -R node:node /app
USER node

# Use JSON-format CMD for proper signal handling
CMD ["/app/entrypoint.sh"]
