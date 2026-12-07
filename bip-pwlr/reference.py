#!/usr/bin/env python3
"""Reference model of the PWLR consensus rules.

This is an executable description of the rules in bip-pwlr.md, not a node
implementation. Two things are stand-ins:

* Legacy script, signature and sunset-rule validation is not performed.
  Each input states whether its original legacy spending conditions are
  satisfied (`script_valid`), whether it is a sunset-valid spend under the
  sunset proposal's rules (`sunset_valid`), and the sighash type of each
  signature that verified successfully (`sighash_types`). `None` represents
  an empty or unverified signature, including a tapscript signature for an
  unknown public-key type, and is ignored. The model checks only the
  PWLR-specific requirement that every successfully verified signature
  commits to all outputs.
* What counts as a post-quantum output is defined by the sunset proposal PWLR
  is deployed with. As a placeholder, this model treats a witness version 3
  output with a 32-byte program (OP_3 <32 bytes>) as post-quantum.

Run with no arguments to check every case in test_vectors.json.
"""

import json
import os
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# Parameters ------------------------------------------------------------------

CAP_MAX = 100_000_000                 # 1 BTC, in satoshis
R_HALF = 1_000_000 * 100_000_000      # 1,000,000 BTC, in satoshis
GRACE = 262_800                       # blocks from H_sunset to H_redeem (~5 years)

# Verified 64-byte Schnorr signatures use DEFAULT; verified 65-byte Schnorr
# and ECDSA signatures use the sighash type in their last byte.
SIGHASH_DEFAULT = 0x00                # Taproot key-path or script-path default
SIGHASH_ALL = 0x01                    # Commits to all outputs

OP_RETURN = 0x6A
OP_PUSHDATA1 = 0x4C
OP_PUSHDATA2 = 0x4D
OP_3 = 0x53
OP_CHECKSIG = 0xAC


# Data model ------------------------------------------------------------------

@dataclass
class TxOut:
    value: int
    script: bytes


@dataclass
class Coin:
    """A UTXO being spent."""
    value: int
    script: bytes


@dataclass
class TxIn:
    script_valid: bool = True
    sunset_valid: bool = False
    # Sighash type per successfully verified signature; None is ignored.
    sighash_types: List[Optional[int]] = field(default_factory=lambda: [SIGHASH_ALL])
    taproot: bool = False


@dataclass
class Tx:
    spent: List[Coin]        # spent[i] is the coin spent by inputs[i]
    inputs: List[TxIn]
    outputs: List[TxOut]


@dataclass
class Block:
    height: int
    coinbase_outputs: List[TxOut]
    txs: List[Tx]


# Helpers ---------------------------------------------------------------------

def is_post_quantum(script: bytes) -> bool:
    """Placeholder: the sunset proposal defines post-quantum output types."""
    return len(script) == 34 and script[0] == OP_3 and script[1] == 0x20


def is_p2pk(script: bytes) -> bool:
    """<33-byte or 65-byte public key> OP_CHECKSIG, with a direct push."""
    return (len(script) in (35, 67) and script[0] == len(script) - 2
            and script[-1] == OP_CHECKSIG)


def is_restricted(coin: Coin, height: int, h_sunset: int) -> bool:
    return height >= h_sunset and not is_post_quantum(coin.script)


def is_redeemable(coin: Coin, height: int, h_sunset: int) -> bool:
    if not is_restricted(coin, height, h_sunset):
        return False
    return height >= h_sunset + GRACE or is_p2pk(coin.script)


def parse_payee_commitment(out: TxOut) -> Optional[bytes]:
    """Return the payee script if `out` is a valid payee commitment, else None.

    A payee commitment has value zero and a scriptPubKey of OP_RETURN followed
    by exactly one data push containing the payee script, which must be a
    post-quantum output.
    """
    s = out.script
    if out.value != 0 or len(s) < 2 or s[0] != OP_RETURN:
        return None
    op = s[1]
    if 1 <= op <= 75:
        n, start = op, 2
    elif op == OP_PUSHDATA1 and len(s) >= 3 and s[2] >= 76:
        n, start = s[2], 3
    elif op == OP_PUSHDATA2 and len(s) >= 4 and int.from_bytes(s[2:4], "little") >= 256:
        n, start = int.from_bytes(s[2:4], "little"), 4
    else:
        return None
    data = s[start:]
    if len(data) != n or not is_post_quantum(data):
        return None
    return data


def block_subsidy(height: int) -> int:
    halvings = height // 210_000
    return 0 if halvings >= 64 else (50 * 100_000_000) >> halvings


def redemption_cap(redeemed_before: int) -> int:
    """CAP_h, computed from the parent block's redeemed total R_(h-1)."""
    halvings = redeemed_before // R_HALF
    return 0 if halvings >= 64 else CAP_MAX >> halvings


# Transaction rules -----------------------------------------------------------

@dataclass
class TxResult:
    valid: bool
    reason: str
    is_redemption: bool = False
    fee: int = 0
    payee: Optional[bytes] = None


