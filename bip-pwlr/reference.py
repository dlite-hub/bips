#!/usr/bin/env python3
"""Reference model of the PWLR consensus rules.

This is an executable description of the rules in bip-pwlr.md, not a node
implementation. Three aspects are stand-ins:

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
* Reserve inputs' scriptSig and witness emptiness is checked structurally, but
  the pre-activation anyone-can-spend behavior of RESERVE_SCRIPT is assumed
  rather than executed.

Run with no arguments to check every case in test_vectors.json.

Block checks receive the reserve outpoint set from the start of the block so
the mandatory fixed release cannot spend outputs created in that same block.
"""

import json
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import List, Optional

# Parameters ------------------------------------------------------------------

CAP_MAX = 100_000_000                 # 1 BTC, in satoshis
R_HALF = 1_000_000 * 100_000_000      # 1,000,000 BTC, in satoshis
GRACE = 262_800                       # blocks from H_sunset to H_redeem (~5 years)
RESERVE_SCRIPT = bytes.fromhex("60025057")  # OP_16 <2 bytes 0x5057>
RESERVE_RELEASE = 2_016               # reserve release period, in blocks
FINDER_DIVISOR = 4                    # finder may receive at most floor(F / 4)

# Verified 64-byte Schnorr signatures use DEFAULT; verified 65-byte Schnorr
# and ECDSA signatures use the sighash type in their last byte.
SIGHASH_DEFAULT = 0x00                # Taproot key-path or script-path default
SIGHASH_ALL = 0x01                    # Commits to all outputs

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
    outpoint: str = ""


@dataclass
class TxIn:
    script_valid: bool = True
    sunset_valid: bool = False
    # Sighash type per successfully verified signature; None is ignored.
    sighash_types: List[Optional[int]] = field(default_factory=lambda: [SIGHASH_ALL])
    taproot: bool = False
    script_sig: bytes = b""
    witness: List[bytes] = field(default_factory=list)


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
    # The fixed reserve script is exempt even though it is not post-quantum.
    return (coin.script != RESERVE_SCRIPT and height >= h_sunset
            and not is_post_quantum(coin.script))


def is_redeemable(coin: Coin, height: int, h_sunset: int) -> bool:
    if not is_restricted(coin, height, h_sunset):
        return False
    return height >= h_sunset + GRACE or is_p2pk(coin.script)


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
    is_reserve: bool = False
    fee: int = 0
    redeemed: int = 0


def check_transaction(tx: Tx, height: int, h_sunset: int,
                      redeemed_before: int) -> TxResult:
    fee = sum(c.value for c in tx.spent) - sum(o.value for o in tx.outputs)

    # Reserve spends are classified first. Mixing reserve and ordinary inputs
    # cannot turn the reserve output into an unrestricted spend.
    if height >= h_sunset and any(c.script == RESERVE_SCRIPT for c in tx.spent):
        if (len(tx.inputs) != len(tx.spent)
                or any(c.script != RESERVE_SCRIPT for c in tx.spent)
                or any(txin.script_sig or txin.witness for txin in tx.inputs)):
            return TxResult(False, "reserve-input")
        if len(tx.outputs) != 1:
            return TxResult(False, "reserve-output-count")
        reserve_out = tx.outputs[0]
        if reserve_out.script != RESERVE_SCRIPT:
            return TxResult(False, "reserve-output-script")
        q = sum(c.value for c in tx.spent)
        if reserve_out.value < q - q // RESERVE_RELEASE:
            return TxResult(False, "reserve-release-over")
        if reserve_out.value > q - q // RESERVE_RELEASE:
            return TxResult(False, "reserve-release-under")
        if fee < 0:
            return TxResult(False, "outputs-exceed-inputs")
        return TxResult(True, "ok-reserve", is_reserve=True, fee=fee)

    if fee < 0:
        return TxResult(False, "outputs-exceed-inputs")

    restricted = [i for i, c in enumerate(tx.spent) if is_restricted(c, height, h_sunset)]
    if not restricted:
        # PWLR does not affect this transaction. Ordinary rules apply.
        return TxResult(True, "ok-not-redemption", fee=fee)

    # A sunset-valid spend is never a redemption, even if its outputs have the
    # redemption form, so it does not count toward R or trigger block rules.
    if (len(tx.inputs) == len(tx.spent)
            and all(tx.inputs[i].sunset_valid for i in restricted)):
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

    # Rule 4: output form. A matching first output identifies a partial
    # redemption; otherwise the transaction has the full-redemption form.
    partial = bool(tx.outputs) and tx.outputs[0].script == coin.script
    if partial:
        if len(tx.outputs) < 2:
            return TxResult(False, "redemption-output-count")
        remainder = tx.outputs[0]
        if remainder.value <= 0:
            return TxResult(False, "redemption-remainder-zero")
        v_out = remainder.value
        reserve_out = tx.outputs[1]
        finder_outputs = tx.outputs[2:]
    else:
        if len(tx.outputs) < 1:
            return TxResult(False, "redemption-output-count")
        # Preserve the specific remainder-script diagnostic for an apparent
        # partial redemption whose reserve deposit is otherwise in position.
        if (v_in > cap and tx.outputs[0].script != RESERVE_SCRIPT
                and len(tx.outputs) >= 2
                and tx.outputs[1].script == RESERVE_SCRIPT):
            return TxResult(False, "redemption-remainder-script")
        if v_in > cap:
            return TxResult(False, "redemption-full-over-cap")
        v_out = 0
        reserve_out = tx.outputs[0]
        finder_outputs = tx.outputs[1:]

    # Rule 5: 0 < F <= CAP_h, where F is the amount removed from the
    # restricted coin rather than the transaction's ordinary fee.
    f = v_in - v_out
    if f <= 0:
        return TxResult(False, "redemption-fee-zero")
    if f > cap:
        return TxResult(False, "redemption-fee-over-cap")

    if reserve_out.script != RESERVE_SCRIPT:
        return TxResult(False, "redemption-reserve-missing")
    if reserve_out.value < f - f // FINDER_DIVISOR:
        return TxResult(False, "redemption-reserve-short")
    if any(not is_post_quantum(o.script) for o in finder_outputs):
        return TxResult(False, "redemption-finder-output")

    return TxResult(True, "ok-redemption", is_redemption=True, fee=fee,
                    redeemed=f)


