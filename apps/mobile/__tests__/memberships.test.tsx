import { fireEvent, render, screen } from '@testing-library/react-native';

import { MembershipsScreen } from '@/features/onboarding/MembershipsScreen';

describe('MembershipsScreen', () => {
  it('saves the selected memberships', async () => {
    const save = jest.fn(async () => {});
    const onSaved = jest.fn();
    await render(<MembershipsScreen onSaved={onSaved} save={save} />);
    await fireEvent(screen.getByTestId('membership-zepto_club'), 'valueChange', true);
    await fireEvent(screen.getByTestId('membership-amazon_prime'), 'valueChange', true);
    await fireEvent(screen.getByTestId('membership-amazon_prime'), 'valueChange', false);
    await fireEvent.press(screen.getByTestId('save-memberships'));
    expect(save).toHaveBeenCalledWith(['zepto_club']);
    expect(onSaved).toHaveBeenCalledWith(['zepto_club'], false);
  });

  it('"Not sure" clears the toggles and saves an empty list', async () => {
    const save = jest.fn(async () => {});
    const onSaved = jest.fn();
    await render(<MembershipsScreen initial={['swiggy_one']} onSaved={onSaved} save={save} />);
    expect(screen.getByTestId('membership-swiggy_one').props.value).toBe(true);
    await fireEvent(screen.getByTestId('membership-not-sure'), 'valueChange', true);
    expect(screen.getByTestId('membership-swiggy_one').props.value).toBe(false);
    await fireEvent.press(screen.getByTestId('save-memberships'));
    expect(save).toHaveBeenCalledWith([]);
    expect(onSaved).toHaveBeenCalledWith([], true);
  });

  it('keeps going when saving fails', async () => {
    const onSaved = jest.fn();
    await render(
      <MembershipsScreen
        onSaved={onSaved}
        save={jest.fn(async () => Promise.reject(new Error()))}
      />,
    );
    await fireEvent.press(screen.getByTestId('save-memberships'));
    expect(onSaved).toHaveBeenCalledWith([], false);
    expect(screen.getByRole('alert')).toBeTruthy();
  });
});
