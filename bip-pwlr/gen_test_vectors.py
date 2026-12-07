#!/usr/bin/env python3
"""Generate P2PK-only redemption and fixed reserve-release vectors for PWLR.

Every expected result below is written by hand from the specification in
bip-pwlr.md. reference.py then checks that the model agrees with them.
"""

import json
import os

BTC = 100_000_000
H_SUNSET = 1_000_000          # placeholder sunset height used by the vectors
EARLY_HEIGHT = H_SUNSET + 10
HEIGHT = H_SUNSET + 300_000    # more than five years after the sunset
SUBSIDY = (50 * BTC) >> (HEIGHT // 210_000)

# Example scripts (hex).
P2PKH = "76a914" + "11" * 20 + "88ac"                      # a legacy output
P2PKH_OTHER = "76a914" + "22" * 20 + "88ac"
P2PK = "21" + "02" + "33" * 32 + "ac"                        # compressed-key P2PK
P2PK_UNCOMPRESSED = "41" + "04" + "44" * 64 + "ac"
P2WPKH = "0014" + "55" * 20
P2TR = "5120" + "66" * 32
PQ_POOL = "5320" + "aa" * 32                               # placeholder post-quantum output
PQ_OTHER = "5320" + "bb" * 32
RESERVE = "60025057"                                       # OP_16 <2 bytes 0x5057>
WITNESS_COMMITMENT = "6a24aa21a9ed" + "00" * 32            # coinbase witness commitment


def coin(value, script=P2PKH, outpoint=""):
    result = {"value": value, "script": script}
    if outpoint:
        result["outpoint"] = outpoint
    return result


def txin(script_valid=True, sighash_types=(1,), sunset_valid=False, taproot=False,
         script_sig="", witness=()):
    result = {"script_valid": script_valid, "sunset_valid": sunset_valid,
              "sighash_types": list(sighash_types)}
    if taproot:
        result["taproot"] = True
    if script_sig:
        result["script_sig"] = script_sig
    if witness:
        result["witness"] = list(witness)
    return result


def out(value, script):
    return {"value": value, "script": script}


def tx(spent, outputs, inputs=None):
    return {"spent": spent, "inputs": inputs or [txin() for _ in spent], "outputs": outputs}


def partial(v_in, v_out, deposit=None, finders=None, script=P2PK, **kw):
    f = v_in - v_out
    if deposit is None:
        deposit = f - f // 4
    if finders is None:
        finders = [out(f // 4, PQ_POOL)]
    outputs = [out(v_out, script), out(deposit, RESERVE)] + finders
    return tx([coin(v_in, script)], outputs, **kw)


def full(v_in, deposit=None, finders=None, script=P2PK, **kw):
    if deposit is None:
        deposit = v_in - v_in // 4
    if finders is None:
        finders = [out(v_in // 4, PQ_POOL)]
    return tx([coin(v_in, script)], [out(deposit, RESERVE)] + finders, **kw)


def reserve_tx(q=2_016_000_000, release=1_000_000, outpoint=""):
    return tx([coin(q, RESERVE, outpoint)], [out(q - release, RESERVE)])


def sunset_valid_spend(v_in, script=P2PKH):
    return tx([coin(v_in, script)], [out(v_in - 1000, PQ_OTHER)],
              inputs=[txin(sunset_valid=True)])


def sunset_valid_redemption_shaped_spend(v_in, script=P2PKH):
    return tx([coin(v_in, script)],
              [out(v_in - v_in // 4, RESERVE), out(v_in // 4, PQ_POOL)],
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
    ("partial redemption with F above the cap",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC - 1), bad("redemption-fee-over-cap")),
    ("partial redemption with zero F",
     HEIGHT, 0, partial(50 * BTC, 50 * BTC), bad("redemption-fee-zero")),
    ("remainder sent to a different script",
     HEIGHT, 0, tx([coin(50 * BTC, P2PK)],
                   [out(49 * BTC, P2PKH_OTHER), out(75_000_000, RESERVE),
                    out(25_000_000, PQ_POOL)]),
     bad("redemption-remainder-script")),
    ("partial redemption leaving a zero-value remainder",
     HEIGHT, 0, partial(BTC // 2, 0), bad("redemption-remainder-zero")),
    ("full redemption of a 0.5 BTC coin",
     HEIGHT, 0, full(BTC // 2), ok_redemption()),
    ("full redemption of a coin larger than the cap",
     HEIGHT, 0, full(2 * BTC), bad("redemption-full-over-cap")),
    ("redemption with two inputs",
     HEIGHT, 0, tx([coin(50 * BTC, P2PK), coin(BTC, PQ_OTHER)],
                   [out(49 * BTC, P2PK), out(75_000_000, RESERVE),
                    out(25_000_000, PQ_POOL)]),
     bad("redemption-input-count")),
    ("legacy spending conditions not satisfied",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, inputs=[txin(script_valid=False)]),
     bad("redemption-script-invalid")),
    ("signature uses SIGHASH_SINGLE",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, inputs=[txin(sighash_types=(3,))]),
     bad("redemption-sighash-type")),
    ("Taproot key-path SIGHASH_DEFAULT metadata on a P2PK redemption",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC,
                        inputs=[txin(sighash_types=(0,), taproot=True)]),
     ok_redemption()),
    ("Taproot script-path SIGHASH_DEFAULT metadata on a P2PK redemption",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC,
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
    ("finder output is not post-quantum",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC,
                        finders=[out(25_000_000, P2PKH_OTHER)]),
     bad("redemption-finder-output")),
    ("partial redemption has no reserve output at index 1",
     HEIGHT, 0, tx([coin(50 * BTC, P2PK)],
                   [out(49 * BTC, P2PK), out(75_000_000, PQ_POOL),
                    out(25_000_000, PQ_OTHER)]),
     bad("redemption-reserve-missing")),
    ("reserve deposit is one satoshi short",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, deposit=74_999_999),
     bad("redemption-reserve-short")),
    ("outputs in the wrong order",
     HEIGHT, 0, tx([coin(50 * BTC, P2PK)],
                   [out(75_000_000, RESERVE), out(49 * BTC, P2PK),
                    out(25_000_000, PQ_POOL)]),
     bad("redemption-full-over-cap")),
    ("extra non-post-quantum finder output",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC,
                        finders=[out(25_000_000, PQ_POOL), out(0, "6a00")]),
     bad("redemption-finder-output")),
    ("ordinary non-rescue spend of a P2PKH coin after the sunset",
     HEIGHT, 0, tx([coin(BTC // 2)], [out(BTC // 2 - 1000, PQ_OTHER)]),
     bad("redemption-not-redeemable")),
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
    # P2PK-only redemption and the sunset-valid rescue path.
    ("P2PK partial redemption is allowed shortly after the sunset",
     EARLY_HEIGHT, 0, partial(50 * BTC, 49 * BTC), ok_redemption()),
    ("uncompressed-key P2PK full redemption is allowed shortly after the sunset",
     EARLY_HEIGHT, 0, full(BTC // 2, script=P2PK_UNCOMPRESSED), ok_redemption()),
    ("P2PKH redemption is not redeemable shortly after the sunset",
     EARLY_HEIGHT, 0, partial(50 * BTC, 49 * BTC, script=P2PKH),
     bad("redemption-not-redeemable")),
    ("P2PKH redemption is not redeemable more than five years after the sunset",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, script=P2PKH),
     bad("redemption-not-redeemable")),
    ("P2PK redemption is allowed at the sunset height",
     H_SUNSET, 0, partial(50 * BTC, 49 * BTC), ok_redemption()),
    ("P2WPKH redemption is not redeemable at the sunset height",
     H_SUNSET, 0, partial(50 * BTC, 49 * BTC, script=P2WPKH),
     bad("redemption-not-redeemable")),
    ("P2WPKH redemption is not redeemable more than five years after the sunset",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, script=P2WPKH),
     bad("redemption-not-redeemable")),
    ("P2TR redemption is not redeemable shortly after the sunset",
     EARLY_HEIGHT, 0, partial(50 * BTC, 49 * BTC, script=P2TR),
     bad("redemption-not-redeemable")),
    ("P2TR redemption is not redeemable more than five years after the sunset",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, script=P2TR),
     bad("redemption-not-redeemable")),
    ("sunset-valid spend of a P2PKH coin shortly after the sunset",
     EARLY_HEIGHT, 0, sunset_valid_spend(50 * BTC), {"valid": True, "reason": "ok-sunset"}),
    ("sunset-valid spend is still allowed long after the sunset",
     HEIGHT, 0, sunset_valid_spend(50 * BTC), {"valid": True, "reason": "ok-sunset"}),
    ("sunset-valid spend with full-redemption-shaped outputs is not a redemption",
     HEIGHT, 0, sunset_valid_redemption_shaped_spend(BTC // 2),
     {"valid": True, "reason": "ok-sunset"}),
    ("sunset-valid spend of a P2PK coin (if a rescue protocol covered it)",
     EARLY_HEIGHT, 0, sunset_valid_spend(50 * BTC, P2PK), {"valid": True, "reason": "ok-sunset"}),
    ("sunset-valid spend with a second restricted input that is not sunset-valid",
     HEIGHT, 0, tx([coin(BTC), coin(BTC, P2PKH_OTHER)], [out(2 * BTC - 1000, PQ_OTHER)],
                   inputs=[txin(sunset_valid=True), txin()]),
     bad("redemption-input-count")),
    # Public-split redemption output rules.
    ("partial redemption with zero finder outputs",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, deposit=BTC, finders=[]),
     ok_redemption()),
    ("full redemption with zero finder outputs",
     HEIGHT, 0, full(BTC // 2, deposit=BTC // 2, finders=[]),
     ok_redemption()),
    ("partial redemption with a 0.01 BTC ordinary fee",
     HEIGHT, 0, partial(50 * BTC, 49 * BTC, deposit=75_000_000,
                        finders=[out(24_000_000, PQ_POOL)]),
     ok_redemption()),
    ("partial redemption has only a remainder output",
     HEIGHT, 0, tx([coin(50 * BTC, P2PK)], [out(49 * BTC, P2PK)]),
     bad("redemption-output-count")),
    ("full redemption has no outputs",
     HEIGHT, 0, tx([coin(BTC // 2, P2PK)], []),
     bad("redemption-output-count")),
    ("full redemption reserve output is missing",
     HEIGHT, 0, tx([coin(BTC // 2, P2PK)], [out(BTC // 2, PQ_POOL)]),
     bad("redemption-reserve-missing")),
    ("full redemption reserve deposit is one satoshi short",
     HEIGHT, 0, full(BTC // 2, deposit=37_499_999,
                     finders=[out(12_000_000, PQ_POOL)]),
     bad("redemption-reserve-short")),
    # Reserve outputs are unrestricted, but spending one invokes the reserve
    # transaction rules before ordinary/redemption classification.
    ("reserve transaction releases exactly floor(Q / K)",
     HEIGHT, 0, reserve_tx(), {"valid": True, "reason": "ok-reserve"}),
    ("reserve transaction releases one satoshi too much",
     HEIGHT, 0, reserve_tx(release=1_000_001), bad("reserve-release-over")),
    ("reserve transaction releases one satoshi too little",
     HEIGHT, 0, reserve_tx(release=999_999), bad("reserve-release-under")),
    ("reserve transaction mixes a post-quantum input",
     HEIGHT, 0, tx([coin(2_016_000_000, RESERVE), coin(BTC, PQ_OTHER)],
                   [out(2_115_000_000, RESERVE)]),
     bad("reserve-input")),
    ("reserve transaction pays a normal output script",
     HEIGHT, 0, tx([coin(2_016_000_000, RESERVE)],
                   [out(2_015_000_000, PQ_POOL)]),
     bad("reserve-output-script")),
    ("reserve transaction has two outputs",
     HEIGHT, 0, tx([coin(2_016_000_000, RESERVE)],
                   [out(1_000_000_000, RESERVE), out(1_015_000_000, RESERVE)]),
     bad("reserve-output-count")),
    ("reserve input has a nonempty scriptSig",
     HEIGHT, 0, tx([coin(2_016_000_000, RESERVE)],
                   [out(2_015_000_000, RESERVE)],
                   inputs=[txin(script_sig="00")]),
     bad("reserve-input")),
    ("reserve input has a nonempty witness",
     HEIGHT, 0, tx([coin(2_016_000_000, RESERVE)],
                   [out(2_015_000_000, RESERVE)],
                   inputs=[txin(witness=("00",))]),
     bad("reserve-input")),
    ("ordinary transaction donates to the reserve",
     HEIGHT, 0, tx([coin(BTC, PQ_OTHER)], [out(BTC - 1000, RESERVE)]),
     {"valid": True, "reason": "ok-not-redemption"}),
]

redemption = partial(50 * BTC, 49 * BTC)
ordinary_fee = 2000
ordinary = tx([coin(BTC, PQ_OTHER)], [out(BTC - ordinary_fee, PQ_POOL)])
reserve_release = reserve_tx(outpoint="reserve-main:0")
reserve_with_new_deposit = tx(
    [coin(2_016_000_000, RESERVE, "reserve-main:0"),
     coin(75_000_000, RESERVE, "new-deposit:0")],
    [out(2_089_962_798, RESERVE)])
reward = SUBSIDY + ordinary_fee

block_vectors = [
    ("block with one redemption and an ordinary transaction",
     0, [out(reward, PQ_POOL)], [redemption, ordinary],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}, HEIGHT, []),
    ("zero-value witness commitment alongside an arbitrary coinbase output",
     0, [out(SUBSIDY, PQ_POOL), out(0, WITNESS_COMMITMENT)], [redemption],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}, HEIGHT, []),
    ("coinbase splits the reward between arbitrary scripts",
     0, [out(reward - 1000, PQ_POOL), out(1000, PQ_OTHER)], [redemption, ordinary],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}, HEIGHT, []),
    ("coinbase pays an arbitrary script",
     0, [out(reward, PQ_OTHER)], [redemption, ordinary],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}, HEIGHT, []),
    ("two redemptions in one block",
     0, [out(SUBSIDY, PQ_POOL)], [redemption, partial(20 * BTC, 19 * BTC)],
     {"valid": False, "reason": "block-multiple-redemptions", "redeemed_after": 0},
     HEIGHT, []),
    ("coinbase claims more than subsidy plus fees",
     0, [out(reward + 1, PQ_POOL)], [redemption, ordinary],
     {"valid": False, "reason": "coinbase-overclaim", "redeemed_after": 0}, HEIGHT, []),
    ("redemption that crosses a threshold uses the parent's cap",
     1_000_000 * BTC - 3 * BTC // 10, [out(SUBSIDY, PQ_POOL)], [redemption],
     {"valid": True, "reason": "ok", "redeemed_after": 1_000_000 * BTC + 7 * BTC // 10},
     HEIGHT, []),
    ("block without a redemption: coinbase unrestricted",
     0, [out(SUBSIDY + ordinary_fee, PQ_OTHER), out(0, P2PKH)], [ordinary],
     {"valid": True, "reason": "ok", "redeemed_after": 0}, HEIGHT, []),
    ("block with one redemption and one reserve transaction pays an arbitrary coinbase script",
     0, [out(SUBSIDY + 1_000_000, PQ_OTHER)], [redemption, reserve_release],
     {"valid": True, "reason": "ok", "redeemed_after": BTC},
     HEIGHT, ["reserve-main:0"]),
    ("two reserve transactions in one block",
     0, [out(SUBSIDY, PQ_OTHER)],
     [reserve_release,
      reserve_tx(q=1_008_000_000, release=500_000, outpoint="reserve-main:0")],
     {"valid": False, "reason": "block-multiple-reserve", "redeemed_after": 0},
     HEIGHT, ["reserve-main:0"]),
    ("nonempty start-of-block reserve set requires a reserve transaction",
     0, [out(SUBSIDY, PQ_POOL)], [],
     {"valid": False, "reason": "block-missing-reserve", "redeemed_after": 0},
     HEIGHT, ["reserve-main:0"]),
    ("reserve transaction leaves out one start-of-block reserve output",
     0, [out(SUBSIDY, PQ_POOL)], [reserve_release],
     {"valid": False, "reason": "block-reserve-inputs", "redeemed_after": 0},
     HEIGHT, ["reserve-main:0", "reserve-second:0"]),
    ("reserve transaction includes a redemption deposit created earlier in the block",
     0, [out(SUBSIDY, PQ_POOL)], [redemption, reserve_with_new_deposit],
     {"valid": False, "reason": "block-reserve-inputs", "redeemed_after": 0},
     HEIGHT, ["reserve-main:0"]),
    ("reserve transaction is forbidden when the start-of-block reserve set is empty",
     0, [out(SUBSIDY, PQ_POOL)], [reserve_release],
     {"valid": False, "reason": "block-reserve-inputs", "redeemed_after": 0},
     HEIGHT, []),
    ("valid redemption plus exact start-of-block reserve transaction",
     0, [out(SUBSIDY + 1_000_000, PQ_POOL)], [redemption, reserve_release],
     {"valid": True, "reason": "ok", "redeemed_after": BTC},
     HEIGHT, ["reserve-main:0"]),
    ("valid block with no reserve outputs and no reserve transaction",
     0, [out(SUBSIDY, PQ_POOL)], [],
     {"valid": True, "reason": "ok", "redeemed_after": 0}, HEIGHT, []),
    ("valid otherwise-empty block containing only the required reserve transaction",
     0, [out(SUBSIDY + 1_000_000, PQ_POOL)], [reserve_release],
     {"valid": True, "reason": "ok", "redeemed_after": 0},
     HEIGHT, ["reserve-main:0"]),
]

sunset_spend = sunset_valid_spend(50 * BTC)
sunset_redemption_shaped_spend = sunset_valid_redemption_shaped_spend(BTC // 2)
block_vectors += [
    ("block with a P2PK redemption shortly after the sunset",
     0, [out(50 * BTC >> (EARLY_HEIGHT // 210_000), PQ_POOL)],
     [partial(50 * BTC, 49 * BTC)],
     {"valid": True, "reason": "ok", "redeemed_after": BTC}, EARLY_HEIGHT, []),
    ("block with a sunset-valid spend and no redemption: coinbase unrestricted",
     0, [out(SUBSIDY + 1000, PQ_OTHER)], [sunset_spend],
     {"valid": True, "reason": "ok", "redeemed_after": 0}, HEIGHT, []),
    ("full-redemption-shaped sunset-valid spend does not restrict coinbase or change R",
     0, [out(SUBSIDY, PQ_OTHER)], [sunset_redemption_shaped_spend],
     {"valid": True, "reason": "ok", "redeemed_after": 0}, HEIGHT, []),
]

data = {
    "description": "Test vectors for the PWLR P2PK-only redemption and fixed reserve-release model. "
                   "Amounts are in satoshis; "
                   "scripts are hex. Post-quantum outputs use a placeholder form (OP_3 followed by a "
                   "32-byte push), and the reserve script is the placeholder 60025057.",
    "h_sunset": H_SUNSET,
    "cap": [{"description": d, "redeemed_before": r, "expected_cap": c} for d, r, c in cap_vectors],
    "transactions": [{"description": d, "height": h, "redeemed_before": r, "tx": t, "expected": e}
                     for d, h, r, t, e in tx_vectors],
    "blocks": [{"description": d, "redeemed_before": r, "reserve_before": reserve_before,
                "block": {"height": h, "coinbase_outputs": cb, "txs": txs}, "expected": e}
               for d, r, cb, txs, e, h, reserve_before in block_vectors],
}

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_vectors.json"), "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(f"wrote {len(cap_vectors)} cap, {len(tx_vectors)} transaction and {len(block_vectors)} block vectors")
