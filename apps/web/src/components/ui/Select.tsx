'use client';

import { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';

const defaultInputCls = 'ds-input';

export function Select({
  value,
  onChange,
  options,
  id,
  openUpwards,
  className,
  placeholder = 'Select an option',
}: {
  value: string;
  onChange: (val: string) => void;
  options: { value: string; label: string }[];
  id: string;
  openUpwards?: boolean;
  className?: string;
  placeholder?: string;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const selectedOption = options.find((o) => o.value === value);

  useEffect(() => {
    if (!isOpen) return;
    function handleClick(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClick);
    return () => document.removeEventListener('mousedown', handleClick);
  }, [isOpen]);

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        id={id}
        aria-expanded={isOpen}
        onClick={() => setIsOpen(!isOpen)}
        className={`${className || defaultInputCls} flex items-center justify-between text-left`}
      >
        <span className={`truncate ${!selectedOption ? 'text-neutral-400' : 'text-ink'}`}>
          {selectedOption?.label || placeholder}
        </span>
        <ChevronDown className={`h-4 w-4 shrink-0 text-neutral-400 transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`} />
      </button>

      {isOpen && (
        <div className={`ds-menu absolute z-50 w-full max-h-60 overflow-y-auto ${openUpwards ? 'bottom-full mb-1.5' : 'top-full mt-1.5'}`}>
          {options.map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => {
                onChange(opt.value);
                setIsOpen(false);
              }}
              className={`flex w-full items-center rounded-lg px-3 py-2 text-sm text-left transition-colors hover:bg-neutral-100 ${
                value === opt.value ? 'bg-brand-50 font-semibold text-brand-800' : 'text-neutral-700'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
