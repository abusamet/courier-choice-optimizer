# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from courier_choice_optimizer.cli import main
from courier_choice_optimizer.engine import (
    allocate, break_even_success, compute_cost, sensitivity_sweep,
    single_courier_baseline, top_two_break_even)
from courier_choice_optimizer.models import Courier, Order, RateCard, ZoneRate
from courier_choice_optimizer.rates import load_orders_csv, parse_rate_card
from courier_choice_optimizer.report import render_csv, render_text, result_to_dict


def zone(**kw):
    base = dict(base_charge=60, included_weight_kg=1, per_extra_kg=20,
                cod_fee_percent=1.0, cod_fee_basis="gross", cod_fee_min=0,
                cod_fee_max=None, return_charge_type="flat",
                return_charge_value=30, vat_percent=0)
    base.update(kw)
    return ZoneRate(**base)


def courier(name="Courier A", success=0.9, capacity=None, days=2, payout=3, **zkw):
    return Courier(name, {"inside_dhaka": zone(**zkw), "outside_dhaka": zone(**zkw)},
                   success, days, payout, capacity)


def order(oid="O1", zone_name="inside_dhaka", weight=0.5, cod=1000, priority="normal"):
    return Order(oid, zone_name, weight, cod, priority)


class CostMathTests(unittest.TestCase):
    def test_weight_within_included(self):
        b = compute_cost(order(weight=0.9), courier())
        self.assertEqual(b.extra_kg, 0); self.assertEqual(b.delivery_charge, 60)

    def test_weight_slab_whole_kg_ceil(self):
        b = compute_cost(order(weight=1.1), courier())
        self.assertEqual(b.extra_kg, 1); self.assertEqual(b.delivery_charge, 80)

    def test_weight_slab_exact_boundary(self):
        b = compute_cost(order(weight=2.0), courier())
        self.assertEqual(b.extra_kg, 1)

    def test_weight_slab_two_extra(self):
        b = compute_cost(order(weight=2.01), courier())
        self.assertEqual(b.extra_kg, 2); self.assertEqual(b.delivery_charge, 100)

    def test_cod_gross(self):
        b = compute_cost(order(cod=1000), courier(cod_fee_percent=1.0))
        self.assertAlmostEqual(b.cod_fee, 10)

    def test_cod_net_of_delivery(self):
        b = compute_cost(order(cod=1000), courier(cod_fee_basis="net_of_delivery"))
        self.assertAlmostEqual(b.cod_fee, 9.4)

    def test_cod_net_floor_zero(self):
        b = compute_cost(order(cod=50), courier(cod_fee_basis="net_of_delivery"))
        self.assertAlmostEqual(b.cod_fee, 0)

    def test_cod_min_clamp(self):
        b = compute_cost(order(cod=100), courier(cod_fee_min=10))
        self.assertAlmostEqual(b.cod_fee, 10)

    def test_cod_max_clamp(self):
        b = compute_cost(order(cod=100000), courier(cod_fee_max=50))
        self.assertAlmostEqual(b.cod_fee, 50)

    def test_cod_zero_no_fee(self):
        b = compute_cost(order(cod=0), courier(cod_fee_min=10))
        self.assertEqual(b.cod_fee, 0)

    def test_return_flat(self):
        b = compute_cost(order(), courier(return_charge_type="flat", return_charge_value=30))
        self.assertAlmostEqual(b.returned_cost, 90)

    def test_return_percent(self):
        b = compute_cost(order(), courier(return_charge_type="percent_of_delivery",
                                          return_charge_value=50))
        self.assertAlmostEqual(b.return_charge, 30)

    def test_return_free(self):
        b = compute_cost(order(), courier(return_charge_type="free", return_charge_value=99))
        self.assertEqual(b.return_charge, 0)

    def test_vat_applied(self):
        b = compute_cost(order(cod=1000), courier(vat_percent=15))
        self.assertAlmostEqual(b.vat_on_delivered, 10.5)
        self.assertAlmostEqual(b.delivered_cost, 80.5)
        self.assertAlmostEqual(b.vat_on_returned, 13.5)

    def test_expected_cost(self):
        b = compute_cost(order(cod=1000), courier(success=0.9))
        self.assertAlmostEqual(b.expected_cost, 0.9 * 70 + 0.1 * 90)
        self.assertAlmostEqual(b.cost_per_successful, b.expected_cost / 0.9)

    def test_carrying_cost(self):
        b = compute_cost(order(cod=36500), courier(payout=10), annual_capital_rate=10)
        self.assertAlmostEqual(b.carrying_cost, 100)

    def test_speed_penalty_ranking_only(self):
        b = compute_cost(order(), courier(days=3), speed_penalty_per_day=5)
        self.assertAlmostEqual(b.speed_penalty, 15)
        self.assertAlmostEqual(b.ranking_cost, b.expected_cost + 15)

    def test_unknown_zone_raises(self):
        with self.assertRaises(ValueError):
            compute_cost(order(zone_name="nowhere"), courier())


