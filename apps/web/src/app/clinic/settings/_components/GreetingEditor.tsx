'use client';

import React from 'react';
import { RotateCcw, Check, Sparkles, Plus } from 'lucide-react';
import { ENGLISH_GREETING_PRESETS, GreetingPreset } from '../../constants';

interface GreetingEditorProps {
  presets?: GreetingPreset[];
  languageCode: string;
  greetingPrompt: string;
  setGreetingPrompt: (value: string) => void;
  clinicName: string;
  disabled?: boolean;
}

export function GreetingEditor({
  greetingPrompt,
  setGreetingPrompt,
  clinicName,
  disabled,
  presets = ENGLISH_GREETING_PRESETS,
  languageCode,
}: GreetingEditorProps) {
  const name = clinicName.trim() || 'our clinic';
  const effectivePresets = presets && presets.length > 0 ? presets : ENGLISH_GREETING_PRESETS;

  const personalize = React.useCallback(
    (text: string) => text.replace(/\{\{?clinic_name\}?\}/gi, name),
    [name]
  );

  const templates = React.useMemo(
    () => effectivePresets.map((preset) => ({ ...preset, text: personalize(preset.text) })),
    [effectivePresets, personalize]
  );

  const resolvedGreeting = personalize(greetingPrompt || templates[0]?.text || '');

  React.useEffect(() => {
    if (greetingPrompt && /\{\{?clinic_name\}?\}/i.test(greetingPrompt)) {
      setGreetingPrompt(personalize(greetingPrompt));
    }
  }, [greetingPrompt, personalize, setGreetingPrompt]);

  const insertClinicName = () => {
    if (disabled) return;
    if (resolvedGreeting.includes(name)) return;
    const separator = resolvedGreeting.trim() ? ' ' : '';
    setGreetingPrompt(`${resolvedGreeting.trim()}${separator}${name}`);
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Suggested greeting">
          <div className="mr-1 flex items-center gap-1.5 text-xs font-semibold text-neutral-800">
            <Sparkles className="h-3.5 w-3.5 text-neutral-500" />
            <span>Suggested greeting</span>
          </div>
          {templates.map((template) => {
            const selected = resolvedGreeting.trim() === template.text.trim();
            return (
              <button
                key={template.label}
                type="button"
                aria-pressed={selected}
                disabled={disabled}
                onClick={() => setGreetingPrompt(template.text)}
                className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-900 disabled:cursor-not-allowed disabled:opacity-40 ${
                  selected
                    ? 'bg-neutral-900 text-white shadow-2xs ring-1 ring-neutral-900'
                    : 'border border-neutral-200/90 bg-white text-neutral-700 hover:border-neutral-300 hover:bg-neutral-50'
                }`}
              >
                {selected && <Check className="h-3 w-3 stroke-[2.5]" />}
                <span>{template.label}</span>
              </button>
            );
          })}
        </div>
        <button
          type="button"
          disabled={disabled || templates.length === 0}
          onClick={() => templates[0] && setGreetingPrompt(templates[0].text)}
          title="Restore standard greeting"
          className="inline-flex h-8 items-center gap-1.5 self-start sm:self-auto rounded-lg px-2 text-xs font-medium text-neutral-500 transition-colors hover:text-neutral-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-900 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <RotateCcw className="h-3 w-3" />
          <span>Reset</span>
        </button>
      </div>

      <div className="overflow-hidden rounded-xl border border-neutral-200/90 bg-white shadow-2xs transition-all focus-within:border-neutral-900 focus-within:ring-1 focus-within:ring-neutral-900">
        <label htmlFor="reception-opening-greeting" className="sr-only">
          Opening greeting
        </label>
        <textarea
          id="reception-opening-greeting"
          rows={2}
          maxLength={400}
          lang={languageCode}
          value={resolvedGreeting}
          onChange={(event) => setGreetingPrompt(event.target.value)}
          disabled={disabled}
          readOnly={disabled}
          placeholder={templates[0]?.text || ''}
          className="block min-h-[60px] w-full resize-y border-0 bg-transparent px-4 py-2 text-sm leading-relaxed text-neutral-900 outline-none placeholder:text-neutral-400 focus:ring-0 disabled:cursor-not-allowed disabled:text-neutral-500"
          aria-describedby="greeting-editor-hint"
        />
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-neutral-100 bg-neutral-50/60 px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2 text-neutral-500">
            <span id="greeting-editor-hint">Spoken by AI immediately upon call connection.</span>
            {!resolvedGreeting.includes(name) && (
              <button
                type="button"
                onClick={insertClinicName}
                disabled={disabled}
                className="inline-flex items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 py-0.5 text-[11px] font-medium text-neutral-700 hover:bg-neutral-50 transition-colors"
                title="Append clinic name"
              >
                <Plus className="h-3 w-3 text-neutral-400" />
                <span>Add {name}</span>
              </button>
            )}
          </div>
          <span
            className={`tabular-nums text-[11px] ${
              resolvedGreeting.length > 380
                ? 'font-medium text-amber-600'
                : 'text-neutral-400'
            }`}
          >
            {resolvedGreeting.length} / 400
          </span>
        </div>
      </div>
    </div>
  );
}
