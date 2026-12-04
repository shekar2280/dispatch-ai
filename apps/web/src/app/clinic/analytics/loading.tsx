import { AnalyticsPageSkeleton } from '../_components/ClinicSkeletons';

export default function AnalyticsLoading() {
  return (
    <div className="min-h-full flex flex-col gap-5 font-sans text-ink pb-24 lg:pb-16 select-none">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-ink/[0.08] pb-3">
        <div>
          <h1 className="ds-page-title">
            Practice Growth &amp; Clinical Analytics
          </h1>
          <p className="ds-page-sub">
            Practice activity, completion metrics, slot utilization, and revenue performance.
          </p>
        </div>
      </div>
      <AnalyticsPageSkeleton />
    </div>
  );
}
