FROM node:24-bookworm-slim
WORKDIR /app
COPY package*.json ./
RUN npm ci && chown node:node node_modules
COPY --chown=node:node . .
USER node
CMD ["npm","run","dev","--","--host","0.0.0.0"]
