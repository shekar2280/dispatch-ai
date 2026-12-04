'use client';

import Image from 'next/image';
import { usePathname } from 'next/navigation';
import { Check, IndianRupee, ListOrdered, PhoneIncoming, type LucideIcon } from 'lucide-react';

type Art = {
  src: string;
  alt: string;
  position: string;
  title: string;
  accent: string;
  body: string;
  points?: string[];
  badge: { icon: LucideIcon; title: string; sub: string };
};

const LOGIN: Art = {
  src: '/images/landing3.webp',
  alt: 'A doctor checking the patient queue on a tablet',
  position: 'object-center',
  title: 'Your day,',
  accent: 'at a glance.',
  body: 'Today’s queue, calls, patients and collections, right where you left them.',
  badge: { icon: ListOrdered, title: 'Token #04 · In chamber', sub: 'Next: Sunita Devi · 2 waiting' },
};

const SIGNUP: Art = {
  src: '/images/landing2.webp',
  alt: 'A receptionist welcoming a patient at the clinic front desk',
  position: 'object-[60%_center]',
  title: 'A front desk',
  accent: 'that never misses a call.',
  body: 'Your clinic workspace is ready in about a minute.',
  points: [
    '15 free minutes of voice AI, no card',
    'Talk to it in your browser',
    'Speaks English, Hindi and 6 more',
  ],
  badge: { icon: PhoneIncoming, title: 'Token #08 booked by AI', sub: '10:15 AM · Dr. Mehta · synced to queue' },
};

const DEFAULT_ART: Art = {
  src: '/images/landing1.webp',
  alt: 'A doctor in consultation with a patient',
  position: 'object-[68%_center]',
  title: 'For the people',
  accent: 'in your care.',
  body: 'One calm workspace for clinic calls, queues, patient records and billing.',
  badge: { icon: IndianRupee, title: '₹500 received · UPI', sub: 'Receipt ready to print' },
};

function pickArt(pathname: string | null): Art {
  if (pathname?.startsWith('/login')) return LOGIN;
  if (pathname?.startsWith('/signup')) return SIGNUP;
  return DEFAULT_ART;
}

export function AuthArtwork() {
  const art = pickArt(usePathname());
  const BadgeIcon = art.badge.icon;
  return (
    <>
      <Image key={art.src} src={art.src} alt={art.alt} fill priority sizes="46vw" className={`-z-20 object-cover ${art.position}`} />
      <div aria-hidden="true" className="absolute inset-x-0 top-0 -z-10 h-[62%] bg-gradient-to-b from-[#0B231D]/95 via-[#0B231D]/60 to-transparent" />
      <div aria-hidden="true" className="absolute inset-x-0 bottom-0 -z-10 h-1/3 bg-gradient-to-t from-[#0B231D]/60 to-transparent" />

      <div className="mb-auto mt-10 max-w-md xl:mt-14">
        <h2 className="font-display text-[40px] font-semibold leading-[1.04] tracking-[-0.04em] xl:text-[46px]">
          {art.title}
          <span className="block font-serif text-[1.08em] font-normal italic tracking-[-0.01em] text-amber-200">{art.accent}</span>
        </h2>
        <p className="mt-4 max-w-sm text-[15px] leading-relaxed text-white/80">{art.body}</p>
        {art.points && (
          <ul className="mt-6 space-y-2.5 text-[14px] text-white/85">
            {art.points.map((p) => (
              <li key={p} className="flex items-start gap-2.5">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-amber-400/25 ring-1 ring-amber-300/50">
                  <Check className="h-2.5 w-2.5 text-amber-200" strokeWidth={3} />
                </span>
                {p}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="flex w-fit items-center gap-3 rounded-2xl border border-white/50 bg-white/90 py-2.5 pl-2.5 pr-4 text-forest-950 shadow-[0_20px_40px_-20px_rgba(7,31,26,0.6)] backdrop-blur-xl">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-forest-800 text-amber-300">
          <BadgeIcon className="h-4 w-4" />
        </span>
        <div>
          <p className="text-[13px] font-semibold leading-tight">{art.badge.title}</p>
          <p className="text-xs text-neutral-500">{art.badge.sub}</p>
        </div>
      </div>
    </>
  );
}
