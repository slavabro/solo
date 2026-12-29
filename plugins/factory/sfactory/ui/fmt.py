"""How the factory writes a number, an amount, a duration or a count, everywhere: the Desk, the costs page and the
terminal. One owner, so the same figure never reads two ways (the data-presentation rules: precision matches the
decision; missing is a dash; every figure can say what it is compared to).

Plain text: a page escapes what it puts around these (sfactory/ui/html.py).
"""

from __future__ import annotations

import datetime as dt
import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone, tzinfo
from typing import Any

DASH = "—"
# A figure is outside its usual when it lies past the upper quartile by this many times the spread between the quartiles
# source: Tukey, Exploratory Data Analysis (1977), ch. 2: the inner fence, beyond which a value is "outside"
FENCE = 1.5
QUARTERS = 4  # source: a quartile is a quarter of the samples, so quartiles need four of them at least
# The units a figure is written in.
MINUTE = 60  # source: seconds in a minute
HOUR = 60 * MINUTE  # minutes in an hour
DAY = 24 * HOUR  # hours in a day
WEEK = 7 * DAY  # days in a week
KIB = 1024  # source: IEC 80000-13, bytes in a kibibyte (what "KB" says here, as in the OS's own file sizes)
CENT = 0.01  # source: the smallest part of a dollar
# The precision a decision needs, the data-presentation rule (plugins/factory/skills/data-presentation/SKILL.md).
WHOLE_DOLLARS = 10  # source: data-presentation, "whole dollars above $10, cents below"
FIGURES = 3  # source: data-presentation, "counts in K, M, B to three figures"


def usd(amount: float | None) -> str:
    """Dollars at the precision a decision needs: whole dollars from $10, cents below, "<$0.01" for less."""
    if amount is None:
        return DASH
    if amount == 0:
        return "$0"
    if abs(amount) < CENT:
        return f"<${CENT}"
    return f"${amount:,.2f}" if abs(amount) < WHOLE_DOLLARS else f"${amount:,.0f}"


def usd_exact(amount: float, decimals: int | None = None) -> str:
    """A ledger's figure: cents from a dollar, four places below (a small session's cost doesn't read as nothing)."""
    places = decimals if decimals is not None else (2 if abs(amount) >= 1 or amount == 0 else 4)
    return f"${amount:,.{places}f}"


def figures(v: float, n: int = FIGURES) -> str:
    """`v` to `n` figures, the digits before the point counted (`1.23`, `12.3`, `123`; below 1, `0.50`)."""
    return f"{v:.{max(0, n - len(str(int(abs(v)))))}f}"


def size(n: int) -> str:
    """Bytes as people read a file's size: `512 B`, `300 KB`, `5.0 MB`."""
    if n < KIB:
        return f"{n} B"
    return f"{n / KIB:.0f} KB" if n < KIB * KIB else f"{n / KIB / KIB:.1f} MB"


def tokens(n: float | None) -> str:
    """A count in K, M or B to three figures, so columns of very different sizes stay readable."""
    if n is None:
        return DASH
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= size:
            out = figures(n / size)
            return (out.rstrip("0").rstrip(".") if "." in out else out) + suffix  # never "310" cut to "31"
    return f"{n:,.0f}"


