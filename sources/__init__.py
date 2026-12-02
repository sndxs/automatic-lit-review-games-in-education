"""Search sources. Each module exposes fetch(facet, mode, page) -> list of
candidate dicts (see storage.new_record plus a transient "abstract" key used
only by the local pre-screen). mode is "recent" or "backfill"."""
