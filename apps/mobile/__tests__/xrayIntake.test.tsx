import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import samples from '@/features/ocr/__fixtures__/ocr_samples.json';
import type { IngestPayload } from '@/features/ocr/ingest';
import { containsPii } from '@/features/ocr/redact';
import { ScreenshotIntake, type IntakeDeps } from '@/features/xray/ScreenshotIntake';

jest.mock('expo-image-picker', () => ({ launchImageLibraryAsync: jest.fn() }));
jest.mock('@/features/ocr/recognize', () => ({ recognizeImage: jest.fn() }));

const lines = (samples as { lines: string[] }[]).flatMap((s) => s.lines);
const blocks = lines.map((text, i) => ({
  text,
  bbox: [0, i * 20, 300, 16] as [number, number, number, number],
}));

function deps(over: Partial<IntakeDeps> = {}): IntakeDeps & { sent: IngestPayload[] } {
  const sent: IngestPayload[] = [];
  return {
    sent,
    pickImage: jest.fn(async () => 'file:///bill.png'),
    recognize: jest.fn(async () => blocks),
    hasConsent: jest.fn(async () => false),
    recordConsent: jest.fn(async () => undefined),
    upload: jest.fn(async () => 'up1'),
    submit: jest.fn(async (p: IngestPayload) => {
      sent.push(p);
      return 'v1';
    }),
    now: () => new Date(0),
    ...over,
  };
}

describe('ScreenshotIntake', () => {
  it('sends only redacted text, records consent, and opens the X-ray', async () => {
    const d = deps();
    const onSubmitted = jest.fn();
    await render(<ScreenshotIntake pincode="560034" onSubmitted={onSubmitted} deps={d} />);
    await fireEvent.press(screen.getByTestId('pick-screenshot'));
    await waitFor(() => expect(screen.getByTestId('submit')).toBeTruthy());
    expect(screen.queryByText(/9876543210/)).toBeNull(); // preview is redacted too
    const consent = screen.queryByTestId('consent-switch');
    if (consent) await fireEvent(consent, 'valueChange', true);
    await fireEvent.press(screen.getByTestId('submit'));
    await waitFor(() => expect(onSubmitted).toHaveBeenCalledWith('v1'));

    expect(d.recordConsent).toHaveBeenCalledWith(true);
    expect(d.upload).not.toHaveBeenCalled(); // image stays on the phone by default
    const wire = JSON.stringify(d.sent[0]);
    expect(containsPii(wire)).toBe(false);
    for (const leak of ['Sunshine', 'Priya', 'Koramangala', '560095'])
      expect(wire).not.toContain(leak);
  });

  it('starts straight from a shared screenshot', async () => {
    const d = deps();
    await render(
      <ScreenshotIntake
        pincode="560034"
        initialUri="file:///shared.png"
        onSubmitted={jest.fn()}
        deps={d}
      />,
    );
    await waitFor(() => expect(d.recognize).toHaveBeenCalledWith('file:///shared.png'));
    expect(d.pickImage).not.toHaveBeenCalled();
  });

  it('asks for a pincode before reading', async () => {
    const d = deps();
    await render(<ScreenshotIntake pincode={null} onSubmitted={jest.fn()} deps={d} />);
    await fireEvent.press(screen.getByTestId('pick-screenshot'));
    await waitFor(() => expect(screen.getByTestId('intake-error')).toHaveTextContent(/pincode/));
    expect(d.recognize).not.toHaveBeenCalled();
  });
});