def check_transaction(tx: Tx, height: int, h_sunset: int,
                      redeemed_before: int) -> TxResult:
    fee = sum(c.value for c in tx.spent) - sum(o.value for o in tx.outputs)
    if fee < 0:
        return TxResult(False, "outputs-exceed-inputs")

    restricted = [i for i, c in enumerate(tx.spent) if is_restricted(c, height, h_sunset)]
    if not restricted:
        # PWLR does not affect this transaction. Ordinary rules apply.
        return TxResult(True, "ok-not-redemption", fee=fee)

    # A sunset-valid spend is never a redemption, even if its outputs have the
    # redemption form, so it does not count toward R or trigger block rules.
    if all(tx.inputs[i].sunset_valid for i in restricted):
        return TxResult(True, "ok-sunset", fee=fee)

    # From here on, the transaction must be a redemption transaction.
    cap = redemption_cap(redeemed_before)

    # Rule 1: exactly one input, spending a redeemable UTXO.
    if len(tx.inputs) != 1 or len(tx.spent) != 1:
        return TxResult(False, "redemption-input-count")
    coin, txin = tx.spent[0], tx.inputs[0]
    if not is_redeemable(coin, height, h_sunset):
        return TxResult(False, "redemption-not-yet-redeemable")

    # Rule 2: original legacy spending conditions are satisfied.
    if not txin.script_valid:
        return TxResult(False, "redemption-script-invalid")

    # Rule 3: every signature commits to all outputs.
    if any(t is not None and t != SIGHASH_ALL
           and not (txin.taproot and t == SIGHASH_DEFAULT)
           for t in txin.sighash_types):
        return TxResult(False, "redemption-sighash-type")

    v_in = coin.value

    # Rule 4: output form.
    if len(tx.outputs) == 2:
        remainder, commitment = tx.outputs
        if remainder.script != coin.script:
            return TxResult(False, "redemption-remainder-script")
        if remainder.value <= 0:
            return TxResult(False, "redemption-remainder-zero")
        v_out = remainder.value
    elif len(tx.outputs) == 1:
        commitment = tx.outputs[0]
        if v_in > cap:
            return TxResult(False, "redemption-full-over-cap")
        v_out = 0
    else:
        return TxResult(False, "redemption-output-count")

    payee = parse_payee_commitment(commitment)
    if payee is None:
        return TxResult(False, "redemption-payee-commitment")

    # Rule 5: 0 < F <= CAP_h.
    f = v_in - v_out
    if f <= 0:
        return TxResult(False, "redemption-fee-zero")
    if f > cap:
        return TxResult(False, "redemption-fee-over-cap")

    return TxResult(True, "ok-redemption", is_redemption=True, fee=f, payee=payee)


# Block rules -----------------------------------------------------------------

@dataclass
class BlockResult:
    valid: bool
    reason: str
    redeemed_after: int = 0


def check_block(block: Block, h_sunset: int, redeemed_before: int) -> BlockResult:
    total_fees = 0
    redemptions = []
    for tx in block.txs:
        r = check_transaction(tx, block.height, h_sunset, redeemed_before)
        if not r.valid:
            return BlockResult(False, r.reason, redeemed_before)
        total_fees += r.fee
        if r.is_redemption:
            redemptions.append(r)

    # Existing rule: coinbase may not claim more than subsidy plus fees.
    claimed = sum(o.value for o in block.coinbase_outputs)
    if claimed > block_subsidy(block.height) + total_fees:
        return BlockResult(False, "coinbase-overclaim", redeemed_before)

    # Block rule 1: at most one redemption transaction.
    if len(redemptions) > 1:
        return BlockResult(False, "block-multiple-redemptions", redeemed_before)

    redeemed_after = redeemed_before
    if redemptions:
        r = redemptions[0]
        # Block rule 2: every non-zero coinbase output pays the payee script.
        for o in block.coinbase_outputs:
            if o.value != 0 and o.script != r.payee:
                return BlockResult(False, "coinbase-payee-mismatch", redeemed_before)
        redeemed_after += r.fee

    return BlockResult(True, "ok", redeemed_after)


# Test vector runner ----------------------------------------------------------

def _coin(d):
    return Coin(d["value"], bytes.fromhex(d["script"]))


def _tx(d):
    return Tx(spent=[_coin(c) for c in d["spent"]],
              inputs=[TxIn(script_valid=i["script_valid"],
                           sunset_valid=i.get("sunset_valid", False),
                           sighash_types=i["sighash_types"],
                           taproot=i.get("taproot", False))
                      for i in d["inputs"]],
              outputs=[TxOut(o["value"], bytes.fromhex(o["script"])) for o in d["outputs"]])


def run_vectors(path: str) -> bool:
    with open(path) as f:
        data = json.load(f)
    h_sunset = data["h_sunset"]
    assert data["h_redeem"] == h_sunset + GRACE, "vectors use a different GRACE"
    failures = 0

    for v in data["cap"]:
        got = redemption_cap(v["redeemed_before"])
        ok = got == v["expected_cap"]
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  cap: {v['description']}"
              + ("" if ok else f" (got {got})"))

    for v in data["transactions"]:
        r = check_transaction(_tx(v["tx"]), v["height"], h_sunset, v["redeemed_before"])
        exp = v["expected"]
        ok = r.valid == exp["valid"] and r.reason == exp["reason"]
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  tx: {v['description']}"
              + ("" if ok else f" (got {r.valid}, {r.reason})"))

    for v in data["blocks"]:
        b = v["block"]
        block = Block(b["height"],
                      [TxOut(o["value"], bytes.fromhex(o["script"])) for o in b["coinbase_outputs"]],
                      [_tx(t) for t in b["txs"]])
        r = check_block(block, h_sunset, v["redeemed_before"])
        exp = v["expected"]
        ok = (r.valid == exp["valid"] and r.reason == exp["reason"]
              and r.redeemed_after == exp["redeemed_after"])
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  block: {v['description']}"
              + ("" if ok else f" (got {r.valid}, {r.reason}, {r.redeemed_after})"))

    total = len(data["cap"]) + len(data["transactions"]) + len(data["blocks"])
    print(f"\n{total - failures}/{total} passed")
    return failures == 0


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.exit(0 if run_vectors(os.path.join(here, "test_vectors.json")) else 1)
