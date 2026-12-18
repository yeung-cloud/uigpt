import React from 'react';

export const BrandMark: React.FC<{ size?: 'sm' | 'md' | 'lg' }> = ({ size = 'md' }) => {
  const side = { sm: 24, md: 30, lg: 40 }[size];
  return (
    <svg aria-hidden="true" width={side} height={side} viewBox="0 0 32 32" className="brand-mark">
      <rect width="32" height="32" rx="9" fill="currentColor" />
      <path d="M5 8h6l8 16h-6z" fill="white" fillOpacity=".62" />
      <path d="M13 24 21 8h6l-8 16z" fill="white" />
    </svg>
  );
};

// A folded ribbon, drawn from the same two slopes as the V mark.
export const BrandRibbon = (
  <svg viewBox="0 0 384 120" className="brand-ribbon" aria-hidden="true" fill="none">
    {Array.from({ length: 32 }, (_, i) => {
      const t = i / 31;
      return (
        <path
          key={i}
          stroke="currentColor"
          strokeWidth="1.1"
          d={`M 1 ${88 - t * 20} C 96 ${96 - t * 110}, 98 ${-82 + t * 165}, 189 ${62 + t * 21}
              S 308 ${-41 - t * 16}, 383 ${43 + t * 39}`}
        />
      );
    })}
  </svg>
);
