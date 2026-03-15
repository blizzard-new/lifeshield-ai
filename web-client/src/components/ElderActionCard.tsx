import { Link } from "react-router-dom";

interface ElderActionCardProps {
  to: string;
  title: string;
  description: string;
  cta: string;
}

export function ElderActionCard({ to, title, description, cta }: ElderActionCardProps) {
  return (
    <Link
      to={to}
      className="group flex h-full flex-col justify-between rounded-3xl border border-stone-200 bg-white/85 p-7 shadow-[0_10px_30px_rgba(60,40,20,0.08)] backdrop-blur-sm transition hover:-translate-y-1 hover:bg-[#FFFCF8]"
    >
      <div>
        <h3 className="text-3xl font-bold text-stone-800">{title}</h3>
        <p className="mt-4 text-lg leading-relaxed text-stone-600">{description}</p>
      </div>
      <p className="mt-8 text-xl font-semibold text-[#5D7D6D] group-hover:text-[#4E6B5E]">{cta}</p>
    </Link>
  );
}
