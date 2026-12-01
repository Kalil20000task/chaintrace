# Local Ethereum node (Hardhat) that deploys ReportRegistry on start and shares the address with the backend.
FROM node:20-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY hardhat.config.js ./
COPY contracts ./contracts
COPY scripts ./scripts
RUN npx hardhat compile
EXPOSE 8545
CMD ["sh", "scripts/start-node.sh"]
