// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "@openzeppelin/contracts/access/Ownable.sol";

/// @title ReportRegistry - tamper-evident registry of ChainTrace risk reports
/// @notice Stores only the SHA-256 hash of each report (off-chain data storage pattern): the report itself
///         stays in the ChainTrace database, so no personal data is published on-chain.
///         Records are write-once: a hash can never be changed or deleted after it is anchored.
contract ReportRegistry is Ownable {
    struct Record {
        bytes32 reportHash;
        uint64 anchoredAt;
    }

    mapping(bytes32 => Record) private records;
    uint256 public totalAnchored;

    event ReportAnchored(bytes32 indexed reportId, bytes32 reportHash, uint64 anchoredAt);

    error AlreadyAnchored(bytes32 reportId);
    error EmptyHash();

    constructor(address initialOwner) Ownable(initialOwner) {}

    /// @notice Record the hash of a report. Only the ChainTrace service account (the owner) can write.
    function anchor(bytes32 reportId, bytes32 reportHash) external onlyOwner {
        if (reportHash == bytes32(0)) revert EmptyHash();
        if (records[reportId].anchoredAt != 0) revert AlreadyAnchored(reportId);
        uint64 nowTs = uint64(block.timestamp);
        records[reportId] = Record(reportHash, nowTs);
        totalAnchored += 1;
        emit ReportAnchored(reportId, reportHash, nowTs);
    }

    /// @notice Returns the stored hash and anchoring time (0 if the report was never anchored).
    function getRecord(bytes32 reportId) external view returns (bytes32 reportHash, uint64 anchoredAt) {
        Record memory r = records[reportId];
        return (r.reportHash, r.anchoredAt);
    }

    /// @notice True if `reportHash` matches the hash anchored for `reportId`.
    function verify(bytes32 reportId, bytes32 reportHash) external view returns (bool) {
        Record memory r = records[reportId];
        return r.anchoredAt != 0 && r.reportHash == reportHash;
    }
}
