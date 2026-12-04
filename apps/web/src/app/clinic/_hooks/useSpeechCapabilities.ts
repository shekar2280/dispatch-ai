'use client';

import { useQuery } from '@tanstack/react-query';
import { httpClient } from '@/lib/api/httpClient';
import { VoicePersona } from '../types';

export interface VoiceConfiguration {
  language: string;
  fallback_languages?: string[];
  routing_mode?: 'primary_fallback' | 'monolingual' | 'en_hi_bilingual';
  greeting_template_version?: number;
  greetings: Record<string, string>;
  fallback_voice_id: string | null;
}

export interface SpeechLanguage {
  id: string;
  name: string;
  native_name: string;
  greeting: string;
  greeting_presets: Array<{ label: string; text: string }>;
}

export interface CatalogVoice extends VoicePersona {
  languages: string[];
  available: boolean;
}

interface CapabilitiesResponse {
  languages: SpeechLanguage[];
  voices: Array<{
    id: string; name: string; gender: string;
    accent: string; description: string; languages: string[]; available: boolean;
    sample_phrase?: string;
  }>;
  fallback_options?: string[];
  greeting_template_version?: number;
}

export function useSpeechCapabilities() {
  return useQuery({
    queryKey: ['speech-capabilities'],
    queryFn: async () => {
      const data = await httpClient.get<CapabilitiesResponse>('/api/v1/org/speech-capabilities');
      return {
        languages: data.languages,
        fallback_options: data.fallback_options || ['en', 'hi'],
        greeting_template_version: data.greeting_template_version ?? 3,
        voices: data.voices.map((voice): CatalogVoice => ({
          id: voice.id, label: voice.name, desc: voice.description, tone: voice.description,
          accent: voice.accent, languages: voice.languages, available: voice.available,
          provider: 'deepgram',
          gender: voice.gender === 'female' ? 'feminine' : 'masculine',
          language: voice.languages[0], tier: 'starter', category: 'standard',
          defaultPhrase: voice.sample_phrase,
        })),
      };
    },
    staleTime: 1000 * 60 * 60,
    refetchOnWindowFocus: false,
  });
}
