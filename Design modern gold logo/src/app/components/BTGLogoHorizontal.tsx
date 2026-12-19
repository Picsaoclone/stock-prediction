interface BTGLogoHorizontalProps {
  variant?: 'dark' | 'light';
}

export function BTGLogoHorizontal({ variant = 'dark' }: BTGLogoHorizontalProps) {
  const gradientId = `btg-h-gradient-${Math.random()}`;
  const glowId = `btg-h-glow-${Math.random()}`;
  const textColor = variant === 'light' ? '#1a1a1a' : '#FFFFFF';
  const accentGradient = variant === 'light' ? 'url(#' + gradientId + ')' : 'url(#' + gradientId + ')';
  
  return (
    <div className="inline-flex items-center gap-6">
      {/* Icon Part */}
      <svg
        width="80"
        height="80"
        viewBox="0 0 300 300"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="flex-shrink-0"
      >
        <defs>
          <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#FFD700" />
            <stop offset="50%" stopColor="#FFC107" />
            <stop offset="100%" stopColor="#FF8C00" />
          </linearGradient>
          
          <filter id={glowId} x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="4" result="coloredBlur"/>
            <feMerge>
              <feMergeNode in="coloredBlur"/>
              <feMergeNode in="SourceGraphic"/>
            </feMerge>
          </filter>
        </defs>

        <g filter={`url(#${glowId})`}>
          {/* Simplified Building */}
          <rect x="60" y="160" width="180" height="80" fill={accentGradient} stroke={accentGradient} strokeWidth="4" rx="3"/>
          <path d="M 55 160 L 245 160" stroke={accentGradient} strokeWidth="5" strokeLinecap="round"/>
          
          {/* Tower */}
          <rect x="120" y="80" width="60" height="80" fill={accentGradient} stroke={accentGradient} strokeWidth="4" rx="2"/>
          <path d="M 110 80 Q 115 60 150 55 Q 185 60 190 80" fill={accentGradient} stroke={accentGradient} strokeWidth="4"/>
          
          {/* Spire */}
          <path d="M 143 55 L 150 30 L 157 55" fill={accentGradient} stroke={accentGradient} strokeWidth="3"/>
          <circle cx="150" cy="30" r="6" fill={accentGradient}/>
          
          {/* BTG Circle */}
          <circle cx="150" cy="115" r="24" fill="#1a1a1a" stroke={accentGradient} strokeWidth="4"/>
          <text x="150" y="122" fontSize="20" fontWeight="bold" fill={accentGradient} textAnchor="middle" fontFamily="Arial, sans-serif">BTG</text>
          
          {/* Gate */}
          <path d="M 115 180 Q 115 168 150 168 Q 185 168 185 180 L 185 240 L 115 240 Z" fill="#0a0a0a" stroke={accentGradient} strokeWidth="4"/>
          
          {/* Columns */}
          <rect x="57" y="160" width="8" height="80" fill={accentGradient} opacity="0.9"/>
          <rect x="235" y="160" width="8" height="80" fill={accentGradient} opacity="0.9"/>
          
          {/* Base */}
          <rect x="55" y="240" width="190" height="10" fill={accentGradient} opacity="0.9"/>
        </g>

        {/* Border Circle */}
        <circle cx="150" cy="150" r="138" fill="none" stroke={accentGradient} strokeWidth="3" opacity="0.8"/>
      </svg>

      {/* Text Part */}
      <div className="flex flex-col justify-center">
        <div className="flex items-baseline gap-2">
          <span 
            className="text-5xl font-bold tracking-tight"
            style={{ 
              background: variant === 'light' 
                ? 'linear-gradient(135deg, #FFD700 0%, #FF8C00 100%)'
                : 'linear-gradient(135deg, #FFD700 0%, #FF8C00 100%)',
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              backgroundClip: 'text'
            }}
          >
            BTG
          </span>
          <span 
            className="text-3xl font-light tracking-wider"
            style={{ color: variant === 'light' ? '#4a4a4a' : '#d1d5db' }}
          >
            GROUPS
          </span>
        </div>
        <div 
          className="text-sm tracking-[0.3em] mt-1 font-light"
          style={{ color: variant === 'light' ? '#6b6b6b' : '#9ca3af' }}
        >
          BẾN THÀNH GROUPS
        </div>
      </div>
    </div>
  );
}