def duration(seconds: float | None) -> str:
    """`<1 s`, `45 s`, `1 min 58 s`, `2 h 05 min`: whole units, the second unit only while the first is one digit
    (minutes) and always beside hours."""
    if seconds is None:
        return DASH
    s = int(round(seconds))
    if seconds < 1:
        return "<1 s"
    if s < MINUTE:
        return f"{s} s"
    if s < HOUR:
        return f"{s // MINUTE} min" + (f" {s % MINUTE:02d} s" if len(str(s // MINUTE)) == 1 and s % MINUTE else "")
    return f"{s // HOUR} h {s % HOUR // MINUTE:02d} min"


def age(seconds: float | None) -> str:
    """How long something has waited, at the precision a decision needs: `40 s`, `12 min`, `5 h`, `2 days`."""
    if seconds is None:
        return DASH
    s = max(0, int(seconds))
    if s < MINUTE:
        return f"{s} s"
    if s < HOUR:
        return f"{s // MINUTE} min"
    return f"{s // HOUR} h" if s < DAY else plural(s // DAY, "day")


def ago(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    if seconds < MINUTE:
        return "just now"
    return f"{age(seconds)} ago"


MOMENT = "%a %d %b %H:%M"  # how a moment reads everywhere: `Mon 16 Nov 06:00` (the Desk's `when` draws the same)


def clock(at: float, now: float | None = None, tz: tzinfo | None = None) -> str:
    """A moment as a page says it: a time of day, 24-hour, when it is today (as of `now`): `14:03`; else as every moment
    reads (`MOMENT`): `Thu 19 Nov 23:59`. In `tz` (None: this machine's): a face gives the engine's zone. What a part
    says when it was read: an age would go untrue with no timer to redraw it, a moment never does. The page's one script
    writes the same form in the same zone (`clockText`)."""
    when = datetime.fromtimestamp(at, tz)
    today = datetime.fromtimestamp(now, tz) if now is not None else datetime.now(tz)
    return f"{when.hour:02d}:{when.minute:02d}" if when.date() == today.date() else when.strftime(MOMENT)


def iso(at: float) -> str:
    """An instant as ISO 8601 in UTC, to the second: what a page's `<time datetime>` carries for its script."""
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


def moment(at: dt.datetime, zone: dt.tzinfo | None = None) -> str:
    """A moment in `zone` (None: this machine's), e.g. `Mon 16 Nov 06:00`; a naive one is UTC, as the stores keep."""
    return (at if at.tzinfo else at.replace(tzinfo=dt.timezone.utc)).astimezone(zone).strftime(MOMENT)


def instant(iso: str, zone: dt.tzinfo | None = None) -> str:
    """A stored instant (ISO, as the run log keeps times) as `moment` says it; what is not one, as it is. The `when`
    every face hands the ending reader (runlog.why): the engine's faces give their zone, the terminal its own."""
    try:
        return moment(dt.datetime.fromisoformat(iso), zone) if iso else DASH
    except ValueError:
        return iso


def plural(n: int, word: str, many: str | None = None) -> str:
    """`1 step`, `2 steps`; `many` for a word that doesn't take an s (`1 entry`, `2 entries`)."""
    return f"{n:,} {word if n == 1 else many or word + 's'}"


# The live hub's measures as every face says them (the System page, `factory engine live`): each field's label, keyed
# by the field's name (factory_runtime.live Measures; a test holds every field of it here, but `since`, said as the
# moment the counts start, and the lag pair), in the order shown; `lag` is the pair lag_last / lag_max (`live_lag`).
LIVE_MEASURES = {"viewers": "Streams open", "keys": "Reads watched", "changes": "Changes heard", "pushes": "Pushes",
                 "polls": "Page asks a timer would have made", "lag": "From change to page, last / worst",
                 "reconnects": "Streams that came back"}
NO_PUSH = "no push yet"  # the lag before any push: never 0


def tenths(seconds: float) -> str:
    """Seconds to 0.1 s, as a lag reads (Python's rounding of the float: 0.44 is "0.4 s")."""
    return f"{seconds:.1f} s"


def live_lag(m: Mapping[str, Any]) -> str:
    """The lag pair, last / worst, or NO_PUSH before any push."""
    last, worst = m.get("lag_last"), m.get("lag_max")
    return NO_PUSH if last is None or worst is None else f"{tenths(last)} / {tenths(worst)}"


def live_measures(m: Mapping[str, Any], since: str) -> list[tuple[str, str]]:
    """(label, value) for each of the live hub's measures (a Measures' fields), counts with thousands marks and the lag
    by `live_lag`, after the moment they are counted since (`since`, written by the face's one time formatter)."""
    return [("Counted since", since)] + [(label, live_lag(m) if key == "lag" else f"{m[key]:,}")
                                         for key, label in LIVE_MEASURES.items()]


def live_finding(m: Mapping[str, Any], since: str) -> str:
    """The measures' finding, with what the stream saved: `3 streams watch 7 reads; the last push came 0.4 s after its
    change; 40 pushes where a timer would have asked 960 times. Counted since 09:12.`"""
    watch = "watches" if m["viewers"] == 1 else "watch"
    lag = (f"the last push came {tenths(m['lag_last'])} after its change" if m.get("lag_last") is not None
           else NO_PUSH)
    saved = f"{plural(m['pushes'], 'push', 'pushes')} where a timer would have asked {plural(m['polls'], 'time')}"
    return (f"{plural(m['viewers'], 'stream')} {watch} {plural(m['keys'], 'read')}; {lag}; {saved}. "
            f"Counted since {since}.")


def share(part: float, whole: float) -> str:
    """A part of a whole as a whole percent; `<1%` for a part too small to round up, a dash with no whole."""
    if not whole:
        return DASH
    pct = 100 * part / whole
    return "<1%" if 0 < pct < 1 else f"{pct:.0f}%"


def clip(text: str, chars: int) -> str:
    """Text at most `chars` long, cut at a word and marked with an ellipsis; whole when it fits."""
    if len(text) <= chars:
        return text
    cut = text[: chars - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" ,;:([") + "…"


def day(iso: str | None) -> str:
    """A day as people say it, from an ISO 8601 time: `27 Dec`; a dash for none or one that is not a time."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso or "").strftime("%-d %b")
    except ValueError:
        return DASH


def commit(sha: str | None) -> str:
    """A commit as people quote it: seven characters."""
    return sha[:7] if sha else DASH


@dataclass(frozen=True)
class Spread:
    """What a figure usually is, from its own earlier samples: their quartiles and median, and how many there were. The
    one definition of usual and of slow (a step's time, a CI check's, a runner's wait, a day's spend): no ratio, margin or
    count chosen by hand, each figure judged against how much it strays on its own."""

    low: float  # the lower quartile
    median: float  # the usual
    high: float  # the upper quartile
    n: int  # the samples it rests on

    @property
    def fence(self) -> float:
        """Past this a value is outside the samples' spread (FENCE, Tukey's)."""
        return self.high + FENCE * (self.high - self.low)

    def outside(self, value: float | None) -> bool:
        return value is not None and value > self.fence


def spread(samples: list[float | None] | list[float]) -> Spread | None:
    """The samples' spread; None from fewer than four (a quartile is a quarter of them: four quarters need four), so a
    page says there is no usual yet, never 0. A missing or negative figure is no sample."""
    clean = sorted(float(s) for s in samples if s is not None and s >= 0)
    if len(clean) < QUARTERS:
        return None
    low, _, high = statistics.quantiles(clean, n=4)
    return Spread(low, statistics.median(clean), high, len(clean))


def against(value: float | None, usual: Spread | None) -> tuple[str, bool]:
    """(`usual 1 min 50 s`, whether the value is outside its usual spread: slower than the samples say it strays)."""
    if value is None or usual is None:
        return "", False
    return f"usual {duration(usual.median)}", usual.outside(value)
