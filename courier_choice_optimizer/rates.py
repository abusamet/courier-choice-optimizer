# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Rate-card and orders loading with clear validation errors."""
import csv
import json
from pathlib import Path

from .models import Courier, Order, RateCard, ZoneRate

COD_BASES = ("gross", "net_of_delivery")
RETURN_TYPES = ("flat", "percent_of_delivery", "free")


def _num(value, ctx, minimum=0.0, allow_none=False):
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{ctx}: must be a number, got {value!r}")
    v = float(value)
    if v < minimum:
        raise ValueError(f"{ctx}: must be >= {minimum}, got {v}")
    return v


def _require(obj, key, ctx):
    if not isinstance(obj, dict) or key not in obj:
        raise ValueError(f"{ctx}: missing required field '{key}'")
    return obj[key]


def parse_rate_card(data):
    if not isinstance(data, dict):
        raise ValueError("rate card: top level must be a JSON object")
    couriers_raw = _require(data, "couriers", "rate card")
    if not isinstance(couriers_raw, list) or not couriers_raw:
        raise ValueError("rate card: 'couriers' must be a non-empty list")
    couriers, seen = [], set()
    for i, raw in enumerate(couriers_raw):
        ctx = f"couriers[{i}]"
        if not isinstance(raw, dict):
            raise ValueError(f"{ctx}: must be an object")
        name = _require(raw, "name", ctx)
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{ctx}.name: must be a non-empty string")
        name = name.strip()
        if name in seen:
            raise ValueError(f"{ctx}.name: duplicate courier name {name!r}")
        seen.add(name)
        success = _num(_require(raw, "success_rate", ctx), f"{ctx}.success_rate")
        if not (0 < success <= 1):
            raise ValueError(f"{ctx}.success_rate: must be in (0, 1], got {success}")
        capacity = raw.get("daily_capacity")
        if capacity is not None:
            if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity <= 0:
                raise ValueError(f"{ctx}.daily_capacity: must be a positive integer or null")
        zones_raw = _require(raw, "zones", ctx)
        if not isinstance(zones_raw, dict) or not zones_raw:
            raise ValueError(f"{ctx}.zones: must be a non-empty object")
        zones = {}
        for zone, z in zones_raw.items():
            zctx = f"{ctx}.zones.{zone}"
            if not isinstance(z, dict):
                raise ValueError(f"{zctx}: must be an object")
            basis = _require(z, "cod_fee_basis", zctx)
            if basis not in COD_BASES:
                raise ValueError(f"{zctx}.cod_fee_basis: must be one of {COD_BASES}, got {basis!r}")
            rtype = _require(z, "return_charge_type", zctx)
            if rtype not in RETURN_TYPES:
                raise ValueError(f"{zctx}.return_charge_type: must be one of {RETURN_TYPES}, got {rtype!r}")
            cod_min = _num(z.get("cod_fee_min", 0), f"{zctx}.cod_fee_min")
            cod_max = _num(z.get("cod_fee_max"), f"{zctx}.cod_fee_max", allow_none=True)
            if cod_max is not None and cod_max < cod_min:
                raise ValueError(f"{zctx}.cod_fee_max: must be >= cod_fee_min")
            zones[str(zone)] = ZoneRate(
                base_charge=_num(_require(z, "base_charge", zctx), f"{zctx}.base_charge"),
                included_weight_kg=_num(_require(z, "included_weight_kg", zctx), f"{zctx}.included_weight_kg"),
                per_extra_kg=_num(_require(z, "per_extra_kg", zctx), f"{zctx}.per_extra_kg"),
                cod_fee_percent=_num(_require(z, "cod_fee_percent", zctx), f"{zctx}.cod_fee_percent"),
                cod_fee_basis=basis,
                cod_fee_min=cod_min,
                cod_fee_max=cod_max,
                return_charge_type=rtype,
                return_charge_value=_num(z.get("return_charge_value", 0), f"{zctx}.return_charge_value"),
                vat_percent=_num(z.get("vat_percent", 0), f"{zctx}.vat_percent"),
            )
        couriers.append(Courier(
            name=name, zones=zones, success_rate=success,
            avg_delivery_days=_num(raw.get("avg_delivery_days", 0), f"{ctx}.avg_delivery_days"),
            payout_delay_days=_num(raw.get("payout_delay_days", 0), f"{ctx}.payout_delay_days"),
            daily_capacity=capacity,
        ))
    return RateCard(couriers=couriers)


def load_rate_card(path):
    text = Path(path).read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"rate card {path}: invalid JSON: {exc}") from exc
    return parse_rate_card(data)


def load_orders_csv(path):
    """Return (orders, errors). Invalid rows are skipped and reported."""
    orders, errors, seen = [], [], set()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        required = {"order_id", "zone", "weight_kg", "cod_amount"}
        if reader.fieldnames is None or not required.issubset({f.strip() for f in reader.fieldnames}):
            raise ValueError(f"orders CSV: header must include {sorted(required)}, got {reader.fieldnames}")
        for lineno, row in enumerate(reader, start=2):
            try:
                order_id = (row.get("order_id") or "").strip()
                zone = (row.get("zone") or "").strip()
                if not order_id:
                    raise ValueError("order_id is empty")
                if order_id in seen:
                    raise ValueError(f"duplicate order_id {order_id!r}")
                if not zone:
                    raise ValueError("zone is empty")
                weight = float(row.get("weight_kg"))
                cod = float(row.get("cod_amount"))
                if weight <= 0:
                    raise ValueError("weight_kg must be > 0")
                if cod < 0:
                    raise ValueError("cod_amount must be >= 0")
                priority = (row.get("priority") or "normal").strip().lower() or "normal"
                if priority not in ("normal", "high"):
                    raise ValueError(f"priority must be normal|high, got {priority!r}")
            except (TypeError, ValueError) as exc:
                errors.append(f"line {lineno}: {exc}")
                continue
            seen.add(order_id)
            orders.append(Order(order_id, zone, weight, cod, priority))
    return orders, errors
