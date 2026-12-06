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
  Version: 0.11.2
  Requires: 361
```

## Abstract

This document proposes Proof-of-Work Restricted Legacy Redemption (PWLR), a consensus change that replaces the freeze
phase of a legacy signature sunset such as [BIP 361][bip361] (its Phase B). After the sunset, all legacy
UTXOs, meaning every output not held in a post-quantum output type, can no longer be spent normally. Instead, they can be *redeemed*: a transaction that
satisfies the original legacy spending conditions may move value out of such a UTXO only as a transaction fee, which is
collected by the miner of the block through the coinbase transaction. Redemption is limited to one legacy UTXO per block
and to a consensus-enforced maximum value per block. Any unredeemed balance stays locked under the original script and
the same restrictions.

The intent is to tie the value that sufficiently capable quantum computers can recover from exposed elliptic-curve public
keys to Bitcoin's proof-of-work mining reward, so that this value funds the security of the network instead of being
captured independently of it.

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

1. **Freeze.** Permanently disable the vulnerable spending conditions. This may leave a large amount of bitcoin
   unspendable for good.
2. **Allow.** Keep accepting legacy signatures, including those made with quantum-derived private keys. This could
   transfer an extraordinary amount of wealth to whoever first holds a capable quantum computer, which could undermine
   confidence in Bitcoin itself.
3. **Redirect.** Restrict redemption so that the value of vulnerable legacy UTXOs is directed toward the continued
   security of the network.

PWLR specifies the third option. It aims to:

* **Align economic incentives:** couple the value of quantum key recovery to Bitcoin's proof-of-work mining.
* **Fund long-term security:** provide extra mining revenue without changing the supply limit or the issuance schedule.
* **Align adversarial incentives:** give economically motivated quantum computing operators a financial stake in
  Bitcoin's continued operation and value.
* **Keep consensus stable:** cap redemption rewards so they do not create strong incentives to reorganize the chain.

## Specification

The key words "MUST", "MUST NOT", "SHOULD" and "MAY" are to be interpreted as described in RFC 2119.

### Definitions

* **Sunset height (`H_sunset`):** the block height at which the legacy signature sunset would otherwise make spending
  with legacy elliptic-curve signatures invalid (the start of Phase B of [BIP 361][bip361], or the equivalent in
  whichever sunset proposal PWLR is deployed with). PWLR's rules take effect at this height.
* **Restricted UTXO:** any UTXO in the UTXO set at `H_sunset` whose `scriptPubKey` is not a post-quantum output, or a
  remainder output created by a partial redemption (see below). No distinction is made between output types or
  between outputs whose public keys have or have not been revealed.
* **Redeemed total (`R_h`):** the sum, in satoshis, of the redemption fees of all redemption transactions in blocks
  `H_sunset` through `h`. `R_(H_sunset - 1)` is zero. On a reorganization it is restored along with the chain state.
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
  Restricted UTXOs then remain unspendable except through any ownership-recovery mechanism. In practice this point
  cannot be reached with the proposed values: it would require 27,000,000 BTC to be redeemed, more than the total
  supply. Since `R` cannot exceed 21,000,000 BTC, there are at most 21 halvings and the cap never falls below 47
  satoshis. PWLR sets no minimum floor; adding one would be a separate policy choice.
* **Post-quantum output:** any output type that the legacy signature sunset proposal PWLR is deployed with treats as
  quantum-resistant, meaning the output types it leaves spendable after `H_sunset`. PWLR does not define or select a
  signature scheme.
* **Payee commitment:** a transaction output with value zero whose `scriptPubKey` is `OP_RETURN` followed by a single
  data push containing the serialized `scriptPubKey` of a post-quantum output (the **payee script** `P`).

### Redemption transactions

At or after `H_sunset`, a transaction that spends a restricted UTXO is valid only if it is a **redemption transaction**,
meaning it satisfies all of the following:

1. It has exactly one input, and that input spends a restricted UTXO with value `V_in`.
2. The input satisfies the restricted UTXO's original legacy spending conditions under the script validation rules that
   applied before `H_sunset`. The sunset's invalidation of legacy signatures does not apply to this input.
3. Every signature checked for the input commits to all outputs of the transaction: `SIGHASH_ALL`, or
   `SIGHASH_DEFAULT` for Taproot key-path spends. Signatures with any other sighash type make the transaction invalid.
4. Its outputs are one of the following:
   * **Partial redemption:** exactly two outputs. Output 0 has a `scriptPubKey` byte-for-byte identical to the
     `scriptPubKey` of the spent restricted UTXO, with value `V_out` where `V_in - CAP_h <= V_out < V_in` and `V_out > 0`. Output 1 is a
     payee commitment.
   * **Full redemption:** allowed only if `V_in <= CAP_h`. Exactly one output, which is a payee commitment, and
     `V_out = 0`.
5. The redemption fee `F = V_in - V_out` satisfies `0 < F <= CAP_h`, where `h` is the height of the block containing
   the transaction.

A remainder output created by a partial redemption is itself a restricted UTXO.

### Block rules

At or after `H_sunset`:

1. A block MUST NOT contain more than one redemption transaction.
2. If a block contains a redemption transaction whose payee commitment names payee script `P`, every coinbase output
   with a non-zero value MUST have `scriptPubKey` equal to `P`. Zero-value coinbase outputs, such as the witness
   commitment, are unaffected. As a result, the entire block reward (subsidy, ordinary fees and the redemption fee) goes
   to `P`.
3. The existing rule that coinbase outputs may not exceed the block subsidy plus total fees is unchanged. Redemption fees
   are counted as ordinary fees.
4. The existing coinbase maturity rule (100 blocks) is unchanged and applies to the redeemed value.

### Ownership recovery

PWLR defines no ownership-recovery mechanism of its own. Any recovery mechanism defined by the sunset proposal that
PWLR is deployed with (such as the one discussed in [BIP 361][bip361]) continues to apply to restricted UTXOs
unchanged.

PWLR adds no priority rule of its own between recovery and redemption. If a recovery spend and a redemption are both
valid under the combined consensus rules and conflict over the same UTXO, the conflict is resolved by Bitcoin's
ordinary rules for conflicting spends, as for any other UTXO. Any priority rule that the sunset proposal itself defines
is unaffected.

### Relay and block template policy (non-consensus)

1. Redemption transactions are non-standard. Nodes SHOULD NOT accept them into their mempools and SHOULD NOT relay
   them.
2. A key holder delivers a signed redemption directly to the miner or pool that controls its payee script. That miner
   adds it to its own block templates.
3. Node software MUST NOT place a redemption transaction in a block template unless the template's coinbase pays the
   redemption's payee script as the block rules require. Implementations SHOULD provide a way for a miner to add a
   redemption to its own templates, together with the matching payee script for the coinbase.
4. Mining pools that accept redemptions SHOULD publish the post-quantum payee script to commit to and a way to submit
   signed redemptions.

### Activation

PWLR is intended to replace Phase B of [BIP 361][bip361], or the equivalent freeze in another sunset proposal, and to be
activated in the same deployment as the rest of that proposal. It therefore specifies no activation mechanism of its
own: the sunset proposal's mechanism and timetable apply, and PWLR's rules take effect at `H_sunset` in place of the
freeze.

PWLR could instead be deployed as its own soft fork, activated separately but taking effect at `H_sunset`. In that case
the other parts of the sunset proposal (such as the ban on sending to legacy outputs, and any ownership-recovery
mechanism) can still apply, but the freeze itself must not also be activated.

In either case:

* PWLR is incompatible with a freeze of legacy spending. If both were enforced, every redemption would be invalid and
  the result would be a freeze.
* PWLR must be activated before `H_sunset`. Once a freeze has taken effect, adding PWLR would loosen the rules and so
  require a hard fork.
* The interval between activation and `H_sunset` must give holders several years of notice to migrate.

## Rationale

### Why redirect to miners rather than freeze or allow

Freezing permanently removes the coins from circulation, and allowing unrestricted spending rewards whoever first
builds a capable quantum computer, with no benefit to the network. PWLR keeps the existing supply limit and issuance
schedule unchanged and redistributes existing bitcoin through the mechanism that already pays for Bitcoin's security.

Quantum key derivation is not SHA-256 proof of work, and the economic similarity between the two does not make them
morally equivalent. PWLR does not reward breaking cryptography for its own sake. It ensures that the economic
opportunity created by obsolete cryptography can be realized only through successful block production, or through an
economic arrangement with someone who produces blocks. The market decides how capital is split between quantum key
derivation and conventional mining.

### Why this is not confiscation

A common objection is that redirecting unmigrated coins to miners confiscates them.

PWLR takes **nothing more from the owner than a freeze does**. Either way, an owner who misses the deadline loses the
coins. PWLR only changes where they go afterwards: to miners, paying for network security, rather than being destroyed
in effect or taken by whoever first builds a capable quantum computer.

This holds because PWLR keeps any ownership-recovery mechanism that the sunset proposal provides (see
[Ownership recovery](#ownership-recovery)). Owners keep every right they would have under a freeze, and gain one more:
they can redeem through a miner.

Whether obsolete spending conditions should be retired is a separate question from what should happen to the coins
that depend on them. PWLR addresses only the second. It is proposed as a complement to a migration policy adopted on
its own merits, not as a reason to adopt one.

A freeze and PWLR do differ in one respect: a freeze removes the affected coins from the spendable supply for good,
while PWLR gradually returns them to circulation through block rewards. Neither creates new bitcoin.

### Why PWLR adds no recovery rules

Ownership recovery is already being designed as part of the sunset proposals. Defining a second mechanism in PWLR
would duplicate that work and add complexity. PWLR therefore relies on whatever mechanism the sunset provides.

Giving recovery priority over redemption would need further rules, such as freezing a coin while an ownership claim
is pending. PWLR adds none: conflicting spends are resolved by Bitcoin's ordinary rules, which in practice means the
first valid spend to be confirmed wins. This is fair:

* **If the public key was never revealed,** no one else can redeem the coin, so the owner is effectively first.
* **If the public key was revealed,** the owner was always going to compete with quantum operators. The migration
  deadline was their opportunity to move first.

### Adversarial incentive alignment

Bitcoin's security does not depend on participants being benevolent. It aligns their self-interest with the integrity
of the network. A quantum-capable entity might otherwise try to acquire vulnerable coins, damage confidence in the
network, or profit from disrupting its value. Under PWLR, an economically motivated quantum operator can profit only by
taking part in, or partnering with, the mining economy. That gives it a financial interest in Bitcoin's continued
operation and value, because destroying that value would destroy its own returns. PWLR cannot stop a deliberately
destructive adversary that is indifferent to profit. It aims to make economically motivated participation more
attractive than disruption.

### Long-term security funding

The block subsidy declines over time, leaving transaction fees as the main source of mining revenue. Restricted
redemption could add mining revenue during and after the post-quantum transition, without new issuance. How far extra
revenue turns into extra hash rate and better security needs further economic analysis.

### Redemption cap

A single legacy UTXO can hold a very large amount of bitcoin. Collecting all of it in one block could create strong
incentives to reorganize the chain to capture it. PWLR therefore uses two independent limits:

* at most one redemption transaction (and so one restricted UTXO) per block; and
* at most `CAP_h` redeemed per block.

For example, with a cap of 1 BTC (the proposed starting cap), a 50 BTC restricted UTXO needs at least 50 blocks to redeem fully. Each
redemption adds 1 BTC to that block's reward, and the remainder keeps its restrictions. For comparison, the block subsidy
at the time of writing is 3.125 BTC, so a 1 BTC cap would increase the maximum reward per block by about a third.

Together, these limits are meant to reduce reorganization incentives, rapid redistribution of coins, concentration of
redemption rewards, and large swings in mining profitability.

Four forms of `CAP` were considered. The figures below assume a redemption in every block, which is the fastest
possible case; in practice the pace is set by how fast quantum operators can derive keys.

* **A fixed amount, such as 1 BTC.** Redemption income would continue at the full amount until redeemable coins ran
  out, and miner revenue would then drop all at once. Long before that it would be many times the block subsidy,
  which falls below 0.1 BTC in the 2040s.
* **A fraction of the block subsidy, such as half.** This halves with every halving, so the total that can ever be
  redeemed after 2030 is only about 250,000 BTC. Most restricted coins would remain locked forever, which in effect is
  a freeze.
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
* **It has no cliff.** Redemption revenue steps down gradually, in the same way as the block subsidy, instead of ending
  on a fixed date.
* **It lasts when it is most useful.** It continues to provide meaningful revenue after the subsidy has become small.
* **It is cheap to compute.** `R` is a running sum of redemption fees. Nodes do not need to examine the UTXO set at
  `H_sunset`.

The main trade-off is that the cap falls in discrete, predictable steps rather than smoothly. As with subsidy
halvings, each step changes miner revenue at once, but everyone can see it coming: the remaining distance to the next
step is public at every block. A smooth formula would avoid steps but be harder to compute exactly and to reason about.

`CAP_MAX = 1 BTC` matches the per-block limit proposed in Hourglass V2, which participants in that discussion
treated as a reasonable focal point. It keeps the gain from replacing a block with a competing redemption small compared with amounts miners
have already declined to reorganize for. Block 840,000, the April 2024 halving block, carried about 37.6 BTC in fees
and remained in the chain. `R_HALF = 1,000,000 BTC` gives roughly two decades at the full cap if redemptions occur in
every block. Both values are open to discussion.

The guiding principle is that legacy redemption should strengthen the incentive to extend the chain, not create
extraordinary incentives to rewrite it.

### Throughput

Roughly 52,560 blocks are mined per year. At the full cap of 1 BTC, the first 1,000,000 BTC would take at least about 19
years to redeem, and each further 1,000,000 BTC twice as long as the one before. Total redemption is not bounded in
advance, but it slows as more is redeemed.

### Why the redemption names its payee

Without a payee commitment, a redemption fee would go to whichever miner confirms the transaction. Once a block containing
a redemption was published, the transaction would be public, and a rival miner could replace that block with its own,
include the same redemption, and take the fee. Redemptions would become a target for fee sniping.

Requiring the coinbase to pay **everything** to the committed payee script prevents this:

* **Rival miners gain nothing from copying it.** A rival that includes someone else's redemption must hand its whole
  block reward to that party. It can still replace the block without the redemption, but then it earns no more than
  from any ordinary block. Copying a published redemption therefore adds no incentive to reorganize. A rival that
  holds its *own* valid redemption of the same coin is a different case; see
  [Competing redemptions](#competing-redemptions).
* **A non-miner cannot simply name itself.** A quantum operator can commit to its own script, but then any miner that
  confirms the redemption gives up its entire block reward, including the subsidy. The operator would in effect have to
  buy the whole block. Realizing redeemed value therefore still requires producing a block, or an economic arrangement
  with someone who does.

The sighash restriction ensures that the legacy signature covers the payee commitment, so neither part can be changed
after signing.

### Competing redemptions

PWLR does not give anyone an exclusive right to redeem a coin, and it does not try to determine who derived a key
first; the protocol could not reliably do so. Several parties may derive the same private key and sign competing,
equally valid redemptions of the same coin, each committed to a different payee. Whichever is confirmed first wins.
As in mining, spending on computation does not guarantee a return.

The payee commitment prevents a signed redemption from being *redirected* to someone else. It does not prevent
competing redemptions. A pool holding its own redemption of a coin that has just been redeemed in another pool's block
could gain by replacing that block with one containing its own redemption. The cap is therefore the main limit on
reorganization incentives created by competing redemptions.

Competition between quantum operators may also reduce centralization pressure, by giving more pools access to
redemption opportunities.

### Why the remainder returns to the original script

Requiring the remainder to go back to the identical `scriptPubKey` ensures that a partial redemption cannot be used to
move coins to a new owner. Every satoshi that leaves a restricted UTXO leaves as a block reward.

### Why every legacy output is eligible

PWLR applies one rule to all legacy outputs: anything not held in a post-quantum output at `H_sunset` can be moved
afterwards only through redemption. It does not try to separate "quantum-vulnerable" outputs from others.

* **It is simple and predictable.** Every holder faces the same deadline and the same rule. The message to users is
  simply: migrate before `H_sunset`.
* **Classification by exposure is unreliable.** Whether a public key has been revealed cannot be fully determined from
  the chain. Keys may have been revealed in spends on other chains or forks, in signed messages, in wallet backups, or
  through address reuse. A rule based on exposure would draw an arbitrary line.
* **Eligibility can be determined exactly.** Classifying by `scriptPubKey` type lets every node decide
  deterministically which UTXOs are restricted. Classifying by script contents would be impossible for P2SH and P2WSH,
  whose scripts are hidden until spent.
* **Hidden keys need no special treatment.** A quantum operator cannot derive a key that has never been revealed, so an
  output with an unrevealed key cannot be redeemed until its owner reveals it. Its owner keeps any recovery
  mechanism the sunset proposal provides; proofs based on hashes remain secure against quantum attacks. If the owner
  instead signs a redemption, the public key becomes visible, and any remainder is then exposed like any other.
* **Outputs that need no signature are harmless to include.** Some legacy scripts, such as hash locks or
  anyone-can-spend outputs, need no signature. Under PWLR their value can still leave only as a capped block reward.
  Because no signature covers the outputs of such a redemption, anyone who sees it can substitute a different payee
  commitment. In practice these coins go to whichever miner redeems them, within the cap.

### Owners who still hold their keys

PWLR also gives an exit to owners who could not migrate in time, such as holders of outputs under a timelock that
expires after `H_sunset`. Under a freeze these coins would be lost for good. Under PWLR their owner can still redeem
them by partnering with a miner:

1. The owner signs a redemption that commits to a pool's payee script.
2. The pool confirms it in a block it mines and pays the owner an agreed share of the redeemed amount.

The original spending conditions still apply, so a timelocked output can be redeemed only after its timelock has
expired. Because each redemption spends the previous remainder, an owner can sign a whole chain of redemptions in
advance, committed to one pool, which confirms one per block it mines.

Revealing the public key in the first redemption exposes the remainder to quantum key derivation. A quantum operator
could then race the owner for later portions. Owners should therefore redeem promptly once they start.

The same route is open to outputs that depend on pre-signed transactions, such as open Lightning channels. Pre-signed
transactions do not have the form of a redemption and become invalid at `H_sunset`, so the parties must cooperate to
sign new redemptions. Mechanisms that rely on broadcasting a pre-signed transaction, such as Lightning penalty
transactions, stop working.

### Why redemptions are not relayed

To ordinary mempool logic, a redemption looks like a transaction paying a fee of up to `CAP_h`, far more than any
normal transaction. Block templates chosen by fee rate would put it near the top of every miner's block. A miner whose
coinbase did not pay the committed payee would then produce an invalid block and waste its work. Because anyone holding
a key to a restricted UTXO, or able to satisfy a restricted script that needs no signature, could broadcast redemptions
naming any payee, relaying them would let an attacker cause miners to produce invalid blocks. Ordinary fee-based
replacement also gives no sensible way to choose between competing redemptions of the same coin.

Relaying redemptions would also bring no benefit. Each redemption names a single payee, and only the miner controlling
that payee can confirm it, so the key holder must already be dealing with that miner. Delivering the transaction
directly avoids any change to mempool, fee-ranking or replacement rules.

### Why the payee must be a post-quantum output

If redeemed value could be paid to a quantum-vulnerable output, it would immediately become exposed again. Requiring
the payee script to be a post-quantum output keeps redeemed value out of the vulnerable set.

PWLR deliberately leaves the choice of post-quantum signature scheme to the sunset and migration proposals. It defines a
post-quantum output by reference to the sunset proposal, so whatever scheme is adopted there applies to PWLR
automatically. This also means that "restricted" in PWLR means exactly "disabled by the sunset", so the two proposals
cannot disagree about which coins are affected.

## Backward Compatibility

Compared with today's consensus rules, PWLR only adds restrictions: after `H_sunset`, legacy UTXOs can be spent only by
redemption transactions, and blocks containing a redemption must meet the coinbase rule. It is therefore a soft fork
relative to the current rules, whether deployed in place of a sunset's freeze phase or as a separate soft fork.

Compared with a freeze such as [BIP 361][bip361] Phase B, PWLR is less restrictive, because it permits redemptions that
a freeze would reject. PWLR is therefore an alternative to the freeze, not an addition to it, and must be adopted
before the freeze takes effect (see [Activation](#activation)).

Wallets and nodes that do not implement PWLR are not affected before `H_sunset`. After `H_sunset`, owners of restricted
UTXOs cannot spend them normally, as under the sunset itself.

## Security Considerations

* **Fee sniping and reorganizations.** Because the coinbase must pay everything to the committed payee, a rival miner
  cannot capture a published redemption by copying it into a replacement block. A rival holding its own competing
  redemption of the same coin can still gain by replacing the block (see
  [Competing redemptions](#competing-redemptions)), and the cap is the main limit on that incentive. Incentives
  across several consecutive blocks need analysis.
* **Mining centralization.** See [Mining centralization](#mining-centralization) below.
* **Out-of-band payment.** A miner and a quantum operator can split redemption proceeds off-chain. PWLR does not prevent
  this. It ensures only that the on-chain value passes through block rewards.
* **Profit-indifferent adversaries.** An attacker that does not care about profit is not deterred by PWLR.
* **Outputs that cannot move before the deadline.** Outputs under a timelock that expires after `H_sunset`, and
  outputs that depend on pre-signed transactions (such as open Lightning channels or vault designs), may be impossible
  to migrate in time. They become restricted like any other legacy output, but their owners can still redeem them
  through a miner (see [Owners who still hold their keys](#owners-who-still-hold-their-keys)). Wallets and protocols
  should still plan to migrate before the deadline.
* **Value returned to key holders.** If pools compete for redemption deals, they may pass most of the redeemed value
  back to the key holder, whether an owner or a quantum operator. Owners would then recover more, but less would remain
  with miners as security funding. How the value divides in practice needs economic analysis.
* **Legitimate owners.** Owners who missed the migration deadline are bound by the same restrictions. They can use
  any recovery mechanism the sunset proposal provides, or redeem through a miner. If their public key has been
  revealed, a quantum operator may spend the coin first.

### Mining centralization

A quantum operator that does not mine must commit each redemption to the payee script of a particular pool, in exchange
for a share of the proceeds. Redemption therefore depends on private arrangements between operators and pools.

This is not a new problem. Private deals between transaction creators and miners already exist as
[out-of-band fees][oob-fees], which Bitcoin developers have identified as a centralization pressure because they tend
to favor larger pools. PWLR would add a new source of privately negotiated mining revenue and so could amplify that
pressure.

It does not follow, however, that quantum operators would deal only with large pools:

* **Redemption is not inherently time-sensitive.** A restricted UTXO that only one party can sign for does not need to
  be confirmed in the next block. A larger pool offers faster and more predictable confirmation, but not necessarily a
  better return. A smaller pool can compete by offering the operator a larger share of the proceeds.
* **Deals do not need to be exclusive.** Each redemption transaction spends a different UTXO. An operator holding keys
  for many restricted UTXOs can sign different transactions for different pools' payee scripts at once, and each pool
  can confirm only its own. Because only one redemption fits in a block, an operator working with a single
  pool can redeem only in that pool's blocks. Dealing with many pools lets it use more of the available slots, which
  rewards working with small pools.

Three factors push back toward large pools and need further analysis:

* **Competition between quantum operators.** Once more than one party can derive the same keys, rival operators race
  to redeem the same UTXOs, and redemption becomes time-sensitive. In that race, a pool that finds blocks more often has
  an advantage.
* **Trust and counterparty risk.** Because of the payee commitment, a leaked redemption cannot be taken by another
  miner. A pool can, however, delay including it or fail to pay the operator its agreed share. Operators may prefer a
  few large, well-known counterparties.
* **Pools that pay miners directly.** Some decentralized pools pay their miners directly from the coinbase, using many
  payout scripts. The rule that every coinbase output must pay the single payee script prevents such pools from
  including redemptions at all. Redemption revenue would then go only to pools that hold miners' funds, which is a
  centralization pressure in its own right.

The protocol cannot guarantee a competitive market for redemption. Exclusive arrangements between dominant quantum
operators and dominant pools deserve particular attention. The cap should therefore be judged against three risks:
redistributing coins too quickly, creating reorganization incentives, and giving pools with exclusive access to
redemptions a lasting advantage over other miners.

A larger security budget is not enough if the means of raising it materially weakens the decentralization of mining.
Other designs, such as publicly accessible redemption incentives or protocol-enforced recovery bounties, may deserve
study. They are not part of this proposal.

## Related Work

PWLR builds on existing post-quantum migration proposals.

* [BIP 361][bip361] specifies post-quantum migration and the sunset of vulnerable legacy signature schemes.
* The Hourglass proposals ([v1][hourglass], [v2][hourglass2]) limit how quickly P2PK outputs can be spent after a
  quantum break. Hourglass V2 allows at most one P2PK output and 1 BTC to be spent per block. It limits the rate of
  spending but does not restrict where the coins go: the spender can send them anywhere.
* [Quantum Landmines and Vulnerable Coin Auctions][landmines] describes collateral, commit-reveal and auction schemes
  for contesting quantum theft of legacy coins. It mentions giving forfeited collateral to miners as one option.

PWLR takes Hourglass V2's limit of one coin and 1 BTC per block as its starting point: it is PWLR's initial cap. PWLR
differs in three ways:

* it applies to every legacy output, not only P2PK;
* redeemed value **must** go to the miner of the block, through the coinbase, rather than to an output of the
  spender's choosing; and
* the cap halves as value is redeemed.

## Open Questions

* The cap parameters `CAP_MAX` and `R_HALF`.
* Fee sniping and reorganization incentives, including cumulative rewards across multiple blocks.
* Mining centralization through exclusive arrangements between quantum operators and pools.
* Whether the payee rule can accommodate pools that pay miners directly through many coinbase outputs.
* Whether publicly accessible redemption incentives or protocol-enforced recovery bounties would reduce centralization
  pressure.
* Out-of-band compensation between miners and quantum operators.
* Whether extra mining revenue leads to a meaningful increase in security.
* How much of the redeemed value pools will keep, and how much they will pass back to key holders.
* PWLR depends on the sunset proposal for ownership recovery, and BIP 361's recovery mechanism is not yet specified.
* Compatibility with other post-quantum migration and sunset proposals, and whether their authors would adopt PWLR in
  place of a freeze.
* The behavior of profit-indifferent or externally paid adversaries.
* A standard interface for submitting redemptions to pools and adding them to block templates.
* The long-term consequences of redistributing bitcoin previously considered permanently lost.

## Reference Implementation

A reference model of the PWLR rules, with test vectors, is in the [bip-pwlr](bip-pwlr/) folder:

* [`reference.py`](bip-pwlr/reference.py) implements the cap, the redemption transaction rules and the block rules.
  Run it to check every test vector.
* [`test_vectors.json`](bip-pwlr/test_vectors.json) lists valid and invalid caps, transactions and blocks, each with
  its expected result and reason.
* [`gen_test_vectors.py`](bip-pwlr/gen_test_vectors.py) generates the vectors. Each expected result is written by
  hand from this specification.

The model is not a node implementation. It does not validate legacy scripts or signatures; each input states whether
its spending conditions are satisfied and which sighash types it uses. It also uses a placeholder definition of a
post-quantum output, since that is set by the sunset proposal. A full node implementation depends on the sunset
proposal and its post-quantum output types being implemented first.

## Changelog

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
