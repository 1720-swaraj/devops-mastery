FROM node:26-slim AS builder
WORKDIR /app
COPY package*.json ./
RUN npm install --omit=dev

FROM node:26-slim
RUN useradd -m -u 1006 appuser
WORKDIR /app
COPY --from=builder /app/node_modules ./node_modules
COPY server.js ./
RUN chown -R appuser:appuser /app

USER appuser
EXPOSE 3000
CMD ["node", "server.js"]
