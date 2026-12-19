import React from 'react';
import { motion } from 'motion/react';
import { Button } from '../ui/Button';
import { Building2, TrendingUp, Hammer } from 'lucide-react';

export const Hero = () => {
  return (
    <section className="relative min-h-screen flex items-center pt-20 overflow-hidden">
      <div className="container mx-auto px-6 relative z-10 grid lg:grid-cols-2 gap-12 items-center">
        <motion.div
          initial={{ opacity: 0, x: -50 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.8, ease: "easeOut" }}
        >
          <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-yellow-500/10 border border-yellow-500/20 mb-8">
            <span className="w-2 h-2 rounded-full bg-yellow-500 animate-pulse" />
            <span className="text-yellow-500 text-sm font-medium tracking-wide">HỆ SINH THÁI ĐA NGÀNH</span>
          </div>
          
          <h1 className="text-5xl lg:text-7xl font-bold text-white leading-[1.1] mb-6">
            Kiến Tạo <br />
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-yellow-300 via-yellow-500 to-yellow-600">
              Thịnh Vượng
            </span>
          </h1>
          
          <p className="text-neutral-400 text-lg mb-8 max-w-xl leading-relaxed">
            Đối tác tin cậy hàng đầu trong lĩnh vực Đầu tư Tài chính, Môi giới Bất động sản và Tổng thầu Xây dựng. Chúng tôi mang đến giải pháp toàn diện cho tài sản của bạn.
          </p>

          <div className="flex flex-wrap gap-4">
            <Button size="lg">
              Khám Phá Dịch Vụ
            </Button>
            <Button variant="outline" size="lg">
              Hồ Sơ Năng Lực
            </Button>
          </div>

          <div className="mt-12 flex items-center gap-8">
            {[
              { icon: TrendingUp, label: "Đầu tư Tài chính" },
              { icon: Building2, label: "Bất động sản" },
              { icon: Hammer, label: "Xây dựng & Thiết kế" }
            ].map((item, idx) => (
              <div key={idx} className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-full bg-neutral-900/80 flex items-center justify-center border border-white/10 backdrop-blur-sm">
                  <item.icon className="w-5 h-5 text-yellow-500" />
                </div>
                <span className="text-neutral-300 text-sm font-medium hidden md:block">{item.label}</span>
              </div>
            ))}
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, scale: 0.9 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.8, delay: 0.2 }}
          className="relative hidden lg:block h-[600px]"
        >
          {/* Main Image Grid Composition */}
          <div className="relative w-full h-full">
             {/* Image 1: Real Estate / Architecture */}
             <div className="absolute top-0 right-0 w-2/3 h-2/3 rounded-2xl overflow-hidden border border-white/10 shadow-2xl z-10">
                <img 
                  src="https://images.unsplash.com/photo-1676198082051-2e5bd135141d?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxsdXh1cnklMjBtb2Rlcm4lMjB2aWxsYSUyMGV4dGVyaW9yJTIwbmlnaHQlMjBnb2xkJTIwbGlnaHRpbmd8ZW58MXx8fHwxNzcwMzg2Mjc0fDA&ixlib=rb-4.1.0&q=80&w=1080"
                  alt="Luxury Villa"
                  className="w-full h-full object-cover hover:scale-110 transition-transform duration-700"
                />
                <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/80 to-transparent p-4">
                  <p className="text-white font-bold text-lg">Bất Động Sản Cao Cấp</p>
                </div>
             </div>

             {/* Image 2: Interior / Construction */}
             <div className="absolute bottom-10 left-0 w-1/2 h-1/2 rounded-2xl overflow-hidden border border-white/10 shadow-2xl z-20">
                <img 
                  src="https://images.unsplash.com/photo-1680503146454-0fe569cef4eb?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxtb2Rlcm4lMjBsdXh1cnklMjBpbnRlcmlvciUyMGRlc2lnbiUyMGxpdmluZyUyMHJvb20lMjBnb2xkJTIwYmxhY2t8ZW58MXx8fHwxNzcwMzg2Mjc0fDA&ixlib=rb-4.1.0&q=80&w=1080"
                  alt="Luxury Interior"
                  className="w-full h-full object-cover hover:scale-110 transition-transform duration-700"
                />
             </div>
             
             {/* Floating Stats Card */}
             <motion.div 
               animate={{ y: [0, -10, 0] }}
               transition={{ duration: 5, repeat: Infinity, ease: "easeInOut" }}
               className="absolute top-1/2 left-1/3 transform -translate-x-1/2 -translate-y-1/2 bg-neutral-900/90 backdrop-blur-xl border border-yellow-500/30 p-4 rounded-xl z-30 shadow-lg shadow-yellow-500/10"
             >
               <div className="flex items-center gap-3">
                 <div className="w-10 h-10 rounded-full bg-yellow-500 flex items-center justify-center">
                   <Building2 className="text-black w-6 h-6" />
                 </div>
                 <div>
                   <p className="text-xs text-neutral-400">Dự án đã hoàn thành</p>
                   <p className="text-xl font-bold text-white">150+</p>
                 </div>
               </div>
             </motion.div>
          </div>
        </motion.div>
      </div>
    </section>
  );
};
