# CC-34: heat when the first devices fail

Status: part of WP-3.70, an addition only. Old commands stay valid and give the same verdicts.

A transformer can survive a fault only as long as its fuse works. Until now the study calculated the heat that the backup lets through and judged nothing about it.

| Field in `protection-command.schema.json` | Meaning | Without it |
| --- | --- | --- |
| `withstands[].with_backup` | the element also has to survive when one of the devices that open first fails | the study names the element in a message, and it is no violation |

Every device fails alone, one after the other, and the worst case counts. All ends of a differential zone fail together, as they share one relay. Two failures at the
same time are not judged. They are not always worse: when one of two parallel cables opens, the other one carries the whole current.

With `with_backup` a fault that nothing clears after the failure is a violation without a value, as its heat has no end.
