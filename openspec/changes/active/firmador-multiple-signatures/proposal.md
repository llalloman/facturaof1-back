# Proposal: Firmador multi-document and multi-signature signing

## Problem
The current signing endpoint accepts one PDF and one PKCS#12 certificate. The UI shows batch and multi-signer options as disabled. The three labels SIMPLE, QR and AVANZADA currently select appearance; they do not express distinct cryptographic assurance levels. A reported third-party portal rejection has not yet been reproduced with the affected PDF.

## Goal
Enable multiple PDF signing, sequential signing by distinct signers, and repeated signatures by one signer while preserving all existing PDF signatures and recording identity, consent, result and validation evidence.

## Scope
- Contract and limits for batches of PDFs.
- Incremental PDF updates and distinct signature fields for each signature.
- Signer ownership, invitation and access rules for shared workflows.
- PDF signature format, validation and compatibility evidence.
- Firmador UI and cross-product UI review.

## Current evidence
- POST /api/firmador/firmar/ accepts one PDF and one certificate.
- pyHanko 0.21.0 signs the PDF through an incremental writer; subfilter is not explicit.
- /api/firmador/validar/ reports integrity, validity and trust separately.
- The monthly quota counts document records rather than signature operations.
- No affected PDF, target portal result or independent validator output has been supplied.
- A synthetic PDF with two signatures by one certificate and a third by a different certificate kept all three signatures intact under pyHanko. The test certificates are self-signed, so trust is intentionally not established.

## Product decisions (11 Dec 2026)
- Each signer enters with their own account and certificate and signs in turn.
- Repeated signatures by one person are independent cryptographic signatures, each with its own PDF field.
- The rejecting government portal and exact error are unknown; acceptance cannot yet be claimed.

## Visible date choice (16 Dec 2026)
- In Firmador, the date in a visible PDF signature is selected by a checked-by-default option.
- When unchecked, the visible stamp omits the date line in both QR and data appearances, including repeated signatures. The cryptographic signing time remains part of the signed PDF.
- Existing API clients that omit `show_date` retain the prior visible-date behavior.

## Out of scope until evidence
- Claiming that a third-party portal accepts the output without a tested file and validator report.
- Reusing another person's certificate or sharing private key passwords.
