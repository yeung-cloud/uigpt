import React from 'react';

export const BrandMark: React.FC<{ size?: 'sm' | 'md' | 'lg' }> = ({ size = 'md' }) => {
  const dim = size === 'sm' ? 'h-7 w-7' : size === 'lg' ? 'h-10 w-10' : 'h-9 w-9';
  const svgDim = size === 'sm' ? 'h-3.5 w-3.5' : size === 'lg' ? 'h-5 w-5' : 'h-[18px] w-[18px]';
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-[10px] bg-[var(--accent)] text-white ${dim}`}
      aria-hidden="true"
    >
      <svg viewBox="0 0 24 24" fill="none" className={svgDim}>
        <path
          d="M4.5 5.5L12 19L19.5 5.5"
          stroke="currentColor"
          strokeWidth="2.8"
          strokeLinecap="square"
          strokeLinejoin="miter"
        />
      </svg>
    </span>
  );
};
