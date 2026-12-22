import Link from "next/link";

export default function Home() {
  return (
    <main>
      <h1>AsliTotal</h1>
      <p>
        See the real total of your quick-commerce cart, with every delivery, handling, small-cart and late-night fee,
        before you order.
      </p>
      <p>Coming soon.</p>
      <p>
        <Link href="/fee-index/bengaluru">QC Fee Index: Bengaluru</Link> · <Link href="/b2b">For brands</Link>
      </p>
    </main>
  );
}
