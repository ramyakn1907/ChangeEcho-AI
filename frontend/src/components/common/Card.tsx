import React from 'react';

export interface CardProps {
  children: React.ReactNode;
  className?: string;
}

export const Card: React.FC<CardProps> = ({ children, className = '' }) => (
  <section
    className={`rounded-xl border border-slate-800 bg-slate-900/60 p-5 shadow-sm ${className}`}
  >
    {children}
  </section>
);
