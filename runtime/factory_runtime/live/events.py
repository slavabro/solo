"""The names on the wire: every client listens for these two."""

READ = "read"  # a read's new version (and its value, when the read sends one)
BEAT = "beat"  # nothing changed; the stream is alive
