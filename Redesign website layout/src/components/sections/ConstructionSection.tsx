import React from 'react';
import { motion } from 'motion/react';
import { CheckCircle2, ArrowRight } from 'lucide-react';
import { Button } from '../ui/Button';

export const ConstructionSection = () => {
  return (
    <section className="py-24 relative bg-neutral-900/30" id="construction">
      <div className="container mx-auto px-6 relative z-10">
        <div className="grid lg:grid-cols-2 gap-16 items-center">
          <div>
             <h2 className="text-3xl md:text-5xl font-bold text-white mb-6">Kiến Trúc & <br/><span className="text-yellow-500">Xây Dựng</span></h2>
             <p className="text-neutral-400 text-lg mb-8 leading-relaxed">
               Biến tầm nhìn của bạn thành hiện thực với đội ngũ kiến trúc sư và kỹ sư hàng đầu. Chúng tôi chuyên thi công biệt thự, cao ốc văn phòng và các công trình mang tính biểu tượng.
             </p>

             <div className="space-y-4 mb-10">
               {[
                 "Thiết kế kiến trúc & nội thất hạng sang",
                 "Tổng thầu thi công xây dựng trọn gói",
                 "Cải tạo & nâng cấp không gian sống",
                 "Giám sát & Quản lý dự án chuyên nghiệp"
               ].map((item, idx) => (
                 <div key={idx} className="flex items-center gap-3">
                   <CheckCircle2 className="w-5 h-5 text-yellow-500 flex-shrink-0" />
                   <span className="text-neutral-300">{item}</span>
                 </div>
               ))}
             </div>

             <Button>
               Tư vấn thiết kế miễn phí <ArrowRight className="w-4 h-4" />
             </Button>
          </div>

          <div className="relative">
             <div className="grid grid-cols-2 gap-4">
                <img 
                  src="https://images.unsplash.com/photo-1721244654392-9c912a6eb236?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxhcmNoaXRlY3R1cmFsJTIwYmx1ZXByaW50JTIwY29uc3RydWN0aW9uJTIwc2l0ZSUyMGx1eHVyeXxlbnwxfHx8fDE3NzAzODYyNzR8MA&ixlib=rb-4.1.0&q=80&w=1080" 
                  alt="Construction Plan"
                  className="rounded-2xl object-cover h-64 w-full translate-y-8"
                />
                <img 
                  src="https://images.unsplash.com/photo-1680503146454-0fe569cef4eb?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxtb2Rlcm4lMjBsdXh1cnklMjBpbnRlcmlvciUyMGRlc2lnbiUyMGxpdmluZyUyMHJvb20lMjBnb2xkJTIwYmxhY2t8ZW58MXx8fHwxNzcwMzg2Mjc0fDA&ixlib=rb-4.1.0&q=80&w=1080" 
                  alt="Finished Interior"
                  className="rounded-2xl object-cover h-64 w-full -translate-y-8"
                />
             </div>
             
             {/* Decorative Elements */}
             <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-24 h-24 bg-yellow-500/20 rounded-full blur-xl -z-10" />
             <div className="absolute -bottom-10 -right-10 w-40 h-40 bg-neutral-800 rounded-full blur-3xl opacity-50 -z-10" />
          </div>
        </div>
      </div>
    </section>
  );
};
