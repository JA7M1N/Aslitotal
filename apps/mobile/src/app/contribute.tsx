/** Contribute a checkout/bill screenshot: on-device OCR → redaction → preview → consent → upload. */
import * as ImagePicker from 'expo-image-picker';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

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

type Step =
  | { kind: 'pick' }
  | { kind: 'review'; uri: string; raw: OcrBlock[]; redacted: OcrBlock[]; consent: boolean }
  | { kind: 'sending' }
  | { kind: 'done'; verificationId: string }
  | { kind: 'error'; message: string };

const PINCODE_RE = /^[1-9]\d{5}$/;

export default function Contribute() {
  // Selected pincode; Prompt 11 replaces this field with the saved onboarding pincode.
  const [pincode, setPincode] = useState('');
  const [step, setStep] = useState<Step>({ kind: 'pick' });

  async function pick() {
    const res = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 1 });
    if (res.canceled || !res.assets[0]) return;
    const uri = res.assets[0].uri;
    try {
      const raw = await recognizeImage(uri);
      const consent = await hasContributeConsent().catch(() => false);
      setStep({ kind: 'review', uri, raw, redacted: redactBlocks(raw, pincode), consent });
    } catch (e) {
      setStep({ kind: 'error', message: String(e) });
    }
  }

  async function submit(review: Extract<Step, { kind: 'review' }>, choice: ReviewChoice) {
    setStep({ kind: 'sending' });
    try {
      if (!review.consent) await recordContributeConsent(true);
      const imageUploadId = choice.sendImage ? await uploadScreenshot(review.uri) : undefined;
      const payload = buildIngestPayload({
        blocks: review.raw,
        pincode,
        capturedAt: new Date(),
        imageUploadId,
      });
      setStep({ kind: 'done', verificationId: await submitScreenshotText(payload) });
    } catch (e) {
      setStep({ kind: 'error', message: String(e) });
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
      <Text style={styles.title}>Share a checkout screenshot</Text>
      <Text style={styles.help}>
        Text is read on your phone and personal details are removed before anything is sent.
      </Text>
      <TextInput
        value={pincode}
        onChangeText={setPincode}
        placeholder="Your pincode"
        keyboardType="number-pad"
        maxLength={6}
        style={styles.input}
        accessibilityLabel="Pincode"
      />
      <Pressable
        onPress={pick}
        disabled={!PINCODE_RE.test(pincode) || step.kind === 'sending'}
        accessibilityRole="button"
        style={[styles.button, !PINCODE_RE.test(pincode) && styles.disabled]}
      >
        <Text style={styles.buttonText}>Choose screenshot</Text>
      </Pressable>
      {step.kind === 'sending' && <Text>Sending…</Text>}
      {step.kind === 'done' && <Text>Thanks! Your screenshot is being read.</Text>}
      {step.kind === 'error' && (
        <Text style={styles.error}>Something went wrong: {step.message}</Text>
      )}
      <Text style={styles.note}>Not affiliated with any platform.</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, gap: 12, padding: 24, justifyContent: 'center' },
  title: { fontSize: 22, fontWeight: '700' },
  help: { fontSize: 13, opacity: 0.7 },
  input: { borderWidth: 1, borderColor: '#ccc', borderRadius: 8, padding: 10, fontSize: 16 },
  button: { backgroundColor: '#208AEF', padding: 12, borderRadius: 8, alignItems: 'center' },
  buttonText: { color: 'white', fontWeight: '600' },
  disabled: { opacity: 0.4 },
  error: { color: '#b00020' },
  note: { fontSize: 12, opacity: 0.6, textAlign: 'center' },
});
