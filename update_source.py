"""Best-guess rules for who changed a PowerSchool score: a teacher, or an
automated sync re-saving it.

PowerSchool only records when a score was last saved (scoreentrydate, local
time). It does not record who saved it or whether the value changed, so these
are heuristics, worked out from this district's data in December 2026:

* Automated syncs run at the same clock time night after night (seen at
  ~23:20-23:31 and 03:01:09-03:01:20). A person doesn't enter grades at the
  same minute every night, so a "sync slot" is any clock time (to within
  SLOT_TOLERANCE) at which scores were saved on SLOT_MIN_DAYS or more different
  days, across all classes. Slots are found from the data on every run.

* Scores saved outside sync slots are teacher entries made directly in
  PowerSchool. (Teachers can save many cells at once, so a burst of entries
  seconds apart is not by itself a sign of a sync.)

* A sync can take a few minutes and drift past its slot, so saves for one
  class that are within BURST_GAP_SEC of each other are treated as one burst:
  if any of them hits a slot, the whole burst is the sync.

* Scores saved inside a sync slot came from another system, Schoology here.
  A sync carries both real new grades and re-sends of old ones:
    - the assignment was due more than RESAVE_AGE_DAYS before the save, or
    - it was part of a mass re-send (MASS_SYNC_SIZE+ scores for one class in
      the same sync) and was due more than MASS_RECENT_DAYS before the save
  -> "sync re-save". Otherwise -> "teacher (via Schoology sync)": a grade the
  teacher most likely entered in Schoology that day.
"""
from collections import defaultdict
from datetime import datetime

SLOT_TOLERANCE_MIN = 2   # minutes either side of a clock time
SLOT_MIN_DAYS = 4        # distinct days with saves at that clock time
BURST_GAP_SEC = 90       # saves this close together belong to the same sync
RESAVE_AGE_DAYS = 45     # older than this when synced -> a re-save
MASS_SYNC_SIZE = 10      # this many scores for one class in one sync = mass re-send
MASS_RECENT_DAYS = 7     # ...in which only assignments this recent count as new

TEACHER = "teacher (PowerSchool)"
TEACHER_VIA_SYNC = "teacher (via Schoology sync)"
RESAVE = "sync re-save"


def _when(row):
    try:
        return datetime.strptime(row["entered"], "%Y-%m-%d %H:%M:%S")
    except (KeyError, ValueError):
        return None


def _minute_of_day(t):
    return t.hour * 60 + t.minute + t.second / 60


def _clock_distance(a, b):
    d = abs(a - b) % 1440
    return min(d, 1440 - d)


def classify(rows):
    """Return {assignment_id: (label, reason)} for every row with a save time."""
    timed = [(r, t) for r in rows if (t := _when(r))]

    # 1. Clock times reused on many different days are sync slots.
    slot_hit = {}
    for r, t in timed:
        m = _minute_of_day(t)
        days = {u.date() for _, u in timed
                if _clock_distance(_minute_of_day(u), m) <= SLOT_TOLERANCE_MIN}
        slot_hit[r["assignment_id"]] = len(days) >= SLOT_MIN_DAYS

    # 2. Group each class's saves into bursts (gaps <= BURST_GAP_SEC). A sync
    #    can run for several minutes and drift past its slot, so if any save in
    #    a burst hits a slot, the whole burst is that sync.
    in_slot, sync_size = {}, {}
    by_class = defaultdict(list)
    for r, t in timed:
        by_class[(r["course"], r["term"])].append((t, r))
    for saves in by_class.values():
        saves.sort(key=lambda x: x[0])
        bursts = [[saves[0]]] if saves else []
        for t, r in saves[1:]:
            if (t - bursts[-1][-1][0]).total_seconds() > BURST_GAP_SEC:
                bursts.append([])
            bursts[-1].append((t, r))
        for burst in bursts:
            synced = any(slot_hit[r["assignment_id"]] for _, r in burst)
            for _, r in burst:
                in_slot[r["assignment_id"]] = synced
                sync_size[r["assignment_id"]] = len(burst)

    # 3. Label each save.
    out = {}
    for r, t in timed:
        aid = r["assignment_id"]
        if not in_slot[aid]:
            out[aid] = (TEACHER, f"saved {t:%H:%M}, not a recurring sync time")
            continue
        try:
            age = (t.date() - datetime.strptime(r["due"], "%Y-%m-%d").date()).days
        except ValueError:
            age = None
        size = sync_size.get(aid, 1)
        if age is not None and age > RESAVE_AGE_DAYS:
            out[aid] = (RESAVE, f"nightly sync at {t:%H:%M}; due {age} days earlier")
        elif size >= MASS_SYNC_SIZE and (age is None or age > MASS_RECENT_DAYS):
            out[aid] = (RESAVE, f"mass sync of {size} scores at {t:%H:%M}")
        else:
            due = f"; due {age} days earlier" if age is not None else ""
            out[aid] = (TEACHER_VIA_SYNC, f"nightly sync at {t:%H:%M}{due}")
    return out
