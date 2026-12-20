# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""English / Bangla report rendering (text, JSON dict, CSV rows)."""
import csv
import io

LABELS = {
    "en": {
        "title": "Courier Choice Optimizer", "summary": "Summary",
        "total_orders": "Total orders", "assigned": "Assigned",
        "unassigned": "Unassigned", "expected_total": "Expected total cost (BDT)",
        "expected_delivered": "Expected delivered orders",
        "expected_cod": "Expected COD collected (BDT)",
        "per_courier": "Per courier", "orders": "orders",
        "expected_cost": "expected cost", "baseline": "Single-courier baseline",
        "savings": "Savings vs baseline (BDT)", "assignments": "Assignments",
        "sensitivity": "Sensitivity (success-rate shift)", "break_even": "Break-even",
        "shift": "shift pp", "winner": "winner", "none": "none",
        "no_crossing": "no crossing in [0, 1]",
    },
    "bn": {
        "title": "কুরিয়ার নির্বাচন অপ্টিমাইজার", "summary": "সারসংক্ষেপ",
        "total_orders": "মোট অর্ডার", "assigned": "বরাদ্দকৃত",
        "unassigned": "অবরাদ্দকৃত", "expected_total": "প্রত্যাশিত মোট খরচ (টাকা)",
        "expected_delivered": "প্রত্যাশিত ডেলিভারি হওয়া অর্ডার",
        "expected_cod": "প্রত্যাশিত সংগৃহীত COD (টাকা)",
        "per_courier": "কুরিয়ার অনুযায়ী", "orders": "অর্ডার",
        "expected_cost": "প্রত্যাশিত খরচ", "baseline": "একক কুরিয়ার বেসলাইন",
        "savings": "বেসলাইনের তুলনায় সাশ্রয় (টাকা)", "assignments": "বরাদ্দ তালিকা",
        "sensitivity": "সংবেদনশীলতা বিশ্লেষণ (সাফল্যের হার পরিবর্তন)",
        "break_even": "ব্রেক-ইভেন", "shift": "পরিবর্তন (শতাংশ পয়েন্ট)",
        "winner": "সেরা কুরিয়ার", "none": "নেই",
        "no_crossing": "[0, 1] সীমায় কোনো ক্রসিং নেই",
    },
}


def _money(v):
    return f"{v:,.2f}"


def render_text(result, lang="en", sensitivity=None, break_even=None, errors=None):
    L = LABELS.get(lang, LABELS["en"])
    total = len(result.assignments) + len(result.unassigned)
    lines = [L["title"], "=" * len(L["title"]), "", L["summary"], "-" * len(L["summary"]),
             f"{L['total_orders']}: {total}",
             f"{L['assigned']}: {len(result.assignments)}",
             f"{L['unassigned']}: {len(result.unassigned)}",
             f"{L['expected_total']}: {_money(result.total_expected_cost)}",
             f"{L['expected_delivered']}: {result.total_expected_delivered:.2f}",
             f"{L['expected_cod']}: {_money(result.total_expected_cod_collected)}", "",
             L["per_courier"], "-" * len(L["per_courier"])]
    for name in sorted(result.totals_per_courier):
        t = result.totals_per_courier[name]
        lines.append(f"{name}: {t['orders']} {L['orders']}, "
                     f"{L['expected_cost']} {_money(t['expected_cost'])} BDT")
    lines.append("")
    if result.baseline:
        lines.append(f"{L['baseline']}: {result.baseline['courier']} "
                     f"({_money(result.baseline['total_expected_cost'])} BDT)")
    else:
        lines.append(f"{L['baseline']}: {L['none']}")
    if result.savings_vs_baseline is not None:
        lines.append(f"{L['savings']}: {_money(result.savings_vs_baseline)}")
    lines += ["", L["assignments"], "-" * len(L["assignments"])]
    for a in result.assignments:
        b = a.breakdown
        lines.append(f"{a.order.order_id} -> {b.courier_name} "
                     f"(zone={a.order.zone}, expected={_money(b.expected_cost)}, "
                     f"per_successful={_money(b.cost_per_successful)})")
    for u in result.unassigned:
        lines.append(f"{u.order.order_id} -> UNASSIGNED ({u.reason})")
    if sensitivity:
        lines += ["", L["sensitivity"], "-" * len(L["sensitivity"])]
        for row in sensitivity:
            lines.append(f"{L['shift']} {row['success_shift_pp']:+d}: "
                         f"{L['expected_cost']} {_money(row['total_expected_cost'])} BDT, "
                         f"{L['winner']}: {row['winner_courier']}")
    if break_even:
        p = break_even["break_even_success_rate"]
        val = f"{p:.4f}" if p is not None else L["no_crossing"]
        lines += ["", f"{L['break_even']} ({break_even['order_id']}, "
                      f"{break_even['courier_a']} vs {break_even['courier_b']}): {val}"]
    if errors:
        lines += ["", "Invalid rows:"] + [f"  {e}" for e in errors]
    return "\n".join(lines) + "\n"


