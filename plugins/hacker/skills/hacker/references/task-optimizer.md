# Choose and keep a task optimizer

The controller owns the optimizer: a reusable recipe for deciding what to measure,
which change to try, and how to accept it. Keep the recipe outside the candidate
worker's context. Use the target project's existing scorer, corpus and task ID
where available. Resolve a persistent state directory for that ID, and store one
stable link to its `optimizer/` directory in the task record. Sessions, prompt
filenames and candidate revisions can change while the task link stays the same.

## Three examples for choosing verifiers

For each requirement, ask what evidence would settle it. Use the examples as
few-shot references. Choose or combine the methods that fit the current task.

| Example task and observed failure | Verifier and evidence | Optimization decision |
| --- | --- | --- |
| An extractor cites a passage from the wrong segment. | **Direct check.** Resolve the returned segment ID in the fixed input and test whether the nonempty quote occurs there verbatim. Record the ID, quote and match result. | Try changing the candidate's segment-selection instruction. Accept only if the diagnosed mismatch improves and previously passing cases still pass. Quote matching establishes provenance only. |
| A change to an acceptance function lets an old passing case fail when the mean improves. | **Formal property.** For complete results with identical case IDs, specify that acceptance implies every previously passing case still passes. Bind the statement to the actual function revision. A proof checker verifies the supplied proof under the recorded assumptions. A counterexample refutes the property. A timeout or unfinished proof leaves it unverified. | Try changing the offending acceptance predicate. Require a checked proof when the task requires the invariant. Store the statement, implementation, checker version, assumptions and proof artifact. |
| A feedback classifier calls “Great, another crash” positive. | **Semantic judgment.** Give a separate reviewer the input, candidate output and fixed rubric. Ask for the relevant quote, its meaning in context, and a verdict or `uncertain`. Compare with adjudicated labels where available. An exact quote alone cannot settle sarcasm. | Try one change to the sarcasm instruction. Check plain praise and mixed cases too. Calibrate reviewer decisions against independent labeled cases and record disagreements and abstentions. |

For example, an optimizer for feedback extraction might combine direct checks
for source citations with semantic review for sentiment. If all labels are fixed,
score label equality directly and use the reviewer for diagnosis. Choose formal
verification when the requirement can be stated over a defined implementation
and an appropriate checker is available.

## Save the recipe and reuse it

1. Read the latest revision before designing one. A null revision means first use.
   For a task with older cycle records, start from its existing scorer, baseline,
   gates and remaining budget. For an interrupted cycle read its pinned revision.
2. Write a complete Markdown recipe. Include the task ID and goal, selected
   verifiers and why they fit, their concrete commands or reviewer instructions,
   inputs and expected evidence, uncertain/failure handling, allowed mutation
   strategy and fixed acceptance gates. Embed prompts/rules or use immutable
   references for the scorer, rubric, corpus and other dependencies.
3. Save the recipe, then log the stable task link and full returned revision hash with
   the candidate and evidence. On the next run, load it and check that the goal
   and dependencies still match. An unchanged recipe keeps its revision.
4. When a counterexample or changed requirement justifies revising the recipe,
   record why in the new snapshot and append it after the current revision.
   A changed measurement contract requires a fresh full-corpus baseline on the
   accepted candidate. Compare candidates within one pinned contract. Apply
   optimizer changes between comparisons; retain the task's remaining budget.

Run the bundled [storage helper](../scripts/task_optimizer.py) from the skill
directory, supplying the consuming task's state path. Example commands for a
task whose first draft is saved in `/tmp/feedback-recipe.md`:

```sh
python3 scripts/task_optimizer.py /project/tasks/feedback show
python3 scripts/task_optimizer.py /project/tasks/feedback save /tmp/feedback-recipe.md --parent root
# Set REV to the full revision hash returned by save.
python3 scripts/task_optimizer.py /project/tasks/feedback show --revision "$REV"
python3 scripts/task_optimizer.py /project/tasks/feedback save /tmp/updated-recipe.md --parent "$REV"
```

A revision is the lowercase SHA-256 digest of the byte sequence
`hacker-optimizer`, NUL, the ASCII parent hash (or `root`), NUL, and the
exact UTF-8 recipe bytes. Repeating the same save keeps its hash. Restoring an
older recipe after a change creates a distinct revision linked to the current
parent. Pin the full 64-character hash in the cycle record.

Keep `optimizer/history.sqlite3` with the task. The helper atomically appends
a snapshot only if its expected parent is current. Concurrent writers proposing
different successors must reload the accepted revision before retrying.
Reads verify the requested snapshot against its hash.

For tasks with old numbered Markdown snapshots, switch all writers to this
helper. A read can resolve the legacy history in memory. The first successful
save imports it in a transaction, retaining the original files and numeric pins.
The helper returns hashes for imported and new revisions alike.
