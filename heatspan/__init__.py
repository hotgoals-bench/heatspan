"""HeatSpan: thermal accounting for windows of work.

Exposure (Arrhenius weighted time), rainflow cycling, a conserving allocation of continuous cycling to windows,
cost per successful unit of work, throughput, decision margins and checked accounting laws.
"""
__version__ = "1.2.1"

from .params import DEFAULT, METHODS, PROFILE_V120, Params  # noqa: E402
from .trace import Trace, from_arrays, from_zones  # noqa: E402
from .windows import Window, partition  # noqa: E402
from .cycles import allocate, rainflow, count_window  # noqa: E402
from .account import Account, account  # noqa: E402
from .signature import GoalSignature, SignatureSet, goal_signature  # noqa: E402
from . import decide, resample  # noqa: E402

__all__ = ["Params", "DEFAULT", "METHODS", "PROFILE_V120", "goal_signature", "GoalSignature", "SignatureSet", "Trace", "from_arrays", "from_zones", "Window", "partition",
           "rainflow", "allocate", "count_window", "Account", "account", "decide", "resample"]
