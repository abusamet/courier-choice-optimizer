# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Data models for courier-choice-optimizer."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class ZoneRate:
    base_charge: float
    included_weight_kg: float
    per_extra_kg: float
    cod_fee_percent: float
    cod_fee_basis: str  # "gross" | "net_of_delivery"
    cod_fee_min: float
    cod_fee_max: Optional[float]
    return_charge_type: str  # "flat" | "percent_of_delivery" | "free"
    return_charge_value: float
    vat_percent: float


@dataclass(frozen=True)
class Courier:
    name: str
    zones: Dict[str, ZoneRate]
    success_rate: float
    avg_delivery_days: float
    payout_delay_days: float
    daily_capacity: Optional[int] = None


@dataclass(frozen=True)
class RateCard:
    couriers: List[Courier]

    def courier_names(self):
        return [c.name for c in self.couriers]


@dataclass(frozen=True)
class Order:
    order_id: str
    zone: str
    weight_kg: float
    cod_amount: float
    priority: str = "normal"


@dataclass(frozen=True)
class CostBreakdown:
    order_id: str
    courier_name: str
    zone: str
    extra_kg: int
    delivery_charge: float
    cod_fee: float
    vat_on_delivered: float
    carrying_cost: float
    delivered_cost: float
    return_charge: float
    vat_on_returned: float
    returned_cost: float
    success_rate: float
    expected_cost: float
    cost_per_successful: float
    speed_penalty: float
    ranking_cost: float
    avg_delivery_days: float
    payout_delay_days: float
    cod_amount: float


@dataclass
class Assignment:
    order: Order
    breakdown: CostBreakdown


@dataclass
class Unassigned:
    order: Order
    reason: str


@dataclass
class AllocationResult:
    assignments: List[Assignment] = field(default_factory=list)
    unassigned: List[Unassigned] = field(default_factory=list)
    totals_per_courier: Dict[str, dict] = field(default_factory=dict)
    total_expected_cost: float = 0.0
    total_expected_delivered: float = 0.0
    total_expected_cod_collected: float = 0.0
    baseline: Optional[dict] = None
    savings_vs_baseline: Optional[float] = None
