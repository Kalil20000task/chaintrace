require("@nomicfoundation/hardhat-toolbox");
const { subtask } = require("hardhat/config");
const { TASK_COMPILE_SOLIDITY_GET_SOLC_BUILD } = require("hardhat/builtin-tasks/task-names");

// Offline environments: USE_LOCAL_SOLC=1 compiles with the npm "solc" package instead of downloading solc.
if (process.env.USE_LOCAL_SOLC === "1") {
  subtask(TASK_COMPILE_SOLIDITY_GET_SOLC_BUILD, async (args, _hre, runSuper) => {
    const solc = require("solc");
    if (args.solcVersion === solc.version().split("+")[0]) {
      return { compilerPath: require.resolve("solc/soljson.js"), isSolcJs: true,
               version: args.solcVersion, longVersion: solc.version() };
    }
    return runSuper();
  });
}

/** @type import('hardhat/config').HardhatUserConfig */
module.exports = {
  solidity: { version: "0.8.24", settings: { optimizer: { enabled: true, runs: 200 } } },
  networks: {
    localhost: { url: process.env.RPC_URL || "http://127.0.0.1:8545" },
    // public testnet (optional): SEPOLIA_RPC_URL and DEPLOYER_KEY in the environment
    ...(process.env.SEPOLIA_RPC_URL && process.env.DEPLOYER_KEY
      ? { sepolia: { url: process.env.SEPOLIA_RPC_URL, accounts: [process.env.DEPLOYER_KEY] } }
      : {}),
  },
};
