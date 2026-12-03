"""Compatibility alias: this module lives in the shared `sc_library_analysis` package (SC-DISCOVERY-01 D-D, SC-013).

`app.methodology_intelligence` and `sc_library_analysis.methodology_intelligence` are the same module object, so routes, contracts, private helpers and
tests keep working unchanged. Edit the package, not this file.
"""
import sys

from sc_library_analysis import methodology_intelligence as _impl

sys.modules[__name__] = _impl
