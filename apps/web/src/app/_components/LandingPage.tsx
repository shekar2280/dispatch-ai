'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {
  ArrowRight,
  ArrowUpRight,
  AudioLines,
  CalendarCheck,
  CalendarClock,
  Check,
  ClipboardList,
  FileText,
  Code2 as Github,
  HandHelping,
  IndianRupee,
  LineChart,
  ListOrdered,
  Lock,
  Menu,
  MessageCircleQuestion,
  Mic2,
  PhoneIncoming,
  Pill,
  ShieldCheck,
  Siren,
  Sparkles,
  Stethoscope,
  UserCheck,
  Users,
  X,
  Minus,
  Plus,
  Zap,
  type LucideIcon,
} from 'lucide-react';

const BRAND = { name: 'Dispatch AI', logo: '/images/logo.png' };
const GITHUB_URL = 'https://github.com/shekar2280/dispatch-ai';
const DEEP = '#0B231D';

const NAV = [
  { id: 'demo', label: 'Live demo' },
  { id: 'voice', label: 'Voice AI' },
  { id: 'languages', label: 'Languages' },
  { id: 'queue', label: 'Queue' },
  { id: 'desk', label: 'Front desk' },
  { id: 'faq', label: 'FAQ' },
];

const MOCK_TRANSCRIPT = [
  { who: 'Patient', text: 'Namaste, can I get a consultation slot with Dr. Mehta for fever tomorrow?' },
  { who: 'AI', text: 'Namaste. Dr. Mehta is available at 09:30 AM or 10:15 AM. Which works best?' },
  { who: 'Patient', text: '10:15 AM works best for me.' },
  { who: 'AI', text: 'Confirmed. Token #08 is booked for 10:15 AM tomorrow with Dr. Mehta.' },
];

const QUEUE = [
  { n: '04', name: 'Ramesh Gupta', note: 'General · Fever', chip: 'In chamber', active: true },
  { n: '05', name: 'Sunita Devi', note: 'Follow-up · BP review', chip: 'Waiting' },
  { n: '06', name: 'Amit Sharma', note: 'Consult · Joint pain', chip: 'Arriving' },
];

const METRICS = [
  { k: '8', l: 'Call languages', s: 'English & Hindi, plus 6 in early access' },
  { k: '0', l: 'Phone lines needed', s: 'Talk to it right in your browser' },
  { k: '15', l: 'Specialty presets', s: 'Services & intake ready on day one' },
  { k: '15 min', l: 'Free voice AI', s: 'On every new clinic · no card' },
];

const VOICE_SKILLS: { icon: LucideIcon; t: string; b: string }[] = [
  { icon: CalendarCheck, t: 'Books appointments', b: 'Searches real open slots, reads the details back, and only books once the caller says yes.' },
  { icon: CalendarClock, t: 'Reschedules & cancels', b: 'Confirms who is calling first, then moves or cancels their visit in the live schedule.' },
  { icon: MessageCircleQuestion, t: 'Answers clinic questions', b: 'Timings, fees and services, straight from your clinic settings. Nothing made up.' },
  { icon: Stethoscope, t: '“Is the doctor in?”', b: 'Tells callers whether their doctor is in and consulting right now.' },
  { icon: HandHelping, t: 'Hands off to your desk', b: 'When a receptionist is connected, it transfers the call live instead of guessing.' },
  { icon: Siren, t: 'Spots emergencies', b: 'Tells urgent callers to dial your local emergency number and raises an SOS alert on the dashboard.' },
];

const LANGUAGES = [
  { native: 'English', name: 'English', full: true },
  { native: 'हिन्दी', name: 'Hindi', full: true, deva: true },
  { native: 'বাংলা', name: 'Bengali' },
  { native: 'ગુજરાતી', name: 'Gujarati' },
  { native: 'ಕನ್ನಡ', name: 'Kannada' },
  { native: 'मराठी', name: 'Marathi', deva: true },
  { native: 'தமிழ்', name: 'Tamil' },
  { native: 'తెలుగు', name: 'Telugu' },
];

const QUEUE_POINTS = [
  { k: 'One queue for everyone', v: 'Phone bookings and walk-ins share one capacity-aware queue, balanced by a grace window rather than plain first-come order.' },
  { k: 'No double-booking', v: 'Each slot is locked while the caller confirms, so a phone booking and a desk booking can never take the same token.' },
  { k: 'Ready before they walk in', v: 'The doctor sees the reason for visit, intake answers and past notes the moment the token is called.' },
  { k: 'Hours you control', v: 'Per-slot limits, daily caps, consultation hours and holiday overrides are enforced on the server.' },
];

const DESK: { icon: LucideIcon; t: string; b: string }[] = [
  { icon: UserCheck, t: 'Walk-ins & check-in', b: 'Register walk-ins in seconds. They join the same queue as phone bookings.' },
  { icon: ClipboardList, t: 'Intake that fits your specialty', b: '15 specialty presets plus your own custom fields. The voice agent asks the same questions.' },
  { icon: Pill, t: 'Prescriptions & history', b: 'Write prescriptions and see each patient’s past visits and notes in one drawer.' },
  { icon: IndianRupee, t: 'Billing that adds up', b: 'Cash and UPI, partial payments, advance deposits, refunds and printable receipts.' },
  { icon: LineChart, t: 'Revenue & call analytics', b: 'Daily collections, call outcomes and booking trends without exporting a spreadsheet.' },
  { icon: Users, t: 'Staff access', b: 'Invite doctors and receptionists by email. Each role sees only what it needs.' },
];

