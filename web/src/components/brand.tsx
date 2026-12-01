import Link from "next/link";

/** Product name and tagline, in the header block style of hsbi.de (without the HSBI logo). */
export function Brand() {
  return (
    <Link href="/" className="flex items-center gap-4" aria-label="Callboard home">
      <span className="leading-tight">
        <span className="block text-[19px] font-bold tracking-tight">Callboard</span>
        <span className="block text-[11px] text-muted-foreground">Where and when to publish</span>
      </span>
    </Link>
  );
}
