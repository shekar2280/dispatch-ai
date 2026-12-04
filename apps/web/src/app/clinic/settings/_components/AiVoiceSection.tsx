'use client';

import React from 'react';
import Image from 'next/image';
import {
  Check,
  Square,
  Loader2,
  Play,
  ShieldCheck,
  Volume2,
  Globe,
  Mic,
  MessageSquare,
} from 'lucide-react';
import { SiDeepgram } from 'react-icons/si';
import { VoicePersona, normalizeVoicePersona, ENGLISH_GREETING_PRESETS, LANGUAGE_GREETING_PRESETS } from '../../constants';
import { useClinicSettings } from '../../_context/ClinicSettingsContext';
import { useSpeechCapabilities } from '../../_hooks/useSpeechCapabilities';
import { GreetingEditor } from './GreetingEditor';

const LANGUAGE_DETAILS: Record<string, { label: string; native: string }> = {
  en: { label: 'English', native: 'English' },
  hi: { label: 'Hindi', native: 'हिन्दी' },
  te: { label: 'Telugu', native: 'తెలుగు' },
  ta: { label: 'Tamil', native: 'தமிழ்' },
  mr: { label: 'Marathi', native: 'मराठी' },
  bn: { label: 'Bengali', native: 'বাংলা' },
  kn: { label: 'Kannada', native: 'ಕನ್ನಡ' },
  gu: { label: 'Gujarati', native: 'ગુજરાતી' },
};


