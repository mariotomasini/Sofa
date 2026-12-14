FROM node:24-bookworm-slim
WORKDIR /app
# node-pty richiede il compilatore solo durante l'installazione.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates python3 make g++ \
    && npm_config_nodedir=/usr/local npm install --no-audit --no-fund @letta-ai/letta-code@0.34.98 \
    && apt-get purge -y --auto-remove python3 make g++ \
    && rm -rf /var/lib/apt/lists/* /root/.npm \
    && mkdir -p /memoria/sofa && chown node:node /memoria/sofa
COPY --chown=node:node server.mjs ./
USER node
ENV HOME=/memoria/sofa OLLAMA_BASE_URL=http://ollama:11434
CMD ["node", "server.mjs"]
