import assert from 'node:assert/strict';
import test from 'node:test';

import {
  calculateAddition,
  calculateDivision,
  calculateMultiplication,
  calculateSubtraction,
} from './calculator_mastra.ts';

test('calculator operations return the expected results', () => {
  assert.equal(calculateAddition(8, 2), 10);
  assert.equal(calculateSubtraction(8, 2), 6);
  assert.equal(calculateMultiplication(8, 2), 16);
  assert.equal(calculateDivision(8, 2), 4);
});

test('division rejects zero', () => {
  assert.throws(() => calculateDivision(8, 0), /Cannot divide by zero/);
});

test('operands must be finite numbers', () => {
  for (const invalid of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    assert.throws(() => calculateAddition(invalid, 2));
  }
});

test('overflowing operations reject non-finite results', () => {
  assert.throws(
    () => calculateMultiplication(Number.MAX_VALUE, 2),
    /result must be a finite number/,
  );
});
