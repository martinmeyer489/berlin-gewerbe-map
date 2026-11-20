# Report the host-side shim as sys.executable, so paths graphify persists
# (graphify-out/.graphify_python) work on the host and in the container.
import os, sys
_shim = os.environ.get("GRAPHIFY_HOST_PYTHON")
if _shim:
    sys.executable = _shim
