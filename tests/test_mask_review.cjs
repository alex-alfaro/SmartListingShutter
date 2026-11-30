const { test } = require('node:test');
const assert = require('node:assert/strict');
const { outcome, summarize, validateReview } = require('../sls/web/mask_review.js');
const entry = { id: '0000-label', position: 'label', recording: 'one.mov', split: 'held-out', candidates: { A: { status: 'ok' } } };
const data = { review_id: 'test', aliases: ['A'], entries: [entry] };
const judgment = { criteria: { garment: 'pass', edges: 'pass', background: 'pass', label: 'na' }, notes: '', representative: false };

test('pending, pass, rework and unavailable masks remain distinct', () => {
  assert.equal(outcome(entry, 'A', {}), 'pending');
  assert.equal(outcome(entry, 'A', { '0000-label/A': judgment }), 'pass');
  const failed = { ...entry, candidates: { A: { status: 'failed' } } };
  assert.equal(outcome(failed, 'A', {}), 'rework');
  assert.equal(outcome(entry, 'A', { '0000-label/A': { criteria: { edges: 'rework' } } }), 'rework');
});

test('summary counts held-out positions with pending and technical failures', () => {
  const tuning = { ...entry, split: 'tuning' };
  const failed = { ...entry, id: '0001-label', candidates: { A: { status: 'failed' } } };
  const summary = summarize({ ...data, entries: [entry, tuning, failed] }, {});
  assert.deepEqual(summary[1], { alias: 'A', position: 'label', pass: 0, rework: 1, pending: 1, technical: 1 });
});

test('restores only matching reviews and valid criteria', () => {
  const review = { schema_version: 1, review_id: 'test', judgments: { '0000-label/A': judgment },
    decision: { kind: 'pending', owner: '', rationale: '', all: '', front: '', label: '', back: '' } };
  assert.equal(validateReview(data, review), review);
  assert.throws(() => validateReview(data, { ...review, review_id: 'other' }));
  assert.throws(() => validateReview(data, { ...review, judgments: { unknown: judgment } }));
  assert.throws(() => validateReview(data, { ...review, judgments: { '0000-label/A': { ...judgment, criteria: { garment: 'na' } } } }));
});
