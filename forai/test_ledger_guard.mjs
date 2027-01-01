import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const ctx = {};
vm.runInNewContext(fs.readFileSync(new URL('./ledger_guard.gs', import.meta.url), 'utf8'), ctx);
const row = (id, status, updated = '2026-12-29T08:00:00+09:00') => [id, 't', status, '', '', updated];
const close = (tasks, ledger) => [...ctx.rowsToClose(tasks, ledger)];
const entry = (id, evidence = 'PR #1', at = '2026-12-29 08:40') => [id, 'x', evidence, at];

test('closes open rows recorded as finished, including duplicate rows', () => {
  const tasks = [row('a', 'todo'), row('b', 'todo'), row('a', 'in_progress'), row('a', 'blocked'), row('a', 'review'), row('a', 'done')];
  assert.deepEqual(close(tasks, [entry('a')]), [2, 4, 5]);
});

test('needs evidence', () => {
  assert.deepEqual(close([row('a', 'todo')], [entry('a', ' ')]), []);
});

test('leaves a row that was reopened after the ledger entry', () => {
  assert.deepEqual(close([row('a', 'todo', '2026-12-29T09:00:00+09:00')], [entry('a')]), []);
  assert.deepEqual(close([row('a', 'todo', '2026-12-29T00:00:00Z')], [entry('a')]), []);
});

test('a spec document or a handoff note does not close the task', () => {
  const tasks = [row('a', 'todo'), row('b', 'todo')];
  const doc = ['a', 'x', 'https://docs.google.com/document/d/abc/edit', '2026-12-29 08:40', 'done'];
  const handoff = ['b', 'x', 'PR #1', '2026-12-29 08:40', 'spec → [PC/구현] 인계'];
  assert.deepEqual(close(tasks, [doc, handoff]), []);
});
