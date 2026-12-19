interface BenThanhLogoProps {
  size?: number;
  variant?: 'default' | 'solid' | 'minimal';
}

export function BenThanhLogo({ size = 200, variant = 'default' }: BenThanhLogoProps) {
  const gradientId = `gold-gradient-${variant}`;
  const glowId = `glow-${variant}`;
  
  return (
    <div className="inline-flex items-center justify-center">
      <svg
        width={size}
        height={size}
        viewBox="0 0 240 240"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="drop-shadow-2xl"
      >
        <defs>
          {/* Gold Gradient */}
          <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#FFD700" />
            <stop offset="30%" stopColor="#FFC107" />
            <stop offset="70%" stopColor="#FF8C00" />
            <stop offset="100%" stopColor="#D4AF37" />
          </linearGradient>
          
          {/* Dark Gold for details */}
          <linearGradient id="darkGold" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#B8860B" />
            <stop offset="100%" stopColor="#8B6914" />
          </linearGradient>
          
          {/* Glow Effect */}
          <filter id={glowId} x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="4" result="coloredBlur"/>
            <feMerge>
              <feMergeNode in="coloredBlur"/>
              <feMergeNode in="SourceGraphic"/>
            </feMerge>
          </filter>
          
          {/* Metallic Shine */}
          <radialGradient id="shine" cx="50%" cy="30%">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.4"/>
            <stop offset="50%" stopColor="#FFD700" stopOpacity="0.2"/>
            <stop offset="100%" stopColor="#FF8C00" stopOpacity="0"/>
          </radialGradient>
        </defs>

        {/* Background Glow Circle */}
        <circle
          cx="120"
          cy="120"
          r="110"
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth="0.5"
          opacity="0.2"
          filter={`url(#${glowId})`}
        />

        {/* Main Building Structure */}
        <g filter={variant === 'default' ? `url(#${glowId})` : undefined}>
          
          {/* Main Base Building - Wide rectangular structure */}
          <rect
            x="50"
            y="130"
            width="140"
            height="60"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
            rx="2"
          />
          
          {/* Roof Line */}
          <path
            d="M 45 130 L 195 130"
            stroke={`url(#${gradientId})`}
            strokeWidth="4"
            strokeLinecap="round"
          />
          
          {/* Central Clock Tower */}
          <rect
            x="100"
            y="70"
            width="40"
            height="60"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
            rx="1"
          />
          
          {/* Tower Roof - Distinctive curved Asian-style roof */}
          <path
            d="M 90 70 Q 95 55 120 50 Q 145 55 150 70"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
            strokeLinejoin="round"
          />
          
          {/* Roof decorative curves */}
          <path
            d="M 90 70 Q 85 68 80 70"
            stroke={`url(#${gradientId})`}
            strokeWidth="2.5"
            fill="none"
            strokeLinecap="round"
          />
          <path
            d="M 150 70 Q 155 68 160 70"
            stroke={`url(#${gradientId})`}
            strokeWidth="2.5"
            fill="none"
            strokeLinecap="round"
          />
          
          {/* Spire on top */}
          <path
            d="M 115 50 L 120 30 L 125 50"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="2.5"
            strokeLinejoin="round"
          />
          
          {/* Star ornament */}
          <path
            d="M 120 30 L 122 25 L 120 20 L 118 25 Z"
            fill={`url(#${gradientId})`}
            filter={`url(#${glowId})`}
          />
          <circle
            cx="120"
            cy="25"
            r="4"
            fill={`url(#${gradientId})`}
            filter={`url(#${glowId})`}
          />
          
          {/* Clock Face - Large and prominent */}
          <circle
            cx="120"
            cy="95"
            r="16"
            fill={variant === 'solid' ? '#0a0a0a' : '#1a1a1a'}
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
          />
          
          {/* Clock numbers */}
          <circle cx="120" cy="81" r="1.5" fill={`url(#${gradientId})`}/>
          <circle cx="134" cy="95" r="1.5" fill={`url(#${gradientId})`}/>
          <circle cx="120" cy="109" r="1.5" fill={`url(#${gradientId})`}/>
          <circle cx="106" cy="95" r="1.5" fill={`url(#${gradientId})`}/>
          
          {/* Clock Hands - showing 3 o'clock */}
          <line x1="120" y1="95" x2="120" y2="87" stroke={`url(#${gradientId})`} strokeWidth="2.5" strokeLinecap="round"/>
          <line x1="120" y1="95" x2="128" y2="95" stroke={`url(#${gradientId})`} strokeWidth="2" strokeLinecap="round"/>
          <circle cx="120" cy="95" r="3" fill={`url(#${gradientId})`}/>
          
          {/* Main Entrance - Large arched gateway */}
          <path
            d="M 95 145 Q 95 135 120 135 Q 145 135 145 145 L 145 190 L 95 190 Z"
            fill="#0a0a0a"
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
          />
          
          {/* Entrance doors */}
          <rect x="105" y="160" width="13" height="30" fill="#1a1a1a" stroke="url(#darkGold)" strokeWidth="1.5"/>
          <rect x="122" y="160" width="13" height="30" fill="#1a1a1a" stroke="url(#darkGold)" strokeWidth="1.5"/>
          <line x1="111.5" y1="160" x2="111.5" y2="190" stroke={`url(#${gradientId})`} strokeWidth="0.5"/>
          <line x1="128.5" y1="160" x2="128.5" y2="190" stroke={`url(#${gradientId})`} strokeWidth="0.5"/>
          
          {/* Side Windows - 3 on each side */}
          <rect x="60" y="145" width="18" height="24" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="2"/>
          <rect x="60" y="172" width="18" height="18" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="2"/>
          
          <rect x="162" y="145" width="18" height="24" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="2"/>
          <rect x="162" y="172" width="18" height="18" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="2"/>
          
          {/* Decorative columns */}
          <rect x="48" y="130" width="6" height="60" fill={`url(#${gradientId})`} opacity="0.9"/>
          <rect x="186" y="130" width="6" height="60" fill={`url(#${gradientId})`} opacity="0.9"/>
          
          {/* Column capitals */}
          <rect x="46" y="128" width="10" height="4" fill={`url(#${gradientId})`}/>
          <rect x="184" y="128" width="10" height="4" fill={`url(#${gradientId})`}/>
          
          {/* Base foundation */}
          <rect
            x="45"
            y="190"
            width="150"
            height="8"
            fill={`url(#${gradientId})`}
            opacity="0.8"
          />
          
          {/* Decorative molding */}
          <line x1="50" y1="142" x2="190" y2="142" stroke={`url(#${gradientId})`} strokeWidth="1" opacity="0.6"/>
          
          {/* Metallic shine overlay */}
          {variant === 'default' && (
            <>
              <ellipse
                cx="120"
                cy="90"
                rx="70"
                ry="80"
                fill="url(#shine)"
                opacity="0.6"
                pointerEvents="none"
              />
            </>
          )}
        </g>

        {/* Outer decorative circle */}
        <circle
          cx="120"
          cy="120"
          r="108"
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth="2.5"
          opacity="0.7"
        />
        
        {/* Inner decorative circle */}
        <circle
          cx="120"
          cy="120"
          r="102"
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth="0.8"
          opacity="0.4"
          strokeDasharray="8 4"
        />

        {/* Decorative corner elements - Vietnamese style */}
        <g opacity="0.7">
          <circle cx="30" cy="120" r="3" fill={`url(#${gradientId})`}/>
          <circle cx="210" cy="120" r="3" fill={`url(#${gradientId})`}/>
          <circle cx="120" cy="20" r="3" fill={`url(#${gradientId})`}/>
          <circle cx="120" cy="220" r="3" fill={`url(#${gradientId})`}/>
          
          {/* Diagonal stars */}
          <circle cx="50" cy="50" r="2" fill={`url(#${gradientId})`}/>
          <circle cx="190" cy="50" r="2" fill={`url(#${gradientId})`}/>
          <circle cx="50" cy="190" r="2" fill={`url(#${gradientId})`}/>
          <circle cx="190" cy="190" r="2" fill={`url(#${gradientId})`}/>
        </g>
      </svg>
    </div>
  );
}