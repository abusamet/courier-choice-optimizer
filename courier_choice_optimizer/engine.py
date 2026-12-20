# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Cost math, regret-based allocation, baselines, sensitivity, break-even.

Formulas (also in README):
  extra_kg        = ceil(max(0, weight_kg - included_weight_kg))  # whole-kg steps
  delivery_charge = base_charge + extra_kg * per_extra_kg
  cod basis       = cod_amount (gross) or max(0, cod_amount - delivery) (net)
  cod_fee         = clamp(basis * cod_fee_percent/100, cod_fee_min, cod_fee_max)
                    (0 when cod_amount == 0)
  VAT (assumption)= vat_percent applied to (delivery_charge + cod_fee) when
                    delivered, and to (delivery_charge + return_charge) when returned
  carrying_cost   = cod_amount * annual_capital_rate% * payout_delay_days/365
  delivered_cost  = delivery + cod_fee + VAT + carrying_cost
  returned_cost   = delivery + return_charge + VAT_on_returned
  expected_cost   = p*delivered + (1-p)*returned,  p = success_rate
  cost_per_successful = expected_cost / p
  ranking_cost    = expected_cost + speed_penalty_per_day * avg_delivery_days
                    (speed penalty ranks only; it is not money cost)
"""
import math
from dataclasses import replace

from .models import AllocationResult, Assignment, CostBreakdown, Unassigned


def compute_cost(order, courier, annual_capital_rate=0.0, speed_penalty_per_day=0.0):
    if order.zone not in courier.zones:
        raise ValueError(f"{courier.name} does not serve zone {order.zone!r}")
    z = courier.zones[order.zone]
    extra_raw = max(0.0, order.weight_kg - z.included_weight_kg)
    extra_kg = int(math.ceil(extra_raw)) if extra_raw > 0 else 0
    delivery = z.base_charge + extra_kg * z.per_extra_kg
    if order.cod_amount == 0:
        cod_fee = 0.0
    else:
        basis = order.cod_amount if z.cod_fee_basis == "gross" else max(0.0, order.cod_amount - delivery)
        cod_fee = basis * z.cod_fee_percent / 100.0
        cod_fee = max(cod_fee, z.cod_fee_min)
        if z.cod_fee_max is not None:
            cod_fee = min(cod_fee, z.cod_fee_max)
    vat_delivered = (delivery + cod_fee) * z.vat_percent / 100.0
    carrying = order.cod_amount * (annual_capital_rate / 100.0) * courier.payout_delay_days / 365.0
    delivered = delivery + cod_fee + vat_delivered + carrying
    if z.return_charge_type == "flat":
        return_charge = z.return_charge_value
    elif z.return_charge_type == "percent_of_delivery":
        return_charge = delivery * z.return_charge_value / 100.0
    else:  # free
        return_charge = 0.0
    vat_returned = (delivery + return_charge) * z.vat_percent / 100.0
    returned = delivery + return_charge + vat_returned
    p = courier.success_rate
    expected = p * delivered + (1 - p) * returned
    speed_penalty = speed_penalty_per_day * courier.avg_delivery_days
    return CostBreakdown(
        order_id=order.order_id, courier_name=courier.name, zone=order.zone,
        extra_kg=extra_kg, delivery_charge=delivery, cod_fee=cod_fee,
        vat_on_delivered=vat_delivered, carrying_cost=carrying,
        delivered_cost=delivered, return_charge=return_charge,
        vat_on_returned=vat_returned, returned_cost=returned,
        success_rate=p, expected_cost=expected,
        cost_per_successful=expected / p if p > 0 else math.inf,
        speed_penalty=speed_penalty, ranking_cost=expected + speed_penalty,
        avg_delivery_days=courier.avg_delivery_days,
        payout_delay_days=courier.payout_delay_days, cod_amount=order.cod_amount,
    )


def _effective_capacity(courier, total_orders, max_share_percent):
    cap = courier.daily_capacity
    if max_share_percent is not None:
        share_cap = int(math.floor(total_orders * max_share_percent / 100.0))
        cap = share_cap if cap is None else min(cap, share_cap)
    return cap  # None = unlimited


def allocate(orders, rate_card, annual_capital_rate=0.0, speed_penalty_per_day=0.0,
             max_share_percent=None):
    if max_share_percent is not None and not (0 < max_share_percent <= 100):
        raise ValueError("max_share_percent must be in (0, 100]")
    # Cost options per order
    options = {}
    for order in orders:
        opts = [compute_cost(order, c, annual_capital_rate, speed_penalty_per_day)
                for c in rate_card.couriers if order.zone in c.zones]
        opts.sort(key=lambda b: (b.ranking_cost, b.courier_name))
        options[order.order_id] = opts

    def regret(order):
        opts = options[order.order_id]
        if len(opts) < 2:
            return float("inf") if opts else 0.0
        return opts[1].ranking_cost - opts[0].ranking_cost

    remaining = {c.name: _effective_capacity(c, len(orders), max_share_percent)
                 for c in rate_card.couriers}
    result = AllocationResult()
    # High priority first within equal regret; deterministic tie-breaks.
    ordered = sorted(orders, key=lambda o: (-regret(o), 0 if o.priority == "high" else 1, o.order_id))
    for order in ordered:
        opts = options[order.order_id]
        if not opts:
            result.unassigned.append(Unassigned(order, f"no courier serves zone '{order.zone}'"))
            continue
        placed = None
        for b in opts:
            cap = remaining[b.courier_name]
            if cap is None or cap > 0:
                placed = b
                if cap is not None:
                    remaining[b.courier_name] = cap - 1
                break
        if placed is None:
            result.unassigned.append(Unassigned(order, "all serving couriers at capacity"))
        else:
            result.assignments.append(Assignment(order, placed))
    result.assignments.sort(key=lambda a: a.order.order_id)
    result.unassigned.sort(key=lambda u: u.order.order_id)

    for c in rate_card.couriers:
        mine = [a for a in result.assignments if a.breakdown.courier_name == c.name]
        result.totals_per_courier[c.name] = {
            "orders": len(mine),
            "expected_cost": sum(a.breakdown.expected_cost for a in mine),
            "expected_delivered": sum(a.breakdown.success_rate for a in mine),
            "expected_cod_collected": sum(a.order.cod_amount * a.breakdown.success_rate for a in mine),
            "capacity": _effective_capacity(c, len(orders), max_share_percent),
        }
    result.total_expected_cost = sum(a.breakdown.expected_cost for a in result.assignments)
    result.total_expected_delivered = sum(a.breakdown.success_rate for a in result.assignments)
    result.total_expected_cod_collected = sum(
        a.order.cod_amount * a.breakdown.success_rate for a in result.assignments)
    result.baseline = single_courier_baseline(orders, rate_card, annual_capital_rate, speed_penalty_per_day)
    if result.baseline is not None and not result.unassigned:
        result.savings_vs_baseline = result.baseline["total_expected_cost"] - result.total_expected_cost
    return result


def single_courier_baseline(orders, rate_card, annual_capital_rate=0.0, speed_penalty_per_day=0.0):
    """Cheapest courier that could take ALL orders (daily_capacity respected,
    max-share ignored, since a single courier is by definition 100%)."""
    best = None
    for c in rate_card.couriers:
        if any(o.zone not in c.zones for o in orders):
            continue
        if c.daily_capacity is not None and c.daily_capacity < len(orders):
            continue
        total = sum(compute_cost(o, c, annual_capital_rate, speed_penalty_per_day).expected_cost
                    for o in orders)
        if best is None or (total, c.name) < (best["total_expected_cost"], best["courier"]):
            best = {"courier": c.name, "total_expected_cost": total, "orders": len(orders)}
    return best


def sensitivity_sweep(orders, rate_card, shifts_pp=(-10, -5, 0, 5, 10),
                      annual_capital_rate=0.0, speed_penalty_per_day=0.0, max_share_percent=None):
    """Recompute allocation when every courier's success rate shifts by pp."""
    rows = []
    for shift in shifts_pp:
        shifted = replace(rate_card, couriers=[
            replace(c, success_rate=min(1.0, max(0.01, c.success_rate + shift / 100.0)))
            for c in rate_card.couriers])
        res = allocate(orders, shifted, annual_capital_rate, speed_penalty_per_day, max_share_percent)
        counts = {k: v["orders"] for k, v in res.totals_per_courier.items()}
        winner = max(sorted(counts), key=lambda k: counts[k]) if counts and max(counts.values()) else None
        rows.append({"success_shift_pp": shift, "total_expected_cost": res.total_expected_cost,
                     "assigned": len(res.assignments), "unassigned": len(res.unassigned),
                     "winner_courier": winner, "orders_per_courier": counts})
    return rows


