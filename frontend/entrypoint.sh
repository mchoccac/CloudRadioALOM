#!/bin/sh
# Cloud Radio ALOM Frontend Entrypoint
# Supports development (hot-reload) and production modes

if [ "$NODE_ENV" = "development" ]; then
  npm run dev
else
  node server.js
fi
