import { api, unwrap, type Schemas } from '@/lib/api';

export type Savings = Schemas['SavingsOut'];
export type SavingsMonth = Schemas['SavingsMonth'];
export type Household = Schemas['HouseholdOut'];
export type PriceAlert = Schemas['AlertOut'];

export async function getSavings(months = 6): Promise<Savings> {
  return unwrap(await api.GET('/v1/savings', { params: { query: { months } } }));
}

export async function myHousehold(): Promise<Household | null> {
  return unwrap(await api.GET('/v1/households/mine', {}));
}

export async function createHousehold(name: string): Promise<Household> {
  return unwrap(await api.POST('/v1/households', { body: { name } }));
}

export async function inviteToHousehold(householdId: string): Promise<Schemas['InviteOut']> {
  return unwrap(
    await api.POST('/v1/households/{household_id}/invite', {
      params: { path: { household_id: householdId } },
    }),
  );
}

export async function joinHousehold(token: string): Promise<Household> {
  return unwrap(await api.POST('/v1/households/join', { body: { token } }));
}

export async function listAlerts(): Promise<PriceAlert[]> {
  return unwrap(await api.GET('/v1/alerts', {}));
}

export async function createAlert(body: Schemas['AlertIn']): Promise<PriceAlert> {
  return unwrap(await api.POST('/v1/alerts', { body }));
}

export async function deleteAlert(alertId: string): Promise<void> {
  const r = await api.DELETE('/v1/alerts/{alert_id}', {
    params: { path: { alert_id: alertId } },
  });
  if (!r.response.ok) throw new Error(`HTTP ${r.response.status}`);
}

export async function registerPushToken(token: string, platform: 'android' | 'ios'): Promise<void> {
  const r = await api.POST('/v1/me/push-tokens', { body: { token, platform } });
  if (!r.response.ok) throw new Error(`HTTP ${r.response.status}`);
}
