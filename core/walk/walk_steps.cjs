// A reporter for Playwright, beside the project's own ones: Playwright's JSON report knows nothing of an `expect`, nor of a step that
// skipped itself. A line for each try of a test goes to WALK_CHECKS: {worker, start, steps: [{kind, title, ended, error, skipped, steps}]},
// `kind` is "step", "expect" or "hook"; walk_report.py judges it. An `expect` stands for all in it, for it may try these until they hold.
'use strict';
const fs = require('fs'), file = process.env.WALK_CHECKS;
const KINDS = { 'test.step': 'step', expect: 'expect', hook: 'hook', fixture: 'hook' };
const slim = (steps) => steps.flatMap((s) => {
  const kind = KINDS[s.category];
  if (!kind) return slim(s.steps);
  return [{ kind, title: s.title, ended: s.duration >= 0, error: s.error && { message: s.error.message, location: s.location },
    skipped: (s.annotations || []).some((a) => a.type === 'skip' || a.type === 'fixme'), steps: slim(s.steps) }];
});
module.exports = class {
  printsToStdio() { return false; }
  onTestEnd(_, result) {
    if (file) fs.appendFileSync(file, JSON.stringify({ worker: result.workerIndex, start: result.startTime.toISOString(), steps: slim(result.steps) }) + '\n');
  }
};