const WORKFLOW = [
  { k: '01', t: 'A patient starts talking', b: 'Open the Voice AI Simulator and speak through your microphone. No IVR menu, no “press 1”, no phone line to buy.' },
  { k: '02', t: 'The AI understands the request', b: 'It detects the language, works out what the caller needs and screens for emergencies.' },
  { k: '03', t: 'A slot is offered and confirmed', b: 'Only genuinely open slots are offered. The booking is read back and confirmed before saving.' },
  { k: '04', t: 'The token lands in your queue', b: 'The visit appears on the doctor’s screen and the front-desk schedule instantly.' },
];

const TRUST: { icon: LucideIcon; t: string; b: string }[] = [
  { icon: ShieldCheck, t: 'Role-based access', b: 'Doctors and receptionists see only what their role allows, and every access to patient records is logged per user.' },
  { icon: Lock, t: 'A private workspace per clinic', b: 'Every record, call and bill is scoped to your clinic. Nothing is shared between clinics.' },
  { icon: Siren, t: 'Emergencies never get booked', b: 'Urgent calls skip the booking flow entirely and are surfaced to staff immediately.' },
  { icon: FileText, t: 'Every call on record', b: 'Recordings, transcripts and triage outcomes are kept with the call so staff can review anything.' },
];

const FAQ = [
  { q: 'How long does setup take?', a: 'Sign in with Google and your clinic workspace is created in seconds, with country, timezone, currency and emergency number detected for you. Then open the Voice AI Simulator from the dashboard and book an appointment by talking to it.' },
  { q: 'Do I need a phone number?', a: 'No. You talk to the receptionist through your browser’s microphone using the Voice AI Simulator, and the bookings land in the same live queue a real call would. The code can also connect a real phone number through Twilio, but that is not switched on in this demo.' },
  { q: 'Why is it slow or busy sometimes?', a: 'This demo runs entirely on free hosting. If nobody has visited for a while, the server takes up to a minute to wake up, and only a couple of voice calls can run at the same time. If the line is busy, try again in a minute.' },
  { q: 'Which languages can the receptionist speak?', a: 'English and Hindi are fully supported, including callers who mix the two. Bengali, Gujarati, Kannada, Marathi, Tamil and Telugu are available in early access. You pick the language callers hear first; English and Hindi stay available as fallbacks.' },
  { q: 'What happens if a caller has an emergency?', a: 'The receptionist does not book them. It tells the caller to hang up and dial your local emergency number or go to the nearest emergency room, and an SOS alert appears on the clinic dashboard straight away.' },
  { q: 'Can two people book the same slot?', a: 'No. Each slot is locked while a caller confirms, so a phone booking and a front-desk booking can never take the same token.' },
  { q: 'Can I change what the receptionist says?', a: 'Yes. You can edit the greeting, choose a male or female voice, list the services you offer and set the intake questions it asks before booking.' },
  { q: 'Where is patient data stored?', a: 'Inside your own clinic workspace. Records, recordings and transcripts are scoped to your clinic, and every access to patient records is logged per staff member.' },
];

function Reveal({ children, className = '', delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.disconnect(); } }, { threshold: 0.12 });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <div ref={ref} data-in={seen} className={`ds-reveal ${className}`} style={{ transitionDelay: `${delay}ms` }}>
      {children}
    </div>
  );
}

function useCallSim() {
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setStep(MOCK_TRANSCRIPT.length);
      return;
    }
    const id = setInterval(() => setStep((s) => (s + 1) % (MOCK_TRANSCRIPT.length + 2)), 2400);
    return () => clearInterval(id);
  }, []);
  return { step, booked: step >= MOCK_TRANSCRIPT.length };
}

function LiveWave({ live = false }: { live?: boolean }) {
  const BARS = 14;
  return (
    <span className="flex h-5 items-center gap-[2px]" aria-hidden="true">
      {Array.from({ length: BARS }).map((_, i) => (
        <i
          key={i}
          className="block w-[2px] rounded-full bg-amber-400/80"
          style={{
            height: `${30 + (Math.sin(i * 0.9) * 0.5 + 0.5) * 70}%`,
            animation: live ? `wavePulse 1.1s ease-in-out ${i * 60}ms infinite` : 'none',
          }}
        />
      ))}
    </span>
  );
}

function Logo({ light = false }: { light?: boolean }) {
  return (
    <Link href="/" className="flex items-center gap-2.5 rounded-lg" aria-label={`${BRAND.name} home`}>
      <span className={`flex h-8 w-8 items-center justify-center rounded-full ${light ? 'bg-white/10 p-1 ring-1 ring-white/15' : 'bg-cream'}`}>
        <Image src={BRAND.logo} alt="" width={32} height={32} className="h-full w-auto object-contain" />
      </span>
      <span className={`font-display text-[15px] font-semibold tracking-[-0.02em] ${light ? 'text-white' : 'text-forest-950'}`}>{BRAND.name}</span>
    </Link>
  );
}

function Eyebrow({ children, light = false, center = false }: { children: ReactNode; light?: boolean; center?: boolean }) {
  return (
    <p className={`inline-flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.18em] ${light ? 'text-amber-300' : 'text-forest-700'} ${center ? 'justify-center' : ''}`}>
      <span className={`h-px w-6 ${light ? 'bg-amber-300/60' : 'bg-forest-600/50'}`} /> {children}
    </p>
  );
}

