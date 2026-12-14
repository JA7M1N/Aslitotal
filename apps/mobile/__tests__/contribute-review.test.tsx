import { fireEvent, render, screen } from '@testing-library/react-native';

import { ContributeReview } from '@/features/ocr/ContributeReview';

const blocks = [
  { text: 'Deliver to [address]', bbox: [0, 0, 1, 1] as [number, number, number, number] },
  { text: 'To pay ₹113', bbox: [0, 20, 1, 1] as [number, number, number, number] },
];

describe('ContributeReview', () => {
  it('shows the redacted text and requires consent before submitting', async () => {
    const onSubmit = jest.fn();
    await render(
      <ContributeReview
        blocks={blocks}
        hasConsent={false}
        onSubmit={onSubmit}
        onCancel={jest.fn()}
      />,
    );
    expect(screen.getByText('Deliver to [address]')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('submit'));
    expect(onSubmit).not.toHaveBeenCalled();

    await fireEvent(screen.getByTestId('consent-switch'), 'valueChange', true);
    await fireEvent.press(screen.getByTestId('submit'));
    expect(onSubmit).toHaveBeenCalledWith({ consentGiven: true, sendImage: false });
  });

  it('sends the image only when the user opts in', async () => {
    const onSubmit = jest.fn();
    await render(
      <ContributeReview blocks={blocks} hasConsent onSubmit={onSubmit} onCancel={jest.fn()} />,
    );
    expect(screen.queryByTestId('consent-switch')).toBeNull();
    await fireEvent(screen.getByTestId('image-switch'), 'valueChange', true);
    await fireEvent.press(screen.getByTestId('submit'));
    expect(onSubmit).toHaveBeenCalledWith({ consentGiven: true, sendImage: true });
  });
});
