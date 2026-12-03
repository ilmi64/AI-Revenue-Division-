# Signed first-coding review handoff

This is a private follow-on to the sealed-input custody check and existing
fixed-prompt arithmetic QA. It executes no code from the candidate or the
sealed share and does not dispatch a worker. A recorded handoff remains
`HOLD`, with release denied.

For the synthetic workflow, prepare `CodingHandoffInputs` from the exact
sealed archive, intake, scope and candidate bytes. Retain the approved
archive, intake and output SHA-256 values independently. The existing
verifiers recheck these bytes from the inputs. A failed fixed-prompt QA
cannot become a signed custody record.

`handoff_claim(inputs)` identifies the exact AI Revenue request and
owner-review audience. It binds the intake, scope, sealed archive,
candidate and complete canonical private handoff digests. Under separately
administered company trust, the product-delivery reviewer
(`ar_product_delivery`) and independent engineering reviewer
(`ar_engineering_reviewer`) sign `handoff_payload(...)` for their distinct
roles and keys. Both signatures cover the same scope, nonce, trust epoch
and short validity window.

Provision a private SQLite file from `revenue_coding_handoff.sql` in a
separate directory owned by the operator with mode 0700. The single-link
regular SQLite file must be owned by that operator and use mode 0600.
Bootstrap `CodingHandoffStore(database=..., authority=..., clock=...)`
with independent current company trust and a trusted local clock. The
`record(inputs, authorization)` transaction checks active Ed25519 roles,
rejects a shared principal or key, rechecks current trust and expiry, and
persists one record per request and unique nonce. The stored record
includes the reviewed metadata, payloads and signatures, without candidate
or sealed source bytes.

`private_record(request_reference)` reads stored private evidence and its
digest. It is a historical check. It does not reissue an approval, validate
current revocation or prove independent production custody. The SQLite
fixture assumes a trusted local operator and host. Stale or rolled-back
authority and system-wide rollback need independently administered
controls. Keep all handoff records out of OCC.

The exact fixed-prompt QA and archive evidence are separately pinned. The
record does not establish input-to-output lineage, a genuine Git revision,
native execution, an actual customer's authority, or permission to run any
worker. External delivery, contact, billing and spend remain denied.
Production needs real owner scope approval, independent authenticated role
provisioning and durable external custody before any approved action.

From `operations` in the network-denied environment, use the existing
Ed25519 backend and synthetic test keys only:

```sh
python -m unittest -v test_revenue_coding_handoff test_revenue_coding_scope_custody test_review_native_coding_pilot
python -m unittest discover -v
```

## Export the private owner-review packet

Once the company has recorded and independently retained the receipt
digest, assemble the exact recorded handoff and its original pinned inputs
into one review packet. Install no worker or inference dependency for this
step. The command reads the receipt database in SQLite read-only mode and
rechecks the sealed scope and candidate before writing a deterministic ZIP
once, with mode 0600. Inputs must be owner-private. Use a fresh destination
in an owner-private mode-0700 directory.

```sh
python -m revenue_coding_review_export \
  --database "$handoff_db" --request-reference "$request_reference" \
  --receipt-sha256 "$retained_receipt_digest" \
  --bundle "$sealed_bundle" --bundle-sha256 "$retained_bundle_digest" \
  --intake "$intake" --intake-sha256 "$retained_intake_digest" \
  --scope "$scope" --candidate "$candidate" --candidate-sha256 "$retained_candidate_digest" \
  --output "$owner_review_zip"
```

The result contains the exact receipt, sealed input archive, scope and
candidate text and a manifest pinning each member. Keep the printed export
digest and the archive in Revenue custody. The export stays on HOLD. It
retains historical signatures and provides neither a current release
decision nor independently witnessed production lineage. The candidate
remains text for review.

## Read the owner checklist

The Revenue owner can turn the private ZIP and its independently retained
export and receipt digests into a private review checklist. The reader
verifies the exact canonical archive and handoff, reads members in memory,
and writes the checklist once with mode 0600. Use a new destination in a
private mode-0700 directory.

```sh
python -m revenue_coding_owner_checklist "$owner_review_zip" \
  --export-sha256 "$independently_retained_export_digest" \
  --receipt-sha256 "$independently_retained_receipt_digest" \
  --output "$private_owner_checklist"
```

The checklist surfaces the proposed quote, scope, checks and pending
decisions. It stays on HOLD. The receipt attests to historical review and
the checklist does not recheck live signer status or establish execution
lineage. Worker execution, customer contact, delivery, billing, spending
and release remain denied. Keep this checklist in Revenue custody.

The v2 checklist includes the exact candidate and sealed archive digests,
member count, synthetic fixture classification, and observed static QA
checks for the fixed prompt. This lets the owner review what was observed
separately from the proposed commercial checks, which remain unexecuted.
The workforce route envelope signs the company-local child task, role,
tools, validity window and route observation. Binding an approved
commercial scope and exact sealed input digest to a qualified-worker
grant remains a pending decision. Treat a ready route and the private
checklist as separate evidence until that binding exists.
