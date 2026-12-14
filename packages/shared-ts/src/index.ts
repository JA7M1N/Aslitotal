import createClient from "openapi-fetch";

import type { paths } from "./schema";

export type { components, paths } from "./schema";

/** Typed AsliTotal API client generated from the API's OpenAPI schema. */
export function createApiClient(baseUrl: string) {
  return createClient<paths>({ baseUrl });
}
