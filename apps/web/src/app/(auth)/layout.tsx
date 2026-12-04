import Link from 'next/link';
import Image from 'next/image';
import { ShieldCheck } from 'lucide-react';
import { APP_CONFIG } from '@/lib/constants';
import { AuthArtwork } from './_components/AuthArtwork';

function Brand({ light = false }: { light?: boolean }) {
  return (
    <Link href="/" className="inline-flex w-fit items-center gap-2.5 rounded-lg" aria-label="Dispatch AI home">
      <span className={`flex h-8 w-8 items-center justify-center rounded-full ${light ? 'bg-white/10 p-1 ring-1 ring-white/15' : ''}`}>
        <Image src={APP_CONFIG.logoPath} alt="" width={32} height={32} className="h-full w-auto object-contain" />
      </span>
      <span className={`font-display text-[15px] font-semibold tracking-[-0.02em] ${light ? 'text-white' : 'text-forest-950'}`}>
        Dispatch {APP_CONFIG.nameAccent}
      </span>
    </Link>
  );
}

export default function AuthLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <div className="grid min-h-dvh grid-cols-1 bg-white font-sans text-forest-950 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <aside className="sticky top-0 hidden h-dvh p-3 lg:block">
        <div className="relative isolate flex h-full flex-col justify-between overflow-hidden rounded-[28px] bg-[#0B231D] p-10 text-white xl:p-12">
          <div className="flex items-center justify-between">
            <Brand light />
            <Link href="/" className="rounded-full border border-white/20 bg-white/10 px-3.5 py-1.5 text-xs font-medium text-white/90 backdrop-blur transition hover:bg-white/15 hover:text-white">
              Back to site
            </Link>
          </div>
          <AuthArtwork />
        </div>
      </aside>

      <div className="relative flex min-h-dvh flex-col px-5 py-6 sm:px-10 lg:px-12 lg:py-8">
        <div aria-hidden="true" className="mk-hairline-grid pointer-events-none absolute inset-x-0 top-0 h-80 lg:hidden" />
        <div className="relative flex items-center justify-between lg:justify-end">
          <span className="lg:hidden"><Brand /></span>
        </div>
        <main className="relative flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-[420px]">{children}</div>
        </main>
        <p className="relative flex items-center justify-center gap-2 text-center text-xs leading-relaxed text-neutral-500">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-forest-600" />
          Access is limited to clinic staff. Each clinic works in its own private workspace.
        </p>
      </div>
    </div>
  );
}
