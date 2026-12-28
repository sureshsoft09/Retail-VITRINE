"""Real Cryptographic AP2 Mandate Handler & Merchant Detached-JWS Signer.

Implements the official Google AP2 specification using:
- jwcrypto EC P-256 (ES256) JWK + Detached JWS (`header..signature`) for merchant checkout price locks
- ap2.sdk.mandate.MandateClient (`dc+sd-jwt`) for buyer-signed CheckoutMandate & PaymentMandate
- Cryptographic scope binding (SHA-256 checkout_hash + exact minor-unit total) & nonce anti-replay
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional, Tuple

from jwcrypto.jwk import JWK
from jwcrypto.jws import JWS
from ap2.sdk.mandate import MandateClient
from ap2.sdk.utils import b64url_decode, b64url_encode, compute_sha256_b64url
from ap2.sdk.generated.checkout_mandate import CheckoutMandate
from ap2.sdk.generated.payment_mandate import PaymentMandate
from ap2.sdk.generated.types.amount import Amount
from ap2.sdk.generated.types.merchant import Merchant
from ap2.sdk.generated.types.payment_instrument import PaymentInstrument


def canonical_checkout_json(checkout: Dict[str, Any]) -> str:
    """Canonical deterministic JSON serialization excluding the `ap2` signature wrapper."""
    payload = {k: v for k, v in checkout.items() if k != "ap2"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class MerchantAP2Signer:
    """Merchant-side EC P-256 signer and buyer SD-JWT mandate verifier."""

    def __init__(self, kid: str = "vitrine-merchant-es256"):
        self.key = JWK.generate(kty="EC", crv="P-256", kid=kid, use="sig", alg="ES256")
        self.public_key: Dict[str, Any] = json.loads(self.key.export_public())
        self.mandate_client = MandateClient()
        self.checkout_jwts: Dict[str, str] = {}
        self.redeemed_checkout_hashes: set[str] = set()
        self.redeemed_idempotency_keys: set[str] = set()

    def sign_checkout(self, session: Dict[str, Any]) -> str:
        """Signs a UCP Checkout dict with a detached ES256 JWS (`header..signature`) and stores the full JWT."""
        canonical = canonical_checkout_json(session)
        jws = JWS(canonical.encode("utf-8"))
        jws.add_signature(
            self.key,
            alg="ES256",
            protected=json.dumps({"alg": "ES256", "kid": self.key.kid}),
        )
        checkout_jwt = jws.serialize(compact=True)
        header, _, sig = checkout_jwt.split(".")
        session["ap2"] = {"merchant_authorization": f"{header}..{sig}"}
        self.checkout_jwts[session["id"]] = checkout_jwt
        return checkout_jwt

    def verify_buyer_mandates(
        self,
        checkout_id: str,
        session: Dict[str, Any],
        checkout_mandate_sdjwt: str,
        payment_mandate_sdjwt: str,
        platform_public_jwk: Dict[str, Any],
        idempotency_key: Optional[str] = None,
    ) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """Cryptographically verifies CheckoutMandate & PaymentMandate SD-JWTs, scope binding, and replay."""
        stored_jwt = self.checkout_jwts.get(checkout_id)
        if not stored_jwt:
            return False, "checkout_jwt_not_found", {}

        expected_hash = compute_sha256_b64url(stored_jwt)

        # 1. Anti-replay check (checkout_hash & idempotency-key)
        if expected_hash in self.redeemed_checkout_hashes:
            return False, "mandate_nonce_replay: checkout_hash already redeemed", {"checkout_hash": expected_hash}
        if idempotency_key and idempotency_key in self.redeemed_idempotency_keys:
            return False, "mandate_nonce_replay: idempotency_key already redeemed", {"idempotency_key": idempotency_key}

        # 2. Cryptographic SD-JWT signature verification via ap2.sdk.MandateClient
        try:
            platform_key = JWK(**platform_public_jwk)
            cm = self.mandate_client.verify(
                checkout_mandate_sdjwt, platform_key, payload_type=CheckoutMandate
            ).mandate_payload
            pm = self.mandate_client.verify(
                payment_mandate_sdjwt, platform_key, payload_type=PaymentMandate
            ).mandate_payload
        except Exception as e:
            return False, f"mandate_invalid_signature: {e}", {"checkout_hash": expected_hash}

        # 3. Scope binding: exact merchant-signed checkout JWT, SHA-256 hash, and minor-unit total amount
        expected_total = next(t["amount"] for t in session["totals"] if t["type"] == "total")
        if (
            cm.checkout_jwt != stored_jwt
            or cm.checkout_hash != expected_hash
            or pm.transaction_id != expected_hash
            or pm.payment_amount.amount != expected_total
        ):
            return (
                False,
                (
                    f"mandate_scope_mismatch: expected amount={expected_total}, hash={expected_hash[:12]}...; "
                    f"got amount={pm.payment_amount.amount}, tx={pm.transaction_id[:12]}..."
                ),
                {
                    "expected_total": expected_total,
                    "observed_total": pm.payment_amount.amount,
                    "expected_hash": expected_hash,
                    "observed_hash": cm.checkout_hash,
                },
            )

        # Mark redeemed to prevent future replay attacks
        self.redeemed_checkout_hashes.add(expected_hash)
        if idempotency_key:
            self.redeemed_idempotency_keys.add(idempotency_key)

        return True, None, {
            "checkout_hash": expected_hash,
            "verified_total_minor": expected_total,
            "currency": pm.payment_amount.currency,
            "payee": pm.payee.name,
            "instrument_id": pm.payment_instrument.id,
        }


class AP2Handler:
    """Buyer-side Mock Wallet & AP2 Mandate Signer (verifies merchant JWS, signs buyer SD-JWTs)."""

    def __init__(self, kid: str = "vitrine-shopper-wallet-es256"):
        self.key = JWK.generate(kty="EC", crv="P-256", kid=kid, use="sig", alg="ES256")
        self.public_key: Dict[str, Any] = json.loads(self.key.export_public())
        self.mandates = MandateClient()

    def verify_merchant_authorization(
        self, checkout: Dict[str, Any], merchant_keys: List[Dict[str, Any]]
    ) -> Optional[str]:
        """Verifies the merchant's detached ES256 JWS price guarantee on a UCP Checkout."""
        signature = checkout.get("ap2", {}).get("merchant_authorization")
        if not signature or ".." not in signature:
            return None
        header, _, sig = signature.split(".")
        canonical = canonical_checkout_json(checkout)
        checkout_jwt = f"{header}.{b64url_encode(canonical.encode('utf-8'))}.{sig}"

        try:
            kid = json.loads(b64url_decode(header))["kid"]
            key_dict = next((k for k in merchant_keys if k.get("kid") == kid), None)
            if not key_dict:
                return None
            jws = JWS()
            jws.deserialize(checkout_jwt)
            jws.verify(JWK(**key_dict))
        except Exception:
            return None
        return checkout_jwt

    def create_mandates(
        self,
        checkout: Dict[str, Any],
        checkout_jwt: str,
        merchant_name: str,
        instrument_id: str = "vitrine_wallet_card_1",
        instrument_description: str = "VITRINE Mock Wallet (Biometric Passkey)",
        tamper_amount_minor: Optional[int] = None,
        use_forged_key: bool = False,
    ) -> Tuple[str, str, str]:
        """Creates and signs SD-JWT CheckoutMandate and PaymentMandate bound to checkout_hash."""
        checkout_hash = compute_sha256_b64url(checkout_jwt)
        total = next(t["amount"] for t in checkout["totals"] if t["type"] == "total")
        billed_amount = tamper_amount_minor if tamper_amount_minor is not None else total
        now = int(time.time())

        checkout_mandate = CheckoutMandate(
            checkout_jwt=checkout_jwt,
            checkout_hash=checkout_hash,
            iat=now,
            exp=now + 600,
        )
        payment_mandate = PaymentMandate(
            transaction_id=checkout_hash,
            payee=Merchant(id=merchant_name, name=merchant_name),
            payment_amount=Amount(amount=billed_amount, currency=checkout["currency"]),
            payment_instrument=PaymentInstrument(
                id=instrument_id, type="card", description=instrument_description
            ),
            iat=now,
            exp=now + 600,
        )

        signing_key = JWK.generate(kty="EC", crv="P-256", kid="forged-rogue-key") if use_forged_key else self.key
        cm_token = self.mandates.create(payloads=[checkout_mandate], issuer_key=signing_key)
        pm_token = self.mandates.create(payloads=[payment_mandate], issuer_key=signing_key)
        return cm_token, pm_token, checkout_hash