class AllocationTests(unittest.TestCase):
    def card2(self):
        cheap = courier("Cheap", base_charge=50, capacity=1)
        pricey = courier("Pricey", base_charge=100)
        return RateCard([cheap, pricey])

    def test_capacity_respected(self):
        res = allocate([order("O1"), order("O2")], self.card2())
        self.assertEqual(res.totals_per_courier["Cheap"]["orders"], 1)
        self.assertEqual(len(res.assignments), 2)

    def test_regret_gives_capacity_to_biggest_saver(self):
        # O1 saves little on Cheap (small COD), O2 saves a lot (COD fee basis
        # differs): construct via weight so delivery gap differs.
        cheap = courier("Cheap", base_charge=50, per_extra_kg=10, capacity=1)
        pricey = courier("Pricey", base_charge=55, per_extra_kg=100)
        res = allocate([order("O1", weight=0.5), order("O2", weight=4)],
                       RateCard([cheap, pricey]))
        by_id = {a.order.order_id: a.breakdown.courier_name for a in res.assignments}
        self.assertEqual(by_id["O2"], "Cheap")
        self.assertEqual(by_id["O1"], "Pricey")

    def test_max_share(self):
        card = RateCard([courier("A", base_charge=50), courier("B", base_charge=100)])
        res = allocate([order(f"O{i}") for i in range(10)], card, max_share_percent=60)
        self.assertLessEqual(res.totals_per_courier["A"]["orders"], 6)

    def test_unassigned_capacity(self):
        card = RateCard([courier("A", capacity=1)])
        res = allocate([order("O1"), order("O2")], card)
        self.assertEqual(len(res.unassigned), 1)
        self.assertIn("capacity", res.unassigned[0].reason)

    def test_unassigned_zone(self):
        res = allocate([order(zone_name="nowhere")], RateCard([courier()]))
        self.assertEqual(len(res.unassigned), 1)
        self.assertIn("no courier", res.unassigned[0].reason)

    def test_baseline_and_savings(self):
        card = self.card2()
        base = single_courier_baseline([order("O1")], card)
        self.assertEqual(base["courier"], "Cheap")
        res = allocate([order("O1")], card)
        self.assertAlmostEqual(res.savings_vs_baseline, 0)

    def test_baseline_infeasible_capacity(self):
        card = RateCard([courier("A", capacity=1)])
        self.assertIsNone(single_courier_baseline([order("O1"), order("O2")], card))

    def test_sensitivity_monotonic(self):
        card = RateCard([courier("A"), courier("B", base_charge=80)])
        rows = sensitivity_sweep([order(f"O{i}") for i in range(5)], card)
        costs = [r["total_expected_cost"] for r in rows]
        # Higher success -> more delivered (delivered > returned here? delivered
        # 70, returned 90, so higher success lowers expected cost).
        self.assertEqual(costs, sorted(costs, reverse=True))

    def test_break_even(self):
        b1 = compute_cost(order(), courier("A", base_charge=50, return_charge_value=100))
        b2 = compute_cost(order(), courier("B", base_charge=90, return_charge_value=0))
        p = break_even_success(b1, b2)
        self.assertIsNotNone(p); self.assertTrue(0 <= p <= 1)

    def test_break_even_no_crossing(self):
        b1 = compute_cost(order(), courier("A", base_charge=50))
        b2 = compute_cost(order(), courier("B", base_charge=50))
        self.assertIsNone(break_even_success(b1, b2))

    def test_top_two_break_even(self):
        card = RateCard([courier("A", base_charge=50), courier("B", base_charge=90)])
        out = top_two_break_even([order()], card)
        self.assertEqual(out["order_id"], "O1")


