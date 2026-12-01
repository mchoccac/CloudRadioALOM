FROM mcr.microsoft.com/playwright:v1.49.0-jammy

LABEL maintainer="Cloud Radio ALOM"
LABEL description="Automated E2E test suite with Playwright and TypeScript"

WORKDIR /tests

COPY package.json tsconfig.json playwright.config.ts ./
RUN npm install

COPY helpers ./helpers
COPY tests ./tests

ENTRYPOINT ["npx", "playwright", "test"]