# Block rules -----------------------------------------------------------------

@dataclass
class BlockResult:
    valid: bool
    reason: str
    redeemed_after: int = 0


def check_block(block: Block, h_sunset: int, redeemed_before: int,
                reserve_before=()) -> BlockResult:
    total_fees = 0
    redemptions = []
    reserves = []
    for tx in block.txs:
        r = check_transaction(tx, block.height, h_sunset, redeemed_before)
        if not r.valid:
            return BlockResult(False, r.reason, redeemed_before)
        total_fees += r.fee
        if r.is_redemption:
            redemptions.append(r)
        if r.is_reserve:
            reserves.append(tx)

    # Existing rule: coinbase may not claim more than subsidy plus fees.
    claimed = sum(o.value for o in block.coinbase_outputs)
    if claimed > block_subsidy(block.height) + total_fees:
        return BlockResult(False, "coinbase-overclaim", redeemed_before)

    # Block rule 1: at most one redemption transaction.
    if len(redemptions) > 1:
        return BlockResult(False, "block-multiple-redemptions", redeemed_before)

    # Block rule 2: at most one reserve transaction.
    if len(reserves) > 1:
        return BlockResult(False, "block-multiple-reserve", redeemed_before)

    # The fixed release schedule spends exactly the reserve UTXO set from the
    # start of the block. Outputs created in this block wait until the next one.
    if (block.height >= h_sunset and reserve_before
            and not reserves):
        return BlockResult(False, "block-missing-reserve", redeemed_before)
    if reserves:
        spent_outpoints = Counter(c.outpoint for c in reserves[0].spent)
        if spent_outpoints != Counter(reserve_before):
            return BlockResult(False, "block-reserve-inputs", redeemed_before)

    redeemed_after = redeemed_before
    if redemptions:
        r = redemptions[0]
        redeemed_after += r.redeemed

    return BlockResult(True, "ok", redeemed_after)


# Test vector runner ----------------------------------------------------------

def _coin(d):
    return Coin(d["value"], bytes.fromhex(d["script"]), d.get("outpoint", ""))


def _tx(d):
    return Tx(spent=[_coin(c) for c in d["spent"]],
              inputs=[TxIn(script_valid=i["script_valid"],
                           sunset_valid=i.get("sunset_valid", False),
                           sighash_types=i["sighash_types"],
                           taproot=i.get("taproot", False),
                           script_sig=bytes.fromhex(i.get("script_sig", "")),
                           witness=[bytes.fromhex(w) for w in i.get("witness", [])])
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
        r = check_block(block, h_sunset, v["redeemed_before"],
                        v.get("reserve_before", []))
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
