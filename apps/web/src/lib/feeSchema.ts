import Ajv2020, { type ErrorObject } from "ajv/dist/2020";
import addFormats from "ajv-formats";

import schema from "@/generated/fee_rules.schema.json";

const ajv = new Ajv2020({ allErrors: true, strict: false });
addFormats(ajv);
const validator = ajv.compile(schema);

export type SchemaIssue = { path: string; message: string };

/** Parse and validate a fee-rules document. Returns [] when it is valid. */
export function validateFeeConfig(text: string): { value: unknown; issues: SchemaIssue[] } {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (e) {
    return { value: undefined, issues: [{ path: "", message: `Invalid JSON: ${(e as Error).message}` }] };
  }
  if (validator(value)) return { value, issues: [] };
  return { value, issues: (validator.errors ?? []).map(describe) };
}

function describe(e: ErrorObject): SchemaIssue {
  const path = e.instancePath || "/";
  if (e.keyword === "additionalProperties") {
    return { path, message: `unknown property "${String(e.params.additionalProperty)}"` };
  }
  if (e.keyword === "enum") {
    return { path, message: `must be one of ${(e.params.allowedValues as unknown[]).join(", ")}` };
  }
  return { path, message: e.message ?? e.keyword };
}
