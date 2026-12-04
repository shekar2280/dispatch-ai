'use client';

import React, { useEffect, useState } from 'react';
import { CheckCircle2, LifeBuoy, Loader2, Star, X } from 'lucide-react';
import { ApiError, httpClient } from '@/lib/api/httpClient';
import { getRecentClientErrors } from '../_lib/clientErrors';
import { useClinicStore } from '../store';

type FeedbackCategory = 'feedback' | 'review' | 'bug' | 'feature' | 'help';

const CATEGORIES: Array<{ id: FeedbackCategory; label: string }> = [
  { id: 'feedback', label: 'Feedback' },
  { id: 'review', label: 'Review' },
  { id: 'bug', label: 'Bug Report' },
  { id: 'feature', label: 'Feature' },
  { id: 'help', label: 'Help' },
];

interface FeedbackModalProps {
  isOpen: boolean;
  onClose: () => void;
  pathname: string;
  callId?: string;
}

export function FeedbackModal({ isOpen, onClose, pathname, callId }: FeedbackModalProps) {
  const orgId = useClinicStore((s) => s.orgId);
  const [category, setCategory] = useState<FeedbackCategory>('feedback');
  const [rating, setRating] = useState<number>(5);
  const [subject, setSubject] = useState('');
  const [message, setMessage] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    setSent(false);
  }, [isOpen]);

  if (!isOpen) return null;

  const handleClose = () => {
    if (isSubmitting) return;
    setSubject('');
    setMessage('');
    setCategory('feedback');
    setRating(5);
    setError(null);
    setSent(false);
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = message.trim();
    if (trimmed.length < 5) {
      setError('Please enter at least 5 characters.');
      return;
    }
    setIsSubmitting(true);
    setError(null);
    try {
      const context = {
        app_version: process.env.NEXT_PUBLIC_APP_VERSION || 'dev',
        url: typeof window !== 'undefined' ? window.location.pathname : pathname,
        user_agent: typeof navigator !== 'undefined' ? navigator.userAgent : '',
        viewport: typeof window !== 'undefined' ? `${window.innerWidth}x${window.innerHeight}` : '',
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
        client_errors: getRecentClientErrors(),
      };
      await httpClient.post(
        '/api/v1/feedback',
        {
          category,
          rating: category === 'review' || category === 'feedback' ? rating : undefined,
          subject: subject.trim() || undefined,
          message: trimmed,
          page: pathname,
          call_id: callId,
          context,
        },
        { orgId: orgId ?? undefined },
      );
      setSent(true);
      setSubject('');
      setMessage('');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message || 'Could not send feedback. Please try again.');
      } else {
        setError('Could not send feedback. Please try again.');
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="ds-overlay z-[80] flex items-end justify-center p-3 sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="feedback-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) handleClose();
      }}
    >
      <div className="w-full max-w-lg overflow-hidden rounded-2xl border border-line bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-line px-5 py-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
              <LifeBuoy className="h-4 w-4" />
            </div>
            <div>
              <h2 id="feedback-modal-title" className="text-sm font-semibold text-ink">
                Help &amp; Feedback
              </h2>
              <p className="text-xs text-neutral-500">Share feedback, report a bug, or ask for help.</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close feedback modal"
            className="rounded-lg p-1.5 text-neutral-400 transition hover:bg-neutral-100 hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {sent ? (
          <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-emerald-50 text-emerald-600">
              <CheckCircle2 className="h-6 w-6" />
            </div>
            <h3 className="mt-3 text-base font-semibold text-ink">Thank you for sharing</h3>
            <p className="mt-1 max-w-sm text-xs text-neutral-500">
              We&apos;ve received your message and our team will review it shortly.
            </p>
            <button type="button" onClick={handleClose} className="ds-btn ds-btn-primary mt-5">
              Done
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit}>
            <div className="space-y-4 px-5 py-4 sm:px-6">
              <div>
                <span className="ds-label">Category</span>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {CATEGORIES.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setCategory(item.id)}
                      className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                        category === item.id
                          ? 'border-ink bg-ink text-white'
                          : 'border-line bg-white text-neutral-600 hover:bg-neutral-50'
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              {(category === 'review' || category === 'feedback') && (
                <div>
                  <span className="ds-label">Rating</span>
                  <div className="mt-1 flex items-center gap-1">
                    {[1, 2, 3, 4, 5].map((value) => (
                      <button
                        key={value}
                        type="button"
                        onClick={() => setRating(value)}
                        aria-label={`Rate ${value} out of 5`}
                        className="rounded-lg p-1 text-amber-400 transition hover:bg-amber-50"
                      >
                        <Star
                          className={`h-5 w-5 ${
                            value <= rating ? 'fill-amber-400 text-amber-400' : 'text-neutral-300'
                          }`}
                        />
                      </button>
                    ))}
                    <span className="ml-2 text-xs text-neutral-500">{rating} / 5</span>
                  </div>
                </div>
              )}

              <div>
                <label htmlFor="feedback-subject" className="ds-label">
                  Subject <span className="font-normal text-neutral-400">(optional)</span>
                </label>
                <input
                  id="feedback-subject"
                  type="text"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  maxLength={120}
                  placeholder="Short summary..."
                  className="ds-input mt-1"
                />
              </div>

              <div>
                <label htmlFor="feedback-message" className="ds-label">
                  Message or Review
                </label>
                <textarea
                  id="feedback-message"
                  rows={4}
                  required
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  maxLength={1500}
                  placeholder="Tell us what's working well, what needs fixing, or how we can help..."
                  className="ds-input mt-1 min-h-[104px] resize-y py-2.5"
                />
                <div className="mt-1 flex justify-end text-[11px] text-neutral-400">{message.length}/1500</div>
              </div>

              {error && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700">
                  {error}
                </div>
              )}
            </div>

            <div className="flex flex-col-reverse gap-2 border-t border-line bg-neutral-50 px-5 py-3.5 sm:flex-row sm:items-center sm:justify-end sm:px-6">
              <button type="button" onClick={handleClose} disabled={isSubmitting} className="ds-btn ds-btn-secondary">
                Cancel
              </button>
              <button type="submit" disabled={isSubmitting || message.trim().length < 5} className="ds-btn ds-btn-primary">
                {isSubmitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Sending...
                  </>
                ) : (
                  'Send Feedback'
                )}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
