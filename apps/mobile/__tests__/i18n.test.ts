import en from '@/i18n/en.json';
import hi from '@/i18n/hi.json';
import i18n from '@/i18n';

function keys(o: object, prefix = ''): string[] {
  return Object.entries(o).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? keys(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe('i18n', () => {
  it('has every English key in Hindi (stubbed keys fall back to English)', () => {
    expect(keys(hi).sort()).toEqual(keys(en).sort());
    expect(keys(en).every((k) => i18n.t(k, { lng: 'en' }) !== '')).toBe(true);
  });

  it('falls back to English for stubbed Hindi keys', () => {
    expect(i18n.t('tabs.compare', { lng: 'hi' })).toBe('तुलना');
    expect(i18n.t('welcome.anonymous', { lng: 'hi' })).toBe('Continue without account');
  });
});
