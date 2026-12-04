import { CallsPageSkeleton } from '../_components/ClinicSkeletons';

export default function CallsLoading() {
  return (
    <div className="w-full space-y-4 font-sans text-ink pb-20 select-none">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        <div>
          <h1 className="ds-page-title">
            Call Records &amp; AI Reception
          </h1>
          <p className="ds-page-sub">
            Review caller logs, AI reception transcripts, triage tags, and audio recordings.
          </p>
        </div>
      </div>
      <CallsPageSkeleton />
    </div>
  );
}
