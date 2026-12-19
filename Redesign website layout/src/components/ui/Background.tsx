import React from 'react';

export const Background = ({ children }: { children: React.ReactNode }) => {
  return (
    <div className="relative min-h-screen bg-black overflow-hidden selection:bg-yellow-500/30 selection:text-yellow-200">
      {/* Fixed Background Layer */}
      <div className="fixed inset-0 z-0 pointer-events-none">
        {/* Main dark base */}
        <div className="absolute inset-0 bg-neutral-950" />
        
        {/* Top Right Gold Glow */}
        <div 
          className="absolute top-[-20%] right-[-10%] w-[800px] h-[800px] rounded-full blur-[120px] opacity-20"
          style={{
            background: 'radial-gradient(circle, rgba(234,179,8,0.3) 0%, rgba(0,0,0,0) 70%)'
          }}
        />
        
        {/* Bottom Left Subtle Glow */}
        <div 
          className="absolute bottom-[-10%] left-[-10%] w-[600px] h-[600px] rounded-full blur-[100px] opacity-10"
          style={{
            background: 'radial-gradient(circle, rgba(234,179,8,0.2) 0%, rgba(0,0,0,0) 70%)'
          }}
        />

        {/* Center Deep Ambient Light */}
        <div 
          className="absolute top-1/2 left-1/2 transform -translate-x-1/2 -translate-y-1/2 w-[1000px] h-[1000px] rounded-full blur-[150px] opacity-5"
          style={{
            background: 'radial-gradient(circle, rgba(255,255,255,0.1) 0%, rgba(0,0,0,0) 70%)'
          }}
        />

        {/* Noise Texture for Premium Feel */}
        <div className="absolute inset-0 opacity-[0.03] mix-blend-overlay bg-[url('https://grainy-gradients.vercel.app/noise.svg')]"></div>
      </div>

      {/* Content Layer */}
      <div className="relative z-10">
        {children}
      </div>
    </div>
  );
};
