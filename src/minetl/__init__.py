"""minetl: open government mine-site data, expressed through one ontology. Imports nothing from `ama` (D162)."""

import os

# Here, because Python runs this before any other module of ours, and CocoIndex sends usage events as soon as it is
# imported.
os.environ["COCOINDEX_DISABLE_USAGE_TRACKING"] = "1"

__version__ = "0.1.0"
