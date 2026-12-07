#!/usr/bin/env python3
"""Generate test_vectors.json for the PWLR reference model.

Every expected result below is written by hand from the specification in
bip-pwlr.md. reference.py then checks that the model agrees with them.
"""

import json
import os

BTC = 100_000_000
H_SUNSET = 1_000_000          # placeholder sunset height used by the vectors
GRACE = 262_800
H_REDEEM = H_SUNSET + GRACE
HEIGHT = H_REDEEM + 10         # a height at which every legacy output is redeemable
IN_GRACE = H_SUNSET + 10       # a height in the grace period: only P2PK is redeemable
SUBSIDY = (50 * BTC) >> (HEIGHT // 210_000)

# Example scripts (hex).
P2PKH = "76a914" + "11" * 20 + "88ac"                      # a legacy output
P2PKH_OTHER = "76a914" + "22" * 20 + "88ac"
P2PK = "21" + "02" + "33" * 32 + "ac"                        # compressed-key P2PK
P2PK_UNCOMPRESSED = "41" + "04" + "44" * 64 + "ac"
TAPROOT = "5120" + "55" * 32
PQ_POOL = "5320" + "aa" * 32                               # placeholder post-quantum output
PQ_OTHER = "5320" + "bb" * 32
WITNESS_COMMITMENT = "6a24aa21a9ed" + "00" * 32            # coinbase witness commitment


def commitment(payee_hex):
    n = len(payee_hex) // 2
    return "6a" + f"{n:02x}" + payee_hex


def coin(value, script=P2PKH):
    return {"value": value, "script": script}


def txin(script_valid=True, sighash_types=(1,), sunset_valid=False, taproot=False):
    result = {"script_valid": script_valid, "sunset_valid": sunset_valid,
              "sighash_types": list(sighash_types)}
    if taproot:
        result["taproot"] = True
    return result


def out(value, script):
    return {"value": value, "script": script}


def tx(spent, outputs, inputs=None):
    return {"spent": spent, "inputs": inputs or [txin() for _ in spent], "outputs": outputs}


def partial(v_in, v_out, payee=PQ_POOL, script=P2PKH, **kw):
    return tx([coin(v_in, script)], [out(v_out, script), out(0, commitment(payee))], **kw)


def full(v_in, payee=PQ_POOL, script=P2PKH):
    return tx([coin(v_in, script)], [out(0, commitment(payee))])


def sunset_valid_spend(v_in, script=P2PKH):
    return tx([coin(v_in, script)], [out(v_in - 1000, PQ_OTHER)],
              inputs=[txin(sunset_valid=True)])


def sunset_valid_redemption_shaped_spend(v_in, script=P2PKH):
    return tx([coin(v_in, script)], [out(v_in - BTC, script), out(0, commitment(PQ_POOL))],
              inputs=[txin(sunset_valid=True)])


def ok_redemption():
    return {"valid": True, "reason": "ok-redemption"}


def bad(reason):
    return {"valid": False, "reason": reason}


cap_vectors = [
    ("no value redeemed yet", 0, 100_000_000),
    ("just below the first threshold", 1_000_000 * BTC - 1, 100_000_000),
    ("exactly 1,000,000 BTC redeemed: first halving", 1_000_000 * BTC, 50_000_000),
    ("2,000,000 BTC redeemed", 2_000_000 * BTC, 25_000_000),
    ("20,999,999 BTC redeemed: 20 halvings", 20_999_999 * BTC, 95),
    ("26,000,000 BTC (unreachable): 1 satoshi", 26_000_000 * BTC, 1),
    ("27,000,000 BTC (unreachable): cap reaches zero", 27_000_000 * BTC, 0),
]

tx_vectors = [
    ("partial redemption of 1 BTC from a 50 BTC coin",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC), ok_redemption()),
    ("partial redemption with fee above the cap",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC - 1), bad("redemption-fee-over-cap")),
    ("partial redemption with zero fee",
     HEIGHT, 0, partial(50 * BTC, 50 * BTC), bad("redemption-fee-zero")),
    ("remainder sent to a different script",
     HEIGHT, 0, tx([coin(50 * BTC)], [out(49 * BTC, P2PKH_OTHER), out(0, commitment(PQ_POOL))]),
     bad("redemption-remainder-script")),
    ("partial redemption leaving a zero-value remainder",
     HEIGHT, 0, partial(BTC // 2, 0), bad("redemption-remainder-zero")),
    ("full redemption of a 0.5 BTC coin",
     HEIGHT, 0, full(BTC // 2), ok_redemption()),
    ("full redemption of a coin larger than the cap",
     HEIGHT, 0, full(2 * BTC), bad("redemption-full-over-cap")),
    ("redemption with two inputs",
     HEIGHT, 0, tx([coin(50 * BTC), coin(BTC, PQ_OTHER)],
                   [out(50 * BTC, P2PKH), out(0, commitment(PQ_POOL))]),
     bad("redemption-input-count")),
    ("legacy spending conditions not satisfied",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, inputs=[txin(script_valid=False)]),
     bad("redemption-script-invalid")),
    ("signature uses SIGHASH_SINGLE",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, inputs=[txin(sighash_types=(3,))]),
     bad("redemption-sighash-type")),
    ("Taproot key-path signature with SIGHASH_DEFAULT",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, script=TAPROOT,
                        inputs=[txin(sighash_types=(0,), taproot=True)]),
     ok_redemption()),
    ("Taproot script-path signature with SIGHASH_DEFAULT",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, script=TAPROOT,
                        inputs=[txin(sighash_types=(0,), taproot=True)]),
     ok_redemption()),
    ("SIGHASH_DEFAULT on a non-Taproot input",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, inputs=[txin(sighash_types=(0,))]),
     bad("redemption-sighash-type")),
    ("empty signature alongside SIGHASH_ALL",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, inputs=[txin(sighash_types=(None, 1))]),
     ok_redemption()),
    ("signature uses SIGHASH_ALL|ANYONECANPAY",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, inputs=[txin(sighash_types=(0x81,))]),
     bad("redemption-sighash-type")),
    ("payee is not a post-quantum output",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, payee=P2PKH_OTHER), bad("redemption-payee-commitment")),
    ("payee commitment uses OP_PUSHDATA1 for a 34-byte payee",
     HEIGHT, 0, tx([coin(50 * BTC)],
                   [out(49 * BTC, P2PKH), out(0, "6a4c22" + PQ_POOL)]),
     bad("redemption-payee-commitment")),
    ("payee commitment uses OP_PUSHDATA2 for a 34-byte payee",
     HEIGHT, 0, tx([coin(50 * BTC)],
                   [out(49 * BTC, P2PKH), out(0, "6a4d2200" + PQ_POOL)]),
     bad("redemption-payee-commitment")),
    ("payee commitment has a trailing byte",
     HEIGHT, 0, tx([coin(50 * BTC)],
                   [out(49 * BTC, P2PKH), out(0, commitment(PQ_POOL) + "00")]),
     bad("redemption-payee-commitment")),
    ("payee commitment carries value",
     HEIGHT, 0, tx([coin(50 * BTC)], [out(49 * BTC - 1000, P2PKH), out(1000, commitment(PQ_POOL))]),
     bad("redemption-payee-commitment")),
    ("outputs in the wrong order",
     HEIGHT, 0, tx([coin(50 * BTC)], [out(0, commitment(PQ_POOL)), out(49 * BTC, P2PKH)]),
     bad("redemption-remainder-script")),
    ("extra output",
     HEIGHT, 0, tx([coin(50 * BTC)], [out(49 * BTC, P2PKH), out(0, commitment(PQ_POOL)), out(0, "6a00")]),
     bad("redemption-output-count")),
    ("ordinary spend of a legacy coin after the sunset",
     HEIGHT, 0, tx([coin(BTC // 2)], [out(BTC // 2 - 1000, PQ_OTHER)]),
     bad("redemption-payee-commitment")),
    ("ordinary spend of a post-quantum coin is unaffected",
     HEIGHT, 0, tx([coin(BTC, PQ_OTHER)], [out(BTC - 1000, PQ_POOL)]),
     {"valid": True, "reason": "ok-not-redemption"}),
    ("legacy spend before the sunset is unaffected",
     H_SUNSET - 1, 0, tx([coin(50 * BTC)], [out(50 * BTC - 1000, P2PKH_OTHER)]),
     {"valid": True, "reason": "ok-not-redemption"}),
    ("after the first halving, 0.5 BTC fee is allowed",
     HEIGHT, 1_000_000 * BTC, partial(50 * BTC, 49 * BTC + BTC // 2), ok_redemption()),
    ("after the first halving, 0.6 BTC fee is over the cap",
     HEIGHT, 1_000_000 * BTC, partial(50 * BTC, 49 * BTC + 4 * BTC // 10),
     bad("redemption-fee-over-cap")),
    ("cap is zero: no redemption is possible",
     HEIGHT, 27_000_000 * BTC, partial(50 * BTC, 50 * BTC - 1), bad("redemption-fee-over-cap")),
    # Two-stage redemption and the sunset-valid path.
    ("grace period: P2PK partial redemption is allowed",
     IN_GRACE, 0, partial(50 * BTC, 49 * BTC, script=P2PK), ok_redemption()),
    ("grace period: uncompressed-key P2PK full redemption is allowed",
     IN_GRACE, 0, full(BTC // 2, script=P2PK_UNCOMPRESSED), ok_redemption()),
    ("grace period: P2PKH redemption is not yet allowed",
     IN_GRACE, 0, partial(50 * BTC, 49 * BTC), bad("redemption-not-yet-redeemable")),
    ("last block of the grace period: P2PKH redemption is not yet allowed",
     H_REDEEM - 1, 0, partial(50 * BTC, 49 * BTC), bad("redemption-not-yet-redeemable")),
    ("first block at H_redeem: P2PKH redemption is allowed",
     H_REDEEM, 0, partial(50 * BTC, 49 * BTC), ok_redemption()),
    ("grace period: sunset-valid spend of a P2PKH coin",
     IN_GRACE, 0, sunset_valid_spend(50 * BTC), {"valid": True, "reason": "ok-sunset"}),
    ("after H_redeem: sunset-valid spend is still allowed",
     HEIGHT, 0, sunset_valid_spend(50 * BTC), {"valid": True, "reason": "ok-sunset"}),
    ("sunset-valid spend with redemption-shaped outputs is not a redemption (hypothetical: BIP 361 Phase A would forbid this remainder; tests classification order only)",
     HEIGHT, 0, sunset_valid_redemption_shaped_spend(50 * BTC),
     {"valid": True, "reason": "ok-sunset"}),
    ("sunset-valid spend of a P2PK coin (if a rescue protocol covered it)",
     IN_GRACE, 0, sunset_valid_spend(50 * BTC, P2PK), {"valid": True, "reason": "ok-sunset"}),
    ("sunset-valid spend with a second restricted input that is not sunset-valid",
     HEIGHT, 0, tx([coin(BTC), coin(BTC, P2PKH_OTHER)], [out(2 * BTC - 1000, PQ_OTHER)],
                   inputs=[txin(sunset_valid=True), txin()]),
     bad("redemption-input-count")),
]

redemption = partial(50 * BTC, 49 * BTC)
ordinary_fee = 2000
ordinary = tx([coin(BTC, PQ_OTHER)], [out(BTC - ordinary_fee, PQ_POOL)])
reward = SUBSIDY + BTC + ordinary_fee

block_vectors = [
    ("block with one redemption, whole coinbase to the payee",
     0, [out(reward, PQ_POOL)], [redemption, ordinary],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}),
    ("zero-value witness commitment alongside the payee output",
     0, [out(SUBSIDY + BTC, PQ_POOL), out(0, WITNESS_COMMITMENT)], [redemption],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}),
    ("coinbase splits the reward with another script",
     0, [out(reward - BTC, PQ_POOL), out(BTC, PQ_OTHER)], [redemption, ordinary],
     {"valid": False, "reason": "coinbase-payee-mismatch", "redeemed_after": 0}),
    ("coinbase pays a script other than the payee",
     0, [out(reward, PQ_OTHER)], [redemption, ordinary],
     {"valid": False, "reason": "coinbase-payee-mismatch", "redeemed_after": 0}),
    ("two redemptions in one block",
     0, [out(SUBSIDY + 2 * BTC, PQ_POOL)], [redemption, partial(20 * BTC, 19 * BTC)],
     {"valid": False, "reason": "block-multiple-redemptions", "redeemed_after": 0}),
    ("coinbase claims more than subsidy plus fees",
     0, [out(reward + 1, PQ_POOL)], [redemption, ordinary],
     {"valid": False, "reason": "coinbase-overclaim", "redeemed_after": 0}),
    ("redemption that crosses a threshold uses the parent's cap",
     1_000_000 * BTC - 3 * BTC // 10, [out(SUBSIDY + BTC, PQ_POOL)], [redemption],
     {"valid": True, "reason": "ok", "redeemed_after": 1_000_000 * BTC + 7 * BTC // 10}),
    ("block without a redemption: coinbase unrestricted",
     0, [out(SUBSIDY + ordinary_fee, PQ_OTHER), out(0, P2PKH)], [ordinary],
     {"valid": True, "reason": "ok", "redeemed_after": 0}),
]

sunset_spend = sunset_valid_spend(50 * BTC)
sunset_redemption_shaped_spend = sunset_valid_redemption_shaped_spend(50 * BTC)
block_vectors += [
    ("grace period: block with a P2PK redemption",
     0, [out((50 * BTC >> (IN_GRACE // 210_000)) + BTC, PQ_POOL)],
     [partial(50 * BTC, 49 * BTC, script=P2PK)],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}, IN_GRACE),
    ("block with a sunset-valid spend and no redemption: coinbase unrestricted",
     0, [out(SUBSIDY + 1000, PQ_OTHER)], [sunset_spend],
     {"valid": True, "reason": "ok", "redeemed_after": 0}),
    ("redemption-shaped sunset-valid spend does not restrict coinbase or change R (hypothetical, as above)",
     0, [out(SUBSIDY + BTC, PQ_OTHER)], [sunset_redemption_shaped_spend],
     {"valid": True, "reason": "ok", "redeemed_after": 0}),
]
block_vectors = [v if len(v) == 6 else v + (HEIGHT,) for v in block_vectors]

data = {
    "description": "Test vectors for the PWLR reference model. Amounts are in satoshis; scripts are hex. "
                   "Post-quantum outputs use a placeholder form (OP_3 followed by a 32-byte push).",
    "h_sunset": H_SUNSET,
    "h_redeem": H_REDEEM,
    "cap": [{"description": d, "redeemed_before": r, "expected_cap": c} for d, r, c in cap_vectors],
    "transactions": [{"description": d, "height": h, "redeemed_before": r, "tx": t, "expected": e}
                     for d, h, r, t, e in tx_vectors],
    "blocks": [{"description": d, "redeemed_before": r,
                "block": {"height": h, "coinbase_outputs": cb, "txs": txs}, "expected": e}
               for d, r, cb, txs, e, h in block_vectors],
}

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_vectors.json"), "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(f"wrote {len(cap_vectors)} cap, {len(tx_vectors)} transaction and {len(block_vectors)} block vectors")
