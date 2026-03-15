import { Link } from "react-router-dom";

interface FeatureCardProps {
  to: string;
  title: string;
  description: string;
  tag: string;
  cta: string;
}

export function FeatureCard({ to, title, description, tag, cta }: FeatureCardProps) {
  return (
    <Link
      to={to}
      className="group rounded-3xl border border-white/20 bg-white/10 p-5 shadow-[0_24px_60px_-28px_rgba(56,189,248,0.6)] backdrop-blur-xl transition duration-300 hover:-translate-y-1 hover:border-cyan-200/50 hover:bg-white/15"
    >
      <p className="text-xs font-medium uppercase tracking-[0.22em] text-cyan-100/80">{tag}</p>
      <h3 className="mt-3 text-xl font-semibold text-white">{title}</h3>
      <p className="mt-2 text-sm leading-relaxed text-slate-200">{description}</p>
      <p className="mt-6 inline-flex items-center gap-2 text-sm font-medium text-cyan-100 transition group-hover:text-white">
        {cta}
        <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-cyan-100/80" />
      </p>
    </Link>
  );
}
