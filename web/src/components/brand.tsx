import Link from "next/link";
import Image from "next/image";

/** HSBI logo + product name, laid out like hsbi.de's header block. */
export function Brand() {
  return (
    <Link href="/" className="flex items-center gap-4" aria-label="Callboard home">
      <Image src="/brand/hsbi-logo.svg" alt="HSBI" width={110} height={36} priority className="h-9 w-auto" />
      <span className="h-9 w-px bg-black" aria-hidden />
      <span className="leading-tight">
        <span className="block text-[19px] font-bold tracking-tight">Callboard</span>
        <span className="block text-[11px] text-muted-foreground">Where and when to publish</span>
      </span>
    </Link>
  );
}
