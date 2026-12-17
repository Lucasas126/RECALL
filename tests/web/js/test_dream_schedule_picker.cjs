const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the dream schedule picker <-> stored fields mapping (pure helpers of app.js, loaded without the DOM)
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/\/\/ The dream schedule picker[\s\S]*?\/\/ ---- end settings helpers/)[0];
const context = vm.createContext({});
vm.runInContext(`${code}
this.api = { dreamPickerFromSchedule, dreamScheduleFromPicker, dreamParseWeekdays };`, context);
const api = context.api;
const plain = (value) => JSON.parse(JSON.stringify(value));
const stored = (fields) => ({ every_hours: null, daily_at: null, cron: null, every_chats: null, every_messages: null, ...fields });
const picker = (fields) => ({ mode: "repeat", n: 1, unit: "hours", time: "", weekdays: [], cron: "", count: null, per: "chats", ...fields });

test("existing configs load into the picker", () => {
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({}))), picker({ mode: "manual", n: null }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ every_hours: 6 }))), picker({ n: 6, unit: "hours" }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ every_hours: 48 }))), picker({ n: 2, unit: "days" }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ every_hours: 336 }))), picker({ n: 2, unit: "weeks" }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ daily_at: "04:30" }))), picker({ n: 1, unit: "days", time: "04:30" }));
});

test("cron loads as weekly/daily when it is that simple, else stays an advanced expression", () => {
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ cron: "0 22 * * thu" }))), picker({ n: 1, unit: "weeks", time: "22:00", weekdays: [4] }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ cron: "30 8 * * mon-fri" }))), picker({ n: 1, unit: "weeks", time: "08:30", weekdays: [1, 2, 3, 4, 5] }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ cron: "5 7 * * 0,6" }))), picker({ n: 1, unit: "weeks", time: "07:05", weekdays: [0, 6] }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ cron: "0 3 * * *" }))), picker({ n: 1, unit: "days", time: "03:00" }));
  for (const cron of ["*/15 * * * *", "0 22 1 * *", "0 22 * * */2", "0 9,17 * * 1", "0 22 * 6 thu"]) {
    assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ cron }))), picker({ mode: "cron", n: null, cron }), cron);
  }
});

test("the picker compiles to the stored fields", () => {
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ mode: "manual" }))), stored({}));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 6, unit: "hours" }))), stored({ every_hours: 6 }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 3, unit: "days" }))), stored({ every_hours: 72 }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 2, unit: "weeks" }))), stored({ every_hours: 336 }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 1, unit: "days" }))), stored({ every_hours: 24 }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 1, unit: "days", time: "04:30" }))), stored({ daily_at: "04:30" }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 1, unit: "weeks" }))), stored({ every_hours: 168 }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 1, unit: "weeks", time: "22:00", weekdays: [4] }))), stored({ cron: "0 22 * * 4" }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 1, unit: "weeks", time: "08:05", weekdays: [5, 1] }))), stored({ cron: "5 8 * * 1,5" }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 1, unit: "weeks", time: "08:05", weekdays: [0, 1, 2, 3, 4, 5, 6] }))), stored({ daily_at: "08:05" }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ n: 2, unit: "days", time: "04:30" }))), stored({ every_hours: 48 }));  // a time is only for every 1
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ mode: "cron", cron: "  0 22 * * thu " }))), stored({ cron: "0 22 * * thu" }));
  assert.ok(Number.isNaN(api.dreamScheduleFromPicker(picker({ n: Number.NaN })).every_hours));
});

test("stored -> picker -> stored is stable", () => {
  for (const fields of [{ every_hours: 6 }, { every_hours: 24 }, { every_hours: 48 }, { every_hours: 168 }, { every_hours: 337 }, { daily_at: "04:30" },
    { cron: "0 22 * * 4" }, { cron: "5 8 * * 1,5" }, { cron: "*/15 * * * *" }]) {
    assert.deepEqual(plain(api.dreamScheduleFromPicker(api.dreamPickerFromSchedule(stored(fields)))), stored(fields), JSON.stringify(fields));
  }
  // equivalent spellings normalise: they keep their meaning
  assert.deepEqual(plain(api.dreamScheduleFromPicker(api.dreamPickerFromSchedule(stored({ cron: "0 22 * * thu" })))), stored({ cron: "0 22 * * 4" }));
});

test("the activity trigger loads and compiles both ways", () => {
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ every_chats: 5 }))), picker({ mode: "activity", n: null, count: 5, per: "chats" }));
  assert.deepEqual(plain(api.dreamPickerFromSchedule(stored({ every_messages: 40 }))), picker({ mode: "activity", n: null, count: 40, per: "messages" }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ mode: "activity", count: 5, per: "chats" }))), stored({ every_chats: 5 }));
  assert.deepEqual(plain(api.dreamScheduleFromPicker(picker({ mode: "activity", count: 40, per: "messages" }))), stored({ every_messages: 40 }));
});
