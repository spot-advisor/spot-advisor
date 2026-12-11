# Verifying work handed to native agents

The [original Max pair plan](../../eval/results/fast-planning-20261210/working-parent/protocol.md) and [separate default High plan](../../eval/results/fast-planning-20261210/working-parent/default-high/protocol.md) are frozen with their packet digests. This index records the order of decisions after collection.

1. Preserve the two earlier incomplete trials. Give both new Max owners the [same scoped work order](../../eval/results/fast-planning-20261210/working-parent/brief.txt) and the same accepted decisions. Compare local execution with one worker while the parent handles the second ticket.
2. After the Max comparison missed both thresholds, leave it intact. Run one extra observation of the High default against those controls. Keep separate receipts for the first tested return and subsequent correction.
3. If inspection reveals an untested failure, check every snapshot. Keep the first result visible. Send the specific failing example back to its owner, charge the time and usage of the repair, and rerun the installed workflow.

See the [decision and replay instructions](../../eval/results/fast-planning-20261210/working-parent/README.md). The product change asks for real dependencies, useful parent work and a compatibility check. Its installed prompt was tested independently. The pilot does not isolate the effect of a prompt change.
