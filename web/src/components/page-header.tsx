import { cn } from "@/lib/utils";

export function Container({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("mx-auto w-full max-w-[1320px] px-5 sm:px-8", className)}>{children}</div>;
}

export function PageHeader({
  kicker,
  title,
  intro,
  actions,
  className,
}: {
  kicker?: React.ReactNode;
  title: React.ReactNode;
  intro?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-5 pt-10 pb-8 md:flex-row md:items-end md:justify-between md:pt-14", className)}>
      <div className="max-w-3xl">
        {kicker && <div className="kicker mb-3">{kicker}</div>}
        <h1 className="text-[38px] leading-[1.05] font-bold sm:text-[52px]">{title}</h1>
        {intro && <p className="mt-4 max-w-2xl text-[17px] leading-relaxed text-muted-foreground">{intro}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function SectionTitle({ children, aside, className }: { children: React.ReactNode; aside?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("mb-4 flex items-end justify-between gap-4 border-b-2 border-black pb-2", className)}>
      <h2 className="text-[22px] font-bold">{children}</h2>
      {aside && <div className="text-sm text-muted-foreground">{aside}</div>}
    </div>
  );
}

export function Loading({ text = "Loading…" }: { text?: string }) {
  return <div className="py-20 text-center text-muted-foreground">{text}</div>;
}
