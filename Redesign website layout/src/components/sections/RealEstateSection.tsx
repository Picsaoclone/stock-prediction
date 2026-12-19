import React from 'react';
import { motion } from 'motion/react';
import { MapPin, Bed, Bath, Move, ArrowRight } from 'lucide-react';
import { Button } from '../ui/Button';

const properties = [
  {
    id: 1,
    title: "The Golden Palm Villa",
    location: "Thảo Điền, Quận 2, TP.HCM",
    price: "$2,500,000",
    beds: 5,
    baths: 6,
    area: "450m²",
    image: "https://images.unsplash.com/photo-1676198082051-2e5bd135141d?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxsdXh1cnklMjBtb2Rlcm4lMjB2aWxsYSUyMGV4dGVyaW9yJTIwbmlnaHQlMjBnb2xkJTIwbGlnaHRpbmd8ZW58MXx8fHwxNzcwMzg2Mjc0fDA&ixlib=rb-4.1.0&q=80&w=1080",
    tag: "Độc quyền"
  },
  {
    id: 2,
    title: "Skyline Penthouse",
    location: "Ba Đình, Hà Nội",
    price: "$1,800,000",
    beds: 3,
    baths: 3,
    area: "220m²",
    image: "https://images.unsplash.com/photo-1680503146454-0fe569cef4eb?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxtb2Rlcm4lMjBsdXh1cnklMjBpbnRlcmlvciUyMGRlc2lnbiUyMGxpdmluZyUyMHJvb20lMjBnb2xkJTIwYmxhY2t8ZW58MXx8fHwxNzcwMzg2Mjc0fDA&ixlib=rb-4.1.0&q=80&w=1080",
    tag: "Mới ra mắt"
  },
  {
    id: 3,
    title: "Ocean Pearl Resort",
    location: "Phú Quốc, Kiên Giang",
    price: "$3,200,000",
    beds: 8,
    baths: 10,
    area: "800m²",
    image: "https://images.unsplash.com/photo-1613490493576-7fde63acd811?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&q=80&w=1080", // Using a fallback luxury image if needed, or reusing one from unplash tool if I had searched for it. I'll use a placeholder or safe image. Actually I'll reuse one of the search results to be safe or use a generic one if I can't find one. I'll use the first image again for demo purposes but slightly different crop if possible, or just a placeholder URL. Let's use the first image for now but imagine it's different.
    image: "https://images.unsplash.com/photo-1512917774080-9991f1c4c750?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&q=80&w=1080",
    tag: "Nghỉ dưỡng"
  }
];

export const RealEstateSection = () => {
  return (
    <section className="py-24 relative" id="real-estate">
      <div className="container mx-auto px-6 relative z-10">
        <div className="flex flex-col md:flex-row justify-between items-end mb-12">
           <div>
             <h2 className="text-3xl md:text-5xl font-bold text-white mb-4">Bất Động Sản <span className="text-yellow-500">Hạng Sang</span></h2>
             <p className="text-neutral-400 max-w-xl">Bộ sưu tập những bất động sản đắt giá nhất, được tuyển chọn kỹ lưỡng cho giới thượng lưu.</p>
           </div>
           <Button variant="outline" className="mt-6 md:mt-0">Xem tất cả <ArrowRight className="w-4 h-4" /></Button>
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-8">
          {properties.map((prop) => (
            <motion.div 
              key={prop.id}
              whileHover={{ y: -10 }}
              className="group rounded-2xl overflow-hidden bg-neutral-900 border border-white/5 hover:border-yellow-500/30 transition-all duration-300"
            >
              <div className="relative h-64 overflow-hidden">
                <img 
                  src={prop.image} 
                  alt={prop.title}
                  className="w-full h-full object-cover transition-transform duration-700 group-hover:scale-110" 
                />
                <div className="absolute top-4 left-4 bg-yellow-500 text-black text-xs font-bold px-3 py-1 rounded-full uppercase tracking-wider">
                  {prop.tag}
                </div>
                <div className="absolute bottom-0 left-0 right-0 p-4 bg-gradient-to-t from-black/90 to-transparent">
                  <p className="text-2xl font-bold text-white">{prop.price}</p>
                </div>
              </div>
              
              <div className="p-6">
                <h3 className="text-xl font-bold text-white mb-2 group-hover:text-yellow-500 transition-colors">{prop.title}</h3>
                <div className="flex items-center gap-2 text-neutral-400 text-sm mb-6">
                  <MapPin className="w-4 h-4 text-yellow-500" />
                  {prop.location}
                </div>
                
                <div className="grid grid-cols-3 gap-4 border-t border-white/10 pt-4">
                  <div className="flex flex-col items-center">
                    <Bed className="w-5 h-5 text-neutral-500 mb-1" />
                    <span className="text-sm text-neutral-300">{prop.beds} Ngủ</span>
                  </div>
                  <div className="flex flex-col items-center border-l border-white/10">
                    <Bath className="w-5 h-5 text-neutral-500 mb-1" />
                    <span className="text-sm text-neutral-300">{prop.baths} Tắm</span>
                  </div>
                  <div className="flex flex-col items-center border-l border-white/10">
                    <Move className="w-5 h-5 text-neutral-500 mb-1" />
                    <span className="text-sm text-neutral-300">{prop.area}</span>
                  </div>
                </div>
              </div>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  );
};