def break_even_success(b1, b2):
    """Common success rate p where expected costs of two breakdowns cross.

    expected(p) = returned + p*(delivered - returned). Returns p in [0,1]
    or None when there is no crossing in range."""
    d1, r1 = b1.delivered_cost, b1.returned_cost
    d2, r2 = b2.delivered_cost, b2.returned_cost
    denom = (d1 - r1) - (d2 - r2)
    if abs(denom) < 1e-12:
        return None
    p = (r2 - r1) / denom
    return p if 0.0 <= p <= 1.0 else None


def top_two_break_even(orders, rate_card, annual_capital_rate=0.0, speed_penalty_per_day=0.0):
    """Break-even for the top-2 couriers on the first order (by order_id)."""
    if not orders:
        return None
    order = sorted(orders, key=lambda o: o.order_id)[0]
    opts = sorted((compute_cost(order, c, annual_capital_rate, speed_penalty_per_day)
                   for c in rate_card.couriers if order.zone in c.zones),
                  key=lambda b: (b.ranking_cost, b.courier_name))
    if len(opts) < 2:
        return None
    return {"order_id": order.order_id, "courier_a": opts[0].courier_name,
            "courier_b": opts[1].courier_name,
            "break_even_success_rate": break_even_success(opts[0], opts[1])}
