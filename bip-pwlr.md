```
  BIP: ?
  Layer: Consensus (soft fork)
  Title: Proof-of-Work Restricted Legacy Redemption
  Authors: Doug Ellsley <bip@sunval.com>
  Status: Draft
  Type: Specification
  Assigned: ?
  License: BSD-2-Clause
  Discussion: 2026-12-06: https://groups.google.com/g/bitcoindev/c/a3IbLUTnxHU
  Version: 0.15.0
  Requires: 361
```

## Abstract

This document proposes Proof-of-Work Restricted Legacy Redemption (PWLR), a consensus change that adds another way to
spend legacy UTXOs after the signature sunset of [BIP 361][bip361]. PWLR keeps the sunset's rescue path unchanged and
adds a *redemption* path. A transaction satisfying a UTXO's original legacy spending conditions may redeem a capped
amount: at most one quarter goes to the finder, and at least three quarters enters an on-chain reserve under a fixed
slow-release schedule for miners.

Redemption opens in two stages. P2PK outputs, for which BIP 361 notes no rescue protocol is believed possible, become
redeemable when Phase B begins. Every other legacy output becomes redeemable after a further grace period, during which
it remains governed only by the sunset proposal's rules. Redemption is limited to one legacy UTXO per block and to a
consensus-enforced maximum value per block. Any unredeemed balance stays locked under the original script and the same
restrictions.

The intent is to reward finding redeemable coins while directing most of their value to Bitcoin's proof-of-work
security. The public split lets any miner include a redemption without a private agreement.

## Motivation

Bitcoin turns spending on computation into economic value through proof-of-work mining. Participants commit capital,
energy and hardware in pursuit of Bitcoin-denominated rewards, and the protocol channels that activity into securing the
blockchain.

A sufficiently capable quantum computer offers a second way to turn computation into bitcoin: deriving private keys from
exposed elliptic-curve public keys. In economic terms, an entity that invests in quantum key derivation is doing
something similar to a miner. It spends capital and computation in expectation of acquiring bitcoin. Under current
consensus rules, however, that spending provides nothing to the network.

The move to post-quantum cryptography leaves Bitcoin with a hard choice about legacy UTXOs that are not migrated before
a set deadline. There are three broad options:

1. **Freeze.** Permanently disable vulnerable legacy-signature spending conditions, except for owners who can satisfy a
   rescue protocol. This is the effect of [BIP 361][bip361] Phase B. Coins that require those signatures and whose
   owners cannot or do not rescue them, including every P2PK output, stay unspendable for good.
2. **Allow.** Keep accepting legacy signatures, including those made with quantum-derived private keys. This could
   transfer an extraordinary amount of wealth to whoever first holds a capable quantum computer, which could undermine
   confidence in Bitcoin itself.
3. **Redirect.** Restrict redemption so that the value of vulnerable legacy UTXOs is directed toward the continued
   security of the network.

PWLR specifies the third option, applied on top of the first: the sunset's own spending paths remain, and coins left
under its restrictions may instead be redeemed. A finder may receive at most a quarter of each redeemed amount. At
least three quarters goes to an on-chain reserve for gradual release as fees to successive miners. PWLR aims to:

* **Align economic incentives:** reward quantum key recovery while directing most of its value to proof-of-work.
* **Fund long-term security:** provide extra mining revenue without changing the supply limit or the issuance schedule.
* **Align adversarial incentives:** give economically motivated quantum computing operators a financial stake in
  Bitcoin's continued operation and value.
* **Keep consensus stable:** cap redemption and release the reserve slowly to limit incentives to reorganize the chain.

## Specification

The key words "MUST", "MUST NOT", "SHOULD" and "MAY" are to be interpreted as described in RFC 2119.

### Definitions

* **Sunset height (`H_sunset`):** the block height at which the legacy signature sunset restricts spending with
  legacy elliptic-curve signatures: the start of Phase B of [BIP 361][bip361], or the equivalent in whichever sunset
  proposal PWLR is deployed with.
* **Redemption height (`H_redeem`):** `H_sunset + GRACE`, with proposed `GRACE = 262,800` blocks (about five years).
  The value is open to discussion.
* **Restricted UTXO:** any UTXO other than a reserve output whose `scriptPubKey` is not a post-quantum output, when
  spent at a height at or after `H_sunset`. This includes remainder outputs created by partial redemptions (see below),
  and any legacy output created after `H_sunset`. No distinction is made between outputs whose public keys have or have
  not been revealed.
* **Sunset-valid spend:** any spend of a restricted UTXO that is valid under the sunset proposal's own rules in force
  after `H_sunset`. For BIP 361 Phase B, this includes spends that satisfy a rescue protocol and spends of outputs that
  Phase B leaves spendable, such as scripts that need no legacy signature. PWLR does not define or change these rules.
* **P2PK output:** an output whose `scriptPubKey` is exactly a push of a 33-byte or 65-byte public key followed by
  `OP_CHECKSIG` (`0x21 <33 bytes> 0xac` or `0x41 <65 bytes> 0xac`).
* **Redeemable UTXO:** a restricted UTXO that may be spent by a redemption transaction in a block at height `h`:
  * if `H_sunset <= h < H_redeem`, only a restricted UTXO that is a P2PK output;
  * if `h >= H_redeem`, any restricted UTXO.
* **Redeemed amount (`F`):** the amount removed from the restricted UTXO by a redemption transaction. If the input
  value is `V_in` and the remainder value is `V_out`, then `F = V_in - V_out`; for a full redemption, `V_out = 0`.
* **Redeemed total (`R_h`):** the sum, in satoshis, of `F` over all redemption transactions in blocks `H_sunset`
  through `h`. `R_(H_sunset - 1)` is zero. On a reorganization it is restored along with the chain state.
