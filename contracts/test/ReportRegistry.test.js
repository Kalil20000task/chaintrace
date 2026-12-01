const { expect } = require("chai");
const { ethers } = require("hardhat");

const id = (n) => ethers.zeroPadValue(ethers.toBeHex(n), 32);
const hash = (text) => ethers.sha256(ethers.toUtf8Bytes(text));

describe("ReportRegistry", () => {
  let registry, owner, other;

  beforeEach(async () => {
    [owner, other] = await ethers.getSigners();
    registry = await ethers.deployContract("ReportRegistry", [owner.address]);
  });

  it("stores a report hash with its timestamp and emits an event", async () => {
    const h = hash("report-1");
    await expect(registry.anchor(id(1), h)).to.emit(registry, "ReportAnchored");
    const [stored, at] = await registry.getRecord(id(1));
    expect(stored).to.equal(h);
    expect(at).to.be.greaterThan(0n);
    expect(await registry.totalAnchored()).to.equal(1n);
  });

  it("verifies the original hash and detects a modified report", async () => {
    await registry.anchor(id(2), hash("original"));
    expect(await registry.verify(id(2), hash("original"))).to.equal(true);
    expect(await registry.verify(id(2), hash("tampered"))).to.equal(false);
  });

  it("returns empty for unknown reports", async () => {
    const [stored, at] = await registry.getRecord(id(99));
    expect(at).to.equal(0n);
    expect(stored).to.equal(ethers.ZeroHash);
    expect(await registry.verify(id(99), hash("x"))).to.equal(false);
  });

  it("is write-once: an anchored hash can never be replaced", async () => {
    await registry.anchor(id(3), hash("a"));
    await expect(registry.anchor(id(3), hash("b"))).to.be.revertedWithCustomError(registry, "AlreadyAnchored");
  });

  it("rejects an empty hash", async () => {
    await expect(registry.anchor(id(4), ethers.ZeroHash)).to.be.revertedWithCustomError(registry, "EmptyHash");
  });

  it("only the ChainTrace account (owner) can anchor", async () => {
    await expect(registry.connect(other).anchor(id(5), hash("x")))
      .to.be.revertedWithCustomError(registry, "OwnableUnauthorizedAccount");
  });
});
