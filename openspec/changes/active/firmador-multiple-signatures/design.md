# Design: Firmador multi-signature

## Existing flow
Browser -> POST /api/firmador/firmar/ -> validate PDF and certificate -> create FirmadorDocumento -> pyHanko signature -> optional storage -> binary PDF response.

## Proposed contracts
1. Batch signing accepts a bounded list of PDFs with the same authenticated signer and certificate. Each document receives its own PDF signature and independent result; partial failures are reported without re-submitting successful files.
2. Multiple signers use a persisted signing workflow, explicit signer assignment and per-signer authentication. Each signer supplies only their own certificate and signs the latest revision in sequence. No private key is shared among signers.
3. Repeated signatures by one signer create unique signature fields through incremental updates. The final PDF retains every prior signature and exposes a count and per-signature validation result.
4. Uploaded PDFs and intermediate revisions remain private to authorized workflow participants. The final download exposes the signed version only after the workflow is complete.
5. Signature profiles are described by format and appearance separately. A visible QR or text stamp does not alone establish validity or trust.
6. Signature compatibility is verified against pyHanko validation, PDF signature metadata, and FirmaEC or the specific rejecting portal using a non-sensitive test document.

## Invariants
- Multiple documents use sequential requests to the existing single-document API, capped at 10 in the UI. Each result can be downloaded independently. This is not a server-side batch transaction.
- Optional `signature_placements` on `POST /api/firmador/firmar/` is a JSON array of 2 to 5 `{page,x,y,width,height}` entries. The same authenticated signer applies each signature in an incremental revision. Omitting it preserves the existing request behavior.
- The record retains original and final SHA-256 hashes. `X-Firmador-Signature-Count` reports the number applied. The monthly limit remains document-based, so repeated signatures count as one document. Review this billing rule before changing plan language.
- Failed document records (`ERROR`) do not consume the monthly document allowance. Deleted or expired documents that were successfully signed still count for that month.
- Browser batch results stay in memory until navigating away or resetting; ten 25 MB PDFs can use substantial memory. Streaming or ZIP download is a future improvement.
- Multiple distinct signers use a manual handoff in this slice: each person enters their own account, uploads the latest signed PDF, signs with their own certificate, downloads and passes that PDF to the next signer. The server refuses to append to a PDF with existing signatures whose integrity it cannot confirm. No server-managed invitations, order, privacy or delivery is claimed.
- New signatures use the PAdES `/ETSI.CAdES.detached` PDF subfilter. This is verified by the synthetic PDF test. It does not establish a government portal's acceptance, certificate trust, revocation or long-term validation.
- The validation response reports the embedded PDF subfilter per signature. The UI distinguishes integrity of every signature, OF1 hash registration and locally established certificate trust.
- Never overwrite signed bytes; append an incremental PDF revision.
- Preserve signer identity and certificate fingerprint for each signature.
- Do not count a failed attempt as a successful signature.
- Enforce file, batch, storage and monthly limits before processing.
- Do not silently replace a signed document after any signer has signed.
- Return explicit pending, complete and failed statuses.

## Verification gates
- Synthetic PKCS#12 fixtures only; no production certificate passwords in tests.
- One, two and three signatures on a PDF; verify signature count and intact byte ranges.
- Two different signers; enforce order and reject access by unrelated users.
- Batch with partial failure; successful results remain discoverable.
- Independent validation report with exact portal message retained as evidence.
