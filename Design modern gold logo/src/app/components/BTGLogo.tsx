interface BTGLogoProps {
  size?: number;
  variant?: 'default' | 'solid' | 'minimal';
}

export function BTGLogo({ size = 200, variant = 'default' }: BTGLogoProps) {
  const gradientId = `btg-gold-gradient-${variant}-${Math.random()}`;
  const glowId = `btg-glow-${variant}-${Math.random()}`;
  const shineId = `btg-shine-${Math.random()}`;
  
  return (
    <div className="inline-flex items-center justify-center">
      <svg
        width={size}
        height={size}
        viewBox="0 0 300 300"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="drop-shadow-2xl"
      >
        <defs>
          {/* Premium Gold Gradient */}
          <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#FFD700" />
            <stop offset="25%" stopColor="#FFC107" />
            <stop offset="50%" stopColor="#FFAB00" />
            <stop offset="75%" stopColor="#FF8C00" />
            <stop offset="100%" stopColor="#D4AF37" />
          </linearGradient>
          
          {/* Glow Effect */}
          <filter id={glowId} x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="5" result="coloredBlur"/>
            <feMerge>
              <feMergeNode in="coloredBlur"/>
              <feMergeNode in="SourceGraphic"/>
            </feMerge>
          </filter>
          
          {/* Metallic Shine */}
          <radialGradient id={shineId} cx="40%" cy="30%">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.5"/>
            <stop offset="40%" stopColor="#FFD700" stopOpacity="0.3"/>
            <stop offset="100%" stopColor="#FF8C00" stopOpacity="0"/>
          </radialGradient>
        </defs>

        {/* Outer Glow Ring */}
        <circle
          cx="150"
          cy="150"
          r="140"
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth="0.5"
          opacity="0.3"
          filter={variant === 'default' ? `url(#${glowId})` : undefined}
        />

        {/* Main Logo Container */}
        <g filter={variant === 'default' ? `url(#${glowId})` : undefined}>
          
          {/* Clock Tower Base - Ben Thanh Inspired */}
          <rect
            x="60"
            y="160"
            width="180"
            height="80"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="4"
            rx="3"
          />
          
          {/* Roof Line */}
          <path
            d="M 55 160 L 245 160"
            stroke={`url(#${gradientId})`}
            strokeWidth="5"
            strokeLinecap="round"
          />
          
          {/* Central Clock Tower */}
          <rect
            x="120"
            y="80"
            width="60"
            height="80"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="4"
            rx="2"
          />
          
          {/* Asian-Style Curved Roof */}
          <path
            d="M 110 80 Q 115 60 150 55 Q 185 60 190 80"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="4"
            strokeLinejoin="round"
          />
          
          {/* Roof Decorative Curves */}
          <path
            d="M 110 80 Q 105 78 100 82"
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
            fill="none"
            strokeLinecap="round"
          />
          <path
            d="M 190 80 Q 195 78 200 82"
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
            fill="none"
            strokeLinecap="round"
          />
          
          {/* Spire */}
          <path
            d="M 143 55 L 150 30 L 157 55"
            fill={variant === 'minimal' ? 'none' : `url(#${gradientId})`}
            stroke={`url(#${gradientId})`}
            strokeWidth="3"
            strokeLinejoin="round"
          />
          
          {/* Star Ornament on Top */}
          <circle
            cx="150"
            cy="30"
            r="6"
            fill={`url(#${gradientId})`}
            filter={`url(#${glowId})`}
          />
          <path
            d="M 150 24 L 152 28 L 156 28 L 153 31 L 154 35 L 150 32 L 146 35 L 147 31 L 144 28 L 148 28 Z"
            fill={variant === 'minimal' ? 'none' : '#1a1a1a'}
            stroke={`url(#${gradientId})`}
            strokeWidth="0.5"
          />
          
          {/* BTG Text in Clock Face */}
          <circle
            cx="150"
            cy="115"
            r="24"
            fill={variant === 'solid' ? '#0a0a0a' : '#1a1a1a'}
            stroke={`url(#${gradientId})`}
            strokeWidth="4"
          />
          
          {/* BTG Letters - Stylized */}
          <text
            x="150"
            y="122"
            fontSize="20"
            fontWeight="bold"
            fill={`url(#${gradientId})`}
            textAnchor="middle"
            fontFamily="Arial, sans-serif"
            letterSpacing="1"
          >
            BTG
          </text>
          
          {/* Clock Marks */}
          <circle cx="150" cy="93" r="2" fill={`url(#${gradientId})`}/>
          <circle cx="172" cy="115" r="2" fill={`url(#${gradientId})`}/>
          <circle cx="150" cy="137" r="2" fill={`url(#${gradientId})`}/>
          <circle cx="128" cy="115" r="2" fill={`url(#${gradientId})`}/>
          
          {/* Main Entrance Gate */}
          <path
            d="M 115 180 Q 115 168 150 168 Q 185 168 185 180 L 185 240 L 115 240 Z"
            fill="#0a0a0a"
            stroke={`url(#${gradientId})`}
            strokeWidth="4"
          />
          
          {/* Entrance Doors */}
          <rect x="127" y="200" width="18" height="40" fill="#1a1a1a" stroke={`url(#${gradientId})`} strokeWidth="2"/>
          <rect x="155" y="200" width="18" height="40" fill="#1a1a1a" stroke={`url(#${gradientId})`} strokeWidth="2"/>
          
          {/* Door Handles */}
          <circle cx="141" cy="220" r="2" fill={`url(#${gradientId})`}/>
          <circle cx="159" cy="220" r="2" fill={`url(#${gradientId})`}/>
          
          {/* Side Windows */}
          <rect x="70" y="175" width="25" height="30" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="3"/>
          <rect x="70" y="210" width="25" height="25" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="3"/>
          
          <rect x="205" y="175" width="25" height="30" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="3"/>
          <rect x="205" y="210" width="25" height="25" fill="#0a0a0a" stroke={`url(#${gradientId})`} strokeWidth="3"/>
          
          {/* Decorative Columns */}
          <rect x="57" y="160" width="8" height="80" fill={`url(#${gradientId})`} opacity="0.9"/>
          <rect x="235" y="160" width="8" height="80" fill={`url(#${gradientId})`} opacity="0.9"/>
          
          {/* Column Capitals */}
          <rect x="54" y="157" width="14" height="5" fill={`url(#${gradientId})`}/>
          <rect x="232" y="157" width="14" height="5" fill={`url(#${gradientId})`}/>
          
          {/* Base Foundation */}
          <rect
            x="55"
            y="240"
            width="190"
            height="10"
            fill={`url(#${gradientId})`}
            opacity="0.9"
          />
          
          {/* Metallic Shine Overlay */}
          {variant === 'default' && (
            <ellipse
              cx="150"
              cy="120"
              rx="90"
              ry="110"
              fill={`url(#${shineId})`}
              opacity="0.6"
              pointerEvents="none"
            />
          )}
        </g>

        {/* Outer Circle Border */}
        <circle
          cx="150"
          cy="150"
          r="138"
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth="3"
          opacity="0.8"
        />
        
        {/* Inner Decorative Circle */}
        <circle
          cx="150"
          cy="150"
          r="130"
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth="1"
          opacity="0.4"
          strokeDasharray="10 5"
        />

        {/* Corner Decorative Elements */}
        <g opacity="0.7">
          <circle cx="30" cy="150" r="4" fill={`url(#${gradientId})`}/>
          <circle cx="270" cy="150" r="4" fill={`url(#${gradientId})`}/>
          <circle cx="150" cy="20" r="4" fill={`url(#${gradientId})`}/>
          <circle cx="150" cy="280" r="4" fill={`url(#${gradientId})`}/>
        </g>
      </svg>
    </div>
  );
}