def result_to_dict(result, sensitivity=None, break_even=None, errors=None):
    return {
        "summary": {
            "total_orders": len(result.assignments) + len(result.unassigned),
            "assigned": len(result.assignments),
            "unassigned": len(result.unassigned),
            "total_expected_cost": round(result.total_expected_cost, 4),
            "total_expected_delivered": round(result.total_expected_delivered, 4),
            "total_expected_cod_collected": round(result.total_expected_cod_collected, 4),
            "baseline": result.baseline,
            "savings_vs_baseline": (round(result.savings_vs_baseline, 4)
                                    if result.savings_vs_baseline is not None else None),
        },
        "totals_per_courier": result.totals_per_courier,
        "assignments": [{
            "order_id": a.order.order_id, "zone": a.order.zone,
            "weight_kg": a.order.weight_kg, "cod_amount": a.order.cod_amount,
            "priority": a.order.priority, "courier": a.breakdown.courier_name,
            "extra_kg": a.breakdown.extra_kg,
            "delivery_charge": round(a.breakdown.delivery_charge, 4),
            "cod_fee": round(a.breakdown.cod_fee, 4),
            "vat_on_delivered": round(a.breakdown.vat_on_delivered, 4),
            "carrying_cost": round(a.breakdown.carrying_cost, 4),
            "delivered_cost": round(a.breakdown.delivered_cost, 4),
            "return_charge": round(a.breakdown.return_charge, 4),
            "returned_cost": round(a.breakdown.returned_cost, 4),
            "success_rate": a.breakdown.success_rate,
            "expected_cost": round(a.breakdown.expected_cost, 4),
            "cost_per_successful": round(a.breakdown.cost_per_successful, 4),
            "speed_penalty": round(a.breakdown.speed_penalty, 4),
            "ranking_cost": round(a.breakdown.ranking_cost, 4),
        } for a in result.assignments],
        "unassigned": [{"order_id": u.order.order_id, "zone": u.order.zone,
                        "reason": u.reason} for u in result.unassigned],
        "sensitivity": sensitivity,
        "break_even": break_even,
        "invalid_rows": errors or [],
    }


def render_csv(result):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["order_id", "zone", "weight_kg", "cod_amount", "priority", "courier",
                "delivery_charge", "cod_fee", "expected_cost", "cost_per_successful", "status"])
    for a in result.assignments:
        b = a.breakdown
        w.writerow([a.order.order_id, a.order.zone, a.order.weight_kg, a.order.cod_amount,
                    a.order.priority, b.courier_name, f"{b.delivery_charge:.2f}",
                    f"{b.cod_fee:.2f}", f"{b.expected_cost:.2f}",
                    f"{b.cost_per_successful:.2f}", "assigned"])
    for u in result.unassigned:
        w.writerow([u.order.order_id, u.order.zone, u.order.weight_kg, u.order.cod_amount,
                    u.order.priority, "", "", "", "", "", f"unassigned: {u.reason}"])
    return buf.getvalue()
