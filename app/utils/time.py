from datetime import datetime, UTC


def utcnow():
    """Timezone-aware 'now' in UTC. Use this everywhere instead of the
    deprecated datetime.utcnow() — every default=/onupdate= on a
    timestamp column, and every place that generates 'now' to store
    or compare, should route through here."""
    return datetime.now(UTC)


def as_aware_utc(dt):
    """SQLite drops tzinfo on write, so anything read back out of a
    DateTime column comes back naive even though it was stored as
    UTC — comparing that naive value against an aware datetime.now(UTC)
    raises TypeError. Call this on any value pulled from the DB before
    comparing it against, or serializing it alongside, a fresh
    utcnow()."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt