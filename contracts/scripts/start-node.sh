#!/bin/sh
# Start the Hardhat node, wait until it answers, deploy the contract, keep the node in the foreground.
set -e
npx hardhat node --hostname 0.0.0.0 &
NODE_PID=$!
until node -e "fetch('http://127.0.0.1:8545',{method:'POST',headers:{'content-type':'application/json'},body:'{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"eth_chainId\"}'}).then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"; do
  sleep 1
done
rm -f "${DEPLOYMENT_FILE:-/deploy/localhost.json}"
DEPLOYMENT_FILE="${DEPLOYMENT_FILE:-/deploy/localhost.json}" npx hardhat run scripts/deploy.js --network localhost
wait $NODE_PID
