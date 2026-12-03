"""Security building blocks shared by the modules (ARCHITECTURE.md §7, SECURITY_MODEL.md §4, §6).

- `tokens` (E1.2b): access-token validation;
- `permissions` (E1.3): permissions and the phase 1 matrix, as data;
- `access` (E1.3): `AccessPolicy`, the only point of authorisation decision, and the registry of
  the module rules.
"""

from __future__ import annotations
