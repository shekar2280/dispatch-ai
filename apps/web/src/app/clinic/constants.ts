import {
  LayoutDashboard,
  CalendarClock,
  PhoneCall,
  Users,
  Receipt,
  BarChart3,
  Settings,
  LucideIcon,
} from "lucide-react";
import { VoicePersona, ClinicProfile } from "./types";

export * from "./types";

interface ClinicNavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  badge?: string;
  roles?: ('doctor' | 'receptionist')[];
}

export const CLINIC_NAV_ITEMS: ClinicNavItem[] = [
  { href: "/clinic", label: "Consultation Desk", icon: LayoutDashboard, roles: ['doctor'] },
  { href: "/clinic/schedule", label: "Queue & Schedule", icon: CalendarClock, roles: ['doctor', 'receptionist'] },
  { href: "/clinic/calls", label: "Call History", icon: PhoneCall, roles: ['doctor', 'receptionist'] },
  { href: "/clinic/patients", label: "Patient Records", icon: Users, roles: ['doctor'] },
  { href: "/clinic/revenue", label: "Billing & Revenue", icon: Receipt, roles: ['doctor'] },
  { href: "/clinic/analytics", label: "Reports", icon: BarChart3, roles: ['doctor'] },
  { href: "/clinic/settings", label: "Settings", icon: Settings, roles: ['doctor'] },
];

export { DEFAULT_WEEKLY_HOURS } from '@/lib/weekly-schedule';
export const VOICE_PERSONAS: VoicePersona[] = [
  {
    id: "aura-asteria-en",
    label: "Asteria",
    desc: "Clear, conversational, and natural tone optimized for healthcare reception and patient intake.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "US English",
    language: "english",
    badge: "RECOMMENDED",
    role: "Front-Desk Receptionist",
    tone: "Warm & Conversational",
    defaultPhrase:
      "Hello! Welcome to {clinic_name}. How can I help you today?",
  },
  {
    id: "flux-priya-en",
    label: "Priya",
    desc: "Natural Indian English conversational voice tailored for clinical reception.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "Indian English",
    language: "english",
    role: "Front-Desk Receptionist",
    tone: "Warm & Conversational",
    defaultPhrase:
      "Hello! Welcome to {clinic_name}. How can I assist you with your appointment today?",
  },
  {
    id: "flux-anjali-hi",
    label: "Anjali",
    desc: "Warm native Hindi voice for clinic reception and patient care.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "Hindi · Native",
    language: "hindi",
    badge: "RECOMMENDED",
    role: "Front-Desk Receptionist",
    tone: "Warm & Conversational",
    defaultPhrase:
      "नमस्ते! {clinic_name} में आपका स्वागत है। मैं आपकी क्या सहायता कर सकती हूँ?",
  },
  {
    id: "flux-sravani-te",
    label: "Sravani",
    desc: "Expressive native Telugu voice for appointment coordination and patient support.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "Telugu · Native",
    language: "telugu",
    badge: "RECOMMENDED",
    role: "Front-Desk Receptionist",
    tone: "Warm & Conversational",
    defaultPhrase:
      "నమస్కారం! {clinic_name}కు స్వాగతం. నేను మీకు ఎలా సహాయం చేయగలను?",
  },
  {
    id: "flux-kavya-ta",
    label: "Kavya",
    desc: "Polished native Tamil voice for clinic reception and appointment bookings.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "Tamil · Native",
    language: "tamil",
    badge: "RECOMMENDED",
    role: "Front-Desk Receptionist",
    tone: "Polished & Courteous",
    defaultPhrase:
      "வணக்கம்! {clinic_name}-க்கு உங்களை வரவேற்கிறோம். நான் உங்களுக்கு எப்படி உதவலாம்?",
  },
  {
    id: "flux-manjunath-kn",
    label: "Manjunath",
    desc: "Clear native Kannada voice tailored for clinical scheduling and care intake.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "masculine",
    accent: "Kannada · Native",
    language: "kannada",
    badge: "RECOMMENDED",
    role: "Appointment Specialist",
    tone: "Confident & Friendly",
    defaultPhrase:
      "ನಮಸ್ಕಾರ! {clinic_name}ಗೆ ಸ್ವಾಗತ. ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?",
  },
  {
    id: "flux-pooja-mr",
    label: "Pooja",
    desc: "Gentle native Marathi voice for patient greeting and appointment management.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "Marathi · Native",
    language: "marathi",
    badge: "RECOMMENDED",
    role: "Front-Desk Receptionist",
    tone: "Warm & Conversational",
    defaultPhrase:
      "नमस्कार! {clinic_name} मध्ये आपले स्वागत आहे. मी आपली कशी मदत करू?",
  },
  {
    id: "flux-afsana-bn",
    label: "Afsana",
    desc: "Natural native Bengali voice for patient intake and appointment coordination.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "Bengali · Native",
    language: "bengali",
    badge: "RECOMMENDED",
    role: "Front-Desk Receptionist",
    tone: "Warm & Conversational",
    defaultPhrase:
      "নমস্কার! {clinic_name}-এ আপনাকে স্বাগতম। আমি কীভাবে সাহায্য করতে পারি?",
  },
  {
    id: "flux-bhavna-gu",
    label: "Bhavna",
    desc: "Courteous native Gujarati voice for healthcare scheduling and patient intake.",
    provider: "deepgram",
    sampleAudio: "",
    tier: "starter",
    category: "studio",
    gender: "feminine",
    accent: "Gujarati · Native",
    language: "gujarati",
    badge: "RECOMMENDED",
    role: "Front-Desk Receptionist",
    tone: "Courteous & Friendly",
    defaultPhrase:
      "નમસ્તે! {clinic_name}માં આપનું સ્વાગત છે. હું આપને કેવી રીતે મદદ કરી શકું?",
  },
];

