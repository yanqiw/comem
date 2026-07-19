# Artificial Analysis baseline snapshots

Version 1.1 is the approved cohort. The public Artificial Analysis page is moving
reference material, not a snapshot.

Supply a UTF-8 JSONL file containing one complete `BaselineRecord` per line.
`comem eval baseline sync` validates and copies that supplied file into a named
version directory; it never downloads data.

Each record's `source_sha256` hashes the preserved source evidence used for its
transcription. Its sibling `snapshot.json` hashes both the imported JSONL bytes
and the canonical, sorted record bytes.

A source-version directory is immutable. Corrections require a new, explicitly
named source version and approval. Do not store secrets, subscriptions, hidden
benchmark data, or agent trajectories in this directory.