function CallDemo() {
  const { step, booked } = useCallSim();
  return (
    <div className="overflow-hidden rounded-2xl bg-[#0F2E26]/85 ring-1 ring-white/10 backdrop-blur-xl">
      <div className="flex items-center justify-between gap-3 border-b border-white/10 bg-white/[0.02] px-4 py-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-emerald-500/20 ring-1 ring-emerald-500/40">
            <PhoneIncoming className="h-3 w-3 text-emerald-400" />
          </span>
          <span className="truncate text-[11px] font-medium text-white/60">Simulator call · in your browser · 00:42</span>
        </div>
        <LiveWave live />
      </div>

      <div className="grid md:grid-cols-[5fr_6fr]">
        <div className="border-b border-white/10 md:border-b-0 md:border-r">
          <div className="flex min-h-[240px] flex-col gap-2 px-4 py-4" aria-live="off">
            {MOCK_TRANSCRIPT.map((m, i) => {
              const shown = i <= step || booked;
              const patient = m.who === 'Patient';
              return (
                <div
                  key={i}
                  className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-[12.5px] leading-snug transition duration-500 ${patient ? 'self-start rounded-bl-md bg-white/[0.07] text-white/90' : 'self-end rounded-br-md bg-amber-400 text-[#1a0f05]'} ${shown ? 'opacity-100' : 'translate-y-2 opacity-0'}`}
                >
                  <span className={`mb-0.5 block text-[10px] font-semibold uppercase tracking-[0.1em] ${patient ? 'text-white/40' : 'text-[#1a0f05]/70'}`}>{patient ? 'Patient' : 'Dispatch AI'}</span>
                  {m.text}
                </div>
              );
            })}
          </div>
        </div>

        <div className="bg-white/[0.02]">
          <div className="flex items-center justify-between gap-3 px-4 py-3.5">
            <p className="text-[13px] font-semibold text-white">Chamber queue · Dr. Mehta</p>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/30">
              <i className="h-1.5 w-1.5 rounded-full bg-emerald-400" /> OPD live
            </span>
          </div>
          <ul className="space-y-1 px-2 pb-3">
            {QUEUE.map((q) => (
              <li key={q.n} className={`flex items-center gap-3 rounded-xl px-2.5 py-2.5 ${q.active ? 'bg-white/[0.06]' : ''}`}>
                <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg font-mono text-xs font-semibold ${q.active ? 'bg-amber-400 text-[#1a0f05]' : 'bg-white/[0.06] text-white/60'}`}>{q.n}</span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[13px] font-semibold text-white">{q.name}</p>
                  <p className="truncate text-xs text-white/50">{q.note}</p>
                </div>
                <span className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-medium ${q.active ? 'bg-amber-400/15 text-amber-300' : 'bg-white/[0.06] text-white/50'}`}>{q.chip}</span>
              </li>
            ))}
            <li className={`flex items-center gap-3 rounded-xl border px-2.5 py-2.5 transition-all duration-500 ${booked ? 'border-amber-400 bg-amber-400 text-[#1a0f05]' : 'border-dashed border-white/15 bg-white/[0.02]'}`}>
              <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg font-mono text-xs font-semibold ${booked ? 'bg-[#1a0f05] text-amber-300' : 'bg-white/[0.06] text-white/50'}`}>08</span>
              <div className="min-w-0 flex-1">
                <p className={`truncate text-[13px] font-semibold ${booked ? '' : 'text-white/70'}`}>{booked ? 'New patient · booked by AI' : 'Open slot · 10:15 AM'}</p>
                <p className={`truncate text-xs ${booked ? 'text-[#1a0f05]/70' : 'text-white/40'}`}>{booked ? 'Synced from the live call' : 'Available for booking'}</p>
              </div>
              <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium ${booked ? 'bg-[#1a0f05]/15 text-[#1a0f05]' : 'bg-white/[0.06] text-white/60'}`}>
                {booked && <Check className="h-3 w-3" strokeWidth={3} />}{booked ? 'Confirmed' : 'Empty'}
              </span>
            </li>
          </ul>
        </div>
      </div>
    </div>
  );
}

function FaqItem({ q, a, i }: { q: string; a: string; i: number }) {
  const [open, setOpen] = useState(i === 0);
  const id = `faq-${i}`;
  return (
    <div className="border-b border-forest-900/10 last:border-b-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-start justify-between gap-6 py-6 text-left"
        aria-expanded={open}
        aria-controls={id}
      >
        <span className="font-display text-[17px] font-semibold tracking-[-0.015em] text-forest-950">{q}</span>
        <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-forest-900/15 text-forest-700">
          {open ? <Minus className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
        </span>
      </button>
      <div id={id} className={`grid overflow-hidden transition-all duration-300 ease-out ${open ? 'grid-rows-[1fr] pb-6' : 'grid-rows-[0fr]'}`}>
        <div className="min-h-0">
          <p className="max-w-2xl text-[15px] leading-relaxed text-neutral-600">{a}</p>
        </div>
      </div>
    </div>
  );
}

export default function LandingPage() {
  const [menu, setMenu] = useState(false);
  const [active, setActive] = useState('');
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY;
      setScrolled(y > 12);
      let cur = '';
      for (const { id } of NAV) {
        const el = document.getElementById(id);
        if (el && y >= el.offsetTop - 180 && y < el.offsetTop - 180 + el.offsetHeight) { cur = id; break; }
      }
      setActive(cur);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const solid = scrolled || menu;

  return (
    <div className="landing-root min-h-dvh bg-cream text-forest-950">
      <style>{`
        @keyframes wavePulse { 0%,100% { transform: scaleY(0.4); } 50% { transform: scaleY(1); } }
      `}</style>

      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:text-sm focus:font-semibold">Skip to content</a>

      <nav aria-label="Main" className="fixed inset-x-0 top-0 z-50 px-3 pt-3 sm:px-5">
        <div className={`mx-auto max-w-6xl rounded-2xl border transition-all duration-300 ${solid ? 'border-forest-900/[0.08] bg-white/90 shadow-[0_8px_30px_-12px_rgba(7,31,26,0.18)] backdrop-blur-xl' : 'border-white/15 bg-[#0B231D]/30 backdrop-blur-md'}`}>
          <div className="flex h-14 items-center justify-between gap-4 px-3 sm:px-4">
            <Logo light={!solid} />
            <div className="hidden items-center gap-0.5 lg:flex">
              {NAV.map((n) => (
                <a
                  key={n.id}
                  href={`#${n.id}`}
                  aria-current={active === n.id ? 'true' : undefined}
                  className={`rounded-lg px-3 py-2 text-[13px] font-medium transition-colors ${
                    solid
                      ? (active === n.id ? 'bg-forest-900/[0.06] text-forest-950' : 'text-neutral-600 hover:text-forest-950')
                      : (active === n.id ? 'bg-white/15 text-white' : 'text-white/75 hover:text-white')
                  }`}
                >
                  {n.label}
                </a>
              ))}
            </div>
            <div className="hidden items-center gap-1.5 lg:flex">
              <a href={GITHUB_URL} target="_blank" rel="noreferrer" aria-label="Dispatch AI on GitHub" className={`inline-flex h-9 w-9 items-center justify-center rounded-lg transition ${solid ? 'text-forest-950 hover:bg-forest-900/[0.05]' : 'text-white/90 hover:bg-white/10'}`}>
                <Github className="h-4 w-4" />
              </a>
              <Link href="/login" prefetch className={`rounded-lg px-3 py-2 text-[13px] font-semibold transition ${solid ? 'text-forest-950 hover:bg-forest-900/[0.05]' : 'text-white/90 hover:bg-white/10'}`}>Sign in</Link>
              <Link href="/signup" prefetch className={`inline-flex h-9 items-center gap-1.5 rounded-[10px] px-3.5 text-[13px] font-semibold transition ${solid ? 'bg-forest-800 text-white hover:bg-forest-900' : 'bg-amber-400 text-[#1a0f05] hover:bg-amber-300'}`}>
                Start free <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
            <button type="button" className={`flex h-10 w-10 items-center justify-center rounded-lg lg:hidden ${solid ? 'text-forest-950 hover:bg-forest-900/[0.06]' : 'text-white hover:bg-white/10'}`} onClick={() => setMenu(!menu)} aria-label="Toggle navigation" aria-expanded={menu}>
              {menu ? <X size={20} /> : <Menu size={20} />}
            </button>
          </div>
          {menu && (
            <div className="flex flex-col gap-1 border-t border-forest-900/[0.08] p-3 lg:hidden">
              {NAV.map((n) => <a key={n.id} href={`#${n.id}`} onClick={() => setMenu(false)} className="rounded-lg px-3 py-2.5 text-sm font-medium text-neutral-700 hover:bg-forest-900/[0.05]">{n.label}</a>)}
              <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="flex items-center gap-2 rounded-lg px-3 py-2.5 text-sm font-medium text-neutral-700 hover:bg-forest-900/[0.05]">
                <Github className="h-4 w-4" /> GitHub
              </a>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <Link href="/login" prefetch onClick={() => setMenu(false)} className="inline-flex h-10 items-center justify-center rounded-lg border border-forest-900/15 text-sm font-semibold">Sign in</Link>
                <Link href="/signup" prefetch onClick={() => setMenu(false)} className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-forest-800 text-sm font-semibold text-white">Start free</Link>
              </div>
            </div>
          )}
        </div>
      </nav>

      <main id="main">
        <header className="relative isolate overflow-hidden" style={{ backgroundColor: DEEP }}>
          <div aria-hidden="true" className="absolute inset-0 -z-20">
            <Image
              src="/images/landing1.webp"
              alt=""
              fill
              priority
              sizes="100vw"
              className="object-cover object-[72%_center] lg:object-right"
            />
          </div>
          <div aria-hidden="true" className="absolute inset-0 -z-10 bg-[#0B231D]/70 lg:bg-transparent lg:bg-[linear-gradient(90deg,rgba(11,35,29,0.94)_0%,rgba(11,35,29,0.8)_34%,rgba(11,35,29,0.25)_58%,rgba(11,35,29,0)_75%)]" />
          <div aria-hidden="true" className="absolute inset-x-0 bottom-0 -z-10 h-2/5 bg-gradient-to-t from-[#0B231D] via-[#0B231D]/70 to-transparent" />

          <div className="relative mx-auto flex min-h-[94vh] max-w-7xl flex-col px-5 pb-12 pt-32 sm:px-8 sm:pt-40">
            <div className="flex-1">
              <div className="max-w-[620px]">
                <p className="inline-flex animate-rise items-center gap-2 rounded-full border border-white/20 bg-white/[0.08] py-1 pl-1 pr-3.5 text-xs font-medium text-white/85 backdrop-blur-md">
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-400 px-2 py-0.5 text-[11px] font-semibold text-[#1a0f05]">
                    <Sparkles className="h-3 w-3" /> Open source
                  </span>
                  AI receptionist + clinic workspace
                </p>
                <h1 className="mt-7 animate-rise font-display text-[46px] font-semibold leading-[0.98] tracking-[-0.045em] text-white sm:text-[68px] lg:text-[78px]" style={{ animationDelay: '80ms' }}>
                  The receptionist
                  <br />
                  <span className="font-serif font-normal italic tracking-[-0.02em] text-amber-200">that never sleeps.</span>
                </h1>
                <p className="mt-7 max-w-xl animate-rise text-[17px] leading-relaxed text-white/80 sm:text-lg" style={{ animationDelay: '160ms' }}>
                  Dispatch AI is a voice receptionist that talks to patients in their language, books
                  them into real open slots, and runs the queue, prescriptions and billing behind it.
                  Try a call right in your browser. No phone line needed.
                </p>
                <div className="mt-10 flex animate-rise flex-col items-stretch gap-3 sm:flex-row sm:items-center" style={{ animationDelay: '240ms' }}>
                  <Link href="/signup" prefetch className="group inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-amber-400 px-6 text-[15px] font-semibold text-[#1a0f05] shadow-[0_20px_60px_-15px_rgba(251,191,36,0.55)] transition hover:bg-amber-300">
                    <Zap className="h-4 w-4" strokeWidth={2.5} /> Try it free with Google
                    <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
                  </Link>
                  <a href="#demo" className="inline-flex h-12 items-center justify-center gap-2 rounded-xl border border-white/25 bg-white/[0.06] px-6 text-[15px] font-semibold text-white backdrop-blur-md transition hover:bg-white/10">
                    <AudioLines className="h-4 w-4" /> Watch a live call
                  </a>
                </div>
                <ul className="mt-6 flex animate-rise flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-white/70" style={{ animationDelay: '320ms' }}>
                  {['15 free minutes of voice AI', 'Talk to it in your browser', 'No card required'].map((t) => (
                    <li key={t} className="flex items-center gap-1.5"><Check className="h-3.5 w-3.5 text-amber-300" strokeWidth={2.5} />{t}</li>
                  ))}
                </ul>
              </div>
            </div>

            <Reveal delay={200}>
              <dl className="mt-16 grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-white/10 bg-white/[0.06] backdrop-blur-xl lg:grid-cols-4">
                {METRICS.map((m) => (
                  <div key={m.l} className="flex flex-col bg-[#0B231D]/70 p-5 sm:p-6">
                    <dt className="order-2 mt-1 text-[13px] font-semibold text-white">{m.l}</dt>
                    <dd className="order-1 font-display text-[30px] font-semibold tracking-[-0.03em] text-amber-200 sm:text-[34px]">{m.k}</dd>
                    <dd className="order-3 mt-0.5 text-xs text-white/55">{m.s}</dd>
                  </div>
                ))}
              </dl>
            </Reveal>
          </div>
        </header>

        <section id="demo" className="scroll-mt-24 py-24 sm:py-32" style={{ backgroundColor: DEEP }}>
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="grid gap-14 lg:grid-cols-[1fr_1.15fr] lg:items-center lg:gap-20">
              <Reveal>
                <Eyebrow light>Live demo</Eyebrow>
                <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.05] tracking-[-0.03em] text-white sm:text-[52px]">
                  Watch a call turn into a booked token.
                  <span className="mt-1 block font-serif text-[1.05em] font-normal italic text-amber-200/90">In real time.</span>
                </h2>
                <p className="mt-6 max-w-lg text-[15px] leading-relaxed text-white/70">
                  Talk to it like a patient would. Dispatch AI finds a slot, confirms it with you, and writes the appointment straight into the doctor&apos;s queue. You can watch it appear on the dashboard as you speak.
                </p>
                <ul className="mt-8 space-y-3 text-[14px] text-white/80">
                  {[
                    'Callers can interrupt, just like with a person',
                    'Every booking is read back before it is saved',
                    'Recording and transcript saved with each call',
                  ].map((t) => (
                    <li key={t} className="flex items-start gap-2.5">
                      <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-amber-400/20 ring-1 ring-amber-400/40"><Check className="h-2.5 w-2.5 text-amber-300" strokeWidth={3} /></span>
                      {t}
                    </li>
                  ))}
                </ul>
              </Reveal>
              <Reveal delay={120}>
                <CallDemo />
              </Reveal>
            </div>
          </div>
        </section>

        <section id="voice" className="scroll-mt-24 bg-cream py-24 sm:py-32">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <Reveal>
              <div className="max-w-3xl">
                <Eyebrow>What it does on a call</Eyebrow>
                <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.05] tracking-[-0.035em] text-forest-950 sm:text-[52px]">
                  Everything your front desk does on the phone.
                  <span className="block font-serif text-[1.05em] font-normal italic text-forest-600">Without the hold queue.</span>
                </h2>
              </div>
            </Reveal>
            <div className="mt-14 grid gap-px overflow-hidden rounded-[22px] bg-forest-900/[0.08] sm:grid-cols-2 lg:grid-cols-3">
              {VOICE_SKILLS.map(({ icon: Icon, t, b }, i) => (
                <Reveal key={t} delay={i * 50} className="h-full">
                  <div className="group h-full bg-cream p-8 transition hover:bg-white">
                    <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-forest-800 text-amber-300 transition group-hover:bg-forest-900">
                      <Icon className="h-5 w-5" strokeWidth={1.75} />
                    </span>
                    <h3 className="mt-6 font-display text-[18px] font-semibold tracking-[-0.015em] text-forest-950">{t}</h3>
                    <p className="mt-2 text-[14px] leading-relaxed text-neutral-600">{b}</p>
                  </div>
                </Reveal>
              ))}
            </div>
            <Reveal delay={100}>
              <div className="mt-6 flex flex-col gap-5 rounded-[22px] border border-forest-900/[0.08] bg-white p-6 sm:flex-row sm:items-center sm:p-8">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-700">
                  <Mic2 className="h-5 w-5" strokeWidth={1.75} />
                </span>
                <div className="flex-1">
                  <h3 className="font-display text-[17px] font-semibold tracking-[-0.015em] text-forest-950">It sounds like your clinic</h3>
                  <p className="mt-1 text-[14px] leading-relaxed text-neutral-600">
                    Write your own greeting, choose a male or female voice, and list the services you offer so callers are booked for the right thing.
                  </p>
                </div>
              </div>
            </Reveal>
          </div>
        </section>

        <section id="languages" className="scroll-mt-24 bg-white py-24 sm:py-32">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="grid gap-14 lg:grid-cols-[5fr_7fr] lg:items-center lg:gap-20">
              <Reveal>
                <Eyebrow>Languages</Eyebrow>
                <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.05] tracking-[-0.035em] text-forest-950 sm:text-[48px]">
                  Speaks the way
                  <span className="block font-serif text-[1.05em] font-normal italic text-forest-600">your patients speak.</span>
                </h2>
                <p className="mt-6 max-w-md text-[15px] leading-relaxed text-neutral-600">
                  The receptionist picks up the caller&apos;s language from their first words and replies in it. Callers who mix Hindi and English are understood, and anyone can ask to switch language mid-call.
                </p>
                <ul className="mt-8 space-y-3 text-[14px] text-neutral-700">
                  {[
                    'You choose the language callers hear first',
                    'English and Hindi always available as fallbacks',
                    'Indian-English accent by default',
                  ].map((t) => (
                    <li key={t} className="flex items-start gap-2.5">
                      <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-forest-50 ring-1 ring-forest-200"><Check className="h-2.5 w-2.5 text-forest-700" strokeWidth={3} /></span>
                      {t}
                    </li>
                  ))}
                </ul>
              </Reveal>
              <Reveal delay={100}>
                <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {LANGUAGES.map((l) => (
                    <li
                      key={l.name}
                      className={`flex flex-col justify-between rounded-2xl border p-4 sm:min-h-[132px] ${l.full ? 'border-forest-800 bg-forest-800 text-white' : 'border-forest-900/[0.08] bg-cream/70 text-forest-950'}`}
                    >
                      <span lang={l.name === 'English' ? 'en' : undefined} className={`text-[22px] font-semibold leading-tight ${l.deva ? 'font-deva' : 'font-display'}`}>{l.native}</span>
                      <span className="mt-4 flex flex-wrap items-center justify-between gap-1.5">
                        <span className={`text-[13px] font-medium ${l.full ? 'text-white/80' : 'text-neutral-600'}`}>{l.name}</span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.06em] ${l.full ? 'bg-amber-400 text-[#1a0f05]' : 'bg-forest-900/[0.06] text-forest-700'}`}>
                          {l.full ? 'Full' : 'Early access'}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              </Reveal>
            </div>
          </div>
        </section>

        <section id="queue" className="scroll-mt-24 bg-cream py-24 sm:py-32">
          <div className="mx-auto grid max-w-6xl items-center gap-14 px-5 sm:px-8 lg:grid-cols-2 lg:gap-20">
            <Reveal className="lg:order-2">
              <Eyebrow>For the doctor</Eyebrow>
              <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.04] tracking-[-0.035em] text-forest-950 sm:text-[48px]">
                A calm chamber.
                <span className="block font-serif text-[1.05em] font-normal italic text-forest-600">A synchronized lobby.</span>
              </h2>
              <p className="mt-6 max-w-xl text-[15px] leading-relaxed text-neutral-600">
                Phone bookings and walk-ins land in one live queue. The doctor sees who is next and why they came; the front desk sees the same list, updated the moment anything changes.
              </p>
              <dl className="mt-10 grid gap-6 sm:grid-cols-2">
                {QUEUE_POINTS.map((x) => (
                  <div key={x.k}>
                    <dt className="text-[14px] font-semibold text-forest-950">{x.k}</dt>
                    <dd className="mt-1 text-[14px] leading-relaxed text-neutral-600">{x.v}</dd>
                  </div>
                ))}
              </dl>
            </Reveal>
            <Reveal delay={100} className="lg:order-1">
              <figure className="relative overflow-hidden rounded-[28px] bg-forest-900 ring-1 ring-forest-900/10">
                <div className="relative aspect-[4/5] sm:aspect-[3/4]">
                  <Image src="/images/landing3.webp" alt="A doctor checking the patient queue on a tablet while patients wait outside" fill sizes="(max-width: 1024px) 100vw, 46vw" className="object-cover" />
                  <div aria-hidden="true" className="absolute inset-0 bg-[linear-gradient(180deg,rgba(11,35,29,0)_55%,rgba(11,35,29,0.75)_100%)]" />
                </div>
                <figcaption className="absolute inset-x-5 bottom-5 rounded-2xl border border-white/15 bg-[#0B231D]/55 p-4 backdrop-blur-xl sm:inset-x-7 sm:bottom-7 sm:p-5">
                  <div className="flex items-center gap-3">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-amber-400 text-[#1a0f05]">
                      <ListOrdered className="h-5 w-5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13px] font-semibold text-white">Token #04 · In chamber</p>
                      <p className="truncate text-[12px] text-white/65">Next: Sunita Devi · BP review · 2 waiting</p>
                    </div>
                    <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-emerald-500/20 px-2.5 py-1 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/30">
                      <i className="h-1.5 w-1.5 rounded-full bg-emerald-400" /> Live
                    </span>
                  </div>
                </figcaption>
              </figure>
            </Reveal>
          </div>
        </section>

        <section id="desk" className="scroll-mt-24 bg-white py-24 sm:py-32">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="grid items-center gap-14 lg:grid-cols-[1.05fr_1fr] lg:gap-20">
              <Reveal>
                <Eyebrow>For the front desk</Eyebrow>
                <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.04] tracking-[-0.035em] text-forest-950 sm:text-[48px]">
                  Fewer phone calls.
                  <span className="block font-serif text-[1.05em] font-normal italic text-forest-600">More time for the person in front of you.</span>
                </h2>
                <p className="mt-6 max-w-xl text-[15px] leading-relaxed text-neutral-600">
                  While the AI handles the phone, your receptionist checks patients in, collects payments and prints receipts from the same workspace.
                </p>
              </Reveal>
              <Reveal delay={100}>
                <figure className="relative overflow-hidden rounded-[28px] ring-1 ring-forest-900/10">
                  <div className="relative aspect-[4/3]">
                    <Image src="/images/landing2.webp" alt="A receptionist welcoming a patient at the clinic front desk" fill sizes="(max-width: 1024px) 100vw, 46vw" className="object-cover" />
                  </div>
                  <figcaption className="absolute left-4 top-4 flex items-center gap-2.5 rounded-xl border border-white/60 bg-white/90 py-2 pl-2 pr-3.5 shadow-[0_12px_30px_-12px_rgba(7,31,26,0.45)] backdrop-blur sm:left-6 sm:top-6">
                    <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-forest-800 text-amber-300"><IndianRupee className="h-4 w-4" /></span>
                    <span>
                      <span className="block text-[12.5px] font-semibold leading-tight text-forest-950">₹500 received · UPI</span>
                      <span className="block text-[11px] text-neutral-500">Receipt ready to print</span>
                    </span>
                  </figcaption>
                </figure>
              </Reveal>
            </div>
            <div className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {DESK.map(({ icon: Icon, t, b }, i) => (
                <Reveal key={t} delay={i * 50} className="h-full">
                  <div className="h-full rounded-[18px] border border-forest-900/[0.08] bg-cream/60 p-6">
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-forest-800 text-amber-300">
                      <Icon className="h-[18px] w-[18px]" strokeWidth={1.75} />
                    </span>
                    <h3 className="mt-5 text-[15px] font-semibold tracking-[-0.01em] text-forest-950">{t}</h3>
                    <p className="mt-1.5 text-[14px] leading-relaxed text-neutral-600">{b}</p>
                  </div>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        <section id="workflow" className="scroll-mt-24 bg-cream py-24 sm:py-32">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <Reveal>
              <div className="mx-auto max-w-2xl text-center">
                <Eyebrow center>How it works</Eyebrow>
                <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.05] tracking-[-0.035em] text-forest-950 sm:text-[48px]">
                  From phone ring to
                  <span className="font-serif text-[1.05em] font-normal italic text-forest-600"> confirmed visit.</span>
                </h2>
                <p className="mt-6 text-[15px] leading-relaxed text-neutral-600">
                  Four steps, fully automatic. Your staff only step in when they want to.
                </p>
              </div>
            </Reveal>
            <ol className="mt-16 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {WORKFLOW.map((s, i) => (
                <li key={s.k} className="h-full">
                  <Reveal delay={i * 70} className="h-full">
                    <div className="flex h-full flex-col rounded-[22px] border border-forest-900/[0.08] bg-white p-7">
                      <span className="font-serif text-[52px] italic leading-none text-forest-600/70" aria-hidden="true">{s.k}</span>
                      <h3 className="mt-6 font-display text-[17px] font-semibold leading-snug tracking-[-0.015em] text-forest-950">{s.t}</h3>
                      <p className="mt-2 flex-1 text-[14px] leading-relaxed text-neutral-600">{s.b}</p>
                    </div>
                  </Reveal>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="trust" className="scroll-mt-24 bg-white py-24 sm:py-32">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="grid gap-14 lg:grid-cols-[5fr_7fr] lg:gap-20">
              <Reveal>
                <Eyebrow>Patient data</Eyebrow>
                <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.05] tracking-[-0.035em] text-forest-950 sm:text-[48px]">
                  Careful with patient data.
                  <span className="block font-serif text-[1.05em] font-normal italic text-forest-600">Clear about every call.</span>
                </h2>
                <p className="mt-6 max-w-md text-[15px] leading-relaxed text-neutral-600">
                  Staff stay in control: bookings are confirmed with the caller, urgent calls are surfaced, and every conversation can be reviewed.
                </p>
              </Reveal>
              <div className="grid gap-4 sm:grid-cols-2">
                {TRUST.map(({ icon: Icon, t, b }, i) => (
                  <Reveal key={t} delay={i * 60} className="h-full">
                    <div className="h-full rounded-[18px] border border-forest-900/[0.08] bg-cream/70 p-6">
                      <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-forest-800 text-amber-300">
                        <Icon className="h-[18px] w-[18px]" strokeWidth={1.75} />
                      </span>
                      <h3 className="mt-5 text-[15px] font-semibold tracking-[-0.01em] text-forest-950">{t}</h3>
                      <p className="mt-1.5 text-[14px] leading-relaxed text-neutral-600">{b}</p>
                    </div>
                  </Reveal>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section id="faq" className="scroll-mt-24 bg-cream py-24 sm:py-32">
          <div className="mx-auto grid max-w-6xl gap-14 px-5 sm:px-8 lg:grid-cols-[4fr_7fr] lg:gap-20">
            <Reveal>
              <Eyebrow>FAQ</Eyebrow>
              <h2 className="mt-4 font-display text-[36px] font-semibold leading-[1.05] tracking-[-0.035em] text-forest-950 sm:text-[44px]">
                Questions we hear a lot.
              </h2>
              <p className="mt-5 max-w-sm text-[15px] leading-relaxed text-neutral-600">
                Still curious? Start free and see the answer for yourself in under a minute.
              </p>
            </Reveal>
            <Reveal delay={80}>
              <div className="rounded-[22px] border border-forest-900/[0.08] bg-white px-6 sm:px-8">
                {FAQ.map((f, i) => <FaqItem key={f.q} q={f.q} a={f.a} i={i} />)}
              </div>
            </Reveal>
          </div>
        </section>

        <section className="px-3 pb-3 sm:px-5 sm:pb-5">
          <div className="relative isolate mx-auto max-w-7xl overflow-hidden rounded-[28px] sm:rounded-[36px]" style={{ backgroundColor: DEEP }}>
            <Image src="/images/landing4.webp" alt="" fill sizes="(max-width: 1280px) 100vw, 1280px" className="-z-20 object-cover object-[70%_center] lg:object-center" />
            <div aria-hidden="true" className="absolute inset-0 -z-10 bg-[#0B231D]/75 lg:bg-transparent lg:bg-[linear-gradient(90deg,rgba(11,35,29,0.9)_0%,rgba(11,35,29,0.7)_40%,rgba(11,35,29,0.1)_70%,rgba(11,35,29,0)_100%)]" />
            <div className="relative px-7 py-16 sm:px-14 sm:py-24">
              <div className="max-w-xl text-white">
                <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-amber-300">Start today</p>
                <h2 className="mt-4 font-display text-[40px] font-semibold leading-[1.02] tracking-[-0.04em] sm:text-[58px]">
                  Hear it
                  <span className="block font-serif text-[1.05em] font-normal italic text-amber-200">for yourself.</span>
                </h2>
                <p className="mt-6 max-w-md text-[16px] leading-relaxed text-white/80">
                  Sign in with Google, open the Voice AI Simulator and book an appointment just by talking. 15 free minutes, no card, nothing to install.
                </p>
                <div className="mt-10 flex flex-col gap-3 sm:flex-row">
                  <Link href="/signup" prefetch className="group inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-amber-400 px-6 text-[15px] font-semibold text-[#1a0f05] shadow-[0_20px_60px_-15px_rgba(251,191,36,0.55)] transition hover:bg-amber-300">
                    <Zap className="h-4 w-4" strokeWidth={2.5} /> Start free <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
                  </Link>
                  <Link href="/login" prefetch className="inline-flex h-12 items-center justify-center gap-2 rounded-xl border border-white/25 bg-white/[0.06] px-6 text-[15px] font-semibold text-white backdrop-blur-md transition hover:bg-white/10">
                    I already have an account
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="mx-auto max-w-6xl px-5 pb-10 pt-20 sm:px-8">
        <div className="grid gap-10 sm:grid-cols-2 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <Logo />
            <p className="mt-4 max-w-xs text-[14px] leading-relaxed text-neutral-600">
              An AI voice receptionist and clinic workspace, built for clinics in India.
            </p>
            <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="mt-5 inline-flex items-center gap-1.5 text-[13px] font-semibold text-forest-700 hover:text-forest-950">
              <Github className="h-4 w-4" /> Open source on GitHub <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
          </div>
          <div>
            <h3 className="text-[13px] font-semibold text-forest-950">Product</h3>
            <ul className="mt-4 space-y-2.5 text-[14px] text-neutral-600">
              <li><a href="#voice" className="hover:text-forest-950">Voice receptionist</a></li>
              <li><a href="#languages" className="hover:text-forest-950">Languages</a></li>
              <li><a href="#queue" className="hover:text-forest-950">Live queue</a></li>
              <li><a href="#desk" className="hover:text-forest-950">Billing & records</a></li>
            </ul>
          </div>
          <div>
            <h3 className="text-[13px] font-semibold text-forest-950">Learn more</h3>
            <ul className="mt-4 space-y-2.5 text-[14px] text-neutral-600">
              <li><a href="#demo" className="hover:text-forest-950">Live demo</a></li>
              <li><a href="#workflow" className="hover:text-forest-950">How it works</a></li>
              <li><a href="#trust" className="hover:text-forest-950">Patient data</a></li>
              <li><a href="#faq" className="hover:text-forest-950">FAQ</a></li>
            </ul>
          </div>
          <div>
            <h3 className="text-[13px] font-semibold text-forest-950">Account</h3>
            <ul className="mt-4 space-y-2.5 text-[14px] text-neutral-600">
              <li><Link href="/signup" className="inline-flex items-center gap-1 hover:text-forest-950">Start free <ArrowUpRight className="h-3.5 w-3.5" /></Link></li>
              <li><Link href="/login" className="hover:text-forest-950">Doctor & staff sign in</Link></li>
            </ul>
          </div>
        </div>
        <div className="mt-14 flex flex-wrap items-center justify-between gap-3 border-t border-forest-900/10 pt-6 text-[13px] text-neutral-500">
          <p>© 2026 Dispatch AI</p>
          <p className="flex gap-5"><Link href="/login" className="hover:text-forest-950">Sign in</Link><Link href="/signup" className="hover:text-forest-950">Register clinic</Link></p>
        </div>
      </footer>
    </div>
  );
}
