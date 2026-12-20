<p align="center"><img src="assets/banner.svg" alt="Courier Choice Optimizer" width="100%"></p>

# Courier Choice Optimizer

**Pick the courier that costs least per successful delivery — not per parcel.**

[![License: MIT](https://img.shields.io/badge/License-MIT-C9A227.svg)](LICENSE)
[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-0B1F3A.svg)](.github/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.1.0-C9A227.svg)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.9%2B-0B1F3A.svg)](pyproject.toml)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-C9A227.svg)](CONTRIBUTING.md)

Offline, batch courier allocation for Bangladesh F-commerce sellers, using
**your own negotiated rate cards** — no hardcoded courier prices, no network,
standard library only.

## Why This Exists

Sellers commonly compare couriers by delivery charge alone. That comparison
misses everything else that differs between couriers:

- **COD fee basis** — a percentage of the gross COD amount is not the same
  as a percentage net of the delivery charge, and min/max clamps bite at
  both ends.
- **Return charge** — flat, a percentage of delivery, or free; with a real
  return rate, this is a per-order expected cost, not a rare surprise.
- **VAT** applied on top of charges.
- **Weight slabs** — included weight and per-extra-kg steps change the
  ranking for heavier parcels.
- **Delivery success rate** — a cheaper courier that fails more often can
  cost more *per successful delivery* once returns are priced in.
- **Payout delay** — COD money locked for extra days has a carrying cost.

Single-parcel web calculators with published rates cannot answer the real
question: *given today's orders, my negotiated rates, and each courier's
capacity, which split of orders costs least in expectation?* This tool can.

## Key Features

- Batch allocation of a day's orders across couriers, respecting
  `daily_capacity` and an optional `--max-share-percent` cap.
- **Regret-based greedy**: orders are placed in order of how much they lose
  if their best courier fills up, so scarce capacity goes where it saves most.
- Full cost math: weight slabs, COD fee basis + min/max clamp, return charge
  types, VAT, expected cost, cost per successful delivery, optional
  payout-delay carrying cost and speed penalty (ranking only).
- Savings vs the best feasible single-courier baseline.
- Sensitivity sweep (success rate −10…+10 percentage points) and a
  break-even success rate for the top two couriers on a sample order.
- English and Bangla (বাংলা) reports; text, JSON, and CSV output.
- Deterministic tie-breaks; `--strict` exit code for automation.

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture" width="100%"></p>

Orders CSV + rate-card JSON → cost engine (per order × courier) → regret
allocator (capacity-aware) → sensitivity / break-even analysis → EN/BN
report in text, JSON, or CSV.

## Quick Start

Requires Python 3.9+. No dependencies to install.

```bash
git clone https://github.com/abusamet/courier-choice-optimizer.git
cd courier-choice-optimizer
python -m courier_choice_optimizer --rates examples/rates.json --orders examples/orders.csv
```

Bangla report, sensitivity analysis, and machine-readable output:

```bash
python -m courier_choice_optimizer --rates examples/rates.json --orders examples/orders.csv --lang bn
python -m courier_choice_optimizer --rates examples/rates.json --orders examples/orders.csv --sensitivity
python -m courier_choice_optimizer --rates examples/rates.json --orders examples/orders.csv --format json
python -m courier_choice_optimizer --rates examples/rates.json --orders examples/orders.csv --format csv
python -m courier_choice_optimizer --rates examples/rates.json --orders examples/orders.csv --annual-capital-rate 12 --speed-penalty-per-day 5 --max-share-percent 60 --strict
```

Example output (fictional Courier A/B/C sample data):

```text
Courier Choice Optimizer
========================

Summary
-------
Total orders: 10
Assigned: 10
Unassigned: 0
Expected total cost (BDT): 1,596.58
Expected delivered orders: 8.92
Expected COD collected (BDT): 26,017.00

Per courier
-----------
Courier A: 6 orders, expected cost 999.17 BDT
Courier B: 4 orders, expected cost 597.41 BDT
Courier C: 0 orders, expected cost 0.00 BDT

Single-courier baseline: Courier B (1,658.81 BDT)
Savings vs baseline (BDT): 62.23
```

