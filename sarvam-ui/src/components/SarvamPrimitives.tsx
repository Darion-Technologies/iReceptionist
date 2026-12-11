import React, { useRef } from 'react';
import { Link } from 'react-router-dom';

const BACKEND_PASSTHROUGH = ['/docs', '/redoc', '/health', '/api', '/telephony'];

export function SmartLink({
  href,
  children,
  className = '',
  target,
  rel,
  onClick,
  ariaLabel,
}: {
  href: string;
  children: React.ReactNode;
  className?: string;
  target?: string;
  rel?: string;
  onClick?: () => void;
  ariaLabel?: string;
}) {
  const isInternalSpa =
    href.startsWith('/') && !BACKEND_PASSTHROUGH.some((prefix) => href.startsWith(prefix));
  if (isInternalSpa) {
    return (
      <Link to={href} className={className} onClick={onClick} aria-label={ariaLabel}>
        {children}
      </Link>
    );
  }
  return (
    <a href={href} className={className} target={target} rel={rel} onClick={onClick} aria-label={ariaLabel}>
      {children}
    </a>
  );
}

export function BrandWordmark({ className = '' }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 select-none ${className}`}>
      <svg
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect x="2.5" y="9" width="2.6" height="6" rx="1.3" fill="var(--color-brand-mark)" />
        <rect x="7" y="5" width="2.6" height="14" rx="1.3" fill="var(--color-brand-accent)" />
        <rect x="11.5" y="2.5" width="2.6" height="19" rx="1.3" fill="var(--color-brand-mark)" />
        <rect x="16" y="6.5" width="2.6" height="11" rx="1.3" fill="var(--color-brand-accent)" />
        <rect x="20.5" y="9.5" width="2.2" height="5" rx="1.1" fill="var(--color-brand-mark)" />
      </svg>
      <span className="font-matter font-semibold text-[18px] tracking-[-0.04em] text-brand-wordmark leading-none">
        ireceptionist
      </span>
    </span>
  );
}

export function FourPointStar({
  size = 15,
  className = '',
  style,
  fill = 'var(--color-sr-indigo-700)',
}: {
  size?: number;
  className?: string;
  style?: React.CSSProperties;
  fill?: string;
}) {
  return (
    <svg
      className={`shrink-0 ${className}`}
      style={style}
      width={size}
      height={size}
      viewBox="0 0 15 15"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path
        d="M5.44591 9.26754C4.39059 10.3229 2.67959 10.3229 1.62427 9.26754L0.202621 7.8459C-0.0675402 7.57574 -0.0675402 7.13772 0.202621 6.86756L1.62427 5.44591C2.67959 4.39059 4.39059 4.39059 5.44591 5.44591L7.35673 7.35673L5.44591 9.26754Z"
        fill={fill}
      />
      <path
        d="M5.44591 13.0892C4.39059 12.0339 4.39059 10.3229 5.44591 9.26754L7.35673 7.35673L9.26754 9.26754C10.3229 10.3229 10.3229 12.0339 9.26754 13.0892L7.35673 15L5.44591 13.0892Z"
        fill={fill}
      />
      <path
        d="M5.44591 5.44591C4.39059 4.39059 4.39059 2.67959 5.44591 1.62427L6.86756 0.202621C7.13772 -0.0675402 7.57573 -0.0675402 7.84589 0.202621L9.26754 1.62427C10.3229 2.67959 10.3229 4.39059 9.26754 5.44591L7.35673 7.35673L5.44591 5.44591Z"
        fill={fill}
      />
      <path
        d="M13.0892 9.26754C12.0339 10.3229 10.3229 10.3229 9.26754 9.26754L7.35673 7.35673L9.26754 5.44591C10.3229 4.39059 12.0339 4.39059 13.0892 5.44591L15 7.35672L13.0892 9.26754Z"
        fill={fill}
      />
    </svg>
  );
}

export function GlowButton({
  children,
  variant = 'primary',
  className = '',
  onClick,
  type = 'button',
}: {
  children: React.ReactNode;
  variant?: 'primary' | 'secondary' | 'blur-filled' | 'blur-outline';
  className?: string;
  onClick?: () => void;
  type?: 'button' | 'submit';
}) {
  const glowRef = useRef<HTMLSpanElement | null>(null);

  const handleMouseMove = (e: React.MouseEvent<HTMLButtonElement>) => {
    if (!glowRef.current) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const x = `${e.clientX - rect.left}px`;
    const y = `${e.clientY - rect.top}px`;
    glowRef.current.style.setProperty('--gx', x);
    glowRef.current.style.setProperty('--gy', y);
  };

  if (variant === 'blur-filled') {
    return (
      <button
        type={type}
        onClick={onClick}
        onMouseMove={handleMouseMove}
        className={`group relative inline-flex items-center justify-center cursor-pointer font-season-mix font-medium overflow-hidden rounded-full touch-manipulation min-h-[44px] text-white active:scale-[0.97] active:duration-150 transition-all duration-300 ease-[cubic-bezier(0.2,0,0,1)] px-6 py-3.5 text-base ${className}`}
        style={{ background: 'linear-gradient(to bottom, var(--color-blur-start) 0%, var(--color-blur-end) 100%)' }}
      >
        <span
          ref={glowRef}
          aria-hidden="true"
          className="absolute inset-0 rounded-full pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity duration-300"
          style={{
            background: 'radial-gradient(circle 80px at var(--gx, 50%) var(--gy, 50%), rgba(255,255,255,0.16) 0%, transparent 100%)',
          }}
        />
        <span className="relative z-10 flex items-center gap-2">{children}</span>
      </button>
    );
  }

  if (variant === 'blur-outline') {
    return (
      <button
        type={type}
        onClick={onClick}
        className={`group relative inline-flex items-center justify-center cursor-pointer font-season-mix font-medium rounded-full touch-manipulation overflow-hidden min-h-[44px] text-blur-end active:scale-[0.97] active:duration-150 transition-all duration-300 ease-[cubic-bezier(0.2,0,0,1)] px-6 py-3.5 text-base hover:brightness-98 ${className}`}
        style={{
          background: 'linear-gradient(to bottom, var(--color-sr-white) 0%, var(--color-st-secondary) 100%)',
          boxShadow: 'inset 0 0 0 1px rgba(30,32,51,0.14)',
        }}
      >
        <span className="relative z-10 flex items-center gap-2">{children}</span>
      </button>
    );
  }

  if (variant === 'secondary') {
    return (
      <button
        type={type}
        onClick={onClick}
        className={`group relative inline-flex items-center justify-center cursor-pointer font-matter rounded-full max-w-full whitespace-nowrap touch-manipulation active:scale-[0.96] active:duration-150 overflow-hidden bg-sf-secondary text-tx hover:bg-white shadow-[inset_0_2px_0_rgba(200,200,200,0.1),inset_0_-1px_0_rgba(0,0,0,0.05)] transition-[background-color,box-shadow,color,transform] duration-300 ease-[cubic-bezier(0.2,0,0,1)] font-medium min-h-[40px] px-5 py-2.5 text-base ${className}`}
      >
        <span className="relative z-10 flex items-center gap-2">{children}</span>
      </button>
    );
  }

  return (
    <button
      type={type}
      onClick={onClick}
      onMouseMove={handleMouseMove}
      className={`group relative inline-flex items-center justify-center cursor-pointer font-matter rounded-full max-w-full whitespace-nowrap touch-manipulation active:scale-[0.96] active:duration-150 overflow-hidden shadow-[inset_0_1px_0_rgba(255,255,255,0.4),inset_0_-2px_0_rgba(0,0,0,0.2)] transition-[background-color,box-shadow,color,transform] duration-300 ease-[cubic-bezier(0.2,0,0,1)] font-medium min-h-[40px] text-white bg-sr-slate px-5 py-2.5 text-base ${className}`}
    >
      <span
        ref={glowRef}
        aria-hidden="true"
        className="absolute inset-0 rounded-full pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity duration-300 bg-[radial-gradient(circle_80px_at_var(--gx,50%)_var(--gy,50%),rgba(255,255,255,0.16)_0%,transparent_100%)]"
      />
      <span className="relative z-10 flex items-center gap-2">{children}</span>
    </button>
  );
}

export function NavMenuIcon({ iconKey, className = '' }: { iconKey: string; className?: string }) {
  const common = { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, className };
  switch (iconKey) {
    case 'voice':
    case 'translate':
      return (
        <svg {...common}>
          <path d="M5.6 5.66C6.8 4.49 9.8 3.31 11.6 4.49C14.95 6.66 12.8 10.34 9.2 10.93C10.8 10.93 14 11.63 14 14.44C14 18.79 9.2 21.18 5.6 19.41C2 17.63 2 14.76 2 13" />
          <path d="M19 10C18.05 13.75 14.97 13.25 13.2 12.39" />
          <path d="M19 5V20" />
          <path d="M16 4C17.5 4.43 19.5 4.87 22 4" />
        </svg>
      );
    case 'work':
      return (
        <svg {...common}>
          <rect x="3" y="2" width="5" height="5" rx="1.4" />
          <rect x="16" y="7" width="5" height="5" rx="1.4" />
          <rect x="3" y="12" width="5" height="5" rx="1.4" />
          <rect x="16" y="17" width="5" height="5" rx="1.4" />
          <path d="M8 4.5L15 9.5L9 14.5L16 19.5" />
        </svg>
      );
    case 'code':
      return (
        <svg {...common}>
          <path d="M8 8L4 12L8 16" />
          <path d="M16 8L20 12L16 16" />
          <path d="M13.5 6L10.5 18" />
        </svg>
      );
    case 'studio':
      return (
        <svg {...common}>
          <rect x="3" y="3" width="18" height="18" rx="4" />
          <path d="M3.5 8H20.5M9 8V21M13 12H17M13 16H15" />
        </svg>
      );
    case 'doc':
      return (
        <svg {...common}>
          <path d="M14 2.5H7.5C5.2 2.5 4 3.7 4 6V18C4 20.3 5.2 21.5 7.5 21.5H16.5C18.8 21.5 20 20.3 20 18V8.5L14 2.5Z" />
          <path d="M14 2.5V8.5H20M9 13H15M9 17H13" />
        </svg>
      );
    case 'server':
      return (
        <svg {...common}>
          <rect x="3" y="4" width="18" height="7" rx="2" />
          <rect x="3" y="13" width="18" height="7" rx="2" />
          <circle cx="7" cy="7.5" r="0.8" fill="currentColor" />
          <circle cx="7" cy="16.5" r="0.8" fill="currentColor" />
        </svg>
      );
    case 'brain':
      return (
        <svg {...common}>
          <path d="M9.5 4C7.5 4 6 5.5 6 7.5C4.5 8 3.5 9.4 3.5 11C3.5 12.8 4.8 14.3 6.5 14.7C6.8 16.6 8.3 18 10.2 18H12V4H9.5Z" />
          <path d="M14.5 4C16.5 4 18 5.5 18 7.5C19.5 8 20.5 9.4 20.5 11C20.5 12.8 19.2 14.3 17.5 14.7C17.2 16.6 15.7 18 13.8 18H12V4H14.5Z" />
        </svg>
      );
    case 'phone':
      return (
        <svg {...common}>
          <rect x="6" y="2.5" width="12" height="19" rx="3" />
          <path d="M10.5 18.5H13.5" />
        </svg>
      );
    case 'tts':
      return (
        <svg {...common}>
          <rect x="3" y="3" width="18" height="18" rx="4" />
          <path d="M12 8V16M15 10V14M9 10.5V13.5M6 12V12.5" />
        </svg>
      );
    case 'stt':
    case 'mic':
      return (
        <svg {...common}>
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11C5 14.87 8.13 18 12 18C15.87 18 19 14.87 19 11M12 18V21" />
        </svg>
      );
    case 'pricing':
      return (
        <svg {...common}>
          <rect x="2.5" y="5" width="19" height="14" rx="2.5" />
          <circle cx="12" cy="12" r="2.5" />
          <path d="M6 9H6.01M18 15H18.01" />
        </svg>
      );
    case 'plug':
      return (
        <svg {...common}>
          <path d="M9 4V8M15 4V8M7 8H17V11.5C17 14.26 14.76 16.5 12 16.5C9.24 16.5 7 14.26 7 11.5V8ZM12 16.5V21" />
        </svg>
      );
    case 'discord':
      return (
        <svg {...common}>
          <path d="M9 12.5A1 1 0 1 0 9 10.5A1 1 0 0 0 9 12.5ZM15 12.5A1 1 0 1 0 15 10.5A1 1 0 0 0 15 12.5Z" fill="currentColor" stroke="none" />
          <path d="M6 7C8 5.8 10 5.5 12 5.5C14 5.5 16 5.8 18 7L19.5 15.5C17.5 17 15.5 17.5 14 17.5L13 16M6 7L4.5 15.5C6.5 17 8.5 17.5 10 17.5L11 16" />
        </svg>
      );
    case 'kivi':
      return (
        <svg viewBox="0 0 24 24" className="w-6 h-6" fill="none">
          <rect width="24" height="24" rx="6" fill="#0d1b0f" />
          <circle cx="12" cy="12" r="7" fill="#5ce65c" opacity="0.85" />
          <circle cx="14.5" cy="10" r="1.3" fill="#0d1b0f" />
        </svg>
      );
    case 'calendar':
      return (
        <svg {...common}>
          <rect x="3.5" y="4.5" width="17" height="16" rx="3" />
          <path d="M8 2.5V6M16 2.5V6M3.5 9.5H20.5M8.5 14H11.5M14 14H15.5M8.5 17.5H13.5" />
        </svg>
      );
    case 'building':
      return (
        <svg {...common}>
          <rect x="4" y="3" width="10" height="18" rx="1.5" />
          <path d="M14 9H20V21H14M7.5 7H10.5M7.5 11H10.5M7.5 15H10.5M16.5 13H17.5M16.5 17H17.5" />
        </svg>
      );
    case 'medical':
      return (
        <svg {...common}>
          <rect x="3.5" y="4.5" width="17" height="16" rx="3.5" />
          <path d="M12 8.5V16.5M8 12.5H16" />
        </svg>
      );
    case 'briefcase':
      return (
        <svg {...common}>
          <rect x="3" y="7" width="18" height="13" rx="2.5" />
          <path d="M9 7V5C9 4.1 9.6 3.5 10.5 3.5H13.5C14.4 3.5 15 4.1 15 5V7M3 12.5H21" />
        </svg>
      );
    case 'shield':
      return (
        <svg {...common}>
          <path d="M12 3L19 6V11.5C19 16.2 15.9 19.8 12 21C8.1 19.8 5 16.2 5 11.5V6L12 3Z" />
          <path d="M9 12L11 14L15.5 9.5" />
        </svg>
      );
    default:
      return (
        <svg {...common}>
          <rect x="4" y="4" width="16" height="16" rx="3" />
          <path d="M8 9H16M8 13H14M8 17H11" />
        </svg>
      );
  }
}
