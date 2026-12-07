#!/usr/bin/env python3
"""Finder-income model for a PWLR "public split".

Question: with a fixed finder's share, is there enough incentive for quantum operators to redeem at all?

All amounts are in BTC. Key-derivation cost is unknown, so it is a scenario input, not a forecast.
Prints markdown tables.
"""
import json
import os

BLOCKS_PER_YEAR = 52_560
SHARES = [0.10, 0.25, 0.50, 1.00]          # 1.00 = no split (Hourglass-like: the finder keeps it all)
CAPS = {"1 BTC cap": 1.0, "0.25 BTC cap": 0.25}
KEY_COST_SCENARIOS = [                      # cost to derive ONE private key, in BTC (hypothetical)
    ("Early: 100 BTC/key", 100.0),
    ("Maturing: 10 BTC/key", 10.0),
    ("Cheap: 1 BTC/key", 1.0),
    ("Commodity: 0.1 BTC/key", 0.1),
]
COIN_SIZES = [0.01, 0.1, 1, 10, 50, 500]
P2PK_50_COINS = 34_000                     # ~1.7M BTC in ~50 BTC P2PK outputs (commonly cited; not verified)


def pct(s):
    return f"{int(s * 100)}%"


out = []
p = out.append

# 1. Ceiling on what all finders together can earn per year (first cap tier, a redemption in every block).
p("## 1. Most that all finders together can earn per year\n")
p("A redemption in every block, first cap tier. Miners as a group get the rest of the cap.\n")
p("| Finder's share | " + " | ".join(CAPS) + " |")
p("|---|" + "---|" * len(CAPS))
for s in SHARES:
    p(f"| {pct(s)} | " + " | ".join(f"{s * c * BLOCKS_PER_YEAR:,.0f} BTC" for c in CAPS.values()) + " |")

# 2. Smallest coin worth redeeming: share * V must exceed the cost of deriving its key.
p("\n## 2. Smallest coin worth redeeming\n")
p("A finder redeems a coin only if its share of the coin is worth more than deriving the key: "
  "`share x coin value > key cost`, so the smallest worthwhile coin is `key cost / share`.\n")
p("| Key cost scenario | " + " | ".join(pct(s) for s in SHARES) + " |")
p("|---|" + "---|" * len(SHARES))
chart = []
for name, c in KEY_COST_SCENARIOS:
    p(f"| {name} | " + " | ".join(f"{c / s:,.1f} BTC" for s in SHARES) + " |")
    for s in SHARES:
        chart.append({"scenario": name, "share": f"finder {pct(s)}", "smallest_coin_btc": round(c / s, 3)})

# 3. Profit per key for typical coin sizes at a 25% share.
p("\n## 3. Finder's profit per key at a 25% share\n")
p("Profit = 25% x coin value - key cost. Negative means nobody bothers (the coin simply waits).\n")
p("| Coin size | " + " | ".join(n for n, _ in KEY_COST_SCENARIOS) + " |")
p("|---|" + "---|" * len(KEY_COST_SCENARIOS))
for v in COIN_SIZES:
    p(f"| {v:g} BTC | " + " | ".join(f"{0.25 * v - c:+,.2f}" for _, c in KEY_COST_SCENARIOS) + " |")

# 4. Slot scarcity: how long the 50 BTC P2PK coins alone would occupy every redemption slot,
#    with the cap halving each time R_HALF more has been redeemed.
def years_to_redeem(total, cap_max, r_half):
    years, redeemed, cap = 0.0, 0.0, cap_max
    while redeemed < total:
        chunk = min(r_half - (redeemed % r_half), total - redeemed)
        years += chunk / (cap * BLOCKS_PER_YEAR)
        redeemed += chunk
        if redeemed % r_half == 0:
            cap /= 2
    return years

p("\n## 4. Are block slots scarce?\n")
p(f"About {P2PK_50_COINS:,} P2PK coins of 50 BTC, {P2PK_50_COINS * 50:,} BTC in all (a commonly cited estimate, "
  "not verified). Minimum time to redeem them all, with a redemption in every block and the cap halving as designed:\n")
p("| Cap design | Years of every slot |")
p("|---|---|")
for n, cmax, rh in [("1 BTC, halving every 1,000,000 BTC", 1.0, 1_000_000), ("0.25 BTC, halving every 250,000 BTC", 0.25, 250_000)]:
    p(f"| {n} | {years_to_redeem(P2PK_50_COINS * 50, cmax, rh):,.0f} |")

# 5. Who gets the surplus once slots are scarce.
p("\n## 5. Where the surplus goes when slots are scarce (25% share, 50 BTC coin, 1 BTC cap)\n")
p("| Key cost | Finder's gross per block | Finder's cost per block | Surplus per block a finder could bid as fee |")
p("|---|---|---|---|")
for name, c in KEY_COST_SCENARIOS:
    gross = 0.25 * 1.0                  # 25% of each 1 BTC slice
    cost = c / 50                       # one key spread over the coin's 50 slices
    p(f"| {name} | {gross:.3f} BTC | {cost:.3f} BTC | {max(gross - cost, 0):.3f} BTC |")

text = "\n".join(out)
print(text)
