import React from 'react';

const ColorSwatch = ({ name, hex, tailwind, gradient }: { name: string, hex?: string, tailwind: string, gradient?: string }) => (
  <div className="flex flex-col gap-2">
    <div 
      className={`h-24 w-full rounded-xl shadow-lg border border-white/10 ${gradient ? gradient : ''}`}
      style={!gradient ? { backgroundColor: hex } : undefined}
    ></div>
    <div>
      <p className="text-white font-medium text-sm">{name}</p>
      <p className="text-neutral-500 text-xs font-mono">{tailwind}</p>
      {hex && <p className="text-neutral-600 text-xs font-mono">{hex}</p>}
    </div>
  </div>
);

export const ColorPalette = () => {
  return (
    <section className="py-24 bg-neutral-950 border-t border-white/10" id="design-system">
      <div className="container mx-auto px-6">
        <div className="mb-12">
          <h2 className="text-3xl font-bold text-white mb-4">Design System & <span className="text-yellow-500">Color Palette</span></h2>
          <p className="text-neutral-400">Reference guide for the visual identity system used across the platform.</p>
        </div>

        <div className="space-y-12">
          {/* Primary Colors */}
          <div>
            <h3 className="text-xl font-semibold text-white mb-6 border-l-4 border-yellow-500 pl-4">Primary Brand Colors (Gold)</h3>
            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-6">
              <ColorSwatch name="Gold Light" hex="#FEF08A" tailwind="bg-yellow-200" />
              <ColorSwatch name="Gold Main" hex="#EAB308" tailwind="bg-yellow-500" />
              <ColorSwatch name="Gold Dark" hex="#CA8A04" tailwind="bg-yellow-600" />
              <ColorSwatch name="Gold Gradient" tailwind="from-yellow-400 to-yellow-600" gradient="bg-gradient-to-br from-yellow-400 to-yellow-600" />
            </div>
          </div>

          {/* Neutral Colors */}
          <div>
            <h3 className="text-xl font-semibold text-white mb-6 border-l-4 border-neutral-500 pl-4">Neutral / Dark Mode Scale</h3>
            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-6">
              <ColorSwatch name="Pure Black" hex="#000000" tailwind="bg-black" />
              <ColorSwatch name="Dark Surface" hex="#0A0A0A" tailwind="bg-neutral-950" />
              <ColorSwatch name="Card Surface" hex="#171717" tailwind="bg-neutral-900" />
              <ColorSwatch name="Border" hex="#262626" tailwind="bg-neutral-800" />
              <ColorSwatch name="Secondary Text" hex="#A3A3A3" tailwind="bg-neutral-400" />
              <ColorSwatch name="White" hex="#FFFFFF" tailwind="bg-white" />
            </div>
          </div>

          {/* Semantic Colors */}
          <div>
            <h3 className="text-xl font-semibold text-white mb-6 border-l-4 border-green-500 pl-4">Functional Colors</h3>
            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-6">
              <ColorSwatch name="Success / Gain" hex="#22C55E" tailwind="bg-green-500" />
              <ColorSwatch name="Error / Loss" hex="#EF4444" tailwind="bg-red-500" />
              <ColorSwatch name="Overlay" hex="rgba(234, 179, 8, 0.1)" tailwind="bg-yellow-500/10" />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
