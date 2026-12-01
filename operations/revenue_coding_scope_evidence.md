# First coding review synthetic scope evidence

Use this follow-on to the private intake packet only for a separately approved
synthetic share. It verifies file bytes before an owner reviews the proposed
scope. A file digest match neither verifies Git history nor approves delivery.

1. Retain the exact intake SHA-256 separately from the intake and share.
2. Create a scope declaration containing `schema_version: 1`,
   `classification: AUTHORIZED_SYNTHETIC_FIXTURE`, and the identical
   `company_id`, `request_reference`, `source_revision`, `files` and
   `checks` from the intake. Put the exact declaration SHA-256 in the intake
   as `scope_sha256` before retaining the intake's own SHA-256.
3. Stage only the authorized synthetic sources in a named absolute local
   share and provision a private output directory owned by the operator with
   mode 0700. Run from `operations` in the network-denied environment:

```sh
python -m revenue_coding_scope_evidence /absolute/private/intake.json \
  --scope /absolute/private/scope.json \
  --expected-intake-sha256 'retained-exact-intake-digest' \
  --synthetic-share /absolute/authorized/synthetic-share \
  --output /absolute/private/scope-evidence.json
```

The verifier checks the intake and declaration before opening the share. It
opens only declared relative files through the supplied share descriptor,
rejects symlinks, hardlinks and nonregular files, and hashes at most 256 KiB
per source. It does not scan for additional files or read a Git repository.
The evidence records names, sizes and digests, with the declared revision and
check labels explicitly unverified and unexecuted. It does not include
source contents.

The output is private and created exclusively with mode 0600. Standard
output contains its SHA-256 only. Retain it under company authority. The
owner still needs to verify the inbound authorization, data scope, source
revision, worker/check plan and independent QA. Separate real delivery and
billing approvals remain required. The receipt remains `HOLD` and grants
no worker execution, contact, delivery, spend or billing. Verification
covers bytes observed in this run. Storage custody and the actual state of
the share after readback are separate checks.

```sh
python -m unittest -v test_revenue_coding_scope_evidence test_revenue_coding_review_packet
python -m unittest discover -v
```

### Retain exact verified input bytes

Add `--sealed-input-zip` and choose a fresh private `--output` path to
retain the same bytes the verifier hashed. The ZIP contains the original
`scope-evidence.json` and only the pinned members under `inputs/`.
It is written once with mode 0600. Independently retain its emitted
SHA-256 and verify that digest before reuse. Keeping the verified bytes
in this bundle avoids reopening a mutable share for later review.

The bundle is company-private synthetic material. All embedded scope
status and permissions remain on HOLD. This command does not execute
files, validate an actual Git revision or approve a worker.

## Recheck sealed inputs at private QA handoff

Retain the exact sealed ZIP digest separately from the staged ZIP. Recheck it
with the original intake, its separately retained digest, and its scope
declaration before use:

```sh
python -m revenue_coding_scope_custody /absolute/private/sealed-inputs.zip \
  --expected-bundle-sha256 "$retained_bundle_sha256" \
  --intake /absolute/private/intake.json \
  --expected-intake-sha256 "$retained_intake_sha256" \
  --scope /absolute/private/scope.json \
  --output /absolute/private/verified-custody.json
```

Verification requires an owner-only mode 0600 archive and checks both the
bounded exact archive and intake first. It requires
the closed list and order of stored members, exact scope evidence and source
hashes, and byte equality with canonical private packaging. No file is
extracted and the share is not reopened. Only private custody metadata is
written, with mode 0600 and exclusive creation.

To include the existing fixed synthetic coding-prompt QA in the same
private handoff, also supply `--candidate /absolute/private/candidate.py`
and `--expected-output-sha256 "$retained_candidate_sha256"`. The reviewer
checks the fixed arithmetic grammar without executing the candidate.
A candidate held by this fixed QA still produces a private HOLD handoff
and exits 3. Custody or input refusal exits 2 without creating output.

The combined handoff records two separately pinned checks. It does not
prove the candidate was generated from the sealed input, authenticate the
declared Git revision, or authorize execution. The overall record stays
HOLD with delivery denied. Owner authorization and independent QA remain
required for any further action.

```sh
python -m unittest -v test_revenue_coding_scope_custody test_revenue_coding_scope_evidence test_review_native_coding_pilot
```