const VOICE_PERSONA_ALIASES: Record<string, string> = {
  priya: 'flux-priya-en',
  aria: 'aura-asteria-en',
  'gemini-aoede': 'aura-asteria-en',
  meena: 'aura-asteria-en',
  kavya: 'flux-kavya-ta',
  'gemini-kore': 'aura-asteria-en',
  rohan: 'aura-asteria-en',
  naveen: 'flux-priya-en',
  'gemini-puck': 'aura-asteria-en',
  zeus: 'aura-asteria-en',
  stella: 'aura-asteria-en',
  helios: 'aura-asteria-en',
  asteria: 'aura-asteria-en',
  luna: 'aura-asteria-en',
  athena: 'aura-asteria-en',
  arcas: 'aura-asteria-en',
  'flux-ajay-hi': 'flux-anjali-hi',
  'flux-pavan-te': 'flux-sravani-te',
  'flux-ravi-te': 'flux-sravani-te',
  'flux-gokul-ta': 'flux-kavya-ta',
  'flux-sowmya-ta': 'flux-kavya-ta',
  'flux-vinoth-ta': 'flux-kavya-ta',
  'flux-ishrat-bn': 'flux-afsana-bn',
  'flux-mamun-bn': 'flux-afsana-bn',
  'flux-hetal-gu': 'flux-bhavna-gu',
  'flux-jignesh-gu': 'flux-bhavna-gu',
  'flux-pratik-mr': 'flux-pooja-mr',
  'flux-sneha-mr': 'flux-pooja-mr',
  'aura-luna-en': 'aura-asteria-en',
  'aura-athena-en': 'aura-asteria-en',
  'aura-arcas-en': 'aura-asteria-en',
  'aura-zeus-en': 'aura-asteria-en',
  'aura-stella-en': 'aura-asteria-en',
  'aura-helios-en': 'aura-asteria-en',
};

export function normalizeVoicePersona(id?: string | null): string {
  const candidate = (id || '').trim().toLowerCase();
  const normalized = VOICE_PERSONA_ALIASES[candidate] || candidate;
  return VOICE_PERSONAS.some((persona) => persona.id === normalized) ? normalized : 'aura-asteria-en';
}

export interface GreetingPreset {
  label: string;
  text: string;
}

export const ENGLISH_GREETING_PRESETS: GreetingPreset[] = [
  {
    label: "Suggested",
    text: "Hello! Welcome to {clinic_name}. How can I help you today?",
  },
];

export const LANGUAGE_GREETING_PRESETS: Record<string, GreetingPreset[]> = {
  en: ENGLISH_GREETING_PRESETS,
  hi: [
    {
      label: "Suggested",
      text: "नमस्ते! {clinic_name} में आपका स्वागत है। मैं आपकी क्या सहायता कर सकती हूँ?",
    },
  ],
  te: [
    {
      label: "Suggested",
      text: "నమస్కారం! {clinic_name}కు స్వాగతం. నేను మీకు ఎలా సహాయం చేయగలను?",
    },
  ],
  ta: [
    {
      label: "Suggested",
      text: "வணக்கம்! {clinic_name}-க்கு உங்களை வரவேற்கிறோம். நான் உங்களுக்கு எப்படி உதவலாம்?",
    },
  ],
  kn: [
    {
      label: "Suggested",
      text: "ನಮಸ್ಕಾರ! {clinic_name}ಗೆ ಸ್ವಾಗತ. ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?",
    },
  ],
  mr: [
    {
      label: "Suggested",
      text: "नमस्कार! {clinic_name} मध्ये आपले स्वागत आहे. मी आपली कशी मदत करू?",
    },
  ],
  bn: [
    {
      label: "Suggested",
      text: "নমস্কার! {clinic_name}-এ আপনাকে স্বাগতম। আমি কীভাবে সাহায্য করতে পারি?",
    },
  ],
  gu: [
    {
      label: "Suggested",
      text: "નમસ્તે! {clinic_name}માં આપનું સ્વાગત છે. હું આપને કેવી રીતે મદદ કરી શકું?",
    },
  ],
};

export const SLOT_DURATIONS = [
  { value: "10", label: "10 Minutes (Rapid Checkup)" },
  { value: "15", label: "15 Minutes (Standard OPD)" },
  { value: "20", label: "20 Minutes (In-depth Ped)" },
  { value: "30", label: "30 Minutes (Detailed Consult)" },
  { value: "45", label: "45 Minutes (Specialty)" },
];

export const BUFFER_OPTIONS = [
  { value: "0", label: "0 Minutes (Back-to-back)" },
  { value: "5", label: "5 Minutes (Recommended)" },
  { value: "10", label: "10 Minutes (Relaxed buffer)" },
];

export const MAX_PATIENT_OPTIONS = [
  { value: "20", label: "20 Patients / Day" },
  { value: "25", label: "25 Patients / Day" },
  { value: "30", label: "30 Patients / Day (Default)" },
  { value: "40", label: "40 Patients / Day" },
  { value: "999", label: "Unlimited Bookings" },
];

export const PATIENTS_PER_SLOT_OPTIONS = [
  { value: "1", label: "1 patient (strict)" },
  { value: "2", label: "2 patients" },
  { value: "3", label: "3 patients" },
  { value: "4", label: "4 patients" },
  { value: "5", label: "5 patients" },
];

export const DEFAULT_CLINIC_PROFILE: ClinicProfile = {
  clinicName: "",
  doctorName: "",
  doctorEmail: "",
  doctorPhone: "",
  registrationNumber: "",
  clinicAddress: "",
  city: "",
  timezone: "UTC",
  specialty: "",
  consultationFee: "",
  emergencyPhone: "",
  defaultGreetingPrompt: "",
};