export function AiVoiceSection() {
  const {
    clinicName,
    greetingPrompt,
    setGreetingPrompt,
    voicePersona,
    voiceConfiguration,
    setVoiceConfiguration,
    setLanguageMode,
    isLoadingAudio,
    audioPreviewError,
    isPlayingAudio,
    playingSampleId,
    loadingSampleId,
    playGreetingPreview,
    playPersonaSample,
    stopAudioPreview,
    handleSelectVoice,
  } = useClinicSettings();

  const { data, isPending, isError, refetch } = useSpeechCapabilities();

  if (isPending) {
    return (
      <div
        role="status"
        className="flex items-center justify-center gap-2.5 rounded-xl border border-neutral-200/80 bg-white p-12 text-sm text-neutral-500 shadow-2xs"
      >
        <Loader2 className="h-4 w-4 animate-spin text-neutral-600" />
        <span>Loading voice personas and language routing…</span>
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-rose-200 bg-rose-50/80 p-5 text-sm text-rose-800 shadow-2xs"
      >
        <span>Voice and language configuration could not be loaded. </span>
        <button
          type="button"
          onClick={() => refetch()}
          className="font-medium underline hover:text-rose-900"
        >
          Try again
        </button>
      </div>
    );
  }

  const PRIMARY_ROUTING_MODE = 'primary_fallback' as const;
  // Fallbacks are always English and/or Hindi, never the primary language.
  const fallbacksFor = (code: string): string[] =>
    (['en', 'hi'] as const).filter((item) => item !== code);

  const selectedId = normalizeVoicePersona(voicePersona);
  const selectedVoice = data.voices.find((voice) => voice.id === selectedId);
  const filteredVoices = data.voices.filter(
    (voice) =>
      voice.available &&
      (voice.languages.includes(voiceConfiguration.language) ||
        voice.languages.length > 1)
  );
  const languageVoices =
    filteredVoices.length > 0
      ? filteredVoices
      : data.voices.filter((v) => v.available);
  const compatible = Boolean(selectedVoice?.available);
  const defaultEnglishGreeting = ENGLISH_GREETING_PRESETS[0].text.replace(
    /\{\{?clinic_name\}?\}/gi,
    clinicName.trim() || 'our clinic'
  );

  const applyPrimaryLanguage = (code: string, preferredVoiceId?: string) => {
    stopAudioPreview();
    const resolvedClinic = clinicName.trim() || 'our clinic';
    const greetings = {
      ...voiceConfiguration.greetings,
      [voiceConfiguration.language]: greetingPrompt,
    };
    setVoiceConfiguration({
      ...voiceConfiguration,
      language: code,
      fallback_languages: fallbacksFor(code),
      routing_mode: PRIMARY_ROUTING_MODE,
      greeting_template_version: data.greeting_template_version,
      greetings,
    });
    setLanguageMode(PRIMARY_ROUTING_MODE);

    const existingCustomGreeting = greetings[code];
    if (existingCustomGreeting) {
      setGreetingPrompt(
        existingCustomGreeting.replace(/\{\{?clinic_name\}?\}/gi, resolvedClinic)
      );
    } else {
      // No saved greeting for this language yet: use its own built-in greeting.
      const languageGreeting =
        data.languages.find((lang) => lang.id === code)?.greeting || defaultEnglishGreeting;
      setGreetingPrompt(languageGreeting.replace(/\{\{?clinic_name\}?\}/gi, resolvedClinic));
    }

    const exactVoice = preferredVoiceId
      ? data.voices.find((v) => v.id === preferredVoiceId && v.available)
      : undefined;
    const compatibleVoice =
      exactVoice ||
      data.voices.find(
        (v) =>
          v.available &&
          (v.languages.includes(code) || v.languages.length > 1)
      );
    if (
      compatibleVoice &&
      (exactVoice ||
        (!selectedVoice?.languages.includes(code) &&
          (selectedVoice?.languages.length ?? 0) <= 1))
    ) {
      handleSelectVoice(compatibleVoice);
    }
  };

  const changeLanguage = (code: string) => {
    applyPrimaryLanguage(code);
  };

  const selectVoice = (voice: VoicePersona) => {
    stopAudioPreview();
    handleSelectVoice(voice);
  };

  const editGreeting = (text: string) => {
    stopAudioPreview();
    setGreetingPrompt(text);
  };

  return (
    <div className="space-y-4">
      <section className="rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-card space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-neutral-900 text-white">
              <MessageSquare className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-neutral-950">Opening greeting</h2>
              <p className="mt-0.5 text-xs text-neutral-500">
                The first thing your AI receptionist speaks when a call connects. Pick a preset or write your own.
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={isLoadingAudio || !compatible || !selectedVoice?.available}
            onClick={() =>
              isPlayingAudio
                ? stopAudioPreview()
                : playGreetingPreview(
                    greetingPrompt.trim() || defaultEnglishGreeting,
                    voicePersona
                  )
            }
            className={`inline-flex items-center gap-1.5 self-start sm:self-auto rounded-lg px-3 h-9 text-xs font-semibold transition-all disabled:opacity-40 disabled:cursor-not-allowed ${
              isPlayingAudio
                ? 'bg-neutral-900 text-white shadow-2xs'
                : 'border border-neutral-200/90 bg-white text-neutral-800 hover:border-neutral-300 hover:bg-neutral-50 shadow-2xs'
            }`}
          >
            {isLoadingAudio ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : isPlayingAudio ? (
              <Square className="h-3 w-3 fill-current" />
            ) : (
              <Volume2 className="h-3.5 w-3.5" />
            )}
            <span>
              {isLoadingAudio ? 'Preparing…' : isPlayingAudio ? 'Stop preview' : 'Preview greeting'}
            </span>
          </button>
        </div>

        <GreetingEditor
          presets={LANGUAGE_GREETING_PRESETS[voiceConfiguration.language] || ENGLISH_GREETING_PRESETS}
          languageCode={voiceConfiguration.language}
          greetingPrompt={greetingPrompt}
          setGreetingPrompt={editGreeting}
          clinicName={clinicName}
        />

        {audioPreviewError && (
          <p role="alert" className="text-xs text-rose-700">
            {audioPreviewError}
          </p>
        )}
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-card space-y-4 flex flex-col">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-neutral-100 text-neutral-800">
              <Globe className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-neutral-950">Primary language</h2>
              <p className="mt-0.5 text-xs text-neutral-500 truncate">
                Callers hear this first. English & Hindi used as fallbacks.
              </p>
            </div>
          </div>

          <div
            role="radiogroup"
            aria-label="Conversation language"
            className="grid grid-cols-2 gap-1.5"
          >
            {data.languages.map((lang) => {
              const active = voiceConfiguration.language === lang.id;
              const info = LANGUAGE_DETAILS[lang.id] || { label: lang.name, native: lang.native_name };
              return (
                <button
                  key={lang.id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => changeLanguage(lang.id)}
                  lang={lang.id}
                  className={`flex items-center justify-between gap-2 rounded-lg px-3 h-10 text-xs font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-900 ${
                    active
                      ? 'bg-neutral-900 text-white ring-1 ring-neutral-900 shadow-2xs'
                      : 'border border-neutral-200/90 bg-white text-neutral-700 hover:border-neutral-300 hover:bg-neutral-50'
                  }`}
                >
                  <span className="flex flex-col items-start leading-tight min-w-0">
                    <span className="font-semibold truncate">{info.label}</span>
                    {lang.id !== 'en' && (
                      <span className={`text-[10.5px] truncate ${active ? 'text-white/70' : 'text-neutral-500'}`}>
                        {info.native}
                      </span>
                    )}
                  </span>
                  {active && <Check className="h-3.5 w-3.5 stroke-[2.5] shrink-0" />}
                </button>
              );
            })}
          </div>

          <p className="mt-auto pt-1 text-[11px] text-neutral-500 flex items-center gap-1.5">
            <ShieldCheck className="h-3 w-3 text-neutral-400" />
            Fallbacks: {fallbacksFor(voiceConfiguration.language).map((code) => LANGUAGE_DETAILS[code]?.label ?? code).join(', ')}
          </p>
        </section>

        <section className="rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-card space-y-4 flex flex-col">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-neutral-100 text-neutral-800">
                <Mic className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-neutral-950">Receptionist voice</h2>
                <p className="mt-0.5 text-xs text-neutral-500 truncate">
                  Pick the tone that greets your patients.
                </p>
              </div>
            </div>
            <div className="shrink-0 flex items-center gap-1.5 rounded-md border border-neutral-200/80 bg-neutral-50 px-2 py-1 text-[11px] text-neutral-600">
              <SiDeepgram className="h-3 w-3 text-neutral-800" />
              <span className="font-semibold text-neutral-900">{languageVoices.length}</span>
              <span className="hidden sm:inline">ready</span>
            </div>
          </div>

          {languageVoices.length === 0 ? (
            <div className="flex-1 flex flex-col items-center justify-center rounded-xl border border-dashed border-neutral-200 bg-neutral-50/50 py-10 text-center">
              <Play className="h-6 w-6 text-neutral-300 mb-2" />
              <p className="text-xs font-medium text-neutral-600">
                No voices available for this language.
              </p>
            </div>
          ) : (
            <div
              role="radiogroup"
              aria-label="Receptionist voice"
              className="space-y-2 flex-1"
            >
              {languageVoices.map((voice) => {
                const active = selectedId === voice.id;
                const playing = playingSampleId === voice.id;
                const loading = loadingSampleId === voice.id;
                return (
                  <article
                    key={voice.id}
                    className={`group flex items-center gap-3 rounded-xl border px-3 py-2.5 transition-all ${
                      active
                        ? 'border-neutral-900 bg-neutral-50/70 ring-1 ring-neutral-900 shadow-2xs'
                        : 'border-neutral-200/80 bg-white hover:border-neutral-300'
                    }`}
                  >
                    <label className="flex items-center gap-3 flex-1 min-w-0 cursor-pointer">
                      <input
                        type="radio"
                        name="receptionist-voice"
                        value={voice.id}
                        checked={active}
                        onChange={() => selectVoice(voice)}
                        className="sr-only"
                      />
                      <div className="relative h-10 w-10 shrink-0 overflow-hidden rounded-lg border border-neutral-200/80 bg-neutral-100">
                        <Image
                          src={`/images/voice-personas/${voice.gender === 'feminine' ? 'female' : 'male'}.webp`}
                          alt=""
                          fill
                          sizes="40px"
                          className="object-contain object-bottom pt-0.5"
                        />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-[13px] font-semibold text-neutral-900">{voice.label}</span>
                          {voice.languages.length > 1 && (
                            <span className="shrink-0 rounded bg-neutral-100 px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wide text-neutral-600">
                              Multi
                            </span>
                          )}
                        </div>
                        <span className="block truncate text-[11px] text-neutral-500">
                          {voice.accent} · {voice.gender === 'feminine' ? 'Female' : 'Male'}
                        </span>
                      </div>
                      <span
                        className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full transition-all ${
                          active ? 'bg-neutral-900 text-white' : 'border border-neutral-300 bg-white'
                        }`}
                      >
                        {active && <Check className="h-3 w-3 stroke-[2.5]" />}
                      </span>
                    </label>
                    <button
                      type="button"
                      onClick={(e) => (playing || loading ? stopAudioPreview() : playPersonaSample(e, voice))}
                      aria-label={playing ? `Stop ${voice.label}` : `Play ${voice.label} sample`}
                      className={`shrink-0 inline-flex h-8 w-8 items-center justify-center rounded-lg transition-all ${
                        playing || loading
                          ? 'bg-neutral-900 text-white'
                          : 'border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50 hover:border-neutral-300'
                      }`}
                    >
                      {loading ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : playing ? (
                        <Square className="h-3 w-3 fill-current" />
                      ) : (
                        <Play className="h-3 w-3 fill-current" />
                      )}
                    </button>
                  </article>
                );
              })}
            </div>
          )}

        </section>
      </div>
    </div>
  );
}
