import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

// Minimal browser globals for the wrapper.
const store = new Map<string, string>();
(globalThis as unknown as { window: unknown }).window = {
  localStorage: {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
  },
};

const { track, setConsent, sanitize, __setSink } = await import("./analytics.ts");

const sent: { event: string; props: unknown }[] = [];
beforeEach(() => {
  store.clear();
  sent.length = 0;
  __setSink({
    capture: ((event: string, props: unknown) => {
      sent.push({ event, props });
      return undefined;
    }) as never,
    opt_out_capturing: () => undefined,
  });
});

test("nothing is sent without the analytics consent", async () => {
  assert.equal(await track("compare_viewed", { pincode: "560034" }), false);
  setConsent(false);
  assert.equal(await track("compare_viewed", { pincode: "560034" }), false);
  assert.equal(sent.length, 0);
});

test("events are sent once consent is granted, and stop when it is withdrawn", async () => {
  setConsent(true);
  assert.equal(await track("search_performed", { pincode: "560034", result_count: 4 }), true);
  setConsent(false);
  await track("search_performed", { pincode: "560034" });
  assert.deepEqual(sent, [{ event: "search_performed", props: { pincode: "560034", result_count: 4 } }]);
});

test("PII and unknown props are stripped", () => {
  assert.deepEqual(
    sanitize({ pincode: "560034", lat: 12.9, name: "Asha", query: "amul butter", email: "a@b.c", platform: "zepto" }),
    { pincode: "560034", platform: "zepto" },
  );
  assert.deepEqual(sanitize({ pincode: "12.97,77.59" }), {});
});
