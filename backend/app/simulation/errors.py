"""Exception hierarchy shared by every engine component."""


class SimulationError(Exception):
    """Base class for all errors raised by the simulation engine."""


class ConfigurationError(SimulationError, ValueError):
    """A configuration value is out of range or inconsistent."""


class InterpreterStateError(SimulationError):
    """An operation was requested that the current execution status forbids."""


class InvalidCycleError(SimulationError, ValueError):
    """A requested cycle is outside the recorded history."""


class SimulationInvariantError(SimulationError):
    """An internal consistency rule was violated. Always indicates an engine bug."""
