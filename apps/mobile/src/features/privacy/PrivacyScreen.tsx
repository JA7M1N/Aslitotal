import { useEffect, useState } from 'react';
import { Linking, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import type { ConsentPurpose } from '@/lib/consent';
import {
  DEFAULT_GRIEVANCE_EMAIL,
  LEGAL_PAGES,
  legalUrl,
  privacyApi,
  type ConsentText,
  type ExportState,
  type PrivacyApi,
} from '@/lib/privacy';

type Props = {
  api?: PrivacyApi;
  openUrl?: (url: string) => void;
  /** Called after the account is deleted: clear local data and go back to the start. */
  onDeleted: () => void;
  onAnalyticsChange?: (granted: boolean) => void;
  pollMs?: number;
};

const ORDER: ConsentPurpose[] = ['contribute_prices', 'b2b_aggregate', 'analytics', 'marketing'];

export function PrivacyScreen({
  api = privacyApi,
  openUrl = (u) => void Linking.openURL(u),
  onDeleted,
  onAnalyticsChange,
  pollMs = 2000,
}: Props) {
  const { t } = useTranslation();
  const [texts, setTexts] = useState<ConsentText[]>([]);
  const [granted, setGranted] = useState<Partial<Record<ConsentPurpose, boolean>>>({});
  const [open, setOpen] = useState<ConsentPurpose | null>(null);
  const [exp, setExp] = useState<ExportState | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [grievance, setGrievance] = useState(DEFAULT_GRIEVANCE_EMAIL);

  useEffect(() => {
    let live = true;
    Promise.all([api.texts(), api.mine(), api.exportStatus()])
      .then(([tx, mine, e]) => {
        if (!live) return;
        setTexts(tx);
        setGranted(Object.fromEntries(mine.map((c) => [c.purpose, c.granted])));
        setExp(e);
      })
      .catch(() => live && setError(t('privacy.loadError')));
    api
      .info()
      .then((i) => live && setGrievance(i.grievance_officer.email))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [api, t]);

  // Poll while an export is being prepared.
  useEffect(() => {
    if (!exp || (exp.status !== 'queued' && exp.status !== 'running')) return;
    const id = setTimeout(() => {
      api
        .exportStatus()
        .then(setExp)
        .catch(() => undefined);
    }, pollMs);
    return () => clearTimeout(id);
  }, [api, exp, pollMs]);

  async function toggle(text: ConsentText, on: boolean) {
    setGranted((g) => ({ ...g, [text.purpose]: on }));
    try {
      await api.record(text.purpose, text.version, on);
      if (text.purpose === 'analytics') onAnalyticsChange?.(on);
    } catch {
      setGranted((g) => ({ ...g, [text.purpose]: !on }));
      setError(t('privacy.saveError'));
    }
  }

  async function startExport() {
    setError(null);
    try {
      setExp(await api.requestExport());
    } catch (e) {
      setError(e instanceof Error ? e.message : t('privacy.saveError'));
    }
  }

  async function doDelete() {
    setBusy(true);
    setError(null);
    try {
      await api.deleteAccount();
      onDeleted();
    } catch {
      setError(t('privacy.deleteError'));
      setBusy(false);
    }
  }

  const sorted = ORDER.map((p) => texts.find((x) => x.purpose === p)).filter(
    (x): x is ConsentText => !!x,
  );

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.h2}>{t('privacy.consents')}</Text>
      <Text style={styles.muted}>{t('privacy.consentsHint')}</Text>
      {sorted.map((c) => (
        <View key={c.purpose} style={styles.card} testID={`consent-${c.purpose}`}>
          <View style={styles.toggle}>
            <Text style={[styles.body, { flex: 1 }]}>{c.title}</Text>
            <Switch
              testID={`consent-switch-${c.purpose}`}
              accessibilityLabel={c.title}
              value={granted[c.purpose] ?? false}
              onValueChange={(on) => void toggle(c, on)}
            />
          </View>
          <Text
            style={styles.link}
            accessibilityRole="button"
            onPress={() => setOpen(open === c.purpose ? null : c.purpose)}
          >
            {open === c.purpose ? t('privacy.hideDetails') : t('privacy.details')}
          </Text>
          {open === c.purpose && (
            <Text style={styles.muted} testID={`consent-text-${c.purpose}`}>
              {c.body_md.replace(/\*\*/g, '')}
              {'\n'}
              {t('privacy.version', { version: c.version })}
            </Text>
          )}
        </View>
      ))}

      <Text style={styles.h2}>{t('privacy.yourData')}</Text>
      <Text style={styles.muted}>{t('privacy.exportHint')}</Text>
      {exp?.status === 'done' && exp.download_url ? (
        <Button
          testID="download-export"
          label={t('privacy.download')}
          onPress={() => openUrl(exp.download_url as string)}
        />
      ) : (
        <Button
          testID="request-export"
          variant="secondary"
          label={
            exp?.status === 'queued' || exp?.status === 'running'
              ? t('privacy.preparing')
              : t('privacy.requestExport')
          }
          disabled={exp?.status === 'queued' || exp?.status === 'running'}
          onPress={() => void startExport()}
        />
      )}

      {!confirmDelete ? (
        <Button
          testID="delete-account"
          variant="secondary"
          label={t('privacy.delete')}
          onPress={() => setConfirmDelete(true)}
        />
      ) : (
        <View style={styles.card} testID="delete-confirm">
          <Text style={styles.body}>{t('privacy.deleteTitle')}</Text>
          <Text style={styles.muted}>{t('privacy.deleteBody')}</Text>
          <Button
            testID="delete-confirm-yes"
            label={busy ? t('privacy.deleting') : t('privacy.deleteYes')}
            disabled={busy}
            onPress={() => void doDelete()}
          />
          <Button
            testID="delete-confirm-no"
            variant="secondary"
            label={t('privacy.deleteNo')}
            onPress={() => setConfirmDelete(false)}
          />
        </View>
      )}

      {error && (
        <Text style={styles.error} accessibilityRole="alert">
          {error}
        </Text>
      )}

      <Text style={styles.h2}>{t('privacy.legal')}</Text>
      {LEGAL_PAGES.map((p) => (
        <Text
          key={p}
          testID={`legal-${p}`}
          style={styles.link}
          accessibilityRole="link"
          onPress={() => openUrl(legalUrl(p))}
        >
          {t(`privacy.page.${p}`)}
        </Text>
      ))}
      <Text style={styles.muted} testID="grievance">
        {t('privacy.grievance', { email: grievance })}
      </Text>
      <Text
        style={styles.link}
        accessibilityRole="link"
        onPress={() => openUrl(`mailto:${grievance}`)}
      >
        {t('privacy.writeToUs')}
      </Text>
      <NotAffiliated />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: 24, gap: 12 },
  h2: { fontSize: 18, fontWeight: '600', color: colors.text, marginTop: 8 },
  body: { fontSize: 16, color: colors.text },
  muted: { fontSize: 13, color: colors.muted },
  link: { fontSize: 15, color: colors.accent, paddingVertical: 4 },
  error: { fontSize: 14, color: colors.danger },
  card: { gap: 6, padding: 12, borderRadius: 8, borderWidth: 1, borderColor: colors.border },
  toggle: { flexDirection: 'row', alignItems: 'center', gap: 12 },
});
