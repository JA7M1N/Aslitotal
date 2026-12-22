/**
 * Screenshot → on-device OCR → redaction → preview + consent → upload of redacted text.
 * The image itself is only uploaded when the user opts in on the review screen.
 */
import * as ImagePicker from 'expo-image-picker';
import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import { ContributeReview, type ReviewChoice } from '@/features/ocr/ContributeReview';
import {
  buildIngestPayload,
  hasContributeConsent,
  recordContributeConsent,
  submitScreenshotText,
  uploadScreenshot,
} from '@/features/ocr/ingest';
import { recognizeImage } from '@/features/ocr/recognize';
import { redactBlocks } from '@/features/ocr/redact';
import type { OcrBlock } from '@/features/ocr/types';

export type IntakeDeps = {
  pickImage: () => Promise<string | null>;
  recognize: (uri: string) => Promise<OcrBlock[]>;
  hasConsent: () => Promise<boolean>;
  recordConsent: (granted: boolean) => Promise<void>;
  upload: (uri: string) => Promise<string>;
  submit: typeof submitScreenshotText;
  now: () => Date;
};

export const defaultIntakeDeps: IntakeDeps = {
  pickImage: async () => {
    const res = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 1 });
    return res.canceled ? null : (res.assets[0]?.uri ?? null);
  },
  recognize: recognizeImage,
  hasConsent: () => hasContributeConsent(),
  recordConsent: (g) => recordContributeConsent(g),
  upload: (uri) => uploadScreenshot(uri),
  submit: (p) => submitScreenshotText(p),
  now: () => new Date(),
};

type Step =
  | { kind: 'pick' }
  | { kind: 'reading' }
  | { kind: 'review'; uri: string; raw: OcrBlock[]; redacted: OcrBlock[]; consent: boolean }
  | { kind: 'sending' }
  | { kind: 'error'; message: string };

type Props = {
  pincode: string | null;
  initialUri?: string | null;
  /** Verifying a quote: the checkout is checked against it. */
  quoteId?: string | null;
  onSubmitted: (verificationId: string) => void;
  deps?: IntakeDeps;
};

export function ScreenshotIntake({
  pincode,
  initialUri,
  quoteId,
  onSubmitted,
  deps = defaultIntakeDeps,
}: Props) {
  const { t } = useTranslation();
  const [step, setStep] = useState<Step>(() => {
    if (!initialUri) return { kind: 'pick' };
    return pincode ? { kind: 'reading' } : { kind: 'error', message: t('xray.needPincode') };
  });

  /** OCR then redaction; state only changes once the text is read. */
  async function recognizeAndReview(uri: string, pin: string) {
    try {
      const raw = await deps.recognize(uri);
      const consent = await deps.hasConsent().catch(() => false);
      setStep({ kind: 'review', uri, raw, redacted: redactBlocks(raw, pin), consent });
    } catch {
      setStep({ kind: 'error', message: t('xray.readFailed') });
    }
  }

  useEffect(() => {
    if (!initialUri || !pincode) return;
    let live = true;
    deps
      .recognize(initialUri)
      .then(async (raw) => {
        const consent = await deps.hasConsent().catch(() => false);
        if (live) {
          const redacted = redactBlocks(raw, pincode);
          setStep({ kind: 'review', uri: initialUri, raw, redacted, consent });
        }
      })
      .catch(() => live && setStep({ kind: 'error', message: t('xray.readFailed') }));
    return () => {
      live = false;
    };
  }, [initialUri]); // eslint-disable-line react-hooks/exhaustive-deps

  async function pick() {
    if (!pincode) {
      setStep({ kind: 'error', message: t('xray.needPincode') });
      return;
    }
    const uri = await deps.pickImage();
    if (!uri) return;
    setStep({ kind: 'reading' });
    await recognizeAndReview(uri, pincode);
  }

  async function submit(review: Extract<Step, { kind: 'review' }>, choice: ReviewChoice) {
    if (!pincode) return;
    setStep({ kind: 'sending' });
    try {
      if (!review.consent) await deps.recordConsent(true);
      const imageUploadId = choice.sendImage ? await deps.upload(review.uri) : undefined;
      // buildIngestPayload redacts again: unredacted text can never be sent.
      const payload = buildIngestPayload({
        blocks: review.raw,
        pincode,
        capturedAt: deps.now(),
        imageUploadId,
        quoteId: quoteId ?? undefined,
      });
      onSubmitted(await deps.submit(payload));
    } catch {
      setStep({ kind: 'error', message: t('xray.sendFailed') });
    }
  }

  if (step.kind === 'review') {
    return (
      <ContributeReview
        blocks={step.redacted}
        hasConsent={step.consent}
        onSubmit={(c) => submit(step, c)}
        onCancel={() => setStep({ kind: 'pick' })}
      />
    );
  }

  return (
    <View style={styles.container}>
      <Text style={styles.title} accessibilityRole="header">
        {t('xray.title')}
      </Text>
      <Text style={styles.body}>{t('xray.body')}</Text>
      <Text style={styles.muted}>{t('xray.privacy')}</Text>
      <Button
        testID="pick-screenshot"
        label={t('xray.pick')}
        onPress={pick}
        busy={step.kind === 'reading' || step.kind === 'sending'}
      />
      {step.kind === 'reading' ? <Text style={styles.muted}>{t('xray.reading')}</Text> : null}
      {step.kind === 'sending' ? <Text style={styles.muted}>{t('xray.sending')}</Text> : null}
      {step.kind === 'error' ? (
        <Text style={styles.error} accessibilityRole="alert" testID="intake-error">
          {step.message}
        </Text>
      ) : null}
      <NotAffiliated />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, gap: 14, padding: 24, justifyContent: 'center' },
  title: { fontSize: 22, fontWeight: '700', color: colors.text },
  body: { fontSize: 16, color: colors.text },
  muted: { fontSize: 14, color: colors.muted },
  error: { color: colors.danger, fontSize: 14 },
});
