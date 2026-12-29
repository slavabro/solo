"""The names on the wire: every client listens for these three."""

READ = "read"  # a read's new version (and its value, when the read sends one)
STILL = "still"  # a read answered again with the version the client holds: only its times moved, nothing is redrawn
BEAT = "beat"  # nothing changed; the stream is alive
