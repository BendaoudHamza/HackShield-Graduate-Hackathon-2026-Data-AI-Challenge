package com.hackshield.vericlaim.domain;

/** Policy summary embedded in data/sample-claim/claim.json; the authoritative record is {@link Policy}. */
public record InlinePolicy(String policyId, String coverage, Integer deductibleEur) {
}
