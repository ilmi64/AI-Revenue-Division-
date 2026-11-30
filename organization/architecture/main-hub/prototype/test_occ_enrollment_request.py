"""Portable enrollment handoff between independently scoped synthetic signers."""

from dataclasses import replace
from datetime import timedelta
import json
import unittest

import test_occ_publisher_enrollment as fixtures
from occ_publisher_enrollment import (
    PublisherEnrollment, create_enrollment_request, prepare_enrollment_witness,
)


AI, TRADING, NOW = fixtures.AI, fixtures.TRADING, fixtures.NOW


class EnrollmentRequestTests(unittest.TestCase):
    def setUp(self):
        fixtures.PublisherEnrollmentTests.setUp(self)
        self.issued = NOW
        self.expires = NOW + timedelta(seconds=60)
        self.options = {
            "trust": self.trust[AI], "journal_id": self.scopes[AI][0],
            "custodian_public_key": self.approval_keys[AI],
            "expected_challenge": self.challenges[AI], "now": NOW,
        }
        self.request, binding = create_enrollment_request(
            self.trust[AI], self.scopes[AI][0], self.approval_keys[AI],
            challenge=self.challenges[AI], issued_at=self.issued, expires_at=self.expires,
        )
        self.possession = self.keys[AI].sign(binding)

    sign = fixtures.PublisherEnrollmentTests.sign
    view = fixtures.PublisherEnrollmentTests.view
    prove = fixtures.PublisherEnrollmentTests.prove
    initialize = fixtures.PublisherEnrollmentTests.initialize

    def test_portable_request_prepares_exact_witness_without_creating_authority(self):
        witness_input = prepare_enrollment_witness(self.request, self.possession, **self.options)
        self.assertFalse(self.enrollment_path.exists())
        witness = self.custodians[AI].sign(witness_input)
        proof = PublisherEnrollment(self.challenges[AI], self.issued, self.expires,
                                    self.possession, witness)
        anchor = self.initialize(enrollments={**self.proofs, AI: (self.challenges[AI], proof)})
        self.assertEqual(anchor.read(AI).count, 0)
        self.assertEqual(anchor.read(AI).witnessed_enrollment_sha256, anchor.enrollment_pins[AI])

    def test_publisher_signature_and_exact_peer_scope_are_verified_before_witness(self):
        for changes in (
            {"trust": replace(self.trust[AI], source_revision="c" * 40)},
            {"journal_id": self.scopes[TRADING][0]},
            {"custodian_public_key": self.approval_keys[TRADING]},
            {"expected_challenge": self.challenges[TRADING]},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "approved binding"):
                prepare_enrollment_witness(self.request, self.possession, **{**self.options, **changes})
        with self.assertRaisesRegex(ValueError, "possession"):
            prepare_enrollment_witness(self.request, b"x" * 64, **self.options)
        self.assertFalse(self.enrollment_path.exists())

    def test_rejects_noncanonical_duplicate_or_oversized_portable_packet(self):
        body = json.loads(self.request)
        for packet in (
            self.request + b" ",
            self.request.replace(b'"company_id":', b'"company_id":"ai_revenue","company_id":', 1),
            json.dumps({**body, "private_note": "unapproved"}).encode(),
            b" " * 2049,
            b"[]",
        ):
            with self.subTest(length=len(packet)), self.assertRaises(ValueError):
                prepare_enrollment_witness(packet, self.possession, **self.options)

    def test_expired_or_same_key_enrollment_never_prepares_witness(self):
        with self.assertRaisesRegex(ValueError, "current and independent"):
            prepare_enrollment_witness(
                self.request, self.possession, **{**self.options, "now": self.expires},
            )
        key = self.trust[AI].public_key
        request, binding = create_enrollment_request(
            self.trust[AI], self.scopes[AI][0], key, challenge=self.challenges[AI],
            issued_at=self.issued, expires_at=self.expires,
        )
        with self.assertRaisesRegex(ValueError, "current and independent"):
            prepare_enrollment_witness(
                request, self.keys[AI].sign(binding), **{**self.options, "custodian_public_key": key},
            )
