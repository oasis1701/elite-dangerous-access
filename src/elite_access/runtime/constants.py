"""Shared product runtime phase and command constants."""
from __future__ import annotations

PRODUCT_COMMANDS = frozenset({'stop', 'resume', 'announce'})
PRODUCT_ACTIVE = 'product_observing'
PRODUCT_STOPPED = 'product_stopped'
PRODUCT_RECOVERY = 'product_recovery_required'
PRODUCT_OWNER_EXIT_PENDING = 'product_owner_exit_pending'

DRIVES_OR_FLIES = ('ship', 'srv')  # where the object list, the beacon's lines and the scanner work


def drives(read) -> bool:
    """Whether the pilot is in an SRV. ``read`` gives the value of a state, as the worker's ``_read_valid_state``."""
    return read('context.vehicle') == 'srv'


def ship_is_landed(read) -> bool:
    """Whether the pilot sits in a ship on the ground. The game calls the pilot of an SRV landed too."""
    return read('vehicle.landed') is True and not drives(read)
