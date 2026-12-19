import React from 'react';
import { Layers, Globe, Cpu, Lock } from 'lucide-react';

const features = [
  {
    icon: Layers,
    title: "Giao diện Tối ưu",
    description: "Thiết kế layout thông minh giúp bạn tập trung vào những chỉ số quan trọng nhất."
  },
  {
    icon: Globe,
    title: "Kết nối Toàn cầu",
    description: "Truy cập vào các thị trường lớn nhất thế giới chỉ với một cú click chuột."
  },
  {
    icon: Cpu,
    title: "Công nghệ AI",
    description: "Tích hợp trí tuệ nhân tạo để dự báo xu hướng và hỗ trợ ra quyết định."
  },
  {
    icon: Lock,
    title: "Bảo mật Đa lớp",
    description: "Hệ thống mã hóa chuẩn quân đội bảo vệ tài sản của bạn 24/7."
  }
];

export const Features = () => {
  return (
    <section className="py-24 relative" id="services">
      {/* Background is now global, so we just use transparent background here */}
      <div className="container mx-auto px-6 relative z-10">
        <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-8">
          {features.map((feature, idx) => (
            <div key={idx} className="group p-8 rounded-2xl bg-neutral-900/30 backdrop-blur-sm border border-white/5 hover:bg-neutral-900/60 hover:border-yellow-500/30 transition-all duration-300">
              <div className="w-14 h-14 rounded-xl bg-neutral-800 flex items-center justify-center mb-6 group-hover:bg-yellow-500 transition-colors duration-300">
                <feature.icon className="w-7 h-7 text-yellow-500 group-hover:text-black transition-colors duration-300" />
              </div>
              <h3 className="text-xl font-bold text-white mb-3 group-hover:text-yellow-400 transition-colors">{feature.title}</h3>
              <p className="text-neutral-400 leading-relaxed group-hover:text-neutral-300 transition-colors">
                {feature.description}
              </p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
};
