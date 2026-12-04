import assert from "node:assert/strict";
import test from "node:test";
import {
  formatDuration,
  formatMoney,
  formatRoleLabel,
  parseMajorToMinorUnits,
  roleAtLeast,
} from "../src/lib/format.ts";

test("formatMoney handles USD, EUR, JPY minor units and null", () => {
  assert.equal(formatMoney(15000, "USD"), "$150.00");
  assert.equal(formatMoney(4500, "EUR"), "€45.00");
  assert.equal(formatMoney(1200, "JPY"), "¥1,200");
  assert.equal(formatMoney(null, "USD"), "—");
});

test("parseMajorToMinorUnits converts major decimal strings safely", () => {
  assert.equal(parseMajorToMinorUnits("150.00"), 15000);
  assert.equal(parseMajorToMinorUnits("45.5"), 4550);
  assert.equal(parseMajorToMinorUnits("10"), 1000);
  assert.equal(parseMajorToMinorUnits("0"), null);
  assert.equal(parseMajorToMinorUnits("-5.00"), null);
  assert.equal(parseMajorToMinorUnits("12.345"), null);
  assert.equal(parseMajorToMinorUnits("abc"), null);
});

test("roleAtLeast enforces RBAC hierarchy", () => {
  assert.equal(roleAtLeast("admin", "analyst"), true);
  assert.equal(roleAtLeast("senior_reviewer", "reviewer"), true);
  assert.equal(roleAtLeast("reviewer", "senior_reviewer"), false);
  assert.equal(roleAtLeast("analyst", "reviewer"), false);
  assert.equal(roleAtLeast(undefined, "analyst"), false);
});

test("formatDuration and formatRoleLabel format cleanly", () => {
  assert.equal(formatDuration(0.42), "420 ms");
  assert.equal(formatDuration(12.34), "12.3s");
  assert.equal(formatDuration(125), "2m 5s");
  assert.equal(formatRoleLabel("senior_reviewer"), "Senior Reviewer");
});
