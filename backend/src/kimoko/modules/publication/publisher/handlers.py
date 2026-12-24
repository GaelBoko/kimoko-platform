"""Event handlers of the publisher (ARCH-02), on the queue `publication` (E11.3b, ADR 0072).

Outside `publication/handlers.py` because only the publisher and the entry points may import the
publisher (`publisher-only`): `worker.EXTRA_HANDLERS` loads this module. The handler of
`PublicationReady`, `publication.generate_public_copy`, comes with the publish service (E11.3b3).
"""

from __future__ import annotations

import procrastinate

blueprint = procrastinate.Blueprint()
