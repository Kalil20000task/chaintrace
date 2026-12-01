// Deploys ReportRegistry and writes {address, abi, network} to DEPLOYMENT_FILE (read by the backend).
const fs = require("fs");
const path = require("path");
const { ethers, network, artifacts } = require("hardhat");

async function main() {
  const [deployer] = await ethers.getSigners();
  const registry = await ethers.deployContract("ReportRegistry", [deployer.address]);
  await registry.waitForDeployment();
  const address = await registry.getAddress();
  const out = process.env.DEPLOYMENT_FILE || path.join(__dirname, "..", "deployments", `${network.name}.json`);
  fs.mkdirSync(path.dirname(out), { recursive: true });
  const { abi } = await artifacts.readArtifact("ReportRegistry");
  fs.writeFileSync(out, JSON.stringify({ address, abi, network: network.name, owner: deployer.address }, null, 2));
  console.log(`ReportRegistry deployed to ${address} on ${network.name} (owner ${deployer.address}) -> ${out}`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
