# Aevora AI native runtime prerequisites and current blockers

Read-only reconciliation used pinned workforce architecture
`954a5c25720af01e00d3b79899d05b60e34edcc2` and the existing adapter
contract, technical assessment and acceptance scenarios. It installed
nothing and used no network, credentials, provider API or model execution.

| Candidate | Pinned architecture requirements | Local observation and remaining commissioning evidence |
| --- | --- | --- |
| Paperclip | Candidate release v2026.1106.0 observed upstream. Node.js 24.11+, pnpm 9.15+, runner on qualified x64/ARM64 with glibc 2.39+. Pin reviewed releases and dependency artefacts. Paperclip owns the company parent task and accountability. | This x86-64 local environment previously reported Node 24.22.3, pnpm 11.25.0, glibc 2.41. Paperclip was absent from inspected PATH/cache. Need authenticated identities, tested tenant isolation, role/task adapters, scoped runner and outside policy/tool enforcement. |
| Ruflo | Candidate release v3.76.0 observed upstream. Full CLI install would add hooks, MCP, configuration and a daemon. Select only reviewed, least-privilege integration and pin versions. | Ruflo and a vetted cached adapter were absent from inspected PATH/cache. Need scoped parent-to-child translation, cancellation/revocation, permission intersection, no direct model/tool bypass and bounded retries. |
| Worker/model | A separately version-pinned, cost-classified and authorized runtime with isolated workspace/tools, no unapproved provider/account access. Model must not confer authority. | Python and a Codex executable were available. No approved offline model/weights or native adapter was located in examined paths. Code and OS process checks remain local. Executable presence is not credential, adapter or runtime authorization. |

No native end-to-end verification is recorded. Production also requires
current identity and trust, signed audit/custody, independently witnessed
recovery, actual appointment of operational roles, and explicit owner
approval. Main Hub/OCC receives only existing read-only counters. Neither
the scheduler fixture nor signed test recovery grants external delivery or
company operational authority.