* **Redemption cap (`CAP_h`):** the maximum value, in satoshis, that may be redeemed in block `h`:

  ```
  halvings = floor(R_(h-1) / R_HALF)
  CAP_h    = CAP_MAX >> halvings      (0 if halvings >= 64)
  ```

  with proposed parameters `CAP_MAX = 100,000,000` (1 BTC) and `R_HALF = 100,000,000,000,000` (1,000,000 BTC). The cap
  halves each time a further 1,000,000 BTC has been redeemed. See [Redemption cap](#redemption-cap) for the reasoning;
  both values are open to discussion.

  A block's cap is always computed from its parent's redeemed total `R_(h-1)`. A redemption that takes `R` across a
  multiple of `R_HALF` is valid under the cap that applied before the crossing; the lower cap applies from the next
  block onward.

  With `CAP_MAX = 100,000,000`, the cap is 1 satoshi after 26 halvings and 0 after 27. When `CAP_h` is 0, no
  redemption transaction can satisfy `0 < F <= CAP_h`, so no redemption is valid in that block or any later one.
  Restricted UTXOs then remain unspendable except through sunset-valid spends. In practice this point
  cannot be reached with the proposed values: it would require 27,000,000 BTC to be redeemed, more than the total
  supply. Since the total supply is below 21,000,000 BTC and not all of it is redeemable, `R` can produce at most 20
  halvings and the cap never falls below 95 satoshis. PWLR sets no minimum floor; adding one would be a separate policy
  choice.
* **Post-quantum output:** any output type that the legacy signature sunset proposal PWLR is deployed with treats as
  quantum-resistant. PWLR does not define or select a signature scheme.
* **Finder share (`FINDER_SHARE`):** the finder may take at most `floor(F / 4)`, a quarter of the redeemed amount. The
  value is open to discussion.
* **Reserve release (`RESERVE_RELEASE`, or `K`):** `K = 2,016` blocks. The value is open to discussion.
* **Reserve script (`RESERVE`):** one fixed `scriptPubKey`, assigned at deployment. It MUST be anyone-can-spend under
  the rules in force before activation, so restricting it is a soft fork. For example, it may be a witness program of
  an otherwise unused version. The reference model uses `OP_16 <2 bytes 0x5057>`, hex `60025057`.
* **Reserve output:** an output created at or after `H_sunset` whose `scriptPubKey` is exactly `RESERVE`. Reserve
  outputs are not restricted UTXOs. Donations to `RESERVE` SHOULD be made only at or after `H_sunset`. An output to
  `RESERVE` created earlier is not protected and may be taken in full under the earlier rules.
* **Finder output:** any output of a redemption transaction other than the remainder and the reserve deposit.

### Redemption transactions

At or after `H_sunset`, a transaction that spends a restricted UTXO is first tested under the sunset proposal's rules.
If each restricted input is a sunset-valid spend, the transaction is not a **redemption transaction**, even if it has
redemption-shaped outputs. Otherwise, it is valid only if it is a redemption transaction: a transaction spending a
restricted UTXO whose input is not a sunset-valid spend and that satisfies all of the following. Only redemption
transactions count toward `R_h` and toward the one-redemption-per-block rule.

1. It has exactly one input, and that input spends a redeemable UTXO with value `V_in`.
2. The input satisfies its original spending conditions under every consensus rule active for block `h`, except that
   the sunset proposal's restriction on legacy ECDSA/Schnorr signatures is not applied to this input.
3. Every signature for the input that verifies successfully commits to all outputs: it uses `SIGHASH_ALL`, or, for a
   Taproot key-path or script-path signature, it may use `SIGHASH_DEFAULT`. A 64-byte Schnorr signature uses
   `SIGHASH_DEFAULT`; a 65-byte Schnorr signature's type is its last byte; an ECDSA signature's type is its last byte.
   Empty signatures and signatures that do not verify are ignored, including tapscript unknown-public-key-type
   signatures, which are never verified. Any successfully verified signature with another sighash type, including an
   `ANYONECANPAY` variant, makes the transaction invalid.
4. Its outputs are one of the following:
   * **Partial redemption:** output 0 has a `scriptPubKey` byte-for-byte identical to the `scriptPubKey` of the spent
     restricted UTXO, with value `V_out` where `V_in - CAP_h <= V_out < V_in` and `V_out > 0`. Output 1 is a reserve
     output with value `D`, the reserve deposit. Outputs 2 and later, if any, are finder outputs.
   * **Full redemption:** allowed only if `V_in <= CAP_h`. Output 0 is a reserve output with value `D`, the reserve
     deposit. Outputs 1 and later, if any, are finder outputs, and `V_out = 0`.
5. The redeemed amount `F = V_in - V_out` satisfies `0 < F <= CAP_h`, where `h` is the height of the block containing
   the transaction. The reserve deposit satisfies `D >= F - floor(F / 4)`. Every finder output is a post-quantum
   output; there may be zero finder outputs. The transaction fee is
   `F - D - (sum of finder outputs)`. Ordinary transaction rules already require it to be non-negative. The fee is
   collected by the including miner like any other transaction fee.

At or after `H_sunset`, the remainder of a redemption transaction and every reserve output are exempt from any rule of
the sunset proposal forbidding outputs that are not post-quantum outputs, such as BIP 361 Phase A. The exemption for
reserve outputs applies only to outputs created at or after `H_sunset`. Finder outputs are not exempt.

A remainder output created by a partial redemption has the same `scriptPubKey` as the spent UTXO, so it is itself a
restricted UTXO, and it is redeemable under the same conditions.

### Reserve transactions

The reserve rules are enforced from `H_sunset` and apply only to reserve outputs created at or after `H_sunset`. Any
transaction spending such an output is valid only if it is a **reserve transaction** satisfying all of the following:

1. Every input spends a reserve output, and every input's `scriptSig` and witness are empty.
2. It has exactly one output, which is a reserve output.
3. If `Q` is the sum of its input values, its output value is exactly `Q - floor(Q / K)`.

The difference between `Q` and the output value is the transaction fee. It is collected by the block's miner through
the coinbase under the existing coinbase value rule.

### Block rules

At or after `H_sunset`:

1. A block MUST NOT contain more than one redemption transaction.
2. Let `S` be the reserve outputs in the UTXO set at the start of the block that were created in earlier blocks at or
   after `H_sunset`. If `S` is non-empty, the block MUST contain exactly one reserve transaction, and its inputs MUST
   be exactly every reserve output in `S`. If `S` is empty, the block MUST NOT contain a reserve transaction.
3. A reserve output created in a block, by a redemption, a donation or the reserve transaction itself, is first
   released in the next block.
4. The existing rule that coinbase outputs may not exceed the block subsidy plus total transaction fees is unchanged.
   The transaction fees of redemption and reserve transactions are counted like ordinary fees.
5. The existing coinbase maturity rule of 100 blocks is unchanged.

### Relationship to the rescue protocol

PWLR does not change the sunset proposal's rescue rules. Any sunset-valid spend of a restricted UTXO remains permitted
after `H_sunset`, before and after `H_redeem`, whether or not part of the UTXO has been redeemed.

* **Before `H_redeem`,** a restricted UTXO that is not a P2PK output can be spent only by a sunset-valid spend.
* **From `H_redeem`,** it can be spent by either a sunset-valid spend or a redemption.

PWLR adds no priority rule between sunset-valid spending and redemption. If a sunset-valid spend and a redemption
conflict over the same UTXO, the conflict is resolved by Bitcoin's ordinary rules for conflicting spends, as for any
other UTXO: in practice, the first to be confirmed wins.

### Relay and block template policy (non-consensus)

1. Redemption transactions are standard and relayed. Nodes that implement PWLR treat `RESERVE` outputs, reserve
   transactions and redemption remainders as standard regardless of the dust threshold.
2. Conflicting redemptions, whether spending the same coin or competing for the one slot per block, follow the node's
   ordinary replacement policy. Miners select among redemptions by feerate, like any other transaction.
3. A block template includes at most one redemption transaction and at most one reserve transaction. Whenever reserve
   outputs exist at the start of the block, it includes the required reserve transaction spending all of them.
4. The miner builds the reserve transaction itself, including for an otherwise empty block. It needs no signatures and
   need not be relayed.

### Activation

PWLR can be deployed only as part of the consensus rules that implement the sunset: either in the sunset proposal's own
deployment, or in one soft fork that implements the sunset's phases together with PWLR. It specifies no activation
mechanism of its own. The deployment's mechanism and timetable apply, and PWLR's redemption rules take effect at
`H_sunset`.

* PWLR must be in place before the sunset's rules activate. It cannot be added after the sunset proposal's rules are
  already activated: its Phase A output exemption and Phase B redemption path would loosen those rules and could not
  be a soft fork.
* PWLR and Hourglass are alternative treatments of P2PK. A deployment including both would have to define how they
  combine, including which path applies to a P2PK spend.
* The interval between activation and `H_sunset` must give holders several years of notice to migrate. `GRACE` then
  gives outputs other than P2PK a further period in which only sunset-valid spending can move them.

## Rationale

### Why redirect to miners rather than freeze or allow

Freezing permanently removes the coins from circulation, and allowing unrestricted spending rewards whoever first
builds a capable quantum computer, with no benefit to the network. PWLR keeps the existing supply limit and issuance
schedule unchanged and redistributes existing bitcoin through the mechanism that already pays for Bitcoin's security.

Quantum key derivation is not SHA-256 proof of work, and the economic similarity between the two does not make them
morally equivalent. PWLR does not reward breaking cryptography for its own sake. It ensures that the economic
opportunity created by obsolete cryptography gives most of the recovered value to proof-of-work security. The finder
may keep a capped share for discovering and satisfying the coin's spending conditions. At least three quarters enters
the reserve. Finder outputs and the ordinary fee share at most the remaining quarter.

### Why this is not confiscation

A common objection is that redirecting unmigrated coins to miners confiscates them. PWLR's answer differs for the two
stages.

**P2PK outputs.** No rescue protocol is known for P2PK outputs, so under Phase B alone their owners lose them for good.
For these coins PWLR takes **nothing more from the owner than a freeze does**. It only changes where the coins go
afterwards: at least three quarters to the reserve, and at most a quarter divided between the finder and the ordinary
fee. This replaces permanent lockup or, if the freeze is reversed, capture by the first capable quantum computer.

**Every other legacy output.** Here PWLR does take something a freeze would not: an owner who could satisfy a rescue
protocol but has not done so by `H_redeem` may find that a quantum operator has redeemed the coin first. This is a
deliberate trade-off, justified by what it does for the protocol as a whole:

* **The deadline is long.** Owners get several years' notice before `H_sunset`, and then `GRACE` (about five years) in
  which only they can move their coins.
* **Coins left after that are very likely abandoned.** An owner who has neither migrated nor rescued in that time has
  most likely lost their keys or died.
* **A permanent freeze leaves a permanent temptation.** Frozen coins are dead supply and a standing target. There would
  be lasting pressure to unfreeze them later, by a hard fork, on someone's terms.
* **PWLR settles them by rule.** The cap makes redemption slow, the finder may keep at most a quarter, and at least
  three quarters enters the reserve for gradual release to miners. No committee or vote decides who receives it.
* **The rescue protocol is never taken away.** After `H_redeem` the owner can still use it at any time until the coin
  is redeemed, and the cap makes redemption slow (see [Throughput](#throughput)).

Whether obsolete spending conditions should be retired is a separate question from what should happen to the coins
that depend on them. PWLR addresses only the second. It is proposed as a complement to a migration policy adopted on
its own merits, not as a reason to adopt one.

A freeze and PWLR do differ in one further respect: a freeze removes the affected coins from the spendable supply for
good, while PWLR makes them available to return gradually through finder outputs and mining fees. Neither creates new
bitcoin.

### Why rescue and redemption have no priority rule

Giving rescue priority over redemption after `H_redeem` would need further rules, such as freezing a coin while an
ownership claim is pending. PWLR adds none: conflicting spends are resolved by Bitcoin's ordinary rules, which in
practice means the first valid spend to be confirmed wins. This is fair:

* **If spending requires a public key that was never revealed,** no one else can redeem the coin, so the owner is
  effectively first.
* **If redemption depends on a revealed public key,** the owner had the migration deadline and, for outputs other than
  P2PK, the whole grace period in which only they could move the coin. P2PK is redeemable from `H_sunset` by anyone able
  to satisfy its script.

After `H_redeem`, a miner choosing between a rescue-protocol transaction and a conflicting redemption of the same coin
can earn more by confirming whichever pays the higher ordinary fee. PWLR adds no rule overriding that incentive.

### Why P2PK outputs first, and the rest after a grace period

[BIP 361][bip361] notes that no rescue protocol is believed possible for P2PK outputs, because a quantum operator knows
everything their owner knows. A freeze is therefore final for them, and there is nothing to protect by delaying their
redemption. Other output types may be covered by rescue protocols, such as proofs of knowledge of a BIP-32 parent key.
Which coins a rescue protocol covers cannot be seen on the chain, so PWLR gives every output other than P2PK the same
grace period, in which only a sunset-valid spend can move it.

P2PK outputs are identified by their `scriptPubKey` alone, so every node can decide exactly which coins are redeemable
at each height.

### Adversarial incentive alignment

Bitcoin's security does not depend on participants being benevolent. It aligns their self-interest with the integrity
of the network. A quantum-capable entity might otherwise try to acquire vulnerable coins, damage confidence in the
network, or profit from disrupting its value. Under PWLR, an economically motivated quantum operator can profit only by
acting as a finder, and may keep at most a quarter of what it redeems. Most of the value supports the mining economy.
The operator therefore has a financial interest in Bitcoin's continued operation and value, because destroying that
value would destroy its own returns. PWLR cannot stop a deliberately destructive adversary that is indifferent to
profit. It aims to make economically motivated participation more attractive than disruption.

### Answering BIP 361's objection to throttled redemption

[BIP 361][bip361] considers and rejects proposals that "allow throttled theft of coins", on the grounds that this
"leads to RBF battles and ultimately miners subsidizing their revenue from quantum recovered coins". PWLR is a
throttled design, so it must answer both points.

* **RBF battles.** Competing finders of the same coin may bid through ordinary fee replacement. The contest is limited
  to the finder's quarter, and whatever they bid goes to miners. This is the intended outcome, not a failure of the
  mechanism (see [Competing redemptions](#competing-redemptions)).
* **Miners subsidizing their revenue.** In PWLR this is the purpose, not a side effect. As the block subsidy falls,
  most of the value of coins that would otherwise stay frozen forever is released to miners at a rate bounded by the
  cap and the reserve rule.

### Long-term security funding

The block subsidy declines over time, leaving transaction fees as the main source of mining revenue. Restricted
redemption could add mining revenue during and after the post-quantum transition, without new issuance. At least three
quarters of every redeemed amount enters the reserve, and finder competition can transfer some or all of the remaining
quarter to miners as ordinary fees. How far extra revenue turns into extra hash rate and better security needs further
economic analysis.

### Redemption cap

A single legacy UTXO can hold a very large amount of bitcoin. Redeeming all of it at once could overwhelm the public
split and create a large finder reward. PWLR therefore uses two independent limits:

* at most one redemption transaction (and so one restricted UTXO) per block; and
* at most `CAP_h` redeemed per block.

For example, with a cap of 1 BTC (the proposed starting cap), a 50 BTC restricted UTXO needs at least 50 blocks to
redeem fully. Each full-cap redemption deposits at least 0.75 BTC in the reserve, and the remainder keeps its
restrictions. Its ordinary fee can be at most 0.25 BTC. With `H_sunset` around 2032, the subsidy is 0.78125 BTC in 2032
to 2036 and 0.390625 BTC in 2036 to 2040. A full 1 BTC redeemed amount is about 1.28 and 2.56 times the subsidy,
respectively. At full use, redemptions of up to about 52,560 BTC a year could exceed new issuance of about 41,000 BTC a
year in 2032 to 2036.

Together with the public split and gradual reserve release, these limits reduce reorganization incentives, rapid
redistribution of coins, concentration of finder rewards, and large swings in mining profitability.

Four forms of `CAP` were considered. The figures below assume a redemption in every block, which is the fastest
possible case; in practice the pace is set by how fast quantum operators can derive keys.

* **A fixed amount, such as 1 BTC.** Redemption and reserve deposits could continue at the full amount until redeemable
  coins ran out, and reserve-funded miner revenue would then decline. Long before that the redeemed flow could be many
  times the block subsidy, which falls below 0.1 BTC in the 2040s.
* **A fraction of the block subsidy, such as half.** This halves with every halving, so the total that can ever be
  redeemed after 2030 is only about 250,000 BTC. That is a fixed ceiling. The proposed form has no fixed ceiling, but
  it is also slow: at full use it redeems about 1,000,000 BTC in 19 years, 2,000,000 BTC in 57 years (after which the
  cap is 0.25 BTC per block) and about 2.6 million BTC in the first century.
* **A fraction of the remaining restricted supply.** This depends on the total value still held in restricted UTXOs.
  Because every legacy output is restricted, that total includes coins that can never be redeemed, such as lost coins
  whose public keys were never revealed. If those exceed the threshold, the cap never decays, and this form behaves
  like a fixed cap.
* **Halving with the amount redeemed (proposed).** `CAP_h = CAP_MAX >> floor(R_(h-1) / R_HALF)`. The cap starts at
  `CAP_MAX` and halves each time a further `R_HALF` has been redeemed.

With the proposed values:

| Redeemed so far | Cap per block | Minimum time for the next 1,000,000 BTC |
|---|---|---|
| 0 to 1,000,000 BTC | 1 BTC | about 19 years |
| 1,000,000 to 2,000,000 BTC | 0.5 BTC | about 38 years |
| 2,000,000 to 3,000,000 BTC | 0.25 BTC | about 76 years |

The proposed form has these properties:

* **It adjusts itself.** The cap falls only when value is actually redeemed. If quantum key derivation arrives late or
  proceeds slowly, redemption capacity is preserved rather than lost.
* **Coins that cannot be redeemed do not affect it.** It depends only on what has been redeemed, not on how much
  remains, so it needs no estimate of the unmigrated or lost supply.
* **It has no scheduled cliff.** The maximum redeemed flow steps down gradually, in the same way as the block subsidy,
  instead of ending on a fixed date. It ends if redeemable coins run out.
* **It lasts when it is most useful.** It continues to provide meaningful revenue after the subsidy has become small.
* **It is cheap to compute.** `R` is a running sum of redeemed amounts `F`. Nodes do not need to examine the UTXO set at
  `H_sunset`.

The main trade-off is that the cap falls in discrete, predictable steps rather than smoothly. As with subsidy
halvings, each step changes the maximum redemption and reserve-deposit rate at once, but everyone can see it coming:
the remaining distance to the next step is public at every block. A smooth formula would avoid steps but be harder to
compute exactly and to reason about.

`CAP_MAX = 1 BTC` matches the per-block limit proposed in Hourglass V2, which participants in that discussion treated
as a reasonable focal point. Under the public split it also caps the finder share and ordinary fee at 0.25 BTC. Block
840,000, the April 2024 halving block, carried about 37.6 BTC in fees and remained in the chain. The scheduled reserve
release goes to each block's miner and recurs gradually rather than appearing as a single large prize.
`R_HALF = 1,000,000 BTC` gives roughly two decades at the full cap if redemptions occur in every block. Both values are
open to discussion.

The guiding principle is that legacy redemption should strengthen the incentive to extend the chain, not create
extraordinary incentives to rewrite it.

### Throughput

Roughly 52,560 blocks are mined per year. At the full cap of 1 BTC, the first 1,000,000 BTC would take at least about 19
years to redeem, and each further 1,000,000 BTC twice as long as the one before. Total redemption is not bounded in
advance, but it slows as more is redeemed. Even with a redemption in every block, at most about 2.6 million BTC can be
redeemed in the first century.

A commonly cited estimate is that P2PK outputs alone hold roughly 1,700,000 BTC. If quantum operators redeem them first,
the cap could be fully used by P2PK redemptions for well over two decades, during and long after the grace period. In
practice, then, an owner of another output type who has not yet used the rescue protocol is likely to have much longer
than `GRACE` before their coin's turn comes. PWLR does not rely on this; it is a consequence of the cap.

### Why a public split

Every pool or solo miner can include any redemption. The portion reserved for mining is set by consensus, not by a
private agreement between the finder and a pool. Pools that pay miners directly through multiple coinbase outputs can
participate without changing their payout structure.

The reserve also makes rebates unattractive. A pool that rebates part of the reserve-funded revenue to a finder
subsidizes rival pools, which receive the scheduled release in the blocks they find. Finders instead compete publicly by
paying ordinary fees from their quarter.

### Why the reserve is released slowly

If the including miner received three quarters of `F` at once, a published full-cap redemption would be worth up to
0.75 BTC to a rival attempting to replace its block. The reserve reduces that [fee-sniping][fee-sniping] prize. The
including miner receives the redemption's ordinary fee, at most a quarter of `F`. At least three quarters enters a
reserve. Each block releases `floor(Q / K)` of the whole reserve at the start of that block to its miner.

The reserve must use real transaction outputs because the coinbase cannot claim more than the subsidy plus transaction
fees without a hard fork. Making `RESERVE` anyone-can-spend before activation and restricting reserve outputs created
from `H_sunset` turns the release into ordinary fees and keeps the deployment a soft fork.

Release is required so the schedule is fixed by rule, like the subsidy, rather than depending on miner choices. If
deposits are about 0.75 BTC per block, the rule gives a steady-state reserve of about
`0.75 * 2,016 = 1,512 BTC`, releasing about 0.75 BTC per block. The deposit rate is the only assumption. The reserve
curve and its half-life of about 1,397 blocks, or about 10 days, follow from the rule.

### Why the finder's share is a quarter

The finder needs a reason to pay the cost of deriving a private key. The share applies to the whole coin: at a quarter,
a 50 BTC coin pays up to 12.5 BTC per derived key even though the cap spreads its redemption across many blocks. A coin
becomes worth pursuing when a quarter of its value exceeds the cost of deriving its key, so the largest coins go first
and redemption begins without coordination as key costs fall. The supporting model is
[`finder_model.py`](bip-pwlr/finder_model.py).

When worthwhile coins outnumber block slots, finders compete by paying transaction fees out of their quarter. That
shifts their surplus to miners. At the 1 BTC cap, all finders together can receive at most 13,140 BTC per year.
`FINDER_SHARE` remains open to discussion.

### Competing redemptions

PWLR does not give anyone an exclusive right to redeem a coin, and it does not try to determine who derived a key
first; the protocol could not reliably do so. Several parties may derive the same private key and create competing,
equally valid redemptions of the same coin. They compete through ordinary transaction fees and fee replacement.
Whichever redemption is confirmed first wins. As in mining, spending on computation does not guarantee a return.

A rival that re-includes a published redemption gains only its ordinary fee. Competing blocks at the same height start
with the same reserve outputs and release the same amount; the copied deposit is first released in the next block. A
rival with a different redemption of the same coin can offer a higher fee, but every such bid comes from the finder's
quarter and goes to the miner that confirms it.

### Why the remainder returns to the original script

Requiring the remainder to go back to the identical `scriptPubKey` ensures that a partial redemption cannot be used to
move the unredeemed balance to a new owner. Every satoshi removed from the restricted UTXO is subject to the public
split.

The exemption from the sunset proposal's output restrictions is needed because otherwise a partial redemption could
not recreate the original non-post-quantum `scriptPubKey`.

### Why every legacy output is eventually eligible

PWLR does not try to separate "quantum-vulnerable" outputs from others. Apart from the earlier start for P2PK, it
applies one rule to all legacy outputs: apart from reserve outputs, anything not held in a post-quantum output can be
moved after `H_sunset` only by a sunset-valid spend or, once redeemable, by a redemption.

* **It is simple and predictable.** Every holder faces the same deadlines and the same rule. The message to users is
  simply: migrate before `H_sunset`, and if the sunset restricts your output, use its rescue protocol before
  `H_redeem`.
* **Classification by exposure is unreliable.** Whether a public key has been revealed cannot be fully determined from
  the chain. Keys may have been revealed in spends on other chains or forks, in signed messages, in wallet backups, or
  through address reuse. A rule based on exposure would draw an arbitrary line.
* **Eligibility can be determined exactly.** Classifying by `scriptPubKey` lets every node decide deterministically
  which UTXOs are restricted and which are redeemable. Classifying by script contents would be impossible for P2SH and
  P2WSH, whose scripts are hidden until spent.
* **Hidden keys need no special treatment.** A quantum operator cannot derive a key that has never been revealed, so an
  output with an unrevealed key cannot be redeemed until its owner reveals it. Its owner keeps the rescue protocol;
  proofs based on hashes remain secure against quantum attacks. If the owner instead signs a redemption, the public key
  becomes visible, and any remainder is then exposed like any other.
* **Outputs that need no verified signature are harmless to include.** Some legacy scripts, such as hash locks,
  anyone-can-spend outputs or scripts satisfiable with a non-verifying signature, need no verified signature. Such
  outputs follow the sunset proposal's own rules when their spends are sunset-valid. PWLR adds redemption from
  `H_redeem` as a further option when a spend is not sunset-valid. No verified signature binds the outputs of such a
  redemption, so anyone can redirect its finder outputs, but not the reserve deposit, whose destination and minimum
  value are fixed by the rules.

### Owners who still hold their keys

Owners who can satisfy a rescue protocol can move their coins themselves under Phase B. PWLR also gives an exit to
owners who cannot, such as holders of P2PK outputs who still have their keys, or owners whose wallets no rescue
protocol covers. Under a freeze these coins would be lost for good. Under PWLR, once the coins are redeemable, their
owner can act as the finder, send the finder outputs to a post-quantum output they control, and keep up to a quarter.
No partnership with a pool is needed.

The original spending conditions still apply, so a timelocked output can be redeemed only after its timelock has
expired. If the copied script has no relative timelock, an owner can sign a whole chain of redemptions in advance,
which miners may confirm one per block. A relative timelock applies again to every remainder.

Revealing the public key in the first redemption exposes the remainder to quantum key derivation. A quantum operator
could then race the owner for later portions. Owners should therefore redeem promptly once they start.

The same route is open to outputs that depend on pre-signed transactions, such as open Lightning channels. Pre-signed
transactions do not have the form of a redemption and become invalid at `H_sunset`, so the parties must cooperate to
sign new redemptions. Mechanisms that rely on broadcasting a pre-signed transaction, such as Lightning penalty
transactions, stop working.

### Why finder outputs must be post-quantum

If redeemed value could be paid to a quantum-vulnerable output, it would immediately become exposed again. Requiring
finder outputs to be post-quantum keeps the finder's share out of the vulnerable set. The remainder must preserve the
original script, and the reserve deposit must use `RESERVE`, so those two outputs receive the narrow Phase A exemption.

PWLR deliberately leaves the choice of post-quantum signature scheme to the sunset and migration proposals. It defines a
post-quantum output by reference to the sunset proposal, so whatever scheme is adopted there applies to PWLR
automatically. PWLR's restricted set may be broader than the set whose spending the sunset proposal restricts, because
PWLR classifies UTXOs by `scriptPubKey` while the sunset may leave scripts needing no legacy signature spendable. The
difference has no effect on any coin's spendability: PWLR only adds redemption and never invalidates a sunset-valid
spend.

## Backward Compatibility

Compared with today's consensus rules, a sunset that includes PWLR only adds restrictions: after `H_sunset`, restricted
UTXOs can be spent only through sunset-valid spends or redemption transactions, redemption outputs must follow the
public split, and reserve outputs created from `H_sunset` can be spent only by reserve transactions. The combined rules
are therefore a soft fork relative to today's rules.

PWLR cannot be added by soft fork after the sunset proposal's rules have activated. Relative to those rules it is less
restrictive: its output exemption permits remainder and reserve-deposit outputs forbidden by Phase A, and its
redemption path permits spends forbidden by Phase B. It must be part of the consensus rules that implement the sunset
(see [Activation](#activation)).

Wallets and nodes that do not implement PWLR are not affected before `H_sunset`. After `H_sunset`, owners of restricted
UTXOs remain subject to the sunset proposal's own rules and may also use redemption when eligible.

## Security Considerations

* **Fee sniping and reorganizations.** A redemption's ordinary fee is at most `floor(F / 4)`. A rival that copies a
  published redemption gains only that fee. Competing blocks at the same height release the same amount from the same
  start-of-block reserve outputs, and the copied deposit is first released in the next block. Incentives across several
  consecutive blocks still need analysis (see [Competing redemptions](#competing-redemptions)).
* **Cap-threshold reorganization premium.** When `R` crosses a multiple of `R_HALF`, the cap halves. A redemption that
  fits under the higher cap before the threshold may become invalid after it. A miner that reorgs to place its own
  finder's redemption just before the threshold can gain up to the difference of finder shares. At the first threshold
  this is about 0.124 BTC: a quarter of 1 BTC minus a quarter of 0.5 BTC, less fees. The premium is small, bounded,
  occurs once per threshold, and is comparable to ordinary fee sniping. No rule change is needed.
* **Mining centralization.** See [Mining centralization](#mining-centralization) below.
* **Front-running rescue.** After `H_redeem`, a miner may prefer a redemption over a conflicting rescue-protocol
  transaction if the redemption pays the higher ordinary fee. PWLR adds no priority rule; the first confirmed spend
  wins.
* **Out-of-band payment.** A finder can offer an out-of-band payment for priority in the one-redemption slot, as a
  transaction creator can for ordinary block space. The on-chain split and reserve release remain unchanged.
* **Profit-indifferent adversaries.** An attacker that does not care about profit is not deterred by PWLR.
* **Outputs that cannot move before the deadline.** Outputs under a timelock that expires after `H_sunset`, and
  outputs that depend on pre-signed transactions (such as open Lightning channels or vault designs), may be impossible
  to migrate in time. They become restricted like any other legacy output. Their owners may be able to use a rescue
  protocol, and can otherwise act as their own finder once the outputs are redeemable (see
  [Owners who still hold their keys](#owners-who-still-hold-their-keys)). Wallets and protocols should still plan to
  migrate before the deadline.
* **Signature-free scripts.** If no successfully verified signature binds a redemption's outputs, anyone can redirect
  its finder outputs or increase its fee. The reserve deposit cannot be redirected, and its minimum value is fixed.
* **Many reserve outputs.** Anyone can create many tiny reserve outputs, making the next block's reserve transaction
  larger. The creator pays for each output. They are absorbed once into the transaction's single output. Nodes keep an
  index of reserve outputs to enforce the block rule.
* **Legitimate owners.** Owners who missed the migration deadline are bound by the same restrictions. They retain every
  sunset-valid spending path, including any rescue protocol that covers their output, and may act as finder once the
  coin is redeemable, keeping up to a quarter. Before `H_redeem`, a quantum operator can redeem only P2PK outputs. From
  `H_redeem`, if an owner's public key has been revealed, a quantum operator may spend the coin before the owner uses
  the rescue protocol.

### Mining centralization

The public split removes the proposal's former dependence on private arrangements between finders and pools.
Redemptions are relayed, any pool or solo miner may include them, and the fixed reserve release goes to whoever finds
each block. Decentralized pools that pay miners directly in the coinbase can participate because PWLR places no
restriction on their coinbase outputs.

A finder that mines its own redemption keeps its ordinary transaction fee; otherwise that fee goes to the including
miner. Finders may also offer [out-of-band fees][oob-fees] for priority in the single redemption slot, as transaction
creators can for ordinary block space. Such payments may favor larger pools, but they do not give a pool exclusive
access to the redemption or to later reserve releases.

Competition to derive the same key can still be time-sensitive, and concentrated quantum capability could concentrate
finder income. Neither condition changes the fixed public split. A pool that rebates reserve-funded revenue to a finder
also subsidizes rival miners, which receive the scheduled release when they find blocks.

## Related Work

PWLR builds on existing post-quantum migration proposals.

* [BIP 361][bip361] specifies post-quantum migration and the sunset of vulnerable legacy signature schemes. Its
  Phase B restricts legacy ECDSA/Schnorr spends to rescue protocols. It leaves P2PK outputs, which no rescue protocol
  is believed to cover, to an "Hourglass style" proposal.
* The Hourglass proposals ([v1][hourglass], [v2][hourglass2]) limit how quickly P2PK outputs can be spent after a
  quantum break. Hourglass V2 allows at most one P2PK output and 1 BTC to be spent per block. It limits the rate of
  spending but does not restrict where the coins go: the spender can send them anywhere.
* [Quantum Landmines and Vulnerable Coin Auctions][landmines] describes collateral, commit-reveal and auction schemes
  for contesting quantum theft of legacy coins. It mentions giving forfeited collateral to miners as one option.

For P2PK outputs, PWLR is an alternative to Hourglass. It takes Hourglass V2's limit of one coin and 1 BTC per block as
its starting point: it is PWLR's initial cap. PWLR differs in three ways:

* it applies to P2PK outputs from `H_sunset` and to every other legacy output from `H_redeem`, not only to P2PK;
* Hourglass lets the spender keep everything, while PWLR caps the finder at a quarter and deposits at least three
  quarters in the reserve for miners; and
* the cap halves as value is redeemed.

## Open Questions

* The cap parameters `CAP_MAX` and `R_HALF`, the grace period `GRACE`, and `FINDER_SHARE`.
* The reserve release period `RESERVE_RELEASE` and the fixed `RESERVE` script assigned at deployment.
* Whether the authors of BIP 361 would adopt PWLR in the consensus rules that implement its phases.
* Whether output types other than P2PK for which no rescue protocol is possible should also be redeemable from
  `H_sunset`.
* Fee sniping and reorganization incentives, including reserve releases and cumulative rewards across multiple blocks.
* Mining centralization effects from competition for the single redemption slot and concentrated quantum capability.
* Whether extra mining revenue leads to a meaningful increase in security.
* PWLR depends on the sunset proposal for rescue, and BIP 361's rescue protocols are not yet specified.
* Compatibility with other post-quantum migration and sunset proposals, and with Hourglass.
* The behavior of profit-indifferent or externally paid adversaries.
* The long-term consequences of redistributing bitcoin previously considered permanently lost.

## Reference Implementation

A reference model of the PWLR rules, with test vectors, is in the [bip-pwlr](bip-pwlr/) folder:

* [`reference.py`](bip-pwlr/reference.py) implements the cap, redemption transactions, reserve transactions and block
  rules. Run it to check every test vector.
* [`test_vectors.json`](bip-pwlr/test_vectors.json) lists valid and invalid caps, redemption transactions, reserve
  transactions and blocks, each with its expected result and reason.
* [`gen_test_vectors.py`](bip-pwlr/gen_test_vectors.py) generates the vectors. Each expected result is written by
  hand from this specification.
* [`finder_model.py`](bip-pwlr/finder_model.py) models the key-derivation incentive, finder share and competition for
  block slots.

The model is not a node implementation. It does not validate legacy scripts, signatures or rescue protocols. Each input
states whether its current legacy spending conditions are satisfied, whether it is a sunset-valid spend, whether it is
a Taproot input, and the sighash type of each successfully verified signature. Empty and non-verifying signatures are
omitted. It also uses a placeholder definition of a post-quantum output, since that is set by the sunset proposal. A
full node implementation depends on the sunset proposal and its post-quantum output types being implemented first. The
model uses the placeholder `RESERVE` script specified above and checks the block-wide reserve-input rule and gradual
release.

## Changelog

* __0.15.0__ (2026-12-07):
    * Fix each reserve transaction's output and require it to spend every start-of-block reserve output.
    * Release `floor(Q / K)` on a fixed schedule, with new reserve outputs first released in the next block.
    * Remove voluntary release, optional aggregation and dust-stranding caveats, and update reorganization analysis.
* __0.14.1__ (2026-12-07):
    * Correct the reserve share and protect reserve outputs only from `H_sunset`.
    * Bound copied-redemption and cap-threshold reorganization premiums.
    * Clarify voluntary reserve aggregation, release and dust-sized stranding.
    * Define dust standardness, replacement and feerate policy.
* __0.14.0__ (2026-12-07):
    * Replace the single-recipient coinbase mechanism with a public split: at most a quarter to the finder and the rest
      to an on-chain reserve.
    * Release the reserve gradually through one reserve transaction per block, with `K = 2,016`.
    * Make redemptions standard and fee-ranked, while miners construct their own reserve transactions.
    * Update the incentive, fee-sniping, centralization and reference-model analysis.
* __0.13.0__ (2026-12-06):
    * Require PWLR to be deployed with the sunset's consensus rules, and correct its composition with Hourglass.
    * Classify sunset-valid spends before redemptions, and apply block rules and `R` only to redemptions.
    * Apply every active script rule and restrict sighash types only for successfully verified signatures.
    * Correct coinbase underclaims, P2PK timing, relative timelocks and who may confirm a redemption.
    * Rename the retained path to "sunset-valid spend" and clarify that PWLR never invalidates it.
    * Exempt redemption outputs from Phase A, and specify sighash and payee-commitment encoding byte-for-byte.
    * Correct the cap floor, sunset-era comparison, first-century throughput and related rationale.
    * Reconcile signature-free outputs, rescue front-running and the effects of operator competition.
    * Update the reference-model description.
* __0.12.0__ (2026-12-06):
    * Correct the relationship with BIP 361: its Phase B is a rescue protocol, not a freeze. PWLR now keeps Phase B's
      rescue path and adds redemption as a second spending path, instead of replacing Phase B.
    * Open redemption in two stages: P2PK outputs from `H_sunset`, and every other legacy output from `H_redeem`, after
      a grace period of about five years.
    * Define a restricted UTXO by its `scriptPubKey` when spent, which covers remainders and legacy outputs created
      after `H_sunset`.
    * Answer BIP 361's objection to throttled redemption, and describe PWLR as an alternative to Hourglass for P2PK.
* __0.11.2__ (2026-12-06):
    * Add the mailing-list discussion link to the header.
* __0.11.1__ (2026-12-06):
    * Correct the description of Hourglass: it limits the rate of P2PK spending but not where coins go. Note that the
      initial cap matches Hourglass V2's limit, and cite Quantum Landmines as related work.
* __0.11.0__ (2026-12-06):
    * Add a reference model and test vectors.
    * Require a partial redemption's remainder to be greater than zero.
    * Note that redemptions of outputs needing no signature can have their payee commitment replaced.
* __0.10.0__ (2026-12-06):
    * Specify activation: PWLR replaces the sunset's freeze phase (BIP 361 Phase B) in the same deployment, or may be
      deployed as its own soft fork; it must activate before `H_sunset` and is incompatible with a freeze.
    * Correct Backward Compatibility to describe PWLR as an alternative to the freeze.
* __0.9.1__ (2026-12-06):
    * Define a post-quantum output by reference to the sunset proposal; PWLR selects no signature scheme.
* __0.9.0__ (2026-12-06):
    * Make redemption transactions non-standard and non-relayed; key holders deliver them directly to the payee's
      miner. Require block templates to include a redemption only with a matching coinbase.
* __0.8.1__ (2026-12-06):
    * State that each block's cap is computed from its parent's redeemed total, describe what happens when the cap
      reaches zero, and note that PWLR sets no minimum floor.
    * Describe predictable step-downs as the main trade-off of the halving cap.
* __0.8.0__ (2026-12-06):
    * Replace the supply-based cap with one that halves each time a further `R_HALF` (1,000,000 BTC) has been
      redeemed, starting at `CAP_MAX` (1 BTC). Remove the restricted-supply total `S`.
* __0.7.1__ (2026-12-06):
    * Clarify that PWLR adds no priority rule between recovery and redemption, and does not override one defined by the
      sunset proposal.
* __0.7.0__ (2026-12-06):
    * Add "Competing redemptions": the payee commitment prevents redirection, not competition, and the cap limits the
      resulting reorganization incentive.
    * Add the effect of the payee rule on pools that pay miners directly, and a more cautious view of centralization.
    * Expand the confiscation rationale: retirement and disposition are separate questions; supply effects of a
      freeze versus PWLR.
* __0.6.0__ (2026-12-05):
    * Rely on the sunset proposal's ownership-recovery mechanism, with no priority over redemption: the first valid
      spend wins.
* __0.5.1__ (2026-12-05):
    * Describe how owners of timelocked outputs and outputs tied to pre-signed transactions can redeem through a
      miner.
* __0.5.0__ (2026-12-05):
    * Make every non-post-quantum UTXO at `H_sunset` a restricted UTXO, with no distinction between output types.
* __0.4.0__ (2026-12-05):
    * Add payee commitment: the coinbase of a block containing a redemption must pay everything to a payee script
      signed into the redemption.
    * Propose a redemption cap based on the remaining restricted supply, with a 1 BTC ceiling.
* __0.3.0__ (2026-12-05):
    * Initial draft in BIP format.

## References

* [BIP 361: Post Quantum Migration and Legacy Signature Sunset][bip361]
* [Introducing Hourglass][hourglass]
* [Hourglass V2 Update (Bitcoin Optech Newsletter, 2026-03-06)][hourglass2]
* [Bitcoin Optech: Fee Sniping][fee-sniping]
* [Bitcoin Optech: Out-of-band fees][oob-fees]
* [Quantum Landmines and Vulnerable Coin Auctions (bitcoindev, 2026-11-04)][landmines]

[bip361]: https://github.com/bitcoin/bips/blob/master/bip-0361.mediawiki
[hourglass]: https://mirror.b10c.me/lists/bitcoindev/4f35a82a-bedb-4d4d-9de2-2dbc340b18acn%40googlegroups.com/T/
[hourglass2]: https://bitcoinops.org/en/newsletters/2026/03/06/
[fee-sniping]: https://bitcoinops.org/en/topics/fee-sniping/
[oob-fees]: https://bitcoinops.org/en/topics/out-of-band-fees/
[landmines]: https://gnusha.org/pi/bitcoindev/40a9f73d-481f-47e6-a64b-acfb2c7f4fa8n@googlegroups.com/

## Copyright

This BIP is licensed under the BSD 2-Clause License.
