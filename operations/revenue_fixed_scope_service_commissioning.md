# First fixed-scope coding review commissioning

Limit the first real opportunity to one independently authorized inbound
request for review of a small code change. Prepare the offer and intake
privately. Quote one deliverable consisting of a human-reviewed patch
proposal, test evidence and explicit scope exclusions. Keep the service
out of live customer repositories and production accounts until the
owner approves that access and a data custody plan. Record zero upfront
cost and retain a separate billing approval.

| Step | Commissioning evidence required |
|---|---|
| Intake | Owner independently verifies customer identity, legal authority over the input, boundaries, recipient, fixed price and acceptance criteria. Retain the exact signed scope and input revision privately. The current scheduling fixture uses only synthetic requests. |
| Plan and delegate | Require one approved repository revision and a list of allowed files and tests. Use one authenticated company worker with local read access to the approved inputs and writes in a disposable workspace. Deny credentials, network, arbitrary customer scripts and work outside the statement of work. |
| Verify | Run approved deterministic checks under the isolated test boundary. Record input, command, toolchain, result, output digest and refusal reasons. An independent QA reviewer verifies scope and correctness and attests to the exact artifact. |
| Package | Recheck exact reviewed bytes through internal bundle acceptance. Keep customer material, pricing, review receipts and code private. Use the existing redacted OCC statuses for executive review. |
| Release and bill | Require Revenue owner approval of the exact artifact, recipient, delivery channel and amount. Retain a valid delivery-gate decision, a customer acceptance record and lawful invoice authorization. The current fixture remains on hold with delivery denied. |

Use the existing coding fixture end to end to rehearse these operator
steps. Native worker commissioning, customer contact, customer data
handling, live release and invoicing each need their own evidence and
authority. [Existing internal review workflow](revenue_bundle_acceptance.md)

## Prepare the exact private intake review

Use the local metadata preflight before any worker, Paperclip, Ruflo
or model dispatch. It runs without a provider account. Record
`schema_version: 1`, `company_id: ai_revenue`, a private
`request_reference`, `source_revision`, a signed-scope document's
`scope_sha256`, one to eight relative `files` with each file's
`path` and `sha256`, and one to eight plain `checks` labels. Supply
a positive `quote_cad_cents` and zero `upfront_cost_cad_cents`.
Keep this metadata and the originals in Revenue custody. The owner
retains the exact intake digest through the independent review channel.

```sh
python operations/revenue_coding_review_packet.py "$private_intake" \
  --expected-intake-sha256 "$owner_retained_digest" \
  --output "$private_review_directory/first-coding-review.json"
```

The directory must belong to the operator and use mode 0700. The packet
is written once with mode 0600. It carries a HOLD and contains private
scope and price metadata. Keep it out of OCC. The preflight checks the
input metadata against its retained digest. It leaves verification of
inbound authority, source files, signed scope, approved check commands,
worker identity, independent QA, delivery and billing to the existing
owner workflow. A model outage has no bearing on this metadata step.

## Review the proposed commercial terms

Before authorizing a worker, prepare a private terms JSON with schema
`aevora.first-coding-proposed-terms.v1`, `company_id` of `ai_revenue`,
the same `request_reference` as the intake, a `deliverable` of
`human_reviewed_patch_proposal_with_test_evidence`, an
`acceptance_criteria` object with one short expected outcome per
intake check label, and a nonempty `exclusions` list. These are
review descriptions. The tool never interprets them as commands.

Set the proposed intake's `scope_sha256` to the exact proposed terms
digest. The owner retains both digests independently. From `operations`
use a new destination inside the private mode-0700 review directory.

```sh
python -m revenue_coding_terms_review --intake "$private_intake" \
  --terms "$proposed_terms_json" --intake-sha256 "$retained_intake_digest" \
  --terms-sha256 "$retained_terms_digest" --output "$private_terms_review"
```

Use the result to compare the scoped files, declared revision, fixed
CAD quote, zero upfront cost, expected outcomes and exclusions. It
remains on HOLD in Revenue custody. Before work, the owner must
authenticate inbound authority and signed scope, verify the approved
revision and inputs, and approve the exact worker and check commands.
When signed scope bytes change, rebuild and independently retain the
new intake and scope digests. The proposed terms packet grants no
external or execution authority.

For the sealed-input workforce rehearsal, use
`aevora.first-coding-proposed-terms.v2` with `scope_sha256` in the terms
document and pass `--scope "$synthetic_scope_declaration"`. Keep the exact
scope declaration digest in the intake. Retain the separate exact terms
digest for `--terms-sha256`. The same intake and declaration can now go to
the existing sealed-input route plan. Both reports stay on HOLD. This
option verifies the existing synthetic scope shape and leaves real scope
signoff and worker qualification with the existing owners.
