# Automation Workflow — Daily Courier Allocation

A repeatable daily routine for a seller (or their agent) using this tool.
No step sends data anywhere: everything runs offline.

## Inputs to prepare each day
1. `orders.csv` — export the day's confirmed orders:
   `order_id,zone,weight_kg,cod_amount,priority`
2. `rates.json` — the seller's negotiated rate card. Review it whenever a
   courier renegotiates; keep `success_rate` updated from the last 30–90
   days of actual delivered/returned counts per courier.

## Steps
1. Validate and allocate (strict, so nothing silently drops):
   ```bash
   python -m courier_choice_optimizer --rates rates.json --orders orders.csv --strict --sensitivity
   ```
   Exit code 2 means unassigned orders or invalid rows — fix the input or
   capacity before booking anything.
2. Optional knobs:
   - `--max-share-percent 60` — never depend on one courier for >60% of volume.
   - `--speed-penalty-per-day 5` — value each faster delivery day at 5 BDT
     when ranking (ranking only; reported money cost is unchanged).
   - `--annual-capital-rate 12` — price payout-delay carrying cost at
     12%/year on COD amounts.
   - `--lang bn` — Bangla report for the packing team.
3. Save the machine-readable run for records:
   ```bash
   python -m courier_choice_optimizer --rates rates.json --orders orders.csv --format json --sensitivity > allocation-$(date +%F).json
   ```
4. Book parcels per the allocation list; record actual outcomes.
5. Weekly: recompute each courier's real success rate from outcomes and
   update `rates.json`. If the sensitivity sweep shows the winner flipping
   within ±5 points, treat the split as provisional.

## Guardrails
- Never hardcode a courier's published price as if it were the seller's
  negotiated rate; the seller confirms every number.
- If a zone has no serving courier, the order is reported unassigned —
  add the zone to a rate card or handle that order manually.
- Keep rate cards private: negotiated rates are commercially sensitive.
