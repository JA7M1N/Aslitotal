import { render, screen } from '@testing-library/react-native';

import { SponsoredCard, type Sponsored } from '@/components/SponsoredCard';

// Minimal Node fs typing (the app tsconfig does not include Node types).
type Fs = {
  readdirSync(p: string): string[];
  readFileSync(p: string, enc: 'utf8'): string;
  statSync(p: string): { isDirectory(): boolean };
};
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { readdirSync, readFileSync, statSync } = require('fs') as Fs;
const join = (...parts: string[]) => parts.join('/');

const card = (label: string): Sponsored => ({
  placement_id: 'sp-snap',
  slot: 'search_top',
  label,
  brand: 'BrandCo',
  product: {
    id: 'p1',
    brand: 'BrandCo',
    name: 'Cow Ghee',
    variant: null,
    net_qty: 500,
    unit: 'ml',
    pack_count: 1,
    category: 'dairy',
  },
});

describe('ad labelling', () => {
  it.each([
    ['search slot', card('Sponsored'), undefined],
    ['cart slot with add button', card('Sponsored'), jest.fn()],
    ['placement text without the word', card('Promoted by BrandCo'), undefined],
  ])('%s renders the Sponsored label (snapshot)', async (_name, c, onAdd) => {
    const view = await render(<SponsoredCard card={c} onAdd={onAdd} />);
    expect(screen.getByTestId('sponsored-label')).toHaveTextContent(/^Sponsored/);
    expect(view.toJSON()).toMatchSnapshot();
  });

  it('every screen that shows sponsored data renders it through SponsoredCard', () => {
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const f of readdirSync(dir)) {
        const p = join(dir, f);
        if (statSync(p).isDirectory()) walk(p);
        else if (p.endsWith('.tsx')) files.push(p);
      }
    };
    walk(join(process.cwd(), 'src'));
    const users = files.filter((f) => /\.sponsored\b/.test(readFileSync(f, 'utf8')));
    expect(users.length).toBeGreaterThan(0);
    for (const f of users) {
      expect([f, readFileSync(f, 'utf8').includes('<SponsoredCard')]).toEqual([f, true]);
    }
  });
});
