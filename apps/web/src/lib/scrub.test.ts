import assert from "node:assert/strict";
import { test } from "node:test";

import { scrubEvent, scrubText } from "./scrub.ts";

test("masks emails, phones and coordinates", () => {
  const s = scrubText("jay@example.com called 09876-543210 from lat=12.971598, lng: 77.594566 at 12.9716,77.5946");
  assert.equal(s, "[email] called [phone] from lat=12.972, lng: 77.595 at [coords]");
});

test("scrubEvent drops the user and redacts secret headers", () => {
  const ev = scrubEvent({
    user: { id: "u1", email: "a@b.co" },
    request: { headers: { authorization: "Bearer abc", "x-trace": "+91 98765 43210" } },
    message: "pincode 560034 ok",
  });
  assert.equal((ev as { user?: unknown }).user, undefined);
  assert.deepEqual(ev.request.headers, { authorization: "[redacted]", "x-trace": "[phone]" });
  assert.equal(ev.message, "pincode 560034 ok");
});
