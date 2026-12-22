import { api, unwrap, type Schemas } from '@/lib/api';

export type MyVerification = Schemas['MyVerification'];
export type Impact = Schemas['Impact'];

export async function myVerifications(): Promise<MyVerification[]> {
  return unwrap(await api.GET('/v1/me/verifications', {}));
}

export async function verificationImpact(verificationId: string): Promise<Impact> {
  return unwrap(
    await api.GET('/v1/me/verifications/{verification_id}/impact', {
      params: { path: { verification_id: verificationId } },
    }),
  );
}