class ParsingTests(unittest.TestCase):
    def valid_card(self):
        return {"couriers": [{"name": "Courier A", "success_rate": 0.9,
                "zones": {"inside_dhaka": {"base_charge": 60, "included_weight_kg": 1,
                "per_extra_kg": 20, "cod_fee_percent": 1, "cod_fee_basis": "gross",
                "return_charge_type": "flat", "return_charge_value": 30}}}]}

    def test_parse_valid(self):
        self.assertEqual(parse_rate_card(self.valid_card()).courier_names(), ["Courier A"])

    def test_parse_bad_basis(self):
        d = self.valid_card(); d["couriers"][0]["zones"]["inside_dhaka"]["cod_fee_basis"] = "x"
        with self.assertRaises(ValueError):
            parse_rate_card(d)

    def test_parse_bad_success(self):
        d = self.valid_card(); d["couriers"][0]["success_rate"] = 1.5
        with self.assertRaises(ValueError):
            parse_rate_card(d)

    def test_parse_missing_field(self):
        d = self.valid_card(); del d["couriers"][0]["zones"]["inside_dhaka"]["base_charge"]
        with self.assertRaises(ValueError):
            parse_rate_card(d)

    def test_parse_duplicate_courier(self):
        d = self.valid_card(); d["couriers"].append(dict(d["couriers"][0]))
        with self.assertRaises(ValueError):
            parse_rate_card(d)

    def test_orders_csv_errors(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "o.csv"
            p.write_text("order_id,zone,weight_kg,cod_amount,priority\n"
                         "O1,inside_dhaka,0.5,100,normal\n"
                         "O2,inside_dhaka,-1,100,normal\n"
                         "O1,inside_dhaka,0.5,100,normal\n"
                         "O3,inside_dhaka,0.5,100,urgent\n", encoding="utf-8")
            orders, errors = load_orders_csv(p)
            self.assertEqual(len(orders), 1); self.assertEqual(len(errors), 3)

    def test_orders_csv_bad_header(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "o.csv"; p.write_text("a,b\n1,2\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_orders_csv(p)


class ReportAndCliTests(unittest.TestCase):
    def setUp(self):
        self.rates = str(ROOT / "examples" / "rates.json")
        self.orders = str(ROOT / "examples" / "orders.csv")

    def run_cli(self, *extra):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["--rates", self.rates, "--orders", self.orders, *extra])
        return code, buf.getvalue()

    def test_cli_text(self):
        code, out = self.run_cli()
        self.assertEqual(code, 0); self.assertIn("Courier Choice Optimizer", out)

    def test_cli_json(self):
        code, out = self.run_cli("--format", "json", "--sensitivity")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["summary"]["total_orders"], 10)
        self.assertIsNotNone(data["sensitivity"])

    def test_cli_csv(self):
        code, out = self.run_cli("--format", "csv")
        self.assertEqual(code, 0); self.assertIn("order_id,zone", out)

    def test_cli_bn(self):
        code, out = self.run_cli("--lang", "bn")
        self.assertEqual(code, 0)
        self.assertTrue(any("\u0980" <= ch <= "\u09ff" for ch in out))

    def test_cli_strict_unassigned(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "o.csv"
            p.write_text("order_id,zone,weight_kg,cod_amount\nO1,nowhere,1,100\n",
                         encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["--rates", self.rates, "--orders", str(p), "--strict"])
            self.assertEqual(code, 2)

    def test_cli_subprocess_module(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        proc = subprocess.run([sys.executable, "-m", "courier_choice_optimizer",
                               "--rates", self.rates, "--orders", self.orders],
                              capture_output=True, text=True, env=env, cwd=str(ROOT))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Summary", proc.stdout)

    def test_report_bn_labels(self):
        res = allocate([order()], RateCard([courier()]))
        self.assertIn("সারসংক্ষেপ", render_text(res, lang="bn"))

    def test_result_dict_and_csv(self):
        res = allocate([order()], RateCard([courier()]))
        self.assertEqual(result_to_dict(res)["summary"]["assigned"], 1)
        self.assertIn("assigned", render_csv(res))


if __name__ == "__main__":
    unittest.main()
