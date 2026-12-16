# Tasks

## Discovery
- [x] Trace Firmador UI, API, PDF signing, storage, validation and limits.
- [x] Identify that batch and multi-signer UI modes are disabled.
- [x] Identify that the current PDF subfilter is implicit and trust roots are not configured for Ecuador.
- [ ] Obtain a rejected test PDF and exact third-party portal result.
- [x] Record multi-signer and repeat-signature product decisions (11 Dec 2026).

## Implementation
- [x] Define bounded batch behavior: up to 10 PDFs, sequential existing API requests, one result per document and no automatic retry of successes.
- [x] Implement multi-document UI with progress and individual result download.
- [x] Implement repeat-signature incremental PDF flow and UI placements (2 to 5).
- [x] Enable manual sequential signing by separate authenticated users and certificates; verify prior-signature integrity before appending.
- [ ] Implement server-managed signer invitation, turn order, permissions, private intermediate PDF and audit workflow.
- [x] Clarify appearance labels: the visible stamp is not an assurance level.
- [x] Add a checked-by-default visible-date option to Firmador and pass it through both frontends to the PDF signer.
- [x] Add synthetic PDF regression test for two repeated signatures plus a distinct third signer, integrity, field count and PAdES subfilter.
- [ ] Verify trust, revocation, long-term validation and compatibility with an independent portal using a non-sensitive PDF.
- [x] Review source-level app and Firmador UI flows and document prioritized improvements.

## Release
- [x] Run synthetic backend signing test and production builds for both fronts. No authenticated browser or staging test has been run.
- [ ] Test on staging with synthetic certificates and PDFs.
- [ ] Verify independent validator result.
- [ ] Publish backend before enabling new frontend controls.
- [ ] Verify production without using real customer documents for testing.
