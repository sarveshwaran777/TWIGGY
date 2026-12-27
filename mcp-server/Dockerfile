FROM node:22-alpine

WORKDIR /app

COPY mcp-server/package.json mcp-server/package-lock.json* ./
RUN npm ci || npm install

COPY mcp-server/tsconfig.json ./tsconfig.json
COPY mcp-server/src ./src
RUN npm run build

ENV NODE_ENV=production
ENV MCP_PORT=8080
ENV MCP_HOST=0.0.0.0

EXPOSE 8080

CMD ["node", "dist/index.js"]
