"""The publisher: the only code writing to the public zone (INV-3, ADR 0003, ARCHITECTURE.md §15).

It holds the `publisher_writer` session of `kimoko_public` and the writer account of the bucket
`public` (`PublisherSettings`), and nothing else may import it (`check_module_boundaries.py`,
rule `publisher-only`). Order of a write (ARCHITECTURE.md §12.6): objects of the bucket first,
rows of `pub` next, private state last; every step is idempotent, so a failure is made good by
running the job again.
"""
