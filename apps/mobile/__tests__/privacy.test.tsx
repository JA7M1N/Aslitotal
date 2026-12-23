import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import { PrivacyScreen } from '@/features/privacy/PrivacyScreen';
import type { ConsentText, ExportState, PrivacyApi } from '@/lib/privacy';

const TEXTS: ConsentText[] = (
  ['contribute_prices', 'b2b_aggregate', 'analytics', 'marketing'] as const
).map((purpose) => ({
  purpose,
  version: '2026-12',
  title: `Title ${purpose}`,
  body_md: `Body **${purpose}**`,
}));

function fakeApi(over: Partial<PrivacyApi> = {}) {
  let exportState: ExportState = { export_id: null, status: 'none' };
  const api = {
    texts: jest.fn(async () => TEXTS),
    mine: jest.fn(async () => [
      { purpose: 'contribute_prices' as const, version: '2026-12', granted: true, ts: '' },
    ]),
    record: jest.fn(async (purpose, version, granted) => ({ purpose, version, granted, ts: '' })),
    requestExport: jest.fn(async () => {
      exportState = { export_id: 'e1', status: 'queued' };
      return exportState;
    }),
    exportStatus: jest.fn(async () => {
      if (exportState.status === 'queued') {
        exportState = { export_id: 'e1', status: 'done', download_url: 'https://s3.test/e1.json' };
        return { export_id: 'e1', status: 'queued' as const };
      }
      return exportState;
    }),
    deleteAccount: jest.fn(async () => ({ deleted: true, message: 'ok', final_removal_by: '' })),
    info: jest.fn(async () => ({
      grievance_officer: { email: 'help@asli.test', response_days: 30 },
      retention_days: {},
    })),
    ...over,
  };
  return api as unknown as PrivacyApi & typeof api;
}

describe('PrivacyScreen', () => {
  it('shows each purpose as a separate opt-in and records changes with the text version', async () => {
    const api = fakeApi();
    const onAnalyticsChange = jest.fn();
    await render(
      <PrivacyScreen api={api} onDeleted={jest.fn()} onAnalyticsChange={onAnalyticsChange} />,
    );
    expect(await screen.findByText('Title b2b_aggregate')).toBeTruthy();
    expect(screen.getByTestId('consent-switch-contribute_prices').props.value).toBe(true);
    for (const p of ['b2b_aggregate', 'analytics', 'marketing']) {
      expect(screen.getByTestId(`consent-switch-${p}`).props.value).toBe(false);
    }
    await fireEvent(screen.getByTestId('consent-switch-analytics'), 'valueChange', true);
    expect(api.record).toHaveBeenCalledWith('analytics', '2026-12', true);
    expect(onAnalyticsChange).toHaveBeenCalledWith(true);
    await fireEvent(screen.getByTestId('consent-switch-contribute_prices'), 'valueChange', false);
    expect(api.record).toHaveBeenCalledWith('contribute_prices', '2026-12', false);
    await fireEvent.press(screen.getAllByText('What this means')[0]);
    expect(screen.getByTestId('consent-text-contribute_prices')).toHaveTextContent(
      /Body contribute_prices/,
    );
    expect(screen.getByTestId('grievance')).toHaveTextContent(/help@asli\.test/);
  });

  it('requests an export, polls, and opens the download link', async () => {
    const api = fakeApi();
    const openUrl = jest.fn();
    await render(<PrivacyScreen api={api} onDeleted={jest.fn()} openUrl={openUrl} pollMs={1} />);
    await fireEvent.press(await screen.findByTestId('request-export'));
    expect(api.requestExport).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByTestId('download-export')).toBeTruthy());
    await fireEvent.press(screen.getByTestId('download-export'));
    expect(openUrl).toHaveBeenCalledWith('https://s3.test/e1.json');
  });

  it('deletes the account only after a neutral confirmation', async () => {
    const api = fakeApi();
    const onDeleted = jest.fn();
    await render(<PrivacyScreen api={api} onDeleted={onDeleted} />);
    await fireEvent.press(await screen.findByTestId('delete-account'));
    await fireEvent.press(screen.getByTestId('delete-confirm-no'));
    expect(api.deleteAccount).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('delete-account'));
    expect(screen.getByText('Keep account')).toBeTruthy();
    await act(async () => {
      await fireEvent.press(screen.getByTestId('delete-confirm-yes'));
    });
    expect(api.deleteAccount).toHaveBeenCalledTimes(1);
    expect(onDeleted).toHaveBeenCalled();
  });

  it('links all legal pages', async () => {
    const openUrl = jest.fn();
    await render(<PrivacyScreen api={fakeApi()} onDeleted={jest.fn()} openUrl={openUrl} />);
    for (const p of ['privacy', 'terms', 'disclosures']) {
      await fireEvent.press(await screen.findByTestId(`legal-${p}`));
      expect(openUrl).toHaveBeenLastCalledWith(`https://aslitotal.example/${p}`);
    }
  });
});