- [Workforce adapter contract](https://github.com/ilmi64/AI-Revenue-Division-/blob/954a5c25720af01e00d3b79899d05b60e34edcc2/organization/architecture/workforce-platform-adapter-contract.json)
- [Technical assessment](https://github.com/ilmi64/AI-Revenue-Division-/blob/954a5c25720af01e00d3b79899d05b60e34edcc2/organization/architecture/workforce-platform-current-technical-assessment.md)
- [Adapter acceptance tests](https://github.com/ilmi64/AI-Revenue-Division-/blob/954a5c25720af01e00d3b79899d05b60e34edcc2/organization/security/workforce-platform-adapter-acceptance-tests.json)

## Pinned pilot acquisition manifest

Use [revenue_native_artifacts.json](revenue_native_artifacts.json) as the
starting bill of materials. Its six entries are exact upstream archive or
weight candidates with source revisions, licenses and digest pins. The
Paperclip CLI and server are both pinned at `2026.1106.0`. Ruflo and its CLI
are both pinned at `3.79.0` for the pilot review because this is the first
release with published npm SLSA provenance. Moving from the earlier 3.76.0
architecture candidate requires compatibility review. The CPU-only llama.cpp
`b12644` build is an upstream prerelease candidate. Qwen's 1.5B Q4_K_M weight
is an Apache-2.0 smoke-test candidate for code and structured output. Its
quality and tool protocol suitability require measurement.

On November 26, 2026 the inspected Linux x86-64 host had Node 24.22.3,
pnpm 11.25.0, glibc 2.41, two CPUs available under the cgroup quota, an
8 GiB cgroup memory limit and about 7.3 GiB available storage. Begin with a
single model process and 2,048 tokens of context. Budget 8 GiB total memory
and 5 GiB free staging storage for the initial integrity and pilot review.
Confirm CPU ISA, native library resolution, actual dependency-store size,
peak RSS and task latency before scheduling two concurrent workers. The
host budget is an engineering estimate. The complete dependency tree and
native workers still need qualification.

### Separate acquisition and execution decisions

1. Approve staging the six candidate files and their license and provenance
   records from the exact manifest URLs in a restricted, clean environment.
   Compare publisher attestations to expected package names, source commits
   and CI workflow identities. A registry digest by itself checks bytes.
2. Resolve the reviewed Node lockfiles for the exact pinned graph on this
   platform. Approve and stage each transitive tarball and platform-specific
   dependency with its integrity, source, license and advisory status.
   Include any bundled PostgreSQL/runner and ACP packages used by Paperclip.
   Keep the frozen lockfile and offline store in review custody. The six
   primary artifacts do not establish a complete executable dependency set.
3. On the isolated staging host, obtain the candidate files under the
   manifest basenames. Run this verifier with a directory under company
   control. It does not unpack, install, execute or fetch anything.

   ```sh
   python operations/check_revenue_native_artifacts.py /path/to/private/staging
   ```
4. Review the candidate dependency graph, lifecycle scripts, native
   libraries and archive contents before a separate execution decision.
   Paperclip's advisory history includes inherited account connectors,
   cross-tenant key handling, approval attribution and local-server risks.
   Ruflo exposes hooks, MCP tools, memory and updater paths. Do not run its
   bootstrap or enable native plugins, connectors, self-update, memory
   federation, telemetry or external model providers as a commissioning
   shortcut. Require explicit per-process allowance for any unavoidable
   install-time script and retain its outputs and hashes.
5. Commission Paperclip as the company-local parent-task tracker, and verify
   Ruflo as a bounded worker capability under that task. Run the local model
   as inference only. Inventory an empty credential store, restrict runner
   identity, process, filesystem, IPC and outbound network privileges, bind
   worker outputs to exact scope, and require the external policy/tool
   gateways to recheck identity, cost, revocation and tool authorization.
   Prove denial of direct tools, unapproved network, reused grants, peer
   tenant access and insecure retries. If the vendor runner cannot use the
   approved local model path without an externally authenticated harness,
   keep native execution blocked and record that compatibility evidence.
6. Review native execution, QA and supervision against the pinned workforce
   acceptance cases. Operator signatures and release gates are independent
   of candidate staging, artifact checks and model results.

The shortest current service path is a fixed-scope coding review for one
owner-approved inbound opportunity. Start with the existing intake, delivery
plan, QA evidence and exact private review bundle. Commission on synthetic
inputs first, then require written customer authority and agreed scope,
price, data handling and acceptance criteria before processing customer
materials. Require an independent artifact review, owner release decision
through the authorized delivery path and lawful billing records. Do not
treat an internal ZIP acceptance, unsigned proposal or bounty eligibility as
revenue. These steps do not require a public launch or paid software, and
the current synthetic release denial stays in force.

- [Paperclip candidate release](https://github.com/paperclipai/paperclip/releases/tag/v2026.1106.0)
- [Paperclip vendor advisories](https://github.com/paperclipai/paperclip/security/advisories)
- [Ruflo signed npm release](https://github.com/ruvnet/ruflo/releases/tag/v3.79.0)
- [llama.cpp CPU release](https://github.com/ggml-org/llama.cpp/releases/tag/b12644)
- [Qwen exact weight digest and license](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/blob/f86cb2c1fa58255f8052cc32aeede1b7482d4361/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf)

The upstream Paperclip build lock `pnpm-lock.yaml` at the pinned source
commit has Git blob ID `95c28f080c25654038e6e4ed641a017835f7eea4`.
Verify the build lock against that source when reviewing the candidate.
Record a separate, platform-specific offline install lock for the actual
distribution graph, including optional dependencies needed by the chosen
runner.

The pilot manifest now pins the Paperclip and Ruflo upstream source
build locks by Git blob and SHA-256. During staging review, check the
candidate archive directory and the separately staged source lock files.

```sh
python operations/check_revenue_native_artifacts.py \
  "$candidate_archive_directory" --source-lock-directory "$source_lock_directory"
```

Archive byte matches and source build lock matches are reported separately.
The build locks cover upstream source workspaces. Commissioning still needs
the published-distribution dependency closure for the exact execution
profile and approval for any required lifecycle script. If a publisher
attestation names a different source revision from the approved manifest,
remove that archive from the candidate execution set and retain it in
restricted evidence custody. Resolve the difference against independently
approved source and build provenance before promotion.

See [the bounded CPU inference approval request](revenue_native_pilot_approval.md)
for the exact candidate setup and isolation criteria, and
[fixed-scope coding review commissioning](revenue_fixed_scope_service_commissioning.md)
for the first commercial operator workflow.

## Company-scoped offline model routing

The synthetic workforce exercises the common route selection contract
through its existing fixture mediator. The company-local task grant
names the exact task, company recipient, role, data classification,
tools, expiry and priority-ordered adapter build pins. Health is fresh
and independently supplied to the selector. Only an explicitly unavailable
route can be skipped before dispatch. A stale, missing, unpinned, paid,
networked or scope-changing candidate blocks routing. The result is a
recommendation for the company gateway and carries no execution authority.
A failure after dispatch may have side effects and must be reconciled
before any further attempt. The synthetic fixture uses its closed broker
and fixed test identity. No native credentials or provider adapters are used.

| Layer | Commissioning requirement |
| --- | --- |
| Paperclip parent task and Ruflo bounded swarm | Independently resolve Paperclip source attestation quarantine and Ruflo published closure. Authenticate the company-specific parent task and revocation before mapping child roles. |
| Claude swarms, Gemini and OpenHands | Review exact runtime builds, permissions and data flow separately. Require a qualified tenant sandbox and a route that cannot spend or require a subscription before opting in under this envelope. |
| Qwen and Llama | Qualify the existing isolated Qwen CPU pilot and retain its separate approval. Evaluate and independently pin any later Llama adapter. A fallback must have a distinct approved build pin and the same task grant. |
| AgentMemory and Langfuse | Demonstrate tenant isolation, no model-visible credentials, scoped retention and deletion, and sanitized private telemetry before enabling either. |
| Local work and OCC | The provider-free fixture remains available as a synthetic test path. The company retains operator review, private route evidence and release authority. The hub receives redacted status only. |

Use the local route-plan command to review one named task against exact
retained grant and health metadata before dispatch. The private JSON has
schema `aevora.offline-workforce-route-input.v1`, a `scope` containing
the company, recipient, task, role, classification and allowed tools,
a `grant` containing priority-ordered build pins and validity times, and
a `health` list. The grant and each observation include the exact
canonical scope SHA-256. Each observation binds one build's status,
timestamp, network setting and zero incremental cost. Keep the expected
input digest independently retained and all payloads company-private.

```sh
python operations/revenue_workforce_route_plan.py "$private_route_input" \
  --expected-sha256 "$retained_input_digest" --output "$private_route_plan"
```

The report records which pinned build was selected and which approved
candidates were explicitly unavailable before dispatch. It uses the local
clock for freshness checking and remains on HOLD. The command observes
provided metadata and does not contact an adapter. Operators still need
a separately authenticated grant, trusted time and a qualified runtime
enforcement path before dispatch. The packet can be reviewed with any
of the screened worker candidates without introducing a provider SDK.

### Authenticated parent grants and route health

For the existing local operator command's authenticated path, add the
separately retained authority file and digest:

```sh
python operations/revenue_workforce_route_plan.py "$signed_route_envelope" \
  --expected-sha256 "$retained_envelope_digest" \
  --authority "$private_current_authority" --authority-sha256 "$retained_authority_digest" \
  --output "$private_route_plan"
```

The independent identity/policy owner provisions current authority with
schema `aevora.current-workforce-route-authority.v1`, exact company
scope, epoch, validity window and role-specific public keys. Two distinct
principals supply evidence. A `workforce_parent_route` signer binds the
parent task, exact child scope, policy revision, approved build order and
grant interval. A `workforce_route_health` signer binds the complete
observation snapshot to that exact delegation. Use
`parent_route_payload` and `route_health_payload` for signing bytes.
Both signatures, current authority, zero spend, role/tool inheritance,
company/recipient, classification and expiry have to verify. The
envelope schema is `aevora.authenticated-workforce-route.v1`. It contains
the parent object, trust epoch, both proof objects and the existing
offline route input. The independent operator owns current authority
and retained pins. This file interface does not administer key custody.

The decision invokes the existing selection logic. A valid and current
observation of unavailability can select the next pinned route before
dispatch. Invalid or missing evidence returns a refusal. The private plan
also supplies a small company-scoped `council_review` projection that
omits task, build and key identifiers and denies release. It is an input
for Council review under the existing company publisher boundary. No
automatic publication, request execution, launch decision, native adapter
call or post-dispatch retry follows from selection. The unsigned local
CLI remains available for fixture review and cannot produce authenticated
Council evidence.

### Bind a worker plan to the existing sealed coding inputs

Use version `aevora.authenticated-workforce-route.v2` when a parent task
nominates a specific sealed coding fixture. Put `sealed_input` on the
signed parent with the exact `request_reference`, `bundle_sha256`,
`intake_sha256` and `scope_sha256`. The parent and observation proofs
continue to cover the existing task and preferred build order. The new
input-bound path requires the existing synthetic classification.

Pass the three private inputs to the same authenticated route command
with `--sealed-input "$sealed_zip" --intake "$intake" --scope "$scope"`.
The planner compares the exact binding against the existing sealed
custody verifier without extraction and refuses missing or substituted
inputs. A v1 envelope has no signed input binding. The resulting plan
remains HOLD with execution denied. Retain the plan and the exact sealed
bytes in company custody for a future approved qualified worker handoff.
The Council projection exposes no archive, digest or request identity.
