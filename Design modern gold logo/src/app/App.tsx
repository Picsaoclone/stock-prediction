import { BTGLogo } from './components/BTGLogo';
import { BTGLogoHorizontal } from './components/BTGLogoHorizontal';

export default function App() {
  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 p-8">
      <div className="max-w-7xl mx-auto space-y-16">
        
        {/* Hero Section */}
        <div className="text-center space-y-8 py-12">
          <div className="inline-block">
            <BTGLogo size={280} />
          </div>
          <div className="space-y-3">
            <h1 className="text-7xl font-bold text-transparent bg-clip-text bg-gradient-to-r from-yellow-300 via-yellow-500 to-amber-600">
              BTG GROUPS
            </h1>
            <p className="text-2xl text-gray-400 tracking-[0.3em] font-light">
              BẾN THÀNH GROUPS
            </p>
            <div className="h-1 w-32 mx-auto bg-gradient-to-r from-transparent via-yellow-500 to-transparent"></div>
          </div>
        </div>

        {/* Logo Variations */}
        <div className="space-y-8">
          <h2 className="text-3xl font-bold text-yellow-400 text-center">Logo Variations</h2>
          
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {/* Primary Logo */}
            <div className="bg-gradient-to-br from-slate-900 to-slate-800 rounded-3xl p-8 border border-yellow-500/30 hover:border-yellow-500/60 transition-all">
              <div className="flex items-center justify-center mb-6 h-48">
                <BTGLogo size={180} variant="default" />
              </div>
              <div className="text-center space-y-2">
                <h3 className="text-xl font-bold text-yellow-400">Primary Logo</h3>
                <p className="text-sm text-gray-500">Gradient với hiệu ứng glow</p>
              </div>
            </div>

            {/* Solid Logo */}
            <div className="bg-gradient-to-br from-slate-900 to-slate-800 rounded-3xl p-8 border border-yellow-500/30 hover:border-yellow-500/60 transition-all">
              <div className="flex items-center justify-center mb-6 h-48">
                <BTGLogo size={180} variant="solid" />
              </div>
              <div className="text-center space-y-2">
                <h3 className="text-xl font-bold text-yellow-400">Solid Logo</h3>
                <p className="text-sm text-gray-500">Phiên bản đặc cho nền tối</p>
              </div>
            </div>

            {/* Minimal Logo */}
            <div className="bg-gradient-to-br from-slate-900 to-slate-800 rounded-3xl p-8 border border-yellow-500/30 hover:border-yellow-500/60 transition-all">
              <div className="flex items-center justify-center mb-6 h-48">
                <BTGLogo size={180} variant="minimal" />
              </div>
              <div className="text-center space-y-2">
                <h3 className="text-xl font-bold text-yellow-400">Minimal Logo</h3>
                <p className="text-sm text-gray-500">Outline tối giản</p>
              </div>
            </div>
          </div>
        </div>

        {/* Horizontal Logos */}
        <div className="space-y-8">
          <h2 className="text-3xl font-bold text-yellow-400 text-center">Horizontal Versions</h2>
          
          <div className="space-y-6">
            {/* Dark Background */}
            <div className="bg-slate-950 rounded-3xl p-10 border border-yellow-500/30">
              <div className="flex items-center justify-center">
                <BTGLogoHorizontal />
              </div>
              <p className="text-center text-sm text-gray-500 mt-4">Cho nền tối</p>
            </div>

            {/* Light Background */}
            <div className="bg-gradient-to-br from-gray-100 to-gray-200 rounded-3xl p-10 border border-yellow-500/30">
              <div className="flex items-center justify-center">
                <BTGLogoHorizontal variant="light" />
              </div>
              <p className="text-center text-sm text-gray-600 mt-4">Cho nền sáng</p>
            </div>
          </div>
        </div>

        {/* Size Examples */}
        <div className="space-y-8">
          <h2 className="text-3xl font-bold text-yellow-400 text-center">Size Variations</h2>
          
          <div className="bg-gradient-to-br from-slate-900 to-slate-800 rounded-3xl p-10 border border-yellow-500/30">
            <div className="flex items-end justify-center gap-12 flex-wrap">
              <div className="text-center space-y-3">
                <BTGLogo size={60} />
                <p className="text-xs text-gray-500">60px</p>
              </div>
              <div className="text-center space-y-3">
                <BTGLogo size={100} />
                <p className="text-xs text-gray-500">100px</p>
              </div>
              <div className="text-center space-y-3">
                <BTGLogo size={150} />
                <p className="text-xs text-gray-500">150px</p>
              </div>
              <div className="text-center space-y-3">
                <BTGLogo size={200} />
                <p className="text-xs text-gray-500">200px</p>
              </div>
            </div>
          </div>
        </div>

      </div>
    </div>
  );
}
