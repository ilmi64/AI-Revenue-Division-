"""Synthetic Ed25519 fixtures for the private coding handoff custody seam."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import unittest

from evidence_verifier import VerificationBlocked
from revenue_coding_handoff import (
    CodingHandoffAuthorization, CodingHandoffInputs, CodingHandoffStore, ReviewSignature,
    handoff_claim, handoff_payload,
)
from revenue_coding_scope_evidence import seal_coding_scope
from revenue_fixture_reservation_recovery import CurrentRecoveryTrust
from signed_audit_continuity import ContinuityKey
import test_revenue_coding_scope_evidence as fixtures

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None


def sha(data):
    return sha256(data).hexdigest()


class SyntheticCurrentAuthority:
    def __init__(self, current):
        self.snapshot = current

    def current(self, company_id):
        if company_id != "ai_revenue":
            raise OSError("unexpected fixture trust partition")
        return self.snapshot


@unittest.skipIf(Ed25519PrivateKey is None, "Ed25519 fixture unavailable")
class CodingHandoffTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.CodingScopeEvidenceTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.path = self.fixture.root / "handoff.sqlite"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(Path(__file__).with_name("revenue_coding_handoff.sql").read_text())
        self.path.chmod(0o600)
        self.signers = {
            "intake": ("ar_product_delivery", Ed25519PrivateKey.from_private_bytes(b"i" * 32)),
            "qa": ("ar_engineering_reviewer", Ed25519PrivateKey.from_private_bytes(b"q" * 32)),
        }
        keys = {
            signer: ContinuityKey("ai_revenue", "fixture-" + signer, role,
                                  private.public_key().public_bytes_raw(), 150)
            for signer, (role, private) in self.signers.items()
        }
        self.authority = SyntheticCurrentAuthority(CurrentRecoveryTrust("ai_revenue", 2, 95, 150, keys))
        self.inputs = self.prepare_inputs()

    def store(self, *, authority=..., clock=None):
        return CodingHandoffStore(
            database=self.path, authority=self.authority if authority is ... else authority,
            clock=clock if clock is not None else lambda: 100,
        )

    def prepare_inputs(self):
        intake, scope, pin = self.fixture.inputs()
        bundle = seal_coding_scope(intake, scope, expected_intake_sha256=pin, synthetic_share=self.fixture.share)
        candidate = b"def add(left, right):\n    return left + right\n"
        return CodingHandoffInputs(bundle, intake, scope, candidate, sha(bundle), pin, sha(candidate))

    def sign(self, claim=None, **changes):
        claim = handoff_claim(self.inputs) if claim is None else claim
        auth = CodingHandoffAuthorization(
            claim, 2, 100, 125, "first-private-review",
            ReviewSignature("intake", b""), ReviewSignature("qa", b""),
        )
        auth = replace(auth, **changes)
        review = []
        for key_id, (role, key) in self.signers.items():
            review.append(ReviewSignature(key_id, key.sign(handoff_payload(auth, role, key_id))))
        return replace(auth, intake_review=review[0], independent_qa=review[1])

    def test_exact_dual_review_records_private_hold_and_original_proofs(self):
        auth = self.sign()
        recorded = self.store().record(self.inputs, auth)
        record = json.loads(recorded)
        self.assertEqual(self.store(authority=None).private_record(auth.claim.request_reference), recorded)
        self.assertEqual(record["status"], "HOLD")
        self.assertEqual(record["claim"]["handoff_sha256"], auth.claim.handoff_sha256)
        self.assertTrue(record["review_evidence_recorded"])
        self.assertEqual([review["payload"]["role"] for review in record["signed_reviews"]],
                         ["ar_product_delivery", "ar_engineering_reviewer"])
        self.assertIs(record["private_handoff"]["input_to_output_lineage_verified"], False)
        self.assertIs(record["private_handoff"]["fixed_prompt_qa"]["candidate_executed"], False)
        self.assertIs(record["release_authorized"], False)
        self.assertIs(record["billing_authorized"], False)
        self.assertNotIn(self.inputs.candidate, recorded)

    def test_altered_exact_bytes_wrong_claim_or_failed_qa_cannot_record(self):
        auth = self.sign()
        with self.assertRaisesRegex(ValueError, "retained digest"):
            self.store().record(replace(self.inputs, bundle=self.inputs.bundle + b"extra"), auth)
        for field, value in (("company_id", "trading_technology"), ("handoff_sha256", "0" * 64),
                             ("audience", "shared_research"), ("output_sha256", "0" * 64)):
            with self.subTest(field=field), self.assertRaisesRegex(VerificationBlocked, "claim_mismatch"):
                wrong = self.sign(replace(auth.claim, **{field: value}))
                self.store().record(self.inputs, wrong)
        false_answer = self.inputs.candidate.replace(b"left + right", b"left - right")
        bad = replace(self.inputs, candidate=false_answer, expected_output_sha256=sha(false_answer))
        with self.assertRaisesRegex(VerificationBlocked, "qa_or_scope_held"):
            self.store().record(bad, auth)

    def test_missing_stale_wrong_revoked_or_collapsed_roles_fail(self):
        auth = self.sign()
        original = self.authority.snapshot
        with self.assertRaisesRegex(VerificationBlocked, "authority_unavailable"):
            self.store(authority=None).record(self.inputs, auth)
        for change, reason in (
            ({"trust_epoch": 3}, "trust_stale"), ({"expires_at": 100}, "trust_stale"),
            ({"company_id": "trading_technology"}, "trust_stale"),
            ({"keys": {**original.keys, "qa": replace(original.keys["qa"], revoked=True)}}, "signer_untrusted"),
            ({"keys": {**original.keys, "qa": replace(original.keys["qa"], purpose="ar_cto")}}, "signer_untrusted"),
            ({"keys": {**original.keys, "qa": replace(original.keys["qa"], principal_id="fixture-intake")}},
             "roles_not_independent"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(VerificationBlocked, reason):
                self.authority.snapshot = replace(original, **change)
                self.store().record(self.inputs, auth)

    def test_one_record_per_request_and_same_nonce_cannot_be_reused(self):
        auth = self.sign()

        def attempt(item):
            try:
                return json.loads(self.store().record(self.inputs, item))["release_authorized"]
            except VerificationBlocked as error:
                return str(error)

        with ThreadPoolExecutor(max_workers=2) as group:
            race = tuple(group.map(attempt, (auth, self.sign(nonce="second-review"))))
        self.assertCountEqual(race, (False, "coding_handoff_already_recorded"))
        self.fixture.request["request_reference"] = "another-private-request"
        other = self.prepare_inputs()
        with closing(sqlite3.connect(self.path)) as db:
            consumed = db.execute("SELECT nonce FROM coding_handoff_receipt").fetchone()[0]
        with self.assertRaisesRegex(VerificationBlocked, "already_recorded"):
            self.store().record(other, self.sign(handoff_claim(other), nonce=consumed))

    def test_epoch_changes_expiry_and_compare_and_set_deny_commit(self):
        auth = self.sign()
        current = self.authority.snapshot
        observation = iter((current, replace(current, trust_epoch=3)))
        original = self.authority.current
        self.authority.current = lambda company_id: next(observation)
        try:
            with self.assertRaisesRegex(VerificationBlocked, "authority_changed"):
                self.store().record(self.inputs, auth)
        finally:
            self.authority.current = original
        ticks = iter((100, 125))
        with self.assertRaisesRegex(VerificationBlocked, "expired_before_record"):
            self.store(clock=lambda: next(ticks)).record(self.inputs, auth)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TRIGGER corrupt_handoff AFTER INSERT ON coding_handoff_receipt BEGIN "
                "UPDATE coding_handoff_receipt SET evidence=x'7B7D' WHERE request_reference=new.request_reference; END"
            )
        with self.assertRaisesRegex(VerificationBlocked, "record_changed"):
            self.store().record(self.inputs, auth)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM coding_handoff_receipt").fetchone()[0], 0)
            db.execute("DROP TRIGGER corrupt_handoff")
        self.assertFalse(json.loads(self.store().record(self.inputs, auth))["release_authorized"])


    def test_shared_database_is_refused_without_recording(self):
        auth = self.sign()
        self.path.chmod(0o644)
        with self.assertRaisesRegex(VerificationBlocked, "store_not_private"):
            self.store().record(self.inputs, auth)
        self.path.chmod(0o600)
        with self.assertRaisesRegex(VerificationBlocked, "record_unavailable"):
            self.store().private_record(auth.claim.request_reference)
