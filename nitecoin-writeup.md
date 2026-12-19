# Nitecoin — Web3 (421 pts)

**CTF:** nitectf
**Category:** Web3
**Points:** 421
**Solves:** 11
**Author:** fudgesupreme
**Target:** `nitecoin.challsa.nitectf.com`

## Challenge Description

> Hello check out my flashloan service

The challenge ships a small set of Solidity contracts: a `Setup` contract, a `Vault`, a lending `Pool`, a `Bridge`, and a `NITE` ERC20 token used as collateral/loan currency. The win condition, checked by `Setup.isSolved()`, is that the `Vault` contract's ETH balance reaches zero.

## Summary

The vault is supposed to hold exactly as much ETH as it has recorded as locked collateral. In practice it holds **10 ETH** while its internal accounting (`locked[BORROWER]`) only tracks **5 ETH**, because:

- `new Vault{value: 5 ether}(...)` sends 5 ETH during construction that is never recorded anywhere.
- A subsequent `vault.lockCollateral{value: 5 ether}(BORROWER)` call records only that second 5 ETH, setting `locked[BORROWER] = 5 ether`.

So the vault's real balance is double what its bookkeeping says. Combined with two other bugs, this untracked 5 ETH can be extracted twice, fully draining the vault.

## The Three Bugs

1. **Unrestricted minting.** `NITE.mint()` has no access control, so anyone can mint an unlimited amount of NITE tokens. This made the advertised "flash loan service" irrelevant — there was no need to borrow NITE at all; minting the 10,000 NITE required to trigger liquidation was free.

2. **Untracked collateral.** As described above, the vault's actual ETH balance (10) exceeds what `locked[BORROWER]` accounts for (5), leaving 5 ETH effectively invisible to the contract's own logic.

3. **Reentrancy during collateral release.** `Vault.releaseCollateral` sends ETH via `liquidator.call{value: amount}(...)` *before* decrementing `locked[BORROWER]`. Separately, `Bridge.retryDelivery()` will re-deliver a release that is still marked pending, because the `Bridge` only clears its pending state *after* `_deliver` returns. By calling `retryDelivery()` from inside the `receive()` callback triggered by the first payout, the still-pending release fires a second time — paying out another 5 ETH before `locked` is ever decremented. The second `locked -= amount` then underflows, but harmlessly, inside an `unchecked` block.

## Exploit Flow

1. Mint 10,000 NITE to the attacking contract (no access control — bug #1).
2. Approve the lending `Pool` to spend the NITE.
3. Call `pool.liquidate(BORROWER)`, which instructs the `Bridge` to release 5 ETH of collateral to the attacker.
4. The `Vault` pays the attacker's contract, triggering its `receive()`.
5. Inside `receive()`, call `bridge.retryDelivery()`. Since the `Bridge` hasn't cleared the pending release yet, it re-delivers — and since `locked` still reads 5 ETH (not yet decremented — bug #3), the `Vault` pays out a second 5 ETH.
6. Total released: 10 ETH. `Vault.balance` → 0. `Setup.isSolved()` → `true`.

### Implementation Gotcha

The reentrancy must be triggered from a function called **after** the exploit contract is deployed — not from its constructor. During contract construction there is no runtime code at the contract's address yet, so the `Vault`'s ETH transfer to it can't invoke `receive()`, and the reentrant call silently never happens (confirmed locally: this produced a partial drain of only 5 ETH with `receive()` never firing). The fix is a two-step `deploy()` then `attack()` call pattern.

## Proof of Concept (local)

Before running against the live instance, the full attack was replayed against an in-process EVM:

- Vault balance: `10 ETH → 0 ETH`
- `Setup.isSolved()`: `true`

## Live Run

Against the deployed instance:

- Authenticated to the CTF platform and solved the instancer's kctf proof-of-work gate (difficulty 10000).
- Launched a private instance.
- Deployed the exploit contract, then called `attack()`.
- Result: `Vault.balance` went `10 ETH → 0 ETH`, `Setup.isSolved()` returned `true`.

## Flag

```
nite{br0_y0u_r0bbed_n0w_m3_1m_s4d}
```

## Files

- `Exploit.sol` — the exploit contract (mint, approve, liquidate, reenter via `retryDelivery`)
- `solve.py` — deploys the exploit and drives the two-step attack against a live RPC endpoint
- `localtest.py` — local in-process EVM proof of the exploit
- `pow.py` — solver for the instancer's kctf proof-of-work gate
