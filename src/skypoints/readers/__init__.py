"""Readers: a file's bytes to physical records, and records to fields. No typing here.

Reading and splitting are separate steps, because landing keeps each record whole and typing
splits what landing holds (docs/design.md §5, §6).
"""
