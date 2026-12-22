import { fireEvent, render, screen } from '@testing-library/react-native';

import { ProfileScreen } from '@/features/ProfileScreen';

const base = {
  pincode: '560034',
  city: 'Bengaluru',
  memberships: ['zepto_club'],
  onChangePincode: jest.fn(),
  onChangeMemberships: jest.fn(),
};

describe('ProfileScreen', () => {
  it('shows "API: ok", the pincode and memberships', async () => {
    await render(<ProfileScreen {...base} health={async () => ({ status: 'ok' })} />);
    expect(await screen.findByText('API: ok')).toBeTruthy();
    expect(screen.getByTestId('profile-pincode')).toHaveTextContent('Pincode: 560034, Bengaluru');
    expect(screen.getByText('Memberships: Zepto Club')).toBeTruthy();
    expect(screen.getByText('Not affiliated with any platform.')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('change-pincode'));
    expect(base.onChangePincode).toHaveBeenCalled();
  });

  it('shows unreachable when the health check fails', async () => {
    await render(
      <ProfileScreen
        {...base}
        pincode={null}
        health={async () => Promise.reject(new Error('offline'))}
      />,
    );
    expect(await screen.findByText('API: unreachable')).toBeTruthy();
    expect(screen.getByText('No pincode set')).toBeTruthy();
  });
});

describe('ProfileScreen legal and privacy links', () => {
  it('links every legal page, privacy controls and the grievance contact', async () => {
    const openUrl = jest.fn();
    const onOpenPrivacy = jest.fn();
    await render(
      <ProfileScreen
        {...base}
        health={async () => ({ status: 'ok' })}
        openUrl={openUrl}
        onOpenPrivacy={onOpenPrivacy}
      />,
    );
    for (const p of ['privacy', 'terms', 'disclosures']) {
      await fireEvent.press(screen.getByTestId(`profile-legal-${p}`));
      expect(openUrl).toHaveBeenLastCalledWith(`https://aslitotal.example/${p}`);
    }
    expect(screen.getByTestId('profile-grievance')).toHaveTextContent(
      'Grievance officer: grievance@aslitotal.example',
    );
    await fireEvent.press(screen.getByTestId('open-privacy'));
    expect(onOpenPrivacy).toHaveBeenCalled();
  });
});
