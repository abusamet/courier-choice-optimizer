# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""courier-choice-optimizer: pick the courier that costs least per
successful delivery, not per parcel."""
from .engine import allocate, break_even_success, compute_cost, sensitivity_sweep
from .models import Courier, Order, RateCard, ZoneRate
from .rates import load_orders_csv, load_rate_card, parse_rate_card

__version__ = "0.1.0"
__all__ = ["__version__", "allocate", "break_even_success", "compute_cost",
           "sensitivity_sweep", "Courier", "Order", "RateCard", "ZoneRate",
           "load_orders_csv", "load_rate_card", "parse_rate_card"]
