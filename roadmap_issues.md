# Proposed roadmap issues

These issue drafts describe work a contributor can pick up independently. They record proposed work and acceptance criteria. The scenarios below are examples.

## 1. Read saved index metadata sidecars offline

A mirror operator may retain a wheel's metadata sidecar and the hash advertised by its package index while storing the full wheel elsewhere. Accept a local mapping of wheel filenames, sidecar paths and SHA-256 digests as an alternative input for a comparison.

**Acceptance criteria**

- Verify the digest over the original sidecar bytes before parsing. Identify missing sidecars, digest mismatches, and filename-to-metadata identity mismatches by filename.
- A sidecar and its matching wheel produce the same dependency findings for the same target. Exercise a corrupted sidecar and a mismatched declared version in tests.
- Show the complete offline command and label the metadata source in the report.

## 2. Merge target documents from independent CI jobs

A release matrix can already capture its environment on each runner. The artifact collector then needs to combine documents from different jobs. Add a merge command that preserves their wheel assignments and makes divergent definitions visible.

**Acceptance criteria**

- Round-trip merged configurations through the existing input reader and preserve all environment values and normalized extras.
- Deduplicate identical captures on a retried CI job. For the same target label with different wheel assignments or marker values, identify both source documents and the conflicting fields.
- Produce identical output when input document order changes. Show a matrix where two jobs target the same wheel with different environments.

## 3. Audit release inventory against a saved Simple API response

If a CI job downloads only part of a release, its comparison can miss an entire build platform. Compare the local wheel inventory to an explicitly supplied snapshot of the JSON Simple API project response.

**Acceptance criteria**

- For one selected project and version, identify missing files, unexpected files, and recorded SHA-256 mismatches. Account separately for yanked artifacts, source distributions and other versions.
- Detect duplicate filenames with conflicting digests. Use the snapshot offline and report its identity so a second run can use the same input.
- Cover a complete release, a missing platform wheel, and a snapshot containing more than one version.

## 4. Compare findings between two release attempts

A maintainer rebuilding a release candidate needs to know which target-specific differences appeared, persisted, or disappeared since the prior build. Compare two saved reports using target identity, wheel roles and normalized declarations.

**Acceptance criteria**

- A change in input order produces an empty delta. A newly omitted bound is identified with the affected target and the before-and-after declarations.
- Distinguish removed or renamed targets from resolved dependency drift. Reject report versions that the comparison cannot interpret.
- Include a machine-readable delta and a command exit status that lets CI fail specifically on new drift.

## 5. Emit SARIF results with stable finding identities

Some code-review systems accept SARIF 2.1.0 for inline triage. Add an offline exporter that carries the artifacts, target, extras and declarations associated with each finding.

**Acceptance criteria**

- Validate a report with and without findings against a pinned SARIF schema. Reference an artifact or configuration file that actually exists in the input.
- Keep fingerprints stable across input reordering and equivalent working-directory locations. Preserve distinct target-specific findings.
- Provide a sample export and a documented mapping from report categories to rule IDs and result levels.

## 6. Plan comparisons over declared optional extras

A publisher can forget to configure targets for optional features. Generate an explicit plan containing the base installation, declared extras individually, and combinations the caller chooses to test.

**Acceptance criteria**

- List which wheel declares each extra. Report declaration differences across wheels and reject an unknown requested combination member.
- Accept multi-extra combinations explicitly and deduplicate equivalent normalized names. Show the number of planned comparisons before running the plan.
- Test an extra-specific dependency that differs across wheels, a base-only control, and two names that normalize to the same extra.

## 7. Find a concrete version that distinguishes two constraints

Different constraint strings can look consequential even when they accept the same candidate versions in a release pipeline. Given an explicit local list of candidate dependency versions, show which versions satisfy one declaration and fail the other.

**Acceptance criteria**

- For `>=1,<3` versus `>=1,<2` and candidates `1.5` and `2.0`, identify `2.0` and its direction of acceptance.
- Document and test pre-release handling, wildcard and exclusion specifiers, and combined active requirements. Classify unsupported direct-reference comparisons explicitly.
- When all supplied candidates agree, qualify the finding by the tested candidate list. Record which list was used so another run can reproduce the result.

## 8. Generate marker-equivalence regression cases

Exercise the comparison engine with reproducible transformations whose expected effect is known. Generate pairs of small metadata documents along with environments that exercise the predicates.

**Acceptance criteria**

- Cover order-independent requirement lines, normalized project and extra names, permuted conjunctions, and deliberate changes to an active bound. Include targets where the changed requirement is inactive.
- Support an explicit seed, print it on failure, and save the smallest failing generated input. Keep this test generator outside runtime dependencies.
- Demonstrate that the suite detects a deliberately altered expected result. Document which transformations are guaranteed to preserve meaning.

## 9. Measure scaling with wheel count and marker diversity

An artifact collector needs to budget time and memory for a release with many builds. Prepare a reproducible scaling study that varies wheel count, distinct metadata documents, target count and active extras independently.

**Acceptance criteria**

- Publish the workload generator, fixed inputs or seeds, Python and dependency versions, and the exact commands. Label generated workloads and real release artifacts separately.
- Report repetitions, elapsed times and the method used to measure peak memory. Record unsupported measurements as unavailable on that platform.
- Verify result counts against known expected values at each scale. Report raw measurements alongside summaries so future changes can be compared.

## 10. Publish a versioned JSON Schema for downstream consumers

A release dashboard needs to validate saved reports before importing them. Define a distributable schema for the report format and document how consumers can detect accepted versions.

**Acceptance criteria**

- Validate sample clean and drift reports and a report with structural differences whose declarations agree on every supplied target. Include a failing fixture with an invalid field type and another missing a required finding detail.
- Exercise the schema against actual CLI output in a test. Provide a compatibility check that flags changes affecting consumers of earlier saved reports.
- Ship the schema in the distribution and show how a consumer can load it offline after installing the wheel.
