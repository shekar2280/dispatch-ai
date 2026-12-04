'use client';

import { useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { createClient } from '@/lib/supabase/client';
import { httpClient, ApiError } from '@/lib/api/httpClient';
import { ArrowLeft, ArrowRight, CheckCircle2, Eye, EyeOff, Loader2, MailCheck, ShieldAlert } from 'lucide-react';
import { ALL_COUNTRIES, getAllTimezonesList, getCountryProfile, getTimezonesForCountryCode } from '@/lib/country-metadata';
import { getCountryForTimezone } from 'countries-and-timezones';
import { getEmergencyNumberByCountry } from '@/lib/emergencyNumbers';
import {
  CLINIC_NAME_MAX,
  clinicNameError,
  emergencyPhoneError,
  phoneError,
  phonePlaceholder,
  sanitizeClinicName,
  sanitizeEmergencyPhone,
  sanitizeNationalPhone,
} from '@/lib/profile-validation';
import { getServicePresetsForSpecialty } from '@/lib/clinic-services-presets';
import { Select } from '@/components/ui/Select';
import type { SpeechLanguage } from '@/app/clinic/_hooks/useSpeechCapabilities';

const SIGNUP_LANGUAGES: SpeechLanguage[] = [
  { id: 'en', name: 'English', native_name: 'English', greeting: 'Hello, thank you for calling {{clinic_name}}. How can I help you today?', greeting_presets: [] },
  { id: 'hi', name: 'Hindi', native_name: 'हिन्दी', greeting: 'नमस्ते, {{clinic_name}} में आपका स्वागत है। मैं आपकी कैसे मदद कर सकती हूँ?', greeting_presets: [] },
  { id: 'bn', name: 'Bengali', native_name: 'বাংলা', greeting: 'নমস্কার, {{clinic_name}}-এ আপনাকে স্বাগতম। আমি কীভাবে সাহায্য করতে পারি?', greeting_presets: [] },
  { id: 'gu', name: 'Gujarati', native_name: 'ગુજરાતી', greeting: 'નમસ્તે, {{clinic_name}} માં કૉલ કરવા બદલ આભાર. હું કેવી રીતે મદદ કરી શકું?', greeting_presets: [] },
  { id: 'kn', name: 'Kannada', native_name: 'ಕನ್ನಡ', greeting: 'ನಮಸ್ಕಾರ, {{clinic_name}}ಗೆ ಕರೆ ಮಾಡಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು. ನಾನು ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?', greeting_presets: [] },
  { id: 'mr', name: 'Marathi', native_name: 'मराठी', greeting: 'नमस्कार, {{clinic_name}} मध्ये आपले स्वागत आहे. मी तुम्हाला कशी मदत करू शकते?', greeting_presets: [] },
  { id: 'ta', name: 'Tamil', native_name: 'தமிழ்', greeting: 'வணக்கம், {{clinic_name}}-க்கு நன்றி. நான் எவ்வாறு உதவ முடியும்?', greeting_presets: [] },
  { id: 'te', name: 'Telugu', native_name: 'తెలుగు', greeting: 'నమస్కారం, {{clinic_name}}కు కాల్ చేసినందుకు ధన్యవాదాలు. నేను ఎలా సహాయం చేయగలను?', greeting_presets: [] },
];

const DEFAULT_VOICE_BY_LANGUAGE: Record<string, string> = {
  en: 'flux-priya-en',
  hi: 'flux-anjali-hi',
  mr: 'flux-pooja-mr',
  bn: 'flux-afsana-bn',
  ta: 'flux-kavya-ta',
  te: 'flux-sravani-te',
  kn: 'flux-manjunath-kn',
  gu: 'flux-bhavna-gu',
};

const CLINIC_SPECIALTIES = [
  'General Practice',
  'Pediatrics',
  'Dermatology',
  'Dentistry',
  'Gynecology',
  'Orthopedics',
  'ENT (Ear, Nose & Throat)',
  'Ophthalmology',
  'Cardiology',
  'Neurology',
  'Psychiatry & Mental Health',
  'Physiotherapy',
  'Gastroenterology',
  'Endocrinology',
  'Urology',
  'Other',
];

const inputCls = 'ds-input h-12 border-forest-900/15 focus:border-forest-600 focus:ring-forest-600/15';
const labelCls = 'ds-label';
const primaryBtn = 'ds-btn mk-btn-primary group h-12 w-full rounded-xl text-sm';

export default function SignupPage() {
  const router = useRouter();
  const [step, setStep] = useState<1 | 2>(1);
  const [oauthUserId, setOauthUserId] = useState<string | null>(null);

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const [orgName, setOrgName] = useState('');
  const [clinicSpecialty, setClinicSpecialty] = useState('');
  const [city, setCity] = useState('');
  const [address, setAddress] = useState('');
  const [countryCode, setCountryCode] = useState('');
  const [primaryLanguage, setPrimaryLanguage] = useState('en');
  const [fallbackLanguages, setFallbackLanguages] = useState<string[]>(['hi', 'en']);
  const [voiceId, setVoiceId] = useState('flux-priya-en');
  const [greetingTemplate, setGreetingTemplate] = useState('Hello, thank you for calling {{clinic_name}}. How can I help you today?');
  const [currencyCode, setCurrencyCode] = useState('');
  const [timezone, setTimezone] = useState('');
  const [emergencyPhone, setEmergencyPhone] = useState('');
  const [phone, setPhone] = useState('');
  const [consultationFee, setConsultationFee] = useState('');

  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [needsEmailConfirmation, setNeedsEmailConfirmation] = useState(false);
  const [autoOnboarding, setAutoOnboarding] = useState(false);
  const [editBeforeLaunch, setEditBeforeLaunch] = useState(false);

  const countryProfile = getCountryProfile(countryCode);

  const timezoneOptions = useMemo(
    () => {
      const scoped = getTimezonesForCountryCode(countryCode);
      const source = scoped.length > 0 ? scoped : getAllTimezonesList();
      return source.map((tz) => ({ value: tz.value, label: tz.label }));
    },
    [countryCode]
  );

  const isRegionIncomplete = !countryCode || !timezone || !currencyCode || !emergencyPhone.trim();

  useEffect(() => {
    let active = true;
    const checkExistingSession = async () => {
      const supabase = createClient();
      const { data: { user } } = await supabase.auth.getUser();
      if (!user || !active) return;
      try {
        const me = await httpClient.get<{ user?: { org_id?: string | null } }>('/api/v1/auth/me');
        if (!active) return;
        if (me?.user?.org_id) {
          router.replace('/clinic');
          return;
        }
      } catch {
        if (!active) return;
      }
      const pending = user.user_metadata?.pending_onboard;
      if (pending && typeof pending === 'object') {
        setLoading(true);
        try {
          const onboardRes = await httpClient.post<{ org_id?: string; org?: { id: string } }>('/api/v1/auth/onboard', pending);
          const targetOrgId = onboardRes?.org_id || onboardRes?.org?.id;
          if (targetOrgId) localStorage.setItem('clinic_org_id', targetOrgId);
          await supabase.auth.updateUser({ data: { pending_onboard: null } }).catch(() => undefined);
          if (!active) return;
          router.replace('/clinic');
          router.refresh();
          return;
        } catch (err: any) {
          if (!active) return;
          setLoading(false);
          setError(err?.message || 'We could not finish setting up your clinic. Please check the details and try again.');
          setOauthUserId(user.id);
          setEmail(user.email || '');
          setFullName(String(pending.full_name || ''));
          setOrgName(String(pending.name || ''));
          setClinicSpecialty(String(pending.specialty || ''));
          setCity(String(pending.city || ''));
          setAddress(String(pending.address || ''));
          setCountryCode(String(pending.country_code || ''));
          setTimezone(String(pending.timezone || ''));
          setCurrencyCode(String(pending.currency_code || ''));
          setEmergencyPhone(String(pending.emergency_phone || ''));
          setStep(2);
          return;
        }
      }
      const inferredName = String(user.user_metadata?.full_name || user.user_metadata?.name || '');
      setOauthUserId(user.id);
      setFullName(inferredName);
      setEmail(user.email || '');

      let inferredTz = '';
      let inferredCountry = '';
      try {
        inferredTz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
        const match = inferredTz ? getCountryForTimezone(inferredTz) : null;
        inferredCountry = (match?.id || '').toUpperCase();
      } catch {}
      if (inferredCountry && inferredTz) {
        const profile = getCountryProfile(inferredCountry);
        const firstName = inferredName.trim().split(/\s+/)[0] || 'My';
        setOrgName(clinicNameError(sanitizeClinicName(`${firstName}'s Clinic`)) ? 'My Clinic' : sanitizeClinicName(`${firstName}'s Clinic`).trim());
        setClinicSpecialty('General Practice');
        setCity(profile.name || '');
        setCountryCode(inferredCountry);
        setTimezone(inferredTz);
        setCurrencyCode(profile.currencyCode || '');
        setEmergencyPhone(getEmergencyNumberByCountry(inferredCountry) || '');
        setAutoOnboarding(true);
      } else {
        setStep(2);
      }
    };
    void checkExistingSession();
    return () => { active = false; };
  }, [router]);

  useEffect(() => {
    if (!autoOnboarding || editBeforeLaunch) return;
    if (!oauthUserId || !orgName || !countryCode || !timezone || !currencyCode || !emergencyPhone) return;
    const t = setTimeout(() => {
      const fakeEvent = { preventDefault: () => {} } as React.FormEvent;
      void handleFinalSignup(fakeEvent);
    }, 900);
    return () => clearTimeout(t);
  }, [autoOnboarding, editBeforeLaunch, oauthUserId, orgName, countryCode, timezone, currencyCode, emergencyPhone]);

  const handleGoogleSignup = async () => {
    setGoogleLoading(true);
    setError(null);
    try {
      const { error: authError } = await createClient().auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: `${window.location.origin}/auth/callback?next=/signup` },
      });
      if (authError) setError(authError.message);
    } catch {
      setError('Google sign up is temporarily unavailable. Please try again.');
    } finally {
      setGoogleLoading(false);
    }
  };

  const handleStepOne = (e: React.FormEvent) => {
    e.preventDefault();
    if (!fullName.trim() || !email.trim() || !password) {
      setError('Please fill in your name, email, and password.');
      return;
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.');
      return;
    }
    setError(null);
    setStep(2);
  };

  const handleFinalSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fullName.trim() || !orgName.trim() || !city.trim() || !clinicSpecialty || !countryCode) {
      setError('Please provide the doctor name, clinic name, city, specialty, and country.');
      return;
    }
    if (!timezone) {
      setError('Please select the timezone your clinic operates in. Appointment times are quoted to patients in this timezone.');
      return;
    }
    if (!currencyCode) {
      setError('We could not determine a currency for the selected country. Please re-select your country.');
      return;
    }
    if (!emergencyPhone.trim()) {
      setError('Please enter the emergency number for your area. The AI receptionist gives this number to callers describing a medical emergency.');
      return;
    }
    const nameErr = clinicNameError(orgName);
    if (nameErr) {
      setError(nameErr);
      return;
    }
    const phoneErr = phoneError(phone, countryCode);
    if (phoneErr) {
      setError(phoneErr);
      return;
    }
    const hotlineErr = emergencyPhoneError(emergencyPhone);
    if (hotlineErr) {
      setError(hotlineErr);
      return;
    }
    if (fullName.length > 120 || orgName.length > 120 || city.length > 120 || address.length > 240 || phone.length > 32) {
      setError('One or more fields are too long. Please shorten the clinic details.');
      return;
    }
    setLoading(true);
    setError(null);

    const formattedPhone = phone.trim() ? `${countryProfile.phoneCode} ${phone.trim()}` : null;

    const supabase = createClient();
    const onboardPayload = {
      name: orgName.trim(),
      phone: formattedPhone,
      address: address.trim() || null,
      city: city.trim(),
      country_code: countryCode,
      emergency_phone: emergencyPhone.trim(),
      timezone,
      currency_code: currencyCode,
      full_name: fullName.trim(),
      slot_minutes: 30,
      consultation_fee: Number.isFinite(Number(consultationFee)) && Number(consultationFee) >= 0
        ? Number(consultationFee)
        : 0,
      primary_language: primaryLanguage,
      voice_id: voiceId || DEFAULT_VOICE_BY_LANGUAGE[primaryLanguage] || 'flux-priya-en',
      greeting: (greetingTemplate || '').replace('{{clinic_name}}', orgName.trim()).trim(),
      specialty: clinicSpecialty || null,
      services_offered: getServicePresetsForSpecialty(clinicSpecialty).map(s => ({
        id: s.id,
        label: s.label,
        aliases: s.aliases,
        active: true,
      })),
    };

    if (oauthUserId) {
      try {
        const onboardRes = await httpClient.post<{ org_id?: string; org?: { id: string } }>('/api/v1/auth/onboard', onboardPayload);
        const targetOrgId = onboardRes?.org_id || onboardRes?.org?.id;
        if (targetOrgId) {
          localStorage.setItem('clinic_org_id', targetOrgId);
        }
        router.push('/clinic');
        router.refresh();
        return;
      } catch (err: any) {
        if (err instanceof ApiError && err.status === 409) {
          const detail: any = err.data?.detail;
          if (detail?.error === 'pending_deletion' && detail?.scheduled_purge_at) {
            const date = new Date(detail.scheduled_purge_at).toLocaleDateString(undefined, {
              year: 'numeric', month: 'long', day: 'numeric',
            });
            setError(`This email has a clinic scheduled for deletion until ${date}. Sign in to restore it, or wait until that date to create a fresh one.`);
            setLoading(false);
            return;
          }
        }
        setError(err?.message || 'Failed to onboard clinic organization.');
        setLoading(false);
        return;
      }
    }

    const { data: authData, error: authError } = await supabase.auth.signUp({
      email: email.trim(),
      password,
      options: {
        emailRedirectTo: `${window.location.origin}/auth/callback?next=/signup`,
        data: {
          full_name: fullName.trim(),
          pending_onboard: onboardPayload,
        },
      },
    });

    if (authError || !authData.user) {
      setError(authError?.message || 'Failed to create account.');
      setLoading(false);
      return;
    }

    if (!authData.session) {
      setNeedsEmailConfirmation(true);
      setSuccess(true);
      setLoading(false);
      return;
    }

    try {
      const onboardRes = await httpClient.post<{ org_id?: string; org?: { id: string } }>('/api/v1/auth/onboard', onboardPayload);
      const targetOrgId = onboardRes?.org_id || onboardRes?.org?.id;
      if (targetOrgId) {
        localStorage.setItem('clinic_org_id', targetOrgId);
      }
      await supabase.auth.updateUser({ data: { pending_onboard: null } }).catch(() => undefined);
      setTimeout(() => {
        router.push('/clinic');
        router.refresh();
      }, 1200);
    } catch (err: any) {
      setError(err?.message || 'Failed to onboard clinic organization.');
      setLoading(false);
    }
  };


  if (success) {
    return (
      <div className="py-4 text-center" role="status">
        <div className="relative mx-auto mb-5 flex h-16 w-16 items-center justify-center">
          <span aria-hidden="true" className="absolute inset-0 rounded-full bg-forest-50" />
          <span aria-hidden="true" className="absolute inset-2 rounded-full bg-forest-500/15" />
          {needsEmailConfirmation
            ? <MailCheck className="relative h-7 w-7 text-forest-700" />
            : <CheckCircle2 className="relative h-7 w-7 text-forest-700" />}
        </div>
        <h1 className="font-display text-[28px] font-semibold tracking-[-0.035em] text-forest-950">{needsEmailConfirmation ? 'Check your inbox' : 'Clinic registered'}</h1>
        <p className="mx-auto mt-2 max-w-xs text-sm leading-relaxed text-neutral-600">
          {needsEmailConfirmation
            ? 'We sent a verification link to your email. Click it to activate your clinic workspace.'
            : 'Setting up your clinic workspace and routing configuration…'}
        </p>
        {needsEmailConfirmation && email && (
          <p className="mx-auto mt-4 w-fit max-w-full truncate rounded-full border border-line bg-neutral-50 px-3.5 py-1.5 font-mono text-xs text-neutral-700">{email}</p>
        )}
        {!needsEmailConfirmation && <div className="ds-skeleton mx-auto mt-5 h-1.5 w-40 rounded-full" aria-hidden="true" />}
        {needsEmailConfirmation && (
          <Link href="/login" className="ds-btn mk-btn-primary mt-7 h-12 w-full rounded-xl text-sm">
            Go to sign in
          </Link>
        )}
      </div>
    );
  }

  if (loading) {
    return (
      <div className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-4 bg-white/85 backdrop-blur-md" role="status">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-forest-800 shadow-pop">
          <Loader2 className="h-5 w-5 animate-spin text-forest-300" />
        </span>
        <p className="font-display text-base font-semibold tracking-[-0.01em] text-forest-950">Setting up your clinic workspace...</p>
      </div>
    );
  }

  if (autoOnboarding && !editBeforeLaunch && oauthUserId) {
    const firstName = fullName.trim().split(/\s+/)[0];
    return (
      <div className="py-4 text-center" role="status">
        <div className="relative mx-auto mb-5 flex h-16 w-16 items-center justify-center">
          <span aria-hidden="true" className="absolute inset-0 rounded-full bg-forest-50" />
          <span aria-hidden="true" className="absolute inset-2 rounded-full bg-forest-500/15" />
          <Loader2 className="relative h-7 w-7 animate-spin text-forest-700" />
        </div>
        <h1 className="font-display text-[28px] font-semibold tracking-[-0.035em] text-forest-950">
          Welcome{firstName ? `, ${firstName}` : ''}
        </h1>
        <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-neutral-600">
          Spinning up <span className="font-semibold text-forest-950">{orgName}</span> in{' '}
          <span className="font-mono text-xs">{timezone}</span>. You&apos;ll land in the dashboard in a second.
        </p>
        <dl className="mx-auto mt-5 grid max-w-sm grid-cols-2 gap-2 text-left text-xs">
          <dt className="text-neutral-500">Country</dt>
          <dd className="font-mono text-forest-950">{countryCode} · {currencyCode}</dd>
          <dt className="text-neutral-500">Specialty</dt>
          <dd className="font-mono text-forest-950">{clinicSpecialty}</dd>
          <dt className="text-neutral-500">Emergency</dt>
          <dd className="font-mono text-forest-950">{emergencyPhone}</dd>
        </dl>
        <button
          type="button"
          onClick={() => { setAutoOnboarding(false); setEditBeforeLaunch(true); setStep(2); }}
          className="mt-6 text-xs font-semibold text-forest-700 underline decoration-forest-300 underline-offset-4 hover:text-forest-950"
        >
          Edit details before launching
        </button>
      </div>
    );
  }

  return (
    <>
      {step === 1 && (
        <div className="mb-8">
          <h1 className="font-display text-[34px] font-semibold leading-[1.05] tracking-[-0.04em] text-forest-950">
            Create your <span className="font-serif text-[1.1em] font-normal italic tracking-[-0.01em] text-forest-600">account.</span>
          </h1>
          <p className="mt-2.5 text-[15px] text-neutral-500">
            Start with 15 minutes of free AI voice calls. No card required.
          </p>
        </div>
      )}

      {error && (
        <div role="alert" className="ds-banner ds-banner-error mb-5">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <span>{error}</span>
        </div>
      )}

      {step === 1 && (
        <>
          <button
            type="button"
            onClick={handleGoogleSignup}
            disabled={googleLoading}
            aria-busy={googleLoading}
            className="ds-btn h-12 w-full gap-3 rounded-xl border border-forest-900/15 bg-white text-forest-950 shadow-xs hover:border-forest-900/25 hover:bg-[#FBF9F4]"
          >
            {googleLoading ? (
              <Loader2 className="h-4 w-4 animate-spin text-ink" />
            ) : (
              <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
                <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
              </svg>
            )}
            <span className="text-sm font-semibold">Continue with Google</span>
          </button>

          <div className="my-6 flex items-center gap-3" role="separator">
            <span className="h-px flex-1 bg-forest-900/10" />
            <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-neutral-400">or with email</span>
            <span className="h-px flex-1 bg-forest-900/10" />
          </div>

          <form onSubmit={handleStepOne} className="space-y-4">
            <div>
              <label htmlFor="signup-fullname" className={labelCls}>Full name</label>
              <input
                id="signup-fullname"
                type="text"
                required
                autoComplete="name"
                value={fullName}
                maxLength={120}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Dr. Priya Sharma"
                className={inputCls}
              />
            </div>
            <div>
              <label htmlFor="signup-email" className={labelCls}>Work email</label>
              <input
                id="signup-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                maxLength={254}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="doctor@yourclinic.com"
                className={inputCls}
              />
            </div>
            <div>
              <label htmlFor="signup-password" className={labelCls}>Password</label>
              <div className="relative">
                <input
                  id="signup-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="At least 8 characters"
                  aria-describedby="signup-password-help"
                  aria-invalid={password.length > 0 && password.length < 8 ? true : undefined}
                  className={`${inputCls} pr-11`}
                />
                <button
                  type="button"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute right-1.5 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg text-neutral-400 transition hover:bg-neutral-100 hover:text-ink"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              <p id="signup-password-help" className={password.length > 0 && password.length < 8 ? 'ds-error-text' : 'ds-help'}>
                {password.length >= 8 ? 'Looks good.' : 'Use at least 8 characters.'}
              </p>
            </div>
            <button type="submit" className={primaryBtn}>
              Continue to clinic details <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </button>
          </form>

          <p className="mt-8 text-center text-sm text-neutral-500">
            Already registered?{' '}
            <Link href="/login" className="font-semibold text-forest-700 underline decoration-forest-300 underline-offset-4 transition hover:text-forest-950 hover:decoration-forest-700">
              Sign in
            </Link>
          </p>
        </>
      )}

      {step === 2 && (
        <form onSubmit={handleFinalSignup} className="space-y-6">
          <div className="mb-2">
            {oauthUserId && fullName && (
              <p className="mb-2 text-sm font-medium text-forest-600">
                Welcome, {fullName.split(' ')[0]}
              </p>
            )}
            <h1 className="font-display text-[34px] font-semibold leading-[1.05] tracking-[-0.04em] text-forest-950">
              {oauthUserId
                ? <>Set up your <span className="font-serif text-[1.1em] font-normal italic tracking-[-0.01em] text-forest-600">workspace.</span></>
                : <>Tell us about <span className="font-serif text-[1.1em] font-normal italic tracking-[-0.01em] text-forest-600">your clinic.</span></>}
            </h1>
            <p className="mt-2.5 text-[15px] text-neutral-500">
              {oauthUserId
                ? 'A few details to configure your clinic dashboard and AI receptionist.'
                : 'Specialty, location and regional settings for your workspace.'}
            </p>
          </div>

          <fieldset className="space-y-4">
            <legend className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-neutral-400">
              <span className="h-px flex-1 bg-forest-900/8" />
              Practice
              <span className="h-px flex-1 bg-forest-900/8" />
            </legend>

            {oauthUserId && <div>
              <label htmlFor="signup-doctor-name" className={labelCls}>Doctor / admin name</label>
              <input id="signup-doctor-name" type="text" required value={fullName} maxLength={120} onChange={(e) => setFullName(e.target.value)} className={inputCls} />
            </div>}
            <div>
              <label htmlFor="signup-org-name" className={labelCls}>Clinic / Hospital name</label>
              <input
                id="signup-org-name"
                type="text"
                required
                value={orgName}
                maxLength={CLINIC_NAME_MAX}
                onChange={(e) => setOrgName(sanitizeClinicName(e.target.value))}
                placeholder="e.g. Apex Multispecialty Clinic"
                className={inputCls}
              />
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-3">
              <div>
                <label htmlFor="signup-specialty" className={labelCls}>Specialty</label>
                <Select
                  id="signup-specialty"
                  value={clinicSpecialty}
                  onChange={setClinicSpecialty}
                  placeholder="Select specialty"
                  options={CLINIC_SPECIALTIES.map((s) => ({ value: s, label: s }))}
                />
              </div>
              <div>
                <label htmlFor="signup-city" className={labelCls}>City</label>
                <input
                  id="signup-city"
                  type="text"
                  required
                  value={city}
                  maxLength={120}
                  onChange={(e) => setCity(e.target.value)}
                  placeholder="e.g. Mumbai"
                  className={inputCls}
                />
              </div>
            </div>
            <div>
              <label htmlFor="signup-address" className={labelCls}>
                Street address <span className="font-normal text-neutral-400">(optional)</span>
              </label>
              <input
                id="signup-address"
                type="text"
                value={address}
                maxLength={240}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="e.g. Suite 101, Linking Road"
                className={inputCls}
              />
            </div>
          </fieldset>

          <fieldset className="space-y-4">
            <legend className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-neutral-400">
              <span className="h-px flex-1 bg-forest-900/8" />
              Location &amp; region
              <span className="h-px flex-1 bg-forest-900/8" />
            </legend>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-3">
              <div>
                <label htmlFor="signup-country" className={labelCls}>Country</label>
                <Select
                  id="signup-country"
                  value={countryCode}
                  onChange={(code) => {
                    setCountryCode(code);
                    const profile = getCountryProfile(code);
                    setCurrencyCode(profile.currencyCode || '');
                    const tzs = getTimezonesForCountryCode(code);
                    setTimezone(tzs.length === 1 ? tzs[0].value : '');
                    setEmergencyPhone(getEmergencyNumberByCountry(code));
                  }}
                  placeholder="Select country"
                  options={ALL_COUNTRIES.map((c) => ({ value: c.code, label: c.name }))}
                  openUpwards
                />
              </div>
              <div>
                <label htmlFor="signup-phone" className={labelCls}>Clinic phone</label>
                <div className="flex h-12 items-center overflow-hidden rounded-xl border border-forest-900/15 bg-white shadow-2xs transition hover:border-forest-900/25 focus-within:border-forest-600 focus-within:ring-4 focus-within:ring-forest-600/15">
                  <span className="flex h-full shrink-0 items-center border-r border-forest-900/10 bg-[#FBF9F4] px-3 font-mono text-xs font-medium text-neutral-700">
                    {countryProfile.phoneCode}
                  </span>
                  <input
                    id="signup-phone"
                    type="tel"
                    value={phone}
                    inputMode="numeric"
                    onChange={(e) => setPhone(sanitizeNationalPhone(e.target.value, countryCode))}
                    placeholder={phonePlaceholder(countryCode) || 'Phone number'}
                    className="h-full w-full min-w-0 bg-transparent px-3 text-sm text-ink outline-none placeholder:text-neutral-400 focus-visible:outline-none"
                  />
                </div>
              </div>
            </div>

            <div>
              <label htmlFor="signup-timezone" className={labelCls}>Practice timezone</label>
              <Select
                id="signup-timezone"
                value={timezone}
                onChange={setTimezone}
                placeholder={countryCode ? 'Select timezone' : 'Select a country first'}
                options={timezoneOptions}
                openUpwards
              />
              <p className={countryCode && !timezone ? 'ds-error-text' : 'ds-help'}>
                {countryCode && !timezone
                  ? 'Required — pick the timezone your clinic operates in.'
                  : 'Appointment times are quoted to patients in this timezone.'}
              </p>
            </div>

            <div>
              <label htmlFor="signup-emergency" className={labelCls}>Emergency number</label>
              <input
                id="signup-emergency"
                type="tel"
                value={emergencyPhone}
                inputMode="tel"
                onChange={(e) => setEmergencyPhone(sanitizeEmergencyPhone(e.target.value))}
                placeholder={countryCode ? 'e.g. 112' : 'Select a country first'}
                className={inputCls}
              />
              <p className={countryCode && !emergencyPhone.trim() ? 'ds-error-text' : 'ds-help'}>
                {countryCode && !emergencyPhone.trim()
                  ? 'Required — enter the emergency number used in your area.'
                  : 'The AI receptionist gives this number to callers who describe a medical emergency. Confirm it matches your local service.'}
              </p>
            </div>

            <div>
              <label htmlFor="signup-fee" className={labelCls}>
                Consultation fee <span className="font-normal text-neutral-400">(you can change this anytime)</span>
              </label>
              <div className="flex h-12 items-center overflow-hidden rounded-xl border border-forest-900/15 bg-white shadow-2xs transition hover:border-forest-900/25 focus-within:border-forest-600 focus-within:ring-4 focus-within:ring-forest-600/15">
                <span className="flex h-full shrink-0 items-center border-r border-forest-900/10 bg-[#FBF9F4] px-3 font-mono text-xs font-medium text-neutral-700">
                  {countryProfile.currencySymbol || countryProfile.currencyCode || ''}
                </span>
                <input
                  id="signup-fee"
                  type="number"
                  min={0}
                  step="1"
                  value={consultationFee}
                  onChange={(e) => setConsultationFee(e.target.value)}
                  placeholder="500"
                  inputMode="numeric"
                  className="h-full w-full min-w-0 bg-transparent px-3 text-sm text-ink outline-none placeholder:text-neutral-400 focus-visible:outline-none"
                />
              </div>
              <p className="ds-help">Typical visit fee you charge patients. Leave blank if you want to set it later.</p>
            </div>

            <div className="rounded-xl border border-forest-900/10 bg-forest-50/60 p-4 text-xs text-neutral-700 leading-relaxed">
              <p className="font-semibold text-forest-950 mb-1">We&apos;ll preset your OPD schedule for you</p>
              <ul className="space-y-0.5 text-[11px] text-neutral-600">
                <li>· Mon–Fri: 10:00 AM – 1:00 PM · 5:00 PM – 9:00 PM</li>
                <li>· Saturday: 10:00 AM – 1:00 PM only</li>
                <li>· Sunday: closed</li>
              </ul>
              <p className="mt-2 text-[11px] text-neutral-500">
                Fine-tune anytime in Settings → OPD Schedule.
              </p>
            </div>

          </fieldset>

          <fieldset className="space-y-3">
            <legend className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-neutral-400">
              <span className="h-px flex-1 bg-forest-900/8" />
              AI voice
              <span className="h-px flex-1 bg-forest-900/8" />
            </legend>

            <div className="space-y-3 rounded-xl border border-forest-900/10 bg-forest-50/60 p-4">
              <div>
                <label htmlFor="signup-language" className={labelCls}>Primary call language</label>
                <Select
                  id="signup-language"
                  value={primaryLanguage}
                  onChange={(nextLang) => {
                    setPrimaryLanguage(nextLang);
                    setFallbackLanguages(['en', 'hi'].filter((code) => code !== nextLang));
                    const matchedLang = SIGNUP_LANGUAGES.find((lang) => lang.id === nextLang);
                    setGreetingTemplate(matchedLang?.greeting || '');
                    setVoiceId(DEFAULT_VOICE_BY_LANGUAGE[nextLang] || 'flux-priya-en');
                  }}
                  placeholder="Select language"
                  options={SIGNUP_LANGUAGES.map((lang) => ({
                    value: lang.id,
                    label: `${lang.name} (${lang.native_name})`,
                  }))}
                  openUpwards
                />
              </div>
              <p className="text-xs leading-relaxed text-neutral-600">
                Callers hear this language first. English and Hindi are used as fallbacks.
              </p>
            </div>
          </fieldset>

          <div className="flex gap-2.5 pt-2">
            {!oauthUserId && <button
              type="button"
              onClick={() => { setError(null); setStep(1); }}
              disabled={loading}
              className="ds-btn ds-btn-secondary h-12 rounded-xl border-forest-900/15"
            >
              <ArrowLeft className="h-4 w-4" /> Back
            </button>}
            <button type="submit" disabled={loading || isRegionIncomplete} className={`${primaryBtn} flex-1`}>
              {loading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Creating workspace…
                </>
              ) : (
                oauthUserId ? 'Launch workspace' : 'Complete registration'
              )}
            </button>
          </div>
        </form>
      )}
    </>
  );
}
