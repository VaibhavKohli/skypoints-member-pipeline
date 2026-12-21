"""Readers: a file's bytes to physical records, and records to fields. No typing here.

Reading and splitting are separate steps, because landing keeps each record whole and typing
splits what landing holds (docs/design.md §5, §6). A split record that doesn't fit its format gets
a finding (DQ-04, DQ-18).
"""
