export interface ClinicServicePreset {
  id: string;
  label: string;
  aliases: string[];
}

const GENERAL: ClinicServicePreset[] = [
  { id: 'consultation', label: 'General consultation', aliases: ['checkup', 'general', 'visit', 'opd'] },
  { id: 'fever', label: 'Fever', aliases: ['temperature', 'high fever', 'viral fever'] },
  { id: 'cough_cold', label: 'Cough / cold', aliases: ['cough', 'cold', 'flu', 'sneeze'] },
  { id: 'headache', label: 'Headache', aliases: ['migraine', 'head pain'] },
  { id: 'stomach_pain', label: 'Stomach pain', aliases: ['abdominal pain', 'belly pain', 'gastric'] },
  { id: 'loose_motion', label: 'Loose motion / vomiting', aliases: ['diarrhea', 'vomit', 'stomach upset'] },
  { id: 'body_pain', label: 'Body pain / weakness', aliases: ['tired', 'fatigue', 'bodyache'] },
  { id: 'bp_diabetes', label: 'BP / Diabetes follow-up', aliases: ['bp', 'diabetes', 'sugar', 'blood pressure'] },
  { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report', 'results', 'follow up'] },
];

export const SERVICE_PRESETS_BY_SPECIALTY: Record<string, ClinicServicePreset[]> = {
  'General Practice': GENERAL,
  'Pediatrics': [
    { id: 'consultation', label: 'Child consultation', aliases: ['checkup', 'visit'] },
    { id: 'vaccination', label: 'Vaccination', aliases: ['vaccine', 'immunization', 'shot'] },
    { id: 'fever', label: 'Fever', aliases: ['temperature'] },
    { id: 'cough_cold', label: 'Cough / cold', aliases: ['cough', 'cold', 'flu'] },
    { id: 'diarrhea', label: 'Diarrhea / vomiting', aliases: ['loose motion', 'vomit'] },
    { id: 'growth', label: 'Growth & development check', aliases: ['weight', 'height', 'milestone'] },
    { id: 'rash', label: 'Rash / skin issue', aliases: ['skin', 'allergy', 'itching'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'Dermatology': [
    { id: 'consultation', label: 'Skin consultation', aliases: ['checkup', 'skin'] },
    { id: 'acne', label: 'Acne / pimples', aliases: ['pimple', 'breakout'] },
    { id: 'hair_loss', label: 'Hair loss', aliases: ['hair fall', 'baldness', 'alopecia'] },
    { id: 'rash', label: 'Rash / allergy', aliases: ['itching', 'eczema', 'hives'] },
    { id: 'pigmentation', label: 'Pigmentation / dark spots', aliases: ['melasma', 'dark patch'] },
    { id: 'fungal', label: 'Fungal infection', aliases: ['ringworm', 'tinea'] },
    { id: 'wart_mole', label: 'Wart / mole removal', aliases: ['wart', 'mole', 'skin tag'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'Dentistry': [
    { id: 'consultation', label: 'Dental consultation', aliases: ['checkup'] },
    { id: 'cleaning', label: 'Scaling / cleaning', aliases: ['scaling', 'polish', 'cleaning'] },
    { id: 'toothache', label: 'Toothache', aliases: ['tooth pain', 'cavity pain'] },
    { id: 'filling', label: 'Filling / cavity', aliases: ['cavity', 'filling'] },
    { id: 'rct', label: 'Root canal', aliases: ['rct', 'nerve treatment'] },
    { id: 'extraction', label: 'Tooth extraction', aliases: ['remove tooth', 'pull tooth'] },
    { id: 'braces', label: 'Braces / orthodontic', aliases: ['braces', 'aligner'] },
    { id: 'denture', label: 'Denture / crown', aliases: ['cap', 'crown', 'denture', 'bridge'] },
  ],
  'Gynecology': [
    { id: 'consultation', label: 'Gynec consultation', aliases: ['checkup', 'general'] },
    { id: 'antenatal', label: 'Antenatal / pregnancy visit', aliases: ['pregnancy', 'anc', 'prenatal'] },
    { id: 'period_issue', label: 'Period / menstrual issue', aliases: ['irregular period', 'pain', 'heavy bleed'] },
    { id: 'infertility', label: 'Fertility consultation', aliases: ['infertility', 'conceive'] },
    { id: 'pcod', label: 'PCOD / PCOS', aliases: ['pcod', 'pcos', 'hormonal'] },
    { id: 'contraception', label: 'Contraception advice', aliases: ['family planning', 'birth control'] },
    { id: 'postnatal', label: 'Postnatal check', aliases: ['postpartum'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'Orthopedics': [
    { id: 'consultation', label: 'Ortho consultation', aliases: ['checkup'] },
    { id: 'back_pain', label: 'Back pain', aliases: ['backache', 'spine pain', 'slip disc'] },
    { id: 'knee_pain', label: 'Knee pain', aliases: ['knee ache', 'arthritis'] },
    { id: 'joint_pain', label: 'Joint pain', aliases: ['arthritis', 'joint ache'] },
    { id: 'fracture', label: 'Fracture / injury', aliases: ['broken', 'injury', 'sprain'] },
    { id: 'shoulder_pain', label: 'Shoulder / neck pain', aliases: ['cervical', 'shoulder'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'ENT (Ear, Nose & Throat)': [
    { id: 'consultation', label: 'ENT consultation', aliases: ['checkup'] },
    { id: 'ear_pain', label: 'Ear pain / infection', aliases: ['earache', 'ear infection'] },
    { id: 'hearing', label: 'Hearing issue', aliases: ['hearing loss', 'deaf'] },
    { id: 'throat_pain', label: 'Sore throat', aliases: ['throat', 'tonsils'] },
    { id: 'sinus', label: 'Sinus / blocked nose', aliases: ['sinusitis', 'nose block', 'allergy'] },
    { id: 'vertigo', label: 'Vertigo / dizziness', aliases: ['dizzy', 'spinning'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'Ophthalmology': [
    { id: 'consultation', label: 'Eye consultation', aliases: ['checkup', 'eye test'] },
    { id: 'refraction', label: 'Vision check / glasses', aliases: ['power check', 'specs', 'glasses'] },
    { id: 'redness', label: 'Red / itchy eye', aliases: ['conjunctivitis', 'allergy'] },
    { id: 'cataract', label: 'Cataract evaluation', aliases: ['cataract', 'cloudy vision'] },
    { id: 'glaucoma', label: 'Glaucoma follow-up', aliases: ['pressure', 'glaucoma'] },
    { id: 'retina', label: 'Retina / diabetic eye', aliases: ['retina', 'diabetic retinopathy'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'Cardiology': [
    { id: 'consultation', label: 'Cardiac consultation', aliases: ['heart checkup'] },
    { id: 'chest_pain', label: 'Chest pain', aliases: ['chest discomfort', 'heart pain'] },
    { id: 'bp', label: 'Blood pressure follow-up', aliases: ['bp', 'hypertension'] },
    { id: 'palpitation', label: 'Palpitation / irregular heartbeat', aliases: ['heart racing', 'arrhythmia'] },
    { id: 'breathlessness', label: 'Breathlessness', aliases: ['sob', 'shortness of breath'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'echo', 'ecg', 'report'] },
  ],
  'Neurology': [
    { id: 'consultation', label: 'Neuro consultation', aliases: ['checkup'] },
    { id: 'headache', label: 'Headache / migraine', aliases: ['migraine', 'head pain'] },
    { id: 'seizure', label: 'Seizure / epilepsy', aliases: ['fits', 'epilepsy'] },
    { id: 'numbness', label: 'Numbness / weakness', aliases: ['weakness', 'tingling', 'paralysis'] },
    { id: 'stroke_followup', label: 'Stroke follow-up', aliases: ['stroke', 'paralysis'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report', 'mri'] },
  ],
  'Psychiatry & Mental Health': [
    { id: 'consultation', label: 'Mental health consultation', aliases: ['therapy', 'counseling'] },
    { id: 'anxiety', label: 'Anxiety', aliases: ['panic', 'worry'] },
    { id: 'depression', label: 'Depression / low mood', aliases: ['sad', 'low mood'] },
    { id: 'sleep', label: 'Sleep issue', aliases: ['insomnia', 'cannot sleep'] },
    { id: 'addiction', label: 'Addiction / de-addiction', aliases: ['alcohol', 'smoking', 'substance'] },
    { id: 'followup', label: 'Follow-up / medication review', aliases: ['review', 'medication'] },
  ],
  'Physiotherapy': [
    { id: 'consultation', label: 'Physio consultation', aliases: ['assessment'] },
    { id: 'back_pain', label: 'Back pain therapy', aliases: ['backache', 'spine'] },
    { id: 'knee_rehab', label: 'Knee rehab', aliases: ['knee', 'post-surgery'] },
    { id: 'post_surgery', label: 'Post-surgery rehab', aliases: ['rehab', 'after surgery'] },
    { id: 'sports_injury', label: 'Sports injury', aliases: ['sprain', 'strain', 'injury'] },
    { id: 'stroke_rehab', label: 'Stroke / neuro rehab', aliases: ['paralysis rehab'] },
  ],
  'Gastroenterology': [
    { id: 'consultation', label: 'Gastro consultation', aliases: ['checkup'] },
    { id: 'acidity', label: 'Acidity / reflux', aliases: ['heartburn', 'gerd', 'gas'] },
    { id: 'stomach_pain', label: 'Abdominal pain', aliases: ['stomach pain', 'belly pain'] },
    { id: 'liver', label: 'Liver issue / jaundice', aliases: ['jaundice', 'hepatitis'] },
    { id: 'piles', label: 'Piles / fissure', aliases: ['hemorrhoids', 'bleeding'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'endoscopy', 'report'] },
  ],
  'Endocrinology': [
    { id: 'consultation', label: 'Endocrine consultation', aliases: ['checkup'] },
    { id: 'diabetes', label: 'Diabetes follow-up', aliases: ['sugar', 'diabetic'] },
    { id: 'thyroid', label: 'Thyroid', aliases: ['hypothyroid', 'hyperthyroid'] },
    { id: 'pcos', label: 'PCOS / hormonal', aliases: ['pcod', 'hormonal'] },
    { id: 'obesity', label: 'Obesity / weight', aliases: ['weight loss', 'weight gain'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'Urology': [
    { id: 'consultation', label: 'Urology consultation', aliases: ['checkup'] },
    { id: 'stone', label: 'Kidney stone', aliases: ['stone', 'renal stone'] },
    { id: 'uti', label: 'Urinary infection', aliases: ['uti', 'burning urine'] },
    { id: 'prostate', label: 'Prostate issue', aliases: ['bph', 'prostate'] },
    { id: 'infertility', label: 'Male fertility', aliases: ['infertility'] },
    { id: 'followup', label: 'Follow-up / report review', aliases: ['review', 'report'] },
  ],
  'Other': GENERAL,
};

export function getServicePresetsForSpecialty(specialty: string | null | undefined): ClinicServicePreset[] {
  if (!specialty) return GENERAL;
  return SERVICE_PRESETS_BY_SPECIALTY[specialty] || GENERAL;
}
