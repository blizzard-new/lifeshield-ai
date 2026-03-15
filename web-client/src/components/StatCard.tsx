interface StatCardProps {
  label: string;
  value: string;
}

export function StatCard({ label, value }: StatCardProps) {
  return (
    <div className="rounded-2xl border border-white/15 bg-slate-950/35 px-4 py-3">
      <p className="text-[11px] uppercase tracking-[0.16em] text-cyan-100/75">{label}</p>
      <p className="mt-1 text-sm font-semibold text-white">{value}</p>
    </div>
  );
}
