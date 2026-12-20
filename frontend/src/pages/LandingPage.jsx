import React from 'react';
import { Link } from 'react-router-dom';
import {
  ShieldCheck,
  ScanLine,
  Fingerprint,
  HeartPulse,
  FileCheck2,
  Scale,
  BellRing,
  ArrowRight,
  Lock,
  CheckCircle2,
} from 'lucide-react';
import PublicLayout from '../layouts/PublicLayout';

const FEATURES = [
  {
    icon: ScanLine,
    title: 'AI Receipt & Bill Scanner',
    description:
      'Upload receipts or PDFs. Extract text via OCR and structure product, serial, price, and warranty fields with strict review-before-save validation.',
  },
  {
    icon: Fingerprint,
    title: 'Digital Product Passport',
    description:
      'Every asset gets a unique ID and verifiable lifecycle timeline—documents, maintenance, repairs, and ownership transfers with privacy-protected sharing.',
  },
  {
    icon: HeartPulse,
    title: 'Transparent Health Insights',
    description:
      'Deterministic rule-based scoring across age, condition, repairs, and preventive maintenance—complete with clear factor weights and limitations.',
  },
  {
    icon: FileCheck2,
    title: 'Warranty Claim Assistant',
    description:
      'Preliminary coverage checks, missing-document checklists, editable claim email drafts, and end-to-end claim status tracking.',
  },
  {
    icon: Scale,
    title: 'Repair vs. Replace Advisor',
    description:
      'Compare repair estimates against replacement pricing, product age, and cumulative repair spend without fabricated market numbers.',
  },
  {
    icon: BellRing,
    title: 'Expiry & Recall Governance',
    description:
      'Configurable warranty expiration reminders and verified-source recall checks with honest availability reporting.',
  },
];

export default function LandingPage() {
  return (
    <PublicLayout>
      {/* Hero */}
      <section className="relative overflow-hidden bg-navy-950 text-white">
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,_var(--tw-gradient-stops))] from-iris-600/25 via-brand-600/10 to-transparent pointer-events-none" />
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-28 relative">
          <div className="max-w-3xl">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-navy-800/90 border border-navy-700 text-brand-200 text-xs font-medium mb-6">
              <ShieldCheck className="w-4 h-4 text-brand-400" />
              AI-Powered Product Lifecycle & Warranty Intelligence
            </div>
            <h1 className="text-4xl sm:text-5xl lg:text-6xl font-display font-extrabold tracking-tight leading-[1.08]">
              Every product you own,{' '}
              <span className="text-transparent bg-clip-text bg-gradient-to-r from-brand-400 to-indigo-300">
                verified and protected.
              </span>
            </h1>
            <p className="mt-6 text-base sm:text-lg text-slate-300 leading-relaxed max-w-2xl">
              Prodexa transforms scattered receipts, serial numbers, and repair logs into structured
              Digital Product Passports, proactive warranty alerts, and transparent repair-or-replace
              intelligence.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-4">
              <Link
                to="/register"
                className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl bg-gradient-to-r from-brand-500 to-iris-600 text-white font-semibold text-sm hover:opacity-95 shadow-lg shadow-brand-600/20 transition"
              >
                Create Free Account
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl bg-navy-800 text-slate-100 border border-navy-700 font-semibold text-sm hover:bg-navy-700 transition"
              >
                Sign In to Workspace
              </Link>
            </div>
            <div className="mt-10 flex flex-wrap items-center gap-6 text-xs text-slate-400">
              <span className="flex items-center gap-1.5">
                <Lock className="w-4 h-4 text-brand-400" />
                User-isolated JWT security
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                No fabricated OCR or market guesses
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-indigo-400" />
                Privacy-redacted public passports
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Capabilities Grid */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20">
        <div className="max-w-2xl mb-12">
          <p className="text-xs font-bold uppercase tracking-widest text-brand-600">
            Platform Architecture
          </p>
          <h2 className="mt-2 text-3xl font-display font-bold text-navy-900">
            Built for complete post-purchase clarity
          </h2>
          <p className="mt-3 text-slate-600 text-sm sm:text-base">
            From OCR bill extraction to final claim resolution or resale handoff, every workflow is
            backed by persistent lifecycle records.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {FEATURES.map(({ icon: Icon, title, description }) => (
            <div
              key={title}
              className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card hover:shadow-elevated transition-shadow"
            >
              <div className="w-11 h-11 rounded-xl bg-brand-50 border border-brand-100 text-brand-600 flex items-center justify-center mb-4">
                <Icon className="w-5 h-5" />
              </div>
              <h3 className="text-base font-display font-bold text-navy-900">{title}</h3>
              <p className="mt-2 text-sm text-slate-600 leading-relaxed">{description}</p>
            </div>
          ))}
        </div>
      </section>
    </PublicLayout>
  );
}
