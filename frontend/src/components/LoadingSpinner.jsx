import React from 'react';
import { Loader2 } from 'lucide-react';

export default function LoadingSpinner({ label = 'Loading...', size = 'md' }) {
  const sizes = { sm: 'w-4 h-4', md: 'w-6 h-6', lg: 'w-9 h-9' };
  return (
    <div className="flex flex-col items-center justify-center gap-2.5 py-8 text-slate-500">
      <Loader2 className={`${sizes[size] || sizes.md} animate-spin text-brand-600`} />
      {label && <span className="text-sm font-medium">{label}</span>}
    </div>
  );
}
