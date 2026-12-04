import { RevenuePageSkeleton } from '../_components/ClinicSkeletons';

export default function RevenueLoading() {
  return (
    <div className="w-full space-y-4 pb-24 lg:pb-12 text-ink select-none">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        <div>
          <h1 className="ds-page-title">Revenue Desk</h1>
          <p className="ds-page-sub">
            Real-time fee collection, payments, and daily cash tracking
          </p>
        </div>
      </div>
      <RevenuePageSkeleton />
    </div>
  );
}
