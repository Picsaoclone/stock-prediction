import React from 'react';
import { Navbar } from './components/layout/Navbar';
import { Hero } from './components/sections/Hero';
import { MarketOverview } from './components/sections/MarketOverview';
import { RealEstateSection } from './components/sections/RealEstateSection';
import { ConstructionSection } from './components/sections/ConstructionSection';
import { Features } from './components/sections/Features';
import { Footer } from './components/layout/Footer';
import { Background } from './components/ui/Background';

function App() {
  return (
    <Background>
      <Navbar />
      <main>
        <Hero />
        <Features />
        
        {/* Finance Section */}
        <div id="finance">
          <MarketOverview />
        </div>

        {/* Real Estate Section */}
        <RealEstateSection />

        {/* Construction Section */}
        <ConstructionSection />
        
        {/* Call to Action Section */}
        <section className="py-24 relative overflow-hidden">
          <div className="absolute inset-0 bg-yellow-600/5 z-0" />
          <div className="container mx-auto px-6 relative z-10 text-center">
            <h2 className="text-4xl md:text-5xl font-bold mb-6">Kiến tạo tương lai <span className="text-yellow-500">Thịnh Vượng</span></h2>
            <p className="text-neutral-400 max-w-xl mx-auto mb-10 text-lg">
              Liên hệ với LUXGROUP ngay hôm nay để được tư vấn chiến lược đầu tư và phát triển tài sản toàn diện.
            </p>
            <div className="flex flex-col md:flex-row gap-4 justify-center">
              <button className="bg-gradient-to-r from-yellow-500 via-yellow-400 to-yellow-600 text-black px-10 py-4 rounded-full font-bold text-lg hover:shadow-[0_0_30px_rgba(234,179,8,0.4)] transition-all duration-300 transform hover:scale-105">
                Nhận Tư Vấn Ngay
              </button>
              <button className="border border-white/20 hover:bg-white/10 text-white px-10 py-4 rounded-full font-bold text-lg transition-all duration-300">
                Gọi Hotline: 1900 8888
              </button>
            </div>
          </div>
        </section>
        
      </main>
      <Footer />
    </Background>
  );
}

export default App;