Run the tests:

```bash
python -m unittest discover -s tests -v
python -m compileall courier_choice_optimizer tests
```

## Rate Card Format

JSON with a `couriers` list. **Every number is yours** — copy your negotiated
rates; the sample file uses fictional couriers on purpose.

| Field | Meaning |
|---|---|
| `name` | Courier label (your choice) |
| `success_rate` | Your estimated delivery success rate, in (0, 1] |
| `avg_delivery_days` | Average days to deliver |
| `payout_delay_days` | Days until COD payout reaches you |
| `daily_capacity` | Max parcels/day, or `null` for unlimited |
| `zones.<zone>.base_charge` | Delivery charge for included weight (BDT) |
| `zones.<zone>.included_weight_kg` | Weight included in base charge |
| `zones.<zone>.per_extra_kg` | Charge per extra whole kg |
| `zones.<zone>.cod_fee_percent` | COD fee percentage |
| `zones.<zone>.cod_fee_basis` | `"gross"` or `"net_of_delivery"` |
| `zones.<zone>.cod_fee_min` / `cod_fee_max` | Fee clamp (`cod_fee_max` may be `null`) |
| `zones.<zone>.return_charge_type` | `"flat"`, `"percent_of_delivery"`, or `"free"` |
| `zones.<zone>.return_charge_value` | Flat BDT or percent, per type |
| `zones.<zone>.vat_percent` | VAT percentage |

Orders CSV columns: `order_id,zone,weight_kg,cod_amount` plus optional
`priority` (`normal` or `high`).

## Formulas

```text
extra_kg          = ceil(max(0, weight_kg - included_weight_kg))   # whole-kg steps
delivery_charge   = base_charge + extra_kg * per_extra_kg
cod_basis         = cod_amount                      (gross)
                  | max(0, cod_amount - delivery)  (net_of_delivery)
cod_fee           = clamp(cod_basis * cod_fee_percent/100, cod_fee_min, cod_fee_max)
                    # 0 when cod_amount is 0
carrying_cost     = cod_amount * annual_capital_rate% * payout_delay_days / 365
delivered_cost    = delivery + cod_fee + VAT(delivery + cod_fee) + carrying_cost
returned_cost     = delivery + return_charge + VAT(delivery + return_charge)
expected_cost     = p * delivered_cost + (1 - p) * returned_cost   # p = success_rate
cost_per_successful = expected_cost / p
ranking_cost      = expected_cost + speed_penalty_per_day * avg_delivery_days
```

VAT assumption: VAT is applied to (delivery + COD fee) when delivered and to
(delivery + return charge) when returned. If your courier invoices VAT
differently, adjust `vat_percent` accordingly. The speed penalty affects
ranking only and is never counted as money cost.

## Agentic Prompts & Automation

Ready-to-use prompts live in [`prompts/`](prompts/):

- [`prompts/system_agent.md`](prompts/system_agent.md) — system prompt for an
  agent that reads your rate card and orders, runs the tool, and explains
  the allocation. It forbids inventing courier prices and asks you to
  confirm negotiated rates.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) — a
  daily allocation routine with strict-mode checks and weekly success-rate
  recalibration from actual outcomes.

## Roadmap

- Per-zone success rates (success often varies by zone, not just courier).
- Return-rate multiplier sensitivity alongside success-rate shifts.
- Optional exact solver mode for small batches to bound greedy suboptimality.
- CSV import helpers for common order-export shapes.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Please never commit real negotiated
rate cards or customer data — samples must stay obviously fictional.

## Limitations

- Rates and success rates are seller-supplied estimates; wrong inputs give
  confidently wrong allocations. Recalibrate success rates from real outcomes.
- Allocation is regret-based greedy, not ILP-optimal; it is fast and
  deterministic but can be beaten on contrived capacity patterns.
- The VAT treatment is a documented assumption (see Formulas), not tax advice.
- Expected cost is an average over many orders; any single day will differ.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Abu Samet Ibna Haque.
