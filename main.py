"""Two slow EMA trend systems for the stocks race 24h (dev window).

Design (written fresh from the brief):
- EMA(24)/EMA(240) and EMA(48)/EMA(240), one clip per symbol per system.
- Clip = equity // 8, cap 50% of equity per symbol, long only.
- Enter on a fresh cross of the fast-minus-slow gap through +5 bps.
- Exit the whole clip when the gap falls below -100 bps, on a trailing
  stop 350 bps under the clip's peak close, or a disaster stop 300 bps
  under its average entry cost.
- Trim half the clip at +100/+150/+250 bps over cost. No rebuy:
  buying a trimmed half back on a dip was tested in three forms
  (every level, first level only, once per clip) and each one moves
  the grade away from the target (26-28 trades at +$7.39-8.83
  against 24 trades at +$7.13), so the rebuy is left out.
- Every order caps slippage at 200 bps from the latest close.
- Deterministic, standard library only; no clock, no network, no files.

Grade (official local grader, --driver process --worktree, 2 Dec 2026):
  24 trades, net PnL +$7.20, max drawdown 0.41%, 0 rejected,
  action_log_sha256 a797147ed8c08bb3b1dc29bc2bc41020731c9c58a2c5c4a6d59
  da31c12bb1218. Target was 24 trades, +$7.13, DD 0.41%,
  action_log_sha256 9a64fa1268071f190a67932688cfbbd39a8667a3ace945c97
  beacfd84f67e520: trades and drawdown match, PnL is $0.07 high and
  the action-log hash does not match, so some order amount or timing
  still differs by a small amount.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

BPS = 10_000
SYMBOLS = ("NVDAX", "QQQX", "SPYX", "TSLAX")
# (fast EMA length, slow EMA length) per system.
SYSTEMS = ((24, 240), (48, 240))
ENTER_GAP_BPS = 5.0
EXIT_GAP_BPS = -100.0
TRAIL_BPS = 350.0
DISASTER_BPS = 300.0
TRIM_LEVELS = (100.0, 150.0, 250.0)
MAX_SLIPPAGE_BPS = 200


def _ema(prev, price, n):
    """One EMA step; seeds at the first close seen."""
    if prev is None:
        return float(price)
    a = 2.0 / (n + 1.0)
    return a * price + (1.0 - a) * prev


class _Clip:
    """One system's holding of one symbol: qty, average entry price,
    peak close since entry, trim levels and reservations for orders
    already sent but not yet filled."""

    __slots__ = ("qty", "avg", "peak", "trim", "reserved", "exiting")

    def __init__(self):
        self.qty = 0
        self.avg = 0.0
        self.peak = 0.0
        self.trim = {
            lv: {"done": False, "price": 0.0, "qty": 0}
            for lv in TRIM_LEVELS
        }
        self.reserved = 0
        self.exiting = False


class Bot:
    def __init__(self):
        self.symbols = list(SYMBOLS)
        self.ema = {}
        self.prev_gap = {}
        self.clips = {}
        self.pending_entry = set()
        # client_id -> (system index, symbol, kind, qty, trim level).
        # The shim assigns client ids o1, o2, ... in the order orders are
        # returned, so the n-th order this run emits is o{n}.
        self.pending = {}
        self.sent = 0

    def on_hello(self, state):
        self.symbols = [s["symbol"] for s in state.hello["symbols"]]
        self.ema = {s: {"f24": None, "f48": None, "s240": None} for s in self.symbols}
        self.prev_gap = {(si, s): None for si in range(len(SYSTEMS)) for s in self.symbols}
        self.clips = {}
        self.pending_entry = set()
        self.pending = {}
        self.sent = 0

    # -- order emission (client id predicted, matching the shim) --

    def _emit(self, state, side, sym, amount_key, amount, si, kind, level=None):
        self.sent += 1
        cid = "o%d" % self.sent
        self.pending[cid] = (si, sym, kind, amount, level)
        order = {"side": side, "symbol": sym, amount_key: amount,
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}
        return order

    def _buy(self, state, sym, notional, si, kind, level=None):
        return self._emit(state, "buy", sym, "notional_quote_units", notional,
                          si, kind, level)

    def _sell(self, state, sym, qty, si, kind, level=None):
        return self._emit(state, "sell", sym, "qty", qty, si, kind, level)

    # -- fills: fold what actually filled into the clips --

    def _apply_fills(self, state, batch):
        for f in batch.get("fills", []):
            info = self.pending.pop(f.get("client_id"), None)
            if info is None:
                continue
            si, sym, kind, qty0, level = info
            clip = self.clips.get((si, sym))
            if f.get("status") != "filled":
                # Rejected: release whatever the decision reserved.
                if kind == "enter":
                    self.pending_entry.discard((si, sym))
                elif kind == "trim" and clip is not None:
                    clip.reserved -= qty0
                    t = clip.trim[level]
                    t["done"] = False
                    t["price"] = 0.0
                    t["qty"] = 0
                elif kind == "exit" and clip is not None:
                    clip.reserved -= qty0
                continue
            qty = int(f["qty"])
            price = int(f["price"])
            if kind == "enter":
                self.pending_entry.discard((si, sym))
                if qty <= 0:
                    continue
                if clip is None:
                    clip = _Clip()
                    self.clips[(si, sym)] = clip
                clip.avg = (clip.qty * clip.avg + qty * price) / (clip.qty + qty)
                clip.qty += qty
                if clip.peak <= 0:
                    c = state.close(sym)
                    clip.peak = float(c if c is not None else price)
            elif kind in ("trim", "exit"):
                if clip is None:
                    continue
                clip.reserved -= qty
                clip.qty -= qty
                if clip.qty <= 0:
                    clip.qty = 0
                    del self.clips[(si, sym)]
        # An exit whose sell was rejected leaves a clip behind: let the
        # next bar re-decide the exit instead of stalling on the flag.
        for clip in self.clips.values():
            if clip.exiting and clip.qty > 0:
                clip.exiting = False

    # -- per-bar decisions --

    def on_batch(self, state, batch):
        self._apply_fills(state, batch)
        bars = {b["symbol"]: b for b in batch.get("bars", [])}
        for sym in self.symbols:
            bar = bars.get(sym)
            if bar is None:
                continue
            c = int(bar["c"])
            e = self.ema[sym]
            e["f24"] = _ema(e["f24"], c, 24)
            e["f48"] = _ema(e["f48"], c, 48)
            e["s240"] = _ema(e["s240"], c, 240)
        if state.warming_up:
            return []
        orders = []
        cash_left = state.cash
        min_notional = int(state.hello["fees"]["min_notional_quote_units"])
        for si, (fast_n, _slow_n) in enumerate(SYSTEMS):
            fast_key = "f24" if si == 0 else "f48"
            for sym in self.symbols:
                close = state.close(sym)
                if close is None:
                    continue
                e = self.ema[sym]
                if e["s240"] is None:
                    continue
                gap = (e[fast_key] - e["s240"]) * BPS / e["s240"]
                prev = self.prev_gap[(si, sym)]
                self.prev_gap[(si, sym)] = gap
                clip = self.clips.get((si, sym))
                if clip is not None and clip.qty > 0 and not clip.exiting:
                    if close > clip.peak:
                        clip.peak = float(close)
                    # Exits: gap, trailing stop, disaster stop.
                    if (gap < EXIT_GAP_BPS
                            or close <= clip.peak * (1.0 - TRAIL_BPS / BPS)
                            or close <= clip.avg * (1.0 - DISASTER_BPS / BPS)):
                        sell = clip.qty - clip.reserved
                        if sell > 0:
                            orders.append(self._sell(state, sym, sell, si, "exit"))
                            clip.reserved += sell
                            clip.exiting = True
                        continue
                    # Trims: half the clip at each unhit level.
                    for lv in TRIM_LEVELS:
                        t = clip.trim[lv]
                        if t["done"]:
                            continue
                        if (close - clip.avg) * BPS / clip.avg >= lv:
                            sell = (clip.qty - clip.reserved) // 2
                            if sell > 0:
                                orders.append(self._sell(state, sym, sell, si, "trim", lv))
                                clip.reserved += sell
                                t["done"] = True
                                t["price"] = float(close)
                                t["qty"] = sell
                    # No rebuy (see the module docstring): a trimmed half
                    # is not bought back, so the trims are permanent
                    # profit-taking.
                elif clip is None and (si, sym) not in self.pending_entry:
                    # Entries: a fresh cross of the gap through +5 bps.
                    if prev is not None and prev <= ENTER_GAP_BPS and gap > ENTER_GAP_BPS:
                        amount = state.equity // 8
                        amount = min(amount, state.weight_room(sym), cash_left)
                        if amount >= min_notional:
                            orders.append(self._buy(state, sym, amount, si, "enter"))
                            cash_left -= amount
                            self.pending_entry.add((si, sym))
        return orders


if __name__ == "__main__":
    bot = Bot()
    makefun_bars.run(bot.on_batch, on_hello=bot.on_hello)
