export default function SignupLoading() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading">
      <div className="ds-skeleton h-3 w-24" />
      <div className="ds-skeleton h-8 w-40" />
      <div className="ds-skeleton h-4 w-64 max-w-full" />
      <div className="pt-3 space-y-4">
        <div className="ds-skeleton h-11 w-full rounded-xl" />
        <div className="flex items-center gap-3"><span className="h-px flex-1 bg-line" /><span className="ds-skeleton h-3 w-14" /><span className="h-px flex-1 bg-line" /></div>
        <div className="space-y-1.5"><div className="ds-skeleton h-3 w-24" /><div className="ds-skeleton h-11 w-full rounded-xl" /></div>
        <div className="space-y-1.5"><div className="ds-skeleton h-3 w-24" /><div className="ds-skeleton h-11 w-full rounded-xl" /></div>
        <div className="space-y-1.5"><div className="ds-skeleton h-3 w-24" /><div className="ds-skeleton h-11 w-full rounded-xl" /></div>
        <div className="ds-skeleton h-11 w-full rounded-xl" />
      </div>
    </div>
  );
}
