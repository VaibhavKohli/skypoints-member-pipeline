# Demo deliveries

Four deliveries, loaded in order by `python tasks.py demo` (`docs/design.md` §15). A delivery is a
folder with a `control.json`, which gives the business date and, for each file, its source, row
count, SHA-256, extraction time and provenance label. In production the source system sends the
control file. Here we wrote it.

| Delivery | File | Provenance |
|---|---|---|
| `members_20220913/` | `data/samples/AUS.xlsx`, `USA.csv`, `IND.csv` | The three sample files, untouched. They stay in `data/samples/`, and the control file points there. |
| | `members_20220913_brief.txt` | The flat-file example, transcribed from the brief (p.1-2). The PDF wraps its long lines; that is layout, not data. |
| `members_20220914/` | `members_20220914_synthetic.txt` | **Synthetic.** Elena (`223457`) moves to India: `Country` is `IND`, `State` is `MH` and `Tier_Code` is `PLT`. Every other value is the brief's. |
| `redemptions_20240115/` | `redemptions_20240115_brief.jsonl` | The JSON example, transcribed from the brief (p.2), on one line. |
| `redemptions_20240116/` | `redemptions_20240116_synthetic.jsonl` | **Synthetic.** Redemption `RX10092` again, now `COMPLETED`. |

- The extraction times are ours too: 18:00 UTC on each business date. The samples carry none (DI-19).
- The labels are here and in the control files, never inside the data files. A comment line in a flat
  file would be quarantined (DQ-04), and JSON has no comments.
- Every file here uses LF line endings, and `.gitattributes` keeps the bytes exact, so the SHA-256
  values hold on every platform.
- No real customer data.
