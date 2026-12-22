"""Thresholds for splitting work and files. They are set here once; no connector or producer chooses its own.

Two splits, kept apart. Fetch units are how a source is read: the base picks the kind of split (key range, time
window, area tile, file, page) and its size from what `check` and `add` measure, and a unit that times out or is too
large is halved. Partitions and files are how a facet is stored: one file per partition until it passes the target,
then several, split by the sort key. Growing past a threshold changes the number of files in the next edition and
nothing a reader names.
"""

from __future__ import annotations

TARGET_FILE_BYTES = (
    256 * 1024 * 1024
)  # a partition is one file up to here; Hugging Face recommends files well under 5 GB
MAX_FILE_BYTES = 512 * 1024 * 1024
ROW_GROUP_ROWS = 100_000  # small enough for a range read of one group, large enough to compress well
TARGET_UNIT_BYTES = 8 * 1024 * 1024  # a fetch unit's body: held in memory below this, split or spooled above
PACK_PART_BYTES = 64 * 1024 * 1024  # body bytes in one raw pack file: writing one holds a few times this in memory
MAX_UNITS_CHANGED_BY_GROWTH = 2  # new records may change the last units of a listing, never shift the rest
